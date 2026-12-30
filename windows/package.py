"""Bundle a prepared embedded Python tree and cloudflared into a Windows GUI executable."""
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
src = root / "windows"
runtime, work, output = (Path(arg).resolve() for arg in sys.argv[1:])
work.mkdir(parents=True, exist_ok=True)
os.chdir(work)
shutil.copy(src / "main.go", "main.go")
shutil.copy(src / "resources.json", "resources.json")
shutil.copy(root / "app/static/icon-192.png", "icon.png")
with zipfile.ZipFile("runtime.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
    for folder, prefix in [(runtime, ""), (root / "app", "app/")]:
        for path in sorted(folder.rglob("*")):
            name = path.relative_to(folder).as_posix()
            if (not path.is_file() or path.suffix in {".pyc",".pyo",".db",".log"} or "__pycache__" in name
                    or (not prefix and name.startswith(("app/","site/bin/","start.py"))) or name.startswith(".")):
                continue
            archive.write(path, prefix + name)
    archive.write(src / "start.py", "start.py")
    assert {"app/desktop.py","pythonw.exe","cloudflared.exe","site/fastapi/__init__.py"} <= set(archive.namelist())
subprocess.run(["go-winres","make","--in","resources.json","--arch","amd64"],check=True)
subprocess.run(["go","build","-trimpath","-ldflags","-H=windowsgui","-o",str(output),"."],
               env=dict(os.environ, GO111MODULE="off", GOOS="windows", GOARCH="amd64",CGO_ENABLED="0"),check=True)
