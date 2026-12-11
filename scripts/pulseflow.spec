# -*- mode: python ; coding: utf-8 -*-
# Одна папка: PulseFlow.exe (окно, без консоли) и PulseFlow-cli.exe (--self-test, --probe, --render).
from pathlib import Path

project = Path(SPECPATH).resolve().parent
src = project / "src"
res = project / "resources"
datas = [(str(res / "icons"), "resources/icons"), (str(res / "docs" / "manual.pdf"), "resources/docs")]
excl = ["tkinter", "numpy", "matplotlib", "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtWebEngineCore",
        "PySide6.QtPdf", "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtOpenGL", "PySide6.QtDBus", "PySide6.QtSvg", "win32com", "pythoncom", "pywintypes"]
a = Analysis([str(project / "scripts" / "run_pulseflow.py")], pathex=[str(src)], datas=datas,
             hiddenimports=["pulseflow.app", "pulseflow.ui.tray", "pulseflow.ui.widget", "pulseflow.ui.render",
                            "pulseflow.sources.pdh", "pulseflow.sources.nvml", "pulseflow.sources.shm", "pulseflow.sources.gpu", "pulseflow.updater", "pulseflow.ui.update", "pulseflow.collector"],
             excludes=excl, noarchive=False)
# лишние модули Qt из сборки (меньше размер и память)
drop = ("Qt6Network", "Qt6Qml", "Qt6Quick", "Qt6Pdf", "Qt6OpenGL", "Qt6Svg", "Qt6VirtualKeyboard", "opengl32sw", "Qt6Sql", "Qt6Test")
a.binaries = [b for b in a.binaries if not any(x.lower() in b[0].lower() for x in drop)]
pyz = PYZ(a.pure)
icon = str(res / "icons" / "pulseflow.ico")
gui = EXE(pyz, a.scripts, [], exclude_binaries=True, name="PulseFlow", console=False, upx=False, icon=icon)
cli = EXE(pyz, a.scripts, [], exclude_binaries=True, name="PulseFlow-cli", console=True, upx=False, icon=icon)
coll = COLLECT(gui, cli, a.binaries, a.zipfiles, a.datas, strip=False, upx=False, name="PulseFlow")
import sys as _s
_s.path.insert(0, str(src))
from pulseflow import __version__ as _v
(Path(DISTPATH) / "PulseFlow" / "version.txt").write_text(_v + "\n", encoding="ascii")
