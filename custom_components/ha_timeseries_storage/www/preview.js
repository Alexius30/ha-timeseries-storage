async function start(host){
  try {
    const ui=await import("/ha-ui-core-alexius30/v1.js");
    if(ui.apiVersion!==1 || !["mount","notice","editor","searchable","chart","metric","card"].every(k=>typeof ui[k]==="function"))
      throw Error("API v1 unvollständig");
    if(location.pathname.startsWith("/alexius30-timeseries") || host.hass){
      const {configure}=await import("./configure.js"+new URL(import.meta.url).search);
      configure(host,ui);
    } else (await import("/ha-ui-core-alexius30/example.mjs")).render(host,ui);
  } catch(error) {
    const message=document.createElement("p"),retry=document.createElement("button");
    message.role="alert";
    message.textContent="HA UI Core · Alexius30 fehlt oder ist inkompatibel. Bitte mit Anwendungsmodulen einrichten und neu laden.";
    retry.textContent="Seite neu laden";
    retry.onclick=()=>location.reload();
    (host.shadowRoot??host).replaceChildren(message,retry);
    console.warn("Timeseries Storage",error);
  }
}
if(!customElements.get("ha-storage-preview"))customElements.define("ha-storage-preview",class extends HTMLElement{
  set hass(value){this._hass=value;this.ready?.()}
  get hass(){return this._hass}
  disconnectedCallback(){this.cleanup?.()}
  connectedCallback(){
    this.resume?.();
    if(!this.started){this.started=true;start(this)}
  }
});
