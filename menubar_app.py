import os
import subprocess
import time
import urllib.request
from pathlib import Path

import rumps

BASE_DIR = Path(__file__).resolve().parent
PYTHON_BIN = BASE_DIR / "venv" / "bin" / "python"
APP_PATH = (Path(os.environ["PURESTUDIO_EXECUTABLE"]).resolve().parents[2]
            if "PURESTUDIO_EXECUTABLE" in os.environ else Path("/Applications/PureStudio.app"))
VIEWER_APP = APP_PATH / "Contents/Helpers/PureStudio.app"
if not VIEWER_APP.is_dir():
    VIEWER_APP = BASE_DIR / "build/PureStudio.app/Contents/Helpers/PureStudio.app"
ICON_PATH = str(BASE_DIR / "assets" / "menubar_icon.png")
SERVER_URL = "http://127.0.0.1:8000"


class PureLabsMenuBarApp(rumps.App):
    def __init__(self):
        super().__init__("PureStudio", icon=ICON_PATH, template=True, title=None, quit_button=None)
        self.server_proc = None
        self.status_item = rumps.MenuItem("● Engine Running (Port 8000)")
        self.status_item.set_callback(None)
        self.menu = [
            self.status_item,
            None,
            rumps.MenuItem("Open PureStudio", callback=self.open_studio),
            rumps.MenuItem("Restart Engine", callback=self.restart_server),
            None,
            rumps.MenuItem("Quit PureStudio", callback=self.quit_app),
        ]
        self.start_server(None)

    def _is_running(self):
        try:
            with urllib.request.urlopen(SERVER_URL, timeout=1) as resp:
                return resp.status == 200
        except Exception:
            return False

    def start_server(self, _):
        if self._is_running():
            self.status_item.title = "● Engine Running (Port 8000)"
            return
        self.status_item.title = "○ Starting Engine..."
        cmd = [
            "caffeinate", "-i",
            str(PYTHON_BIN), "-m", "uvicorn",
            "dashboard.app:app",
            "--host", "127.0.0.1",
            "--port", "8000",
        ]
        self.server_proc = subprocess.Popen(
            cmd,
            cwd=str(BASE_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(25):
            if self._is_running():
                self.status_item.title = "● Engine Running (Port 8000)"
                return
            time.sleep(0.3)
        self.status_item.title = "✕ Engine Offline"

    def restart_server(self, _):
        self.status_item.title = "○ Restarting Engine..."
        result = subprocess.run(["/bin/bash", str(BASE_DIR / "restart_dashboard.command")],
                                cwd=BASE_DIR, check=False)
        if result.returncode == 0:
            self.server_proc = None
            self.status_item.title = "● Engine Running (Port 8000)"
        else:
            self.status_item.title = "✕ Restart not verified"

    def open_studio(self, _):
        if not self._is_running():
            self.start_server(None)
        subprocess.Popen(["open", str(VIEWER_APP)])

    def quit_app(self, _):
        subprocess.run(["/bin/bash", str(BASE_DIR / "restart_dashboard.command"), "--stop"],
                       cwd=BASE_DIR, check=False)
        rumps.quit_application()


if __name__ == "__main__":
    PureLabsMenuBarApp().run()
