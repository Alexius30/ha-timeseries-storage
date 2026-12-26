import {configure as openStorage} from "/ha-ui-core-alexius30/storage.mjs";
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
    unselected: "Nicht ausgewählt",
    provisional: "Vorläufig",
    conflict: "Intervallkonflikt",
  };
  const source="ha_timeseries_storage";
  let blocked=false;
  openStorage(host,ui,{source,fields,states,title:"Timeseries Storage",
    pages:[[0,"Übersicht","view-dashboard"],[1,"Datenverwaltung","database"],
      [4,"Speicherintervalle","timer"],[2,"Filter","filter"],[3,"Einstellungen","cog"]],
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
      return host.hass.callWS(payload).catch(error=>{
        if(["unauthorized","invalid_auth"].includes(error?.code))blocked=true;
        throw error;
      });
    }
  });
}
