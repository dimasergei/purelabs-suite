import random
import re
import time
from xml.etree import ElementTree

import uiautomator2

from . import device_manager as dm

PACKAGES = {
    "instagram": ["com.instagram.android"],
    "tiktok": ["com.ss.android.ugc.trill", "com.zhiliaoapp.musically"],
}
HANDLE = r"[A-Za-z0-9_][A-Za-z0-9_.]{0,29}"


def expand(template):
    while re.search(r"\{[^{}]*\}", template):
        template = re.sub(
            r"\{([^{}]*)\}", lambda m: random.choice(m[1].split("|")), template
        )
    if "{" in template or "}" in template:
        raise ValueError("Unbalanced Spintax")
    return template


def spin(template):
    template = expand(template)
    return (
        template
        if "getpurelabs.com" in template
        else template + " https://getpurelabs.com"
    )


def curve():
    x, y = random.uniform(0.4, 0.6), random.uniform(0.75, 0.83)
    bend = random.uniform(0.03, 0.09) * random.choice((-1, 1))
    return [
        (x + bend * 4 * t * (1 - t), y - 0.55 * t) for t in (i / 10 for i in range(11))
    ]


class AdbUI:
    def __init__(self, device):
        self.device = device
        self.driver = None
        self.unavailable = False

    def driver_or_none(self):
        if not self.driver and not self.unavailable:
            try:
                self.driver = uiautomator2.connect(self.device.serial)
            except Exception:
                self.unavailable = True
        return self.driver

    def window_size(self):
        sizes = re.findall(r"(\d+)x(\d+)", dm.shell(self.device, "wm", "size"))
        if not sizes:
            raise RuntimeError("Cannot determine display size")
        return tuple(map(int, sizes[-1]))

    def dump_hierarchy(self):
        # Streaming prevents accidentally reading the previous screen after an idle timeout.
        for native in ([False] if self.driver else [True, False]):
            try:
                if native:
                    raw = dm.shell(self.device, "uiautomator", "dump", "--compressed", "/dev/tty")
                else:
                    driver = self.driver_or_none()
                    if not driver:
                        break
                    raw = driver.dump_hierarchy(compressed=True)
                xml = raw[raw.index("<hierarchy"):raw.rindex("</hierarchy>") + 12]
                ElementTree.fromstring(xml)
                return xml
            except Exception:
                continue
        return "<hierarchy/>"

    def double_tap(self):
        width, height = self.window_size()
        tap = f"input tap {int(width * .62)} {height // 2}"
        dm.shell(self.device, "sh", "-c", f"{tap} && {tap}")

    def find_node(self, pattern=None, text=None, class_name=None, pkg=None):
        xml_str = self.dump_hierarchy()
        start = xml_str.find("<?xml")
        if start == -1:
            start = xml_str.find("<hierarchy")
        if start == -1:
            return None
        root = ElementTree.fromstring(xml_str[start:])
        for node in root.iter("node"):
            if pkg and node.get("package") != pkg:
                continue
            if class_name and node.get("class") != class_name:
                continue
            t = node.get("text", "")
            d = node.get("content-desc", "")
            if text is not None and t == text:
                return node
            if pattern is not None:
                if re.search(pattern, t, re.I) or re.search(pattern, d, re.I):
                    return node
        return None

    def center(self, node):
        m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", node.get("bounds", ""))
        if not m:
            return None
        return ((int(m[1]) + int(m[3])) // 2, (int(m[2]) + int(m[4])) // 2)

    def click_node(self, node):
        pt = self.center(node)
        if pt:
            dm.shell(self.device, "input", "tap", str(pt[0]), str(pt[1]))
            return True
        return False

    def swipe_points(self, points, duration=0.5):
        driver = self.driver_or_none()
        if driver:
            try:
                if driver.swipe_points(points, duration=duration/(len(points)-1)) is not False:
                    return "curved swipe"
            except Exception as exc:
                if "idle" not in str(exc).lower():
                    raise
        dm.shell(self.device, "input", "swipe", *map(str, (*points[0], *points[-1], int(duration*1000))))
        return "straight swipe"

    def type_text(self, body):
        if self.driver:
            self.driver.send_keys(body, clear=False)
            return
        escaped = body.replace(" ", "%s").replace("'", "\\'").replace('"', '\\"')
        dm.shell(self.device, "input", "text", escaped)


class Session:
    def __init__(self, platform, user, dry, serial, log, task):
        self.pkg = PACKAGES[platform]
        self.platform = platform
        self.user = user
        self.dry = dry
        self.log = log or (lambda msg: dm.events(task, "Simulation" if dry else "USB", msg))
        self.log(f"{platform} · work profile {user}")
        if not dry:
            import uiautomator2 as u2
            self.device = dm.connect(serial, user)
            dm.cellular(self.device)
            if platform == "tiktok":
                installed = dm.shell(self.device, "pm", "list", "packages")
                for candidate in ("com.zhiliaoapp.musically", "com.ss.android.ugc.trill"):
                    if candidate in installed:
                        self.pkg = candidate
                        break
            self.ui = u2.connect(serial)

    def pause(self, seconds=None):
        delay = seconds if seconds is not None else random.uniform(2, 6)
        if not self.dry:
            time.sleep(delay)
        return delay

    def check(self):
        dm.cellular(self.device)
        focus = dm.shell(self.device, "dumpsys", "window", "windows")
        if self.pkg not in focus:
            raise RuntimeError("Unlock the emulator and keep TikTok/Instagram in the foreground")

    def launch(self, username=None):
        if self.dry:
            return
        dm.cellular(self.device)
        if username:
            url = (
                "https://www.instagram.com/" + username + "/"
                if self.platform == "instagram"
                else "https://www.tiktok.com/@" + username
            )
            dm.shell(
                self.device, "am", "start", "--user", str(self.user), "-W",
                "-a", "android.intent.action.VIEW", "-d", url, "-p", self.pkg
            )
        else:
            resolved = dm.shell(
                self.device, "cmd", "package", "resolve-activity", "--brief",
                "-c", "android.intent.category.LAUNCHER", self.pkg
            ).strip().splitlines()
            comp = next((line.strip() for line in reversed(resolved) if "/" in line), "")
            if comp:
                dm.shell(self.device, "am", "start", "--user", str(self.user), "-W", "-n", comp)
            else:
                dm.shell(
                    self.device, "am", "start", "--user", str(self.user), "-W",
                    "-a", "android.intent.action.MAIN", "-c", "android.intent.category.LAUNCHER", self.pkg
                )
        self.pause(6.0)
        self.check()
        if username and not self.has_handle(username):
            raise RuntimeError("Profile identity could not be verified")

    def has_handle(self, name):
        return (
            self.ui.find_node(text=name, pkg=self.pkg) is not None
            or self.ui.find_node(text="@" + name, pkg=self.pkg) is not None
        )

    def tap(self, pattern, optional=False):
        self.check()
        node = self.ui.find_node(pattern=pattern, pkg=self.pkg)
        if node is not None:
            if node.get("selected") == "true":
                return False
            self.check()
            if self.ui.click_node(node):
                self.pause()
                return True
        if not optional:
            raise RuntimeError(f"Control unavailable: {pattern}")
        return False

    def like(self, fallback=True):
        self.check()
        node = self.ui.find_node(pattern=r"^(?:Unlike|Liked|Like)(?: video)?(?:,.*)?$", pkg=self.pkg)
        self.check()
        if node is not None:
            label = node.get("content-desc", "") + " " + node.get("text", "")
            if node.get("selected") == "true" or node.get("checked") == "true" or re.search(r"\b(unlike|liked)\b", label, re.I):
                return False
            if self.ui.click_node(node):
                return True
        if fallback:
            self.ui.double_tap()
            return True
        return False

    def swipe(self, pause=True):
        points = curve()
        if not self.dry:
            self.check()
            w, h = self.ui.window_size()
            self.gesture = self.ui.swipe_points(
                [(int(x * w), int(y * h)) for x, y in points], duration=0.45
            )
        return self.pause() if pause else 0

    def candidates(self, target, limit, source):
        if self.dry:
            return [f"demo_{i + 1}" for i in range(limit)]
        self.launch(target)
        if source == "commenters":
            self.tap(r"(?:Photo|Video|Reel|Post|Pinned video)(?: by |, | from ).*")
            self.tap(
                r"(?:View (?:all )?[\d.,KM]+ comments|Comments?|[\d.,KM]+ comments)(?:,.*)?"
            )
        else:
            self.tap(r"(?:[\d.,KM]+\s*)?Followers(?:,.*)?")
        names = []
        for _ in range(4):
            self.check()
            xml_str = self.ui.dump_hierarchy()
            start = xml_str.find("<hierarchy")
            if start != -1:
                root = ElementTree.fromstring(xml_str[start:])
                for node in root.iter("node"):
                    if node.get("package") != self.pkg:
                        continue
                    text = node.get("text", "")
                    if "username" not in node.get("resource-id", "").lower() and not text.startswith("@"):
                        continue
                    name = text.lstrip("@")
                    if re.fullmatch(HANDLE, name) and name not in names and name != target:
                        names.append(name)
                    if len(names) >= limit:
                        return names
            self.swipe()
        if not names:
            raise RuntimeError("No identifiable handles in the visible list")
        return names

    def message(self, name, body, story=True):
        self.launch(name)
        if self.dry:
            preview = "view profile/story" if story else "view profile"
            self.log(f"Preview @{name} · {preview} · DM: {body}")
            return
        if story and self.tap(r"(?:View story|.*profile picture.*has a story.*)", optional=True):
            self.pause(random.uniform(5, 15))
            self.launch(name)
        self.tap("^Message$")
        self.check()
        field = self.ui.find_node(class_name="android.widget.EditText", pkg=self.pkg)
        if field is None:
            raise RuntimeError("Message input field unavailable")
        if not self.ui.click_node(field):
            raise RuntimeError("Cannot focus message editor")
        self.pause(1.0)
        self.check()
        self.ui.type_text(body)
        self.pause()
        if not self.tap("^Send(?: message)?$"):
            raise RuntimeError("Send unavailable")
        self.log(f"Tapped Send for @{name}")


def warmup_feed(
    platform,
    profile_user_id,
    duration_minutes,
    *,
    dry=True,
    serial="SIM",
    log=None,
    niche="fitness,wellness",
):
    s = Session(platform, profile_user_id, dry, serial, log, "warmup")
    s.launch()
    tab = "Reels" if platform == "instagram" else "For You"
    if not dry:
        s.tap(tab, optional=True)
    s.log(f"Opened {tab}")
    words = [w.strip().lower() for w in niche.split(",") if w.strip()]
    start = time.monotonic()
    elapsed = 0
    while elapsed < duration_minutes * 60:
        watch = min(random.uniform(4, 8), duration_minutes * 60 - elapsed)
        if watch < 1:
            s.pause(watch)
            break
        elapsed += s.pause(watch)
        if not dry:
            s.check()
        content = random.choice(words + [""]) if dry else (s.ui.dump_hierarchy().lower() if words else "")
        liked = False
        if any(w in content for w in words) and random.random() < 0.35:
            liked = dry or s.like()
        elapsed += s.swipe(pause=False)
        gesture = "curved swipe" if dry else s.gesture
        s.log(f"Watch {watch:.1f}s · {gesture}" + (" · Like requested" if liked else ""))
        if not dry:
            elapsed = time.monotonic() - start
            remaining = duration_minutes * 60 - elapsed
            if 0 < remaining < 4:
                s.pause(remaining)
                break


def competitor_outreach(
    platform,
    profile_user_id,
    target_username,
    spintax_dm_template,
    max_actions,
    *,
    dry=True,
    serial="SIM",
    log=None,
    source="followers",
    story=True,
):
    target = target_username.lstrip("@")
    if not re.fullmatch(HANDLE, target):
        raise ValueError("Invalid target handle")
    s = Session(platform, profile_user_id, dry, serial, log, "outreach")
    s.log(f"Review {source} of @{target}")
    for name in s.candidates(target, max_actions, source)[:max_actions]:
        s.message(name, spin(spintax_dm_template), story)
        s.pause()


def latest_post(platform, user, primary, comment, *, dry, serial, log):
    name = primary.removeprefix("@")
    if not re.fullmatch(HANDLE, name):
        raise ValueError("Enter a primary account handle")
    s = Session(platform, user, dry, serial, log, "latest")
    comment = expand(comment)
    s.launch(name)
    if dry:
        log(
            f"Preview @{name} · latest unpinned post · Like"
            + (f" · comment: {comment}" if comment else "")
        )
        return
    s.tap(r"^(?!.*pinned)(?:Photo|Video|Reel|Post)(?: by |, | from ).*")
    s.check()
    if s.like():
        log(f"Tapped Like on @{name}")
    if not comment:
        return
    s.tap(r"(?:View (?:all )?[\d.,KM]+ comments|Comments?|[\d.,KM]+ comments)(?:,.*)?")
    s.check()
    editor = s.ui.find_node(class_name="android.widget.EditText", pkg=s.pkg)
    if editor is None:
        raise RuntimeError("Comment editor unavailable")
    if not s.ui.click_node(editor):
        raise RuntimeError("Cannot focus comment editor")
    s.pause(1.0)
    s.check()
    s.ui.type_text(comment)
    s.pause()
    s.tap("^(?:Post|Send comment)$")
    log("Tapped Post")


def sequence(task, log, cancelled):
    for i, user in enumerate(task.profiles):
        if cancelled():
            return
        if i and task.cycle:
            dm.rotate(task.serial, task.dry, log)
        if cancelled():
            return
        opts = dict(dry=task.dry, serial=task.serial, log=log)
        log(f"Profile {user} · {i + 1}/{len(task.profiles)}")
        if task.kind == "latest":
            latest_post(task.platform, user, task.target_username, task.comment, **opts)
        elif task.kind == "warmup":
            warmup_feed(
                task.platform, user, task.duration_minutes, niche=task.niche, **opts
            )
        else:
            competitor_outreach(
                task.platform,
                user,
                task.target_username,
                task.spintax_dm_template,
                task.max_actions,
                source=task.source,
                story=task.story,
                **opts,
            )
