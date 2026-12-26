"""Local demo. Serve only the static example directories."""
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from shutil import copytree
from functools import partial

with TemporaryDirectory() as tmp:
    copytree("ha-ui-core-alexius30/custom_components/ha_ui_core_alexius30/www",
             Path(tmp)/"ha-ui-core-alexius30")
    copytree("custom_components/ha_timeseries_storage/www",
             Path(tmp)/"ha-timeseries-storage-preview")
    print("http://127.0.0.1:8765/ha-timeseries-storage-preview/index.html")
    print("http://127.0.0.1:8765/ha-ui-core-alexius30/index.html")
    ThreadingHTTPServer(("127.0.0.1",8765),partial(SimpleHTTPRequestHandler,directory=tmp)).serve_forever()
