"""Run with Playwright and local Chromium from the repository root."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

www = Path("custom_components/ha_timeseries_storage/www")
source = "const el=element;\n" + (www/"ui-core.mjs").read_text() + "\n" + (www/"preview.mjs").read_text().split("\n",1)[1]
html = Path("preview.html").read_text().replace(' src="./'+str(www)+'/preview.mjs">','>'+source)
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(2500)
    page.set_content(html)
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
    page.set_content(html.replace("<ha-storage-preview>",'<ha-storage-preview data-extra="10000">'))
    page.locator(".item").first.wait_for()
    assert page.locator(".item").count()==20
    page.get_by_role("searchbox").fill("Messstelle 9999")
    page.get_by_text("Messstelle 9999",exact=False).first.wait_for()
    assert page.locator(".item").count()==1
    assert not errors, errors
    browser.close()
