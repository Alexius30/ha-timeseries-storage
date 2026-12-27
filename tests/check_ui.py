"""Run with Playwright and local Chromium from the repository root."""
from pathlib import Path
import re
from playwright.sync_api import sync_playwright

from os import environ

core = Path(environ.get("UI_CORE","ha-ui-core-alexius30"))/"custom_components/ha_ui_core_alexius30/www"
www = Path("custom_components/ha_timeseries_storage/www")
url="http://localhost/ha-timeseries-storage-preview/index.html"
html=(www/"index.html").read_text()
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=environ.get("CHROMIUM"))
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(2500)
    page.route("**/*",lambda r:r.abort())
    for directory,prefix in [(core,"ha-ui-core-alexius30"),(www,"ha-timeseries-storage-preview")]:
        for file in directory.glob("*"):
            page.route(re.compile(re.escape("http://localhost/"+prefix+"/"+file.name)+r"(?:\?.*)?$"),lambda r,request,f=file:r.fulfill(path=f))
    page.goto("http://localhost/ha-ui-core-alexius30/index.html")
    page.get_by_role("button",name="Speicher",exact=True).click()
    assert "Datenbankspeicher" in page.locator(".bar").inner_text()
    page.goto(url)
    page.locator("main").wait_for()
    for width in [1280,360,320]:
        page.set_viewport_size({"width":width,"height":920})
        for theme in ["Dunkelmodus","Hellmodus"]:
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.get_by_role("button",name=theme).click()
    page.locator(".card select").first.select_option("60")
    assert "1.440" in page.locator(".grid").nth(1).inner_text()
    page.get_by_role("button",name="Neu",exact=True).click()
    assert page.locator(".item").count()==2
    page.get_by_label("Garage").select_option("2")
    assert page.locator(".item").count()==1
    page.goto("about:blank")
    page.route(url,lambda r:r.fulfill(content_type="text/html",body=html.replace("<ha-storage-preview>",'<ha-storage-preview data-extra="10000">')))
    page.goto(url)
    page.locator(".item").first.wait_for()
    assert page.locator(".item").count()==20
    page.get_by_role("searchbox").fill("Messstelle 9999")
    page.get_by_text("Messstelle 9999",exact=False).first.wait_for()
    assert page.locator(".item").count()==1
    assert not errors, errors
    page.route("**/v1.js",lambda r:r.abort())
    page.reload()
    page.get_by_text("fehlt oder ist inkompatibel", exact=False).wait_for()
    assert not errors, errors
    page.unroute("**/v1.js")
    page.get_by_role("button",name="Seite neu laden").click()
    page.locator("main").wait_for()
    page.locator(".scrub").press("Home")
    assert "780" in page.locator("output").inner_text()
    assert not errors, errors
    # Simulate the HA panel host, including detach/reattach and sidebar navigation.
    page.evaluate("""() => {
      const panel = document.createElement('ha-storage-preview');
      panel.panel = {};
      document.body.replaceChildren(panel);
      panel.remove();
      document.body.append(panel);
      document.addEventListener('hass-toggle-menu', () => document.title = 'menu', {once:true});
    }""")
    page.get_by_role("button", name="Menü").click()
    assert page.title()=="menu"
    assert page.locator("main").count()==1
    page.get_by_role("searchbox").fill("kein treffer")
    page.get_by_text("Keine Treffer", exact=True).wait_for()
    assert not errors, errors
    page.route("**/v1.js",lambda r:r.fulfill(content_type="text/javascript",body="export const apiVersion=1"))
    page.reload()
    page.get_by_role("alert").wait_for()
    assert not errors, errors
    # Test the HA-only route against the real Python rule evaluator.
    import sys
    sys.path.insert(0,str(Path.cwd()))
    from custom_components.ha_timeseries_storage.configuration import defaults, evaluate, snapshot
    rows=[dict(entity="sensor.grid",name="Netzleistung",unit="W",device="goe",integration="mqtt",labels=["energy"])]
    state=dict(history_configured=False,config=defaults(),revision=0,known=None,version="0.1.0b9",events=[],
               names={"device":{"goe":"Wallbox"},"label":{"energy":"Energie"}})
    def call(msg):
        if msg["type"]=="ha_timeseries_storage/history_probe":
            assert len(msg)==1
            return dict(tls=False,postgres="18.6",timescale="2.31.0",chunks=135,compression=True,
                        samples=[dict(entity="sensor.test",time="2026-12-23T15:00:00Z",
                                      value=0,measurement="W",state=None)])
        if msg["type"]=="ha_ui_core_alexius30/logs":
            assert msg["source"]=="ha_timeseries_storage"
            return dict(entries=[],stats={},days=[[86400,0]],total=0,page=0)
        config=msg.get("config",state["config"])
        inventory,results=evaluate(config,rows,state["known"])
        if msg["action"]=="save":
            assert msg["revision"]==state["revision"]
            state.update(config=config,revision=state["revision"]+1,known=msg.get("reviewed",state["known"]))
        return dict(state,config=config,rows=rows,inventory=snapshot(inventory),results=results)
    page.expose_function("testRequest",call)
    page.unroute("**/v1.js")
    panel_url="http://localhost/alexius30-timeseries"
    # A cached pre-probe module must never be loaded by the HA panel.
    page.route("http://localhost/ha-ui-core-alexius30/storage.mjs",lambda r:r.abort())
    page.route(panel_url,lambda r:r.fulfill(content_type="text/html",body=html.replace(
        "./preview.js","/ha-timeseries-storage-preview/preview.js?v=13&core=12")))
    page.goto(panel_url)
    page.evaluate("document.querySelector('ha-storage-preview').hass={callWS:window.testRequest}")
    def click(name):
        page.get_by_role("button",name=name,exact=True).click()
        if page.get_by_role("button",name="Entwurf behalten und wechseln").count():
            page.get_by_role("button",name="Entwurf behalten und wechseln").click()
    def visible(value):
        page.get_by_text(value,exact=True).first.wait_for()
    def fits():
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("main.page > #main-navigation [aria-current=page]").wait_for()
    page.locator("main.page > #view .metric.card").first.wait_for()
    assert not page.get_by_text("Kombinierte Filter · 0").count()
    assert not page.get_by_role("alert").count()
    click("Datenverwaltung")
    assert page.get_by_role("button",name="Lesetest starten").is_disabled()
    state["history_configured"]=True
    click("Aktualisieren")
    visible("Lesezugriff eingerichtet · Verbindung bei Bedarf prüfen")
    page.evaluate("""document.querySelector('ha-storage-preview').hass={callWS:msg=>
        msg.type.endsWith('/history_probe')?Promise.reject({code:'timeout'}):window.testRequest(msg)}""")
    click("Lesetest starten")
    page.get_by_text("Zeitlimit erreicht.").first.wait_for()
    page.evaluate("document.querySelector('ha-storage-preview').hass={callWS:window.testRequest}")
    click("Lesetest starten")
    visible("0 · W")
    page.get_by_text("Verbindung unverschlüsselt").first.wait_for()
    page.reload()
    page.evaluate("document.querySelector('ha-storage-preview').hass={callWS:window.testRequest}")
    page.locator("main.page > #view .metric.card").first.wait_for()
    click("Datenverwaltung")
    visible("Lesezugriff eingerichtet · Verbindung bei Bedarf prüfen")
    assert not page.get_by_text("0 · W",exact=True).count()
    fits()
    click("Übersicht")
    click("Erstbestand bestätigen")
    visible("Version 0.1.0b9 · Stand 1")
    fits()
    rows.append(dict(rows[0],entity="sensor.pv",name="PV"))
    click("Aktualisieren")
    page.get_by_text("Bestand nach Merkmalen").click()
    visible("1 neu · Entitäten")
    page.get_by_role("button",name="Neue Entitäten").click()
    assert page.locator(".item").count()==1
    click("Speicherprofile")
    click("Neues Profil")
    page.get_by_label("Profilname").fill("Schnell")
    page.get_by_label("Sekunden",exact=True).fill("10")
    click("Profil hinzufügen")
    fits()
    click("Filter")
    click("Alle anzeigen")
    for field in ("device","label","integration","unit","entity"):
        page.get_by_label("Filtertyp").select_option(field)
    page.get_by_label("Profil sensor.grid").select_option(label="Schnell · 10 s")
    click("Vorschau prüfen")
    page.get_by_text("8 640 / Tag",exact=False).first.wait_for()
    fits()
    click("Einstellungen")
    visible("Keine passenden Ereignisse.")
    page.get_by_label("Standardintervall in Sekunden").fill("30")
    click("Speichern")
    visible("Version 0.1.0b9 · Stand 2")
    assert state["config"]["interval"]==30
    assert state["config"]["rules"][0]["group"]==state["config"]["groups"][0]["id"]
    click("Speicherprofile")
    page.locator(".item").get_by_role("button",name="Bearbeiten",exact=True).first.click()
    page.get_by_label("Sekunden",exact=True).fill("20")
    click("Übernehmen")
    page.locator(".volume .decrease").wait_for()
    assert "4320" in "".join(page.locator(".volume .decrease").inner_text().split())
    click("Filter")
    click("Ausschließen sensor.pv")
    visible("Entwurf geprüft · noch nicht gespeichert.")
    page.get_by_label("Auswahl sensor.grid").check()
    assert page.locator(".bulk-panel[open]").count()
    click("Auswahl leeren")
    assert not page.locator(".bulk-panel[open]").count()
    page.get_by_label("Auswahl sensor.grid").check()
    click("Alle Treffer")
    page.get_by_label("Sammelprofil").select_option(label="Schnell · 20 s")
    click("Auf Auswahl anwenden")
    click("Vorschau prüfen")
    assert page.get_by_role("button",name="Ausschließen sensor.pv").get_attribute("aria-pressed")=="true"
    fits()
    assert not errors,errors
    click("Übersicht")
    page.once("dialog", lambda dialog: dialog.accept())
    state["config"]["rules"].append(dict(field="combined",value='[["unit","W"],["device","goe"]]',action="include",group=""))
    click("Aktualisieren")
    page.get_by_text("Bestand nach Merkmalen").click()
    visible("Kombinierte Filter · 1")
    assert not page.get_by_role("alert").count()
    assert not errors,errors
    state["config"]["provisional"]=False
    rows.extend(dict(rows[0],entity=f"sensor.extra_{i:03}",device="test",unit="%",device_class="battery") for i in range(50))
    state["names"]["device"]["test"]="Testgerät"
    click("Aktualisieren")
    page.get_by_role("button",name="Zu prüfen").click()
    assert page.get_by_label("Filterstatus").input_value()=="unselected"
    assert page.locator(".filter-row").first.locator("p").inner_text()=="Testgerät · Batterie · %"
    assert not page.get_by_label("Filtertyp").locator("option[value=area]").count()
    page.get_by_label("Filterstatus").select_option("")
    for width,key,action in [(1080,"012","Ausschließen"),(360,"014","Freigeben")]:
        page.set_viewport_size({"width":width,"height":620})
        button=page.get_by_role("button",name=action+" sensor.extra_"+key)
        button.evaluate("b=>b.scrollIntoView({block:'center'})")
        before=button.bounding_box()["y"]
        button.click()
        page.locator(".draft-strip summary").wait_for()
        assert abs(before-button.bounding_box()["y"])<2
        fits()
        if key=="012":
            assert "1 neuer Ausschluss" in page.locator(".draft-strip").inner_text()
            page.locator(".draft-strip summary").click()
            assert "0 → 0 / Tag" in page.locator(".draft-strip").inner_text()
            page.locator(".draft-strip summary").click()
    page.get_by_label("Filtertyp").select_option("device")
    page.get_by_label("Filterstatus").select_option("unselected")
    assert page.get_by_text("Testgerät",exact=True).count()==1
    page.get_by_label("Filterstatus").select_option("mixed")
    assert "Gemischt" in page.locator(".filter-row").first.inner_text()
    page.get_by_label("Filterstatus").select_option("")
    click("Ausschließen test")
    page.locator('[aria-label="Ausschließen test"][aria-pressed=true]').wait_for()
    click("Ausschließen test")
    page.get_by_role("dialog").get_by_text("Abbrechen").click()
    assert page.get_by_label("Ausschließen test").get_attribute("aria-pressed")=="true"
    click("Ausschließen test")
    page.get_by_role("dialog").get_by_text("Entfernen",exact=True).click()
    page.locator('[aria-label="Ausschließen test"][aria-pressed=false]').wait_for()
    page.locator(".volume").wait_for()
    assert page.locator(".volume").bounding_box()["y"] < 620
    page.evaluate("""() => {
      const host=document.querySelector('ha-storage-preview');
      host.hass={callWS:msg=>msg.action==="save"?new Promise((_,reject)=>{
        window.rejectSave=()=>reject(new Error("Testfehler"));
      }):window.testRequest(msg)};
    }""")
    click("Speichern")
    page.locator(".busy-indicator").wait_for()
    assert page.locator("main").evaluate("m=>m.inert")
    page.evaluate("window.rejectSave()")
    page.locator(".busy-indicator").wait_for(state="hidden")
    assert page.get_by_role("button",name="Speichern",exact=True).is_enabled()
    assert "Entwurf behalten" in page.locator(".draft-strip").inner_text()
    assert not errors,errors
    browser.close()
