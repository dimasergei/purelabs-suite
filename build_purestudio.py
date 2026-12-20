"""Rebuild both local macOS launchers and rasterize the dashboard brand."""
import plistlib
import re
import json
import subprocess
import sys
import sysconfig
import shutil
from pathlib import Path

from PIL import Image, ImageDraw

root = Path(__file__).resolve().parent
assets = root / "assets"
app = root / "build/PureStudio.app"
polygons = re.findall(r'<polygon points="([^"]+)" fill="#111111"/>',
                      (root / "dashboard/shell.js").read_text())
assert len(polygons) == 3


def logo(size, background):
    image = Image.new("RGBA", (4000, 4000), background)
    draw = ImageDraw.Draw(image)
    for polygon in polygons:
        draw.polygon([tuple(float(v) * 40 for v in pair.split(","))
                      for pair in polygon.split()], fill="#111111")
    return image.resize((size, size), Image.Resampling.LANCZOS)


logo(1024, "white").save(assets / "AppIcon.icns")
logo(44, (0, 0, 0, 0)).save(assets / "menubar_icon.png")
python = str(root / "venv/bin/python")
library = Path(sys.base_prefix) / "lib" / sysconfig.get_config_var("LDLIBRARY")
window = """from Foundation import NSProcessInfo
NSProcessInfo.processInfo().setProcessName_('PureStudio')
import webview
webview.create_window('PureStudio', 'http://127.0.0.1:8000', width=1400, height=900)
webview.start(private_mode=False)
"""
for bundle, suffix, args in [
    (app, "", [str(root / "menubar_app.py")]),
    (app / "Contents/Helpers/PureStudio.app", ".viewer", ["-c", window]),
]:
    contents = bundle / "Contents"
    for folder in ["MacOS", "Resources"]:
        (contents / folder).mkdir(parents=True, exist_ok=True)
    metadata = dict(CFBundleName="PureStudio", CFBundleDisplayName="PureStudio",
                    CFBundleExecutable="PureStudio", CFBundleIconFile="AppIcon",
                    CFBundleIdentifier="com.purelabs.purestudio" + suffix,
                    CFBundleVersion="2", CFBundlePackageType="APPL", LSUIElement=not suffix)
    (contents / "Info.plist").write_bytes(plistlib.dumps(metadata))
    shutil.copyfile(assets / "AppIcon.icns", contents / "Resources/AppIcon.icns")
    launcher = contents / "MacOS/PureStudio"
    # Keep the native bundle identity while running the project's virtualenv.
    argv = ", ".join(map(json.dumps, [python, *args]))
    source = f"""
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
int main(int argc, char **args) {{
    void *lib = dlopen({json.dumps(str(library))}, RTLD_NOW | RTLD_GLOBAL);
    int (*run)(int, char **) = lib ? dlsym(lib, "Py_BytesMain") : NULL;
    if (!run) {{ fprintf(stderr, "%s\\n", dlerror()); return 1; }}
    setenv("PURESTUDIO_EXECUTABLE", args[0], 1);
    char *argv[] = {{{argv}, NULL}};
    return run({len(args)+1}, argv);
}}
"""
    subprocess.run(["clang", "-x", "c", "-", "-o", str(launcher)],
                   input=source, text=True, check=True)
