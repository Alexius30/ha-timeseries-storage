// The server owns rule evaluation, validation and persistence. No state subscriptions.
export function configure(host,ui){
  const {mount,element:el,card,metric,segments,searchable,notice}=ui;
  const main=mount(host,"Timeseries Storage");
  const fields={entity:"Entitäten",device:"Geräte",integration:"Integrationen",label:"Labels",unit:"Einheiten"};
  const states={excluded:"Ausgeschlossen",included:"Freigegeben",unselected:"Nicht ausgewählt",provisional:"Vorläufig",conflict:"Intervallkonflikt"};
  const line=(...children)=>{const box=el("div",null,"line");box.append(...children);return box};
  const text=value=>el("p",value,"muted");
  const button=(label,fn)=>{const b=el("button",label);b.type="button";b.onclick=fn;return b};
  function select(label,entries,value){
    const s=el("select");s.setAttribute("aria-label",label);
    for(const [id,title] of entries)s.add(new Option(title,id));
    s.value=value;return s;
  }
  function input(label,value,type="text"){
    const node=el("input");node.type=type;node.placeholder=label;node.setAttribute("aria-label",label);
    node.value=value;return node;
  }
  let data,cfg,dirty=false,page=0,field="entity",onlyNew=false,filter="",busy=false;
  const banner=el("div"),actions=el("div"),content=el("div",null,"fields");
  const nav=segments(["Übersicht","Datenverwaltung","Filter","Einstellungen"],i=>{
    page=i;if(data)draw();
  });
  const preview=button("Vorschau prüfen",()=>request("preview"));
  const save=button("Speichern",()=>request("save"));
  const reload=button("Aktualisieren",()=>{
    if(!dirty||confirm("Ungespeicherte Änderungen verwerfen?"))request("read");
  });
  main.append(nav,banner,actions,content);
  const flash=(message,level="info")=>banner.replaceChildren(notice(level,message));
  function changed(refresh=true){
    dirty=true;flash("Ungespeichert · Ergebnisse gelten für die letzte Prüfung.","warning");
    save.disabled=false;
    if(refresh)draw();
  }
  async function request(action,reviewed){
    if(busy)return;
    if(action!=="read" && content.querySelector("form:invalid")){
      content.querySelector("form:invalid").reportValidity();return;
    }
    busy=true;main.inert=true;flash("Bestand wird geprüft …");
    try{
      const payload={type:"ha_timeseries_storage/configuration",action};
      if(action!=="read")Object.assign(payload,{config:cfg,revision:data.revision});
      if(reviewed)payload.reviewed=reviewed;
      const response=await host.hass.callWS(payload);
      data=response;cfg=data.config;
      if(action!=="preview")dirty=false;
      save.disabled=!dirty;
      actions.replaceChildren(line(text("Version "+data.version+" · Stand "+data.revision),line(reload,preview,save)));
      flash(action==="save"?"Konfiguration lokal gespeichert. Keine Messdaten geschrieben.":
        dirty?"Entwurf geprüft · noch nicht gespeichert.":"Konfigurationsbetrieb · keine aktive Aufzeichnung.");
      draw();
    }catch(error){
      flash(error.message||"Konfiguration konnte nicht geladen werden.","error");
      if(!data)actions.replaceChildren(reload);
    }finally{busy=false;main.inert=false}
  }
  function draw(){
    content.replaceChildren();
    const known=data.known;
    const pending={};
    for(const [key,items] of Object.entries(data.inventory)){
      const seen=new Set(known?.[key]||[]);
      pending[key]=new Set(known?items.filter(id=>!seen.has(id)):[]);
    }
    const rows=new Map(data.rows.map(row=>[row.entity,row]));
    const title=(key,id)=>key==="entity"?rows.get(id)?.name||id:data.names[key]?.[id]||id;
    const groupOptions=()=>[["","Standard · "+cfg.interval+" s"],...cfg.groups.map(g=>[g.name,g.name+" · "+g.seconds+" s"])];
    const section=name=>{const box=card(name);content.append(box);return box};
    const navigate=(key,fresh=false)=>{
      field=key;onlyNew=fresh;filter="";nav.children[2].click();
    };
    if(page===0){
      const grid=el("div",null,"grid"),stats=Object.values(data.results);
      const tile=metric({label:"Neue Entitäten",value:pending.entity.size,detail:known?"Seit der Bestandsprüfung":"Erstbestand offen"});
      tile.append(button("Neue prüfen",()=>navigate("entity",!!known)));
      grid.append(tile,metric({label:"Entitäten im Bestand",value:rows.size,detail:"Aktuell in HA mit Zustand"}),
        metric({label:"Freigegeben",value:stats.filter(r=>r.status==="included").length,detail:"Regelvorschau"}));
      content.append(grid);
      const info=section("Wichtige Hinweise");
      info.append(notice("warning","Keine Datenbank verbunden. Filter und Intervalle werden ausschließlich simuliert."));
      const conflicts=stats.filter(r=>r.status==="conflict").length;
      if(conflicts)info.append(notice("error",conflicts+" Intervallkonflikte. Filter prüfen."));
      if(!known){
        info.append(text("Erstbestand als Vergleichsbasis merken. Damit wird keine Entität automatisch freigegeben."));
        const accept=button("Erstbestand bestätigen",()=>request("save",data.inventory));
        accept.disabled=dirty;info.append(accept);
      }
      const review=section("Bestand überprüfen");
      for(const [key,label] of Object.entries(fields))
        review.append(line(text(label+" · "+data.inventory[key].length),button(known?pending[key].size+" neu · "+label:label,()=>navigate(key,!!known))));
    }
    if(page===1){
      section("Datenbanken").append(text("Keine Verbindung eingerichtet. TimescaleDB wird in diesem Schritt weder abgefragt noch verändert."));
      const groups=section("Speicherintervalle");
      groups.append(text("Standard · "+cfg.interval+" s. Unter Filter können Einträge einer Gruppe zugeordnet werden."));
      function groupRow(group){
        const name=input("Gruppenname",group?.name||""),seconds=input("Sekunden",group?.seconds??60,"number");
        seconds.min=1;seconds.max=86400;
        const apply=button(group?"Übernehmen":"Gruppe hinzufügen",()=>{
          const key=name.value.trim(),n=seconds.valueAsNumber;
          if(!key||!Number.isInteger(n)||n<1||n>86400||cfg.groups.some(g=>g!==group&&g.name.toLowerCase()===key.toLowerCase()))
            return flash("Eindeutigen Namen und 1 bis 86400 Sekunden angeben.","error");
          if(group){
            for(const rule of cfg.rules)if(rule.group===group.name)rule.group=key;
            Object.assign(group,{name:key,seconds:n});
          }else cfg.groups.push({name:key,seconds:n});
          changed();
        });
        const row=line(name,seconds,apply);
        if(group)row.append(button("Entfernen",()=>{
          if(cfg.rules.some(r=>r.group===group.name))return flash("Gruppe ist noch zugeordnet.","warning");
          cfg.groups.splice(cfg.groups.indexOf(group),1);changed();
        }));
        groups.append(row);
      }
      cfg.groups.forEach(groupRow);groupRow();
      const missing=(known?.entity||[]).filter(id=>!rows.has(id));
      const old=section("Altdaten prüfen");
      old.append(text("Prüfgrenze "+cfg.review_days+" Tage · Datenalter erst mit Datenbankzugriff prüfbar. "+missing.length+" bisher bekannte IDs haben aktuell keinen HA-Zustand. Das ist kein Löschgrund."));
      if(missing.length)old.append(searchable(missing,id=>text(id),(id,q)=>id.includes(q)).root);
      const plans=section("Zusammenführung vormerken");
      plans.append(text("Nur Prüfauftrag für Umbenennung oder Gerätetausch. Verlauf und Einheiten müssen vor einer späteren Übernahme geprüft werden."));
      const from=input("Bisherige Entitäts-ID",""),to=input("Neue Entitäts-ID","");
      plans.append(line(from,to,button("Vormerken",()=>{
        const source=from.value.trim(),target=to.value.trim();
        if(source===target||!rows.has(target)||!(rows.has(source)||missing.includes(source)))
          return flash("Zwei unterschiedliche bekannte IDs und ein aktuelles Ziel angeben.","error");
        cfg.plans.push({source,target});changed();
      })));
      cfg.plans.forEach((p,i)=>plans.append(line(text(p.source+" → "+p.target),button("Vormerkung entfernen",()=>{cfg.plans.splice(i,1);changed()}))));
    }
    if(page===2){
      if(field!=="entity" && filter!=="rules")filter="";
      const box=section("Freigaben und Ausschlüsse");
      box.append(text("Ein Ausschluss hat immer Vorrang. Neue Einträge einzeln prüfen. Integrationen entsprechen der HA-Plattform. Geräte-Labels gelten für zugehörige Entitäten."));
      const type=select("Filtertyp",Object.entries(fields),field);
      type.onchange=()=>{field=type.value;filter="";draw()};
      const fresh=button(onlyNew?"Alle anzeigen":"Nur neue",()=>{onlyNew=!onlyNew;draw()});
      fresh.disabled=!known;
      const status=select("Filterstatus",[["","Alle Zustände"],["rules","Mit Regel"],...Object.entries(states)],filter);
      status.onchange=()=>{filter=status.value;draw()};
      box.append(line(type,fresh,status));
      const rules=new Map(cfg.rules.filter(r=>r.field===field).map(r=>[r.value,r]));
      const ids=[...new Set([...data.inventory[field],...rules.keys()])];
      const options=groupOptions();
      const list=searchable(ids,id=>{
        const row=el("div",null,"line item"),desc=el("div"),result=field==="entity"?data.results[id]:null;
        desc.append(el("b",title(field,id)),text(id+(pending[field].has(id)?" · Neu":"")));
        if(result)desc.append(text(states[result.status]+(result.seconds?" · "+result.seconds+" s":"")));
        const rule=rules.get(id);
        const choice=select("Regel "+id,[["","Keine Regel"],["include","Freigeben"],["exclude","Ausschließen"]],rule?.action||"");
        const group=select("Gruppe "+id,options,rule?.group||"");
        group.disabled=choice.value!=="include";
        function update(){
          const old=rules.get(id);
          if(old)cfg.rules.splice(cfg.rules.indexOf(old),1);
          rules.delete(id);
          group.disabled=choice.value!=="include";
          if(group.disabled)group.value="";
          if(choice.value){
            const next={field,value:id,action:choice.value,group:group.value};
            cfg.rules.push(next);rules.set(id,next);
          }
          changed(false);
        }
        choice.onchange=group.onchange=update;
        row.append(desc,choice,group);return row;
      },(id,q)=>(!onlyNew||pending[field].has(id))&&(!filter||(filter==="rules"?rules.has(id):
        field==="entity"&&data.results[id]?.status===filter))&&
        (id+" "+title(field,id)+(field==="entity"?" "+(rows.get(id)?.unit||""):"")).toLowerCase().includes(q),"Name, ID oder Einheit suchen");
      if(field!=="entity")status.options.length=2;
      if(onlyNew||filter)list.refresh();
      box.append(list.root);
    }
    if(page===3){
      const general=section("Allgemeine Einstellungen");
      const levels=[["info","Informationen"],["warning","Warnungen"],["error","Fehler"]];
      general.append(ui.editor([
        {key:"interval",label:"Standardintervall in Sekunden",type:"number",min:1,max:86400,value:cfg.interval},
        {key:"review_days",label:"Altdaten prüfen ab Tagen",type:"number",min:1,max:36500,value:cfg.review_days},
        {key:"provisional",label:"Neue Entitäten vorläufig einplanen",type:"checkbox",value:cfg.provisional},
        {key:"log_level",label:"Lokales Protokoll ab",options:levels,value:cfg.log_level}
      ],(key,value)=>{cfg[key]=value;changed(false)}));
      const log=section("Systemprotokoll");
      const fallback=()=>{
        log.replaceChildren(log.firstChild,text("Lokaler Rückfall · bis zu 100 Ereignisse seit Laden der Integration."));
        if(!data.events.length)log.append(text("Keine Ereignisse vorhanden."));
        for(const event of data.events)log.append(notice(event.level,
          new Date(event.time).toLocaleString("de-AT")+" · "+event.code+" · "+event.message));
      };
      log.append(text("Zentrales Protokoll wird geladen …"));
      import("/ha-ui-core-alexius30/logs.js").then(({logView})=>{
        if(!log.isConnected)return;
        log.replaceChildren(log.firstChild,text("Timeseries Storage · globale Filter und Aufbewahrung im UI Core"),
          logView(host.hass,"ha_timeseries_storage",fallback));
      }).catch(fallback);
    }
  }
  flash("Warte auf Home Assistant …");
  host.ready=()=>{host.ready=null;request("read")};
  if(host.hass)host.ready();
}
