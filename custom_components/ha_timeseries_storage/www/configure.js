const {configure: openStorage} = await import("/ha-ui-core-alexius30/storage.mjs"+new URL(import.meta.url).search);
export function configure(host,ui){
  const fields = {
    entity: "Entitäten",
    combined: "Kombinierte Filter",
    device: "Geräte",
    label: "Labels",
    area: "Bereiche",
    device_class: "Geräteklassen",
    state_class: "Zustandsklassen",
    integration: "Integrationen",
    domain: "Domänen",
    unit: "Einheiten",
  };
  const states = {
    paused: "Pausiert",
    excluded: "Ausgeschlossen",
    included: "Freigegeben",
    unselected: "Zu prüfen",
    provisional: "Vorläufig",
    conflict: "Intervallkonflikt",
  };
  const source="ha_timeseries_storage";
  let blocked=false, inventory;
  const classNames={power:"Leistung",energy:"Energie",battery:"Batterie",battery_charging:"Ladevorgang",
    humidity:"Luftfeuchtigkeit",temperature:"Temperatur",pressure:"Druck",atmospheric_pressure:"Luftdruck",
    signal_strength:"Signalstärke",current:"Stromstärke",voltage:"Spannung",frequency:"Frequenz",
    motion:"Bewegung",door:"Tür",window:"Fenster",distance:"Entfernung",speed:"Geschwindigkeit",
    duration:"Dauer",timestamp:"Zeitstempel",illuminance:"Beleuchtungsstärke",moisture:"Feuchtigkeit",
    data_rate:"Datenrate",water:"Wasser",gas:"Gas",volume:"Volumen",opening:"Öffnung",smoke:"Rauch"};
  openStorage(host,ui,{source,fields,states,classNames,title:"Timeseries Storage",
    pages:[[0,"Übersicht","view-dashboard"],[2,"Filter","filter"],[4,"Speicherprofile","timer"],
      [1,"Datenverwaltung","database"],[3,"Einstellungen","cog"]],
    async trial(action, run="", token=""){
      if(blocked)throw Error("Zugriff gesperrt.");
      try {
        return await host.hass.callWS({type:source+"/trial",action,run,token,
          confirm:action==="start"||action==="delete"});
      } catch(error) {
        if(["unauthorized","invalid_auth"].includes(error?.code))blocked=true;
        throw error;
      }
    },
    async readCapture(){
      if(blocked)throw Error("Zugriff gesperrt.");
      try {
        return await host.hass.callWS({type:source+"/capture_status"});
      } catch(error) {
        if(["unauthorized","invalid_auth"].includes(error?.code))blocked=true;
        throw error;
      }
    },
    async readHistory(){
      if(blocked)throw Error("Zugriff gesperrt.");
      try {
        return await host.hass.callWS({type:source+"/history_probe"});
      } catch(error) {
        if(["unauthorized","invalid_auth"].includes(error?.code))blocked=true;
        const messages=new Map(Object.entries({
          disabled:"Lesezugriff zuerst in Home Assistant über „Neu konfigurieren“ aktivieren.",
          unsafe:"Prüfung abgebrochen. Rollenmitgliedschaft oder zu hohe Rechte.",
          permission:"Leserechte fehlen.",auth:"Anmeldung fehlgeschlagen.",
          schema:"Tabellen und Spaltentypen prüfen.",timeout:"Zeitlimit erreicht.",
          unavailable:"Integration neu geladen. Ansicht aktualisieren.",busy:"Prüfung derzeit nicht möglich.",hypertable:"Hypertable fehlt.",
          extension:"TimescaleDB fehlt.",identity:"Datenbank oder Rolle prüfen."
        }));
        throw Error(messages.get(error?.code) || "Leseprüfung fehlgeschlagen.");
      }
    },
    reportFailure(){
      if(blocked)return;
      host.hass.callWS({type:source+"/ui_failure"}).catch(()=>console.warn("Lokales UI-Protokoll nicht erreichbar"));
    },
    requestData(action,config,revision,reviewed,filters){
      const payload={type:source+"/configuration",action};
      if(action!=="read")Object.assign(payload,{config,revision});
      if(filters)payload.filters=filters;
      if(reviewed)payload.reviewed=reviewed;
      if(blocked)throw Error("Zugriff gesperrt. Berechtigungen prüfen und neu laden.");
      if(action!=="read" && inventory?.inventory_id)payload.inventory_id=inventory.inventory_id;
      return host.hass.callWS(payload).then(result=>{
        if(result.rows) {
          const {rows,names,categories,inventory:values,inventory_id,known}=result;
          inventory={rows,names,categories,inventory:values,inventory_id,known};
        } else if("known" in result)inventory.known=result.known;
        return {...inventory,...result};
      }).catch(error=>{
        if(["unauthorized","invalid_auth"].includes(error?.code))blocked=true;
        throw error;
      });
    }
  });
}
