import {element as el,card,metric,bar,segments,pagedList,styles,number} from "./ui-core.mjs";
const host=document.querySelector("ha-storage-preview"),root=host.attachShadow({mode:"open"});
const main=el("main"),head=el("header",null,"line"),theme=el("button","Dunkelmodus");
theme.onclick=()=>theme.textContent=host.toggleAttribute("dark")?"Hellmodus":"Dunkelmodus";
head.append(el("h1","Langzeitspeicher"),theme);
root.append(el("style",styles),main);
const sample=[
 ["Netzleistung","W",8640],["PV-Leistung","W",4320],["Batterieleistung","W",2880],
 ["Wallbox","W",960],["Außentemperatur","°C",96],["Garage","Kontakt",14,1],
 ["R4 Batterieladestand","%",23,1],["Signalstärke","dBm",720,2]
];
const names=["Aktiv","Neu","Ausgeschlossen"];
const data=sample.map(([name,unit,n,state=0])=>({name,unit,n,state}));
for(let i=1;i<=Number(host.dataset.extra||0);i++)data.push({name:"Temperatur Messstelle "+i,unit:"°C",n:96,state:0});
for(const e of data){
 e.id="sensor."+e.name.toLowerCase().replaceAll(" ","_");
 e.search=[e.name,e.id,e.unit].join(" ").toLowerCase();
}
const metrics=el("div",null,"grid"),pair=el("div",null,"grid");
const top=card("Meiste Messpunkte · 24 h"),sim=card("Intervall simulieren"),compare=el("div");
const interval=el("select");interval.setAttribute("aria-label","Neues Intervall");
for(const seconds of [1,5,10,30,60,300])interval.add(new Option(seconds+" s",seconds,false,seconds===30));
function project(){
 const after=86400/Number(interval.value),max=Math.max(8640,after);
 compare.replaceChildren(bar("Bisher · 10 s",8640,max),bar("Entwurf",after,max),
 el("strong",new Intl.NumberFormat("de-DE",{style:"percent",maximumFractionDigits:1,signDisplay:"exceptZero"}).format(after/8640-1)+" pro Tag","value"));
}
interval.onchange=project;project();
sim.append(el("span","Netzleistung · alle "),interval,compare,el("span","Modell für feste Intervalle bei durchgehendem Betrieb.","muted"));
pair.append(top,sim);
const panel=card("Entitäten"),search=el("input"),note=el("span",null,"muted");
search.type="search";search.placeholder="Name, ID oder Einheit suchen";search.setAttribute("aria-label",search.placeholder);
let mode=0;
const tabs=segments(["Alle",...names],i=>{mode=i;filter()});
function summary(){
 const selected=data.filter(e=>e.state!==2),total=selected.reduce((sum,e)=>sum+e.n,0);
 metrics.replaceChildren(metric({label:"Datenbank",value:"5.566",unit:"MB",detail:"Stand der Migration"}),
 metric({label:"Messpunkte / Tag",value:number.format(total),detail:"Beispiel mit aktueller Auswahl"}),
 metric({label:"Aufzeichnung",value:selected.length,unit:"von "+data.length,detail:data.filter(e=>e.state===1).length+" vorläufig aktiv"}));
 const ranked=selected.sort((a,b)=>b.n-a.n).slice(0,5);
 top.replaceChildren(top.firstChild,...ranked.map(e=>bar(e.name,e.n,ranked[0].n)));
 if(!ranked.length)top.append(el("span","Keine aktive Entität"));
}
const list=pagedList(data,e=>{
 const row=el("div",null,"line item"),info=el("div"),select=el("select");
 info.append(el("b",e.name+" · "+e.unit),el("div",e.id,"muted"));
 select.setAttribute("aria-label",e.name);
 names.forEach((name,i)=>select.add(new Option(name,i,false,i===e.state)));
 select.onchange=()=>{
   e.state=Number(select.value);summary();
   if(mode){filter();search.focus()}
 };
 row.append(info,select);return row;
});
function filter(){
 const q=search.value.trim().toLowerCase();
 list.filter(e=>(!mode||e.state===mode-1)&&e.search.includes(q));
 note.textContent=mode===2?"Neue Entitäten werden bis zur Entscheidung aufgezeichnet.":"";
}
let frame;
search.oninput=()=>{cancelAnimationFrame(frame);frame=requestAnimationFrame(filter)};
panel.append(tabs,note,search,list.root);
main.append(head,el("span","Interaktive Vorschau · Beispieldaten · Änderungen gelten bis zum Neuladen","muted"),metrics,pair,panel);
summary();
