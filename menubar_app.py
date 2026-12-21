import os
import subprocess
from pathlib import Path

import rumps

BASE_DIR = Path(__file__).resolve().parent
APP_PATH = (Path(os.environ["PURESTUDIO_EXECUTABLE"]).resolve().parents[2]
            if "PURESTUDIO_EXECUTABLE" in os.environ else Path("/Applications/PureStudio.app"))
VIEWER_APP = APP_PATH / "Contents/Helpers/PureStudio.app"
if not VIEWER_APP.is_dir():
    VIEWER_APP = BASE_DIR / "build/PureStudio.app/Contents/Helpers/PureStudio.app"
ICON_PATH = str(BASE_DIR / "assets" / "menubar_icon.png")


class PureLabsMenuBarApp(rumps.App):
    def __init__(self):
        super().__init__("PureStudio", icon=ICON_PATH, template=True, title=None, quit_button=None)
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

    def _engine(self, *args):
        result = subprocess.run(
            ["/bin/bash", str(BASE_DIR / "restart_dashboard.command"), *args],
            cwd=BASE_DIR,
            check=False,
        )
        self.status_item.title = (
            "● Engine Running (Port 8000)" if result.returncode == 0
            else "✕ Check data/dashboard-server.log"
        )
        return result.returncode == 0

    def start_server(self, _):
        self.status_item.title = "○ Starting Engine..."
        return self._engine("--start")

    def restart_server(self, _):
        self.status_item.title = "○ Restarting Engine..."
        self._engine()

    def open_studio(self, _):
        if self.start_server(None):
            subprocess.Popen(["open", str(VIEWER_APP)])

    def quit_app(self, _):
        subprocess.run(["/bin/bash", str(BASE_DIR / "restart_dashboard.command"), "--stop"],
                       cwd=BASE_DIR, check=False)
        rumps.quit_application()


if __name__ == "__main__":
    PureLabsMenuBarApp().run()
