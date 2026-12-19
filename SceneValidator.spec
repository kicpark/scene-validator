# -*- mode: python ; coding: utf-8 -*-
# PyInstaller build recipe ("spec") for the Windows app.
# Run through scripts\package.cmd (it builds the C++ release engine first).
# Result: dist\SceneValidator\SceneValidator.exe + dist\SceneValidator\_internal\ (one-folder build).
import sys
from pathlib import Path

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
)

ROOT = Path(SPECPATH)  # SPECPATH = folder of this spec file (the repository root)
sys.path.insert(0, str(ROOT))
from gui import __version__  # single source of the product version (gui/__init__.py has no Qt import)

# "x.y.z" becomes four numbers (x, y, z, 0): Windows file versions always have four parts.
VERSION_QUAD = (tuple(int(part) for part in __version__.split(".")) + (0, 0, 0, 0))[:4]
VERSION_TEXT = ".".join(str(part) for part in VERSION_QUAD)
# Windows file properties (right click on the exe -> Properties -> Details), built from __version__.
VERSION_INFO = VSVersionInfo(
    ffi=FixedFileInfo(filevers=VERSION_QUAD, prodvers=VERSION_QUAD, mask=0x3F, flags=0x0,
                      OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
    kids=[
        StringFileInfo([StringTable("040904B0", [
            StringStruct("CompanyName", ""),
            StringStruct("FileDescription", "Scene Validator - 3D object name and scale checker"),
            StringStruct("FileVersion", VERSION_TEXT),
            StringStruct("InternalName", "SceneValidator"),
            StringStruct("OriginalFilename", "SceneValidator.exe"),
            StringStruct("ProductName", "Scene Validator"),
            StringStruct("ProductVersion", VERSION_TEXT),
        ])]),
        VarFileInfo([VarStruct("Translation", [1033, 1200])]),
    ],
)

ENGINE = ROOT / "build" / "release" / "scene-validator.exe"
if not ENGINE.is_file():
    raise SystemExit("release engine missing: %s (run scripts\\build-engine-release.cmd)" % ENGINE)

SAMPLE_FILES = ["01_valid_scene.csv", "02_invalid_scene.csv", "03_fixed_scene.csv", "04_malformed_scene.csv"]

# Modules the app never imports. Dropping them keeps the package small.
EXCLUDES = [
    # development-only
    "gui.tests", "unittest", "pydoc", "doctest", "test", "tkinter", "turtle", "lib2to3",
    "distutils", "setuptools", "pkg_resources", "pip",
    # network / TLS / OpenSSL (the app never touches the network; hashlib falls back to built-in hashes)
    "ssl", "_ssl", "_hashlib", "ftplib", "http", "urllib.request", "smtplib",
    # unused Qt modules (the app only uses QtCore, QtGui, QtWidgets)
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
    "PySide6.QtWebChannel", "PySide6.QtWebSockets", "PySide6.QtWebView",
    "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.Qt3DInput", "PySide6.Qt3DLogic",
    "PySide6.Qt3DAnimation", "PySide6.Qt3DExtras",
    "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuickWidgets", "PySide6.QtQuickControls2",
    "PySide6.QtQuick3D", "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets",
    "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtGraphs", "PySide6.QtPdf",
    "PySide6.QtPdfWidgets", "PySide6.QtSql", "PySide6.QtNetwork", "PySide6.QtBluetooth",
    "PySide6.QtNfc", "PySide6.QtPositioning", "PySide6.QtLocation", "PySide6.QtSensors",
    "PySide6.QtSerialPort", "PySide6.QtSerialBus", "PySide6.QtTest", "PySide6.QtDesigner",
    "PySide6.QtHelp", "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets", "PySide6.QtSvg",
    "PySide6.QtSvgWidgets", "PySide6.QtXml", "PySide6.QtRemoteObjects", "PySide6.QtScxml",
    "PySide6.QtStateMachine", "PySide6.QtTextToSpeech", "PySide6.QtSpatialAudio",
    "PySide6.QtUiTools", "PySide6.QtConcurrent", "PySide6.QtDBus", "PySide6.QtHttpServer",
    "PySide6.QtAxContainer", "PySide6.QtPrintSupport",
]

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT)],
    binaries=[(str(ENGINE), "engine")],  # -> _internal\engine\scene-validator.exe
    datas=[(str(ROOT / "gui" / "style.qss"), "gui")]
          + [(str(ROOT / "samples" / name), "samples") for name in SAMPLE_FILES],
    hiddenimports=[],
    hookspath=[],
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
)
# Qt ships far more than this app uses. Keep only what a QtCore/QtGui/QtWidgets desktop app needs:
# the three Qt libraries, the Windows platform plugin, the Windows style plugin and a few image readers.
KEEP_QT_LIBS = {"qt6core.dll", "qt6gui.dll", "qt6widgets.dll"}
KEEP_QT_PLUGINS = {"platforms/qwindows.dll", "styles/qmodernwindowsstyle.dll",
                   "imageformats/qico.dll", "imageformats/qgif.dll", "imageformats/qjpeg.dll"}


def wanted(dest: str) -> bool:
    name = dest.replace("\\", "/").lower()
    base = name.rsplit("/", 1)[-1]
    if "pyside6/plugins/" in name:
        return name.split("pyside6/plugins/", 1)[1] in KEEP_QT_PLUGINS
    if "pyside6/translations/" in name:
        return False  # the app loads no Qt translation files
    if base == "opengl32sw.dll":  # software OpenGL fallback; widgets use the raster engine
        return False
    if base.startswith("qt6") and base.endswith(".dll"):
        return base in KEEP_QT_LIBS
    if base.startswith("libssl-"):
        return False
    return True


a.binaries = [item for item in a.binaries if wanted(item[0])]
a.datas = [item for item in a.datas if wanted(item[0])]

pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,  # one-folder build: libraries stay next to the exe
    name="SceneValidator",
    debug=False,
    strip=False,
    upx=False,
    console=False,  # --windowed: no console window
    icon=str(ROOT / "packaging" / "SceneValidator.ico"),
    version=VERSION_INFO,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="SceneValidator")
