# PyInstaller recipe for Ridegears.app. Run through build-app.sh on a Mac.
import re
from PyInstaller.utils.hooks import copy_metadata
version = re.search(r'VERSION = "v([\d.]+)"', open("ridegears.py").read()).group(1)
# the package details include the licenses of everything that ships inside the app
notices = copy_metadata("bleak", recursive=True) + copy_metadata("pywebview", recursive=True)
a = Analysis(["desktop.py"], datas=[("ui.html", "."), ("LICENSE", ".")] + notices,
             hiddenimports=["CoreBluetooth", "libdispatch", "bleak.backends.corebluetooth.client",
                            "bleak.backends.corebluetooth.scanner", "webview.platforms.cocoa"],
             excludes=["tkinter", "PyQt5", "PyQt6", "PySide6", "gi"])
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="Ridegears", console=False, upx=False)
app = BUNDLE(COLLECT(exe, a.binaries, a.datas, name="Ridegears", upx=False),
             name="Ridegears.app", icon="icon.icns", bundle_identifier="local.ridegears", version=version,
             info_plist={"NSBluetoothAlwaysUsageDescription":
                         "Ridegears connects your Zwift Ride and trainer, and passes them on to SYSTM.",
                         "NSHighResolutionCapable": True,
                         "LSApplicationCategoryType": "public.app-category.healthcare-fitness"})
