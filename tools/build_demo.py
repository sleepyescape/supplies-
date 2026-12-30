"""Собирает страницу загрузки и отдельную демонстрацию в docs/ для GitHub Pages.

Запуск: python3 tools/build_demo.py
Сайт: Settings → Pages → Deploy from a branch → папка /docs.
"""
from pathlib import Path
import json
import shutil

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs"
STATIC = ROOT / "app" / "static"


def copy(src: Path, name: str, replace: dict[str, str] | None = None) -> None:
    text = src.read_text(encoding="utf-8")
    for a, b in (replace or {}).items():
        text = text.replace(a, b)
    (OUT / name).write_text(text, encoding="utf-8")


OUT.mkdir(exist_ok=True)
copy(ROOT / "demo" / "downloads.html", "index.html")
copy(ROOT / "demo" / "app.html", "demo.html",
     {'<link rel="icon"': '<link rel="manifest" href="manifest.webmanifest">\n  <link rel="icon"'})
copy(ROOT / "demo" / "mock.js", "mock.js")
copy(STATIC / "app.js", "app.js", {'href="/privacy"': 'href="privacy.html"',
                                   'navigator.serviceWorker.register("/sw.js")': 'navigator.serviceWorker.register("sw.js")'})
copy(STATIC / "style.css", "style.css")
copy(STATIC / "privacy.html", "privacy.html", {'href="/static/style.css"': 'href="style.css"', 'href="/"': 'href="./"'})
copy(STATIC / "sw.js", "sw.js", {'["/", "/static/style.css", "/static/app.js", "/static/icon.svg", "/manifest.webmanifest"]':
                                 '["./", "demo.html", "style.css", "app.js", "mock.js", "icon.svg"]'})
for name in ("icon.svg", "icon-180.png", "icon-192.png", "icon-512.png", "parcel.svg", "manrope.ttf", "OFL.txt"):
    shutil.copy(STATIC / name, OUT / name)

manifest = json.loads((STATIC / "manifest.webmanifest").read_text(encoding="utf-8"))
manifest.update(name="Снабженец · Демо", short_name="Демо", start_url="./demo.html", scope="./")
manifest["icons"] = [{**i, "src": i["src"].removeprefix("/static/")} for i in manifest["icons"]]
(OUT / "manifest.webmanifest").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
(OUT / ".nojekyll").write_text("")
print("Готово:", OUT)
