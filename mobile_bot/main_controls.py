"""Single-use UI controls for an approved TikTok share on Android Main.
The caller holds the device lock, routes the media and persists the claim.
"""

import re
import time
from xml.etree import ElementTree as ET

from .brand_share import _PACKAGES

_HANDLE = "@getpurelabs"
_PUBLIC = {"Everyone", "Public", "Everyone can view this post", "Everyone can view this video"}
_STOP = re.compile(
    r"\b(?:captcha|verification|verify (?:your|you)|security check|log in|sign in|"
    r"switch account|change account|permissions?|try again|discard|continue editing|"
    r"allow access|confirm|save as draft|something went wrong|not eligible|"
    r"community guidelines violation|upload failed|couldn.t post)\b", re.I
)
_SUCCESS = {"Your video has been posted", "Your post is live", "Posted successfully",
            "Your video has been published", "Your post has been published"}
_HINTS = {"", "Add description", "Add a description", "Describe your post",
          "Describe your video", "Write a caption", "Add caption", "Add a caption"}


class ControlError(RuntimeError):
    """Only display-safe instructions, never device output."""


def _labels(node):
    return {node.get(attr, "").strip() for attr in ("text", "content-desc")} - {""}


def _point(node):
    box = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", node.get("bounds", ""))
    if box:
        x, y, right, bottom = map(int, box.groups())
        if x < right and y < bottom:
            return (str((x + right) // 2), str((y + bottom) // 2))


def _one(nodes, message):
    if len(nodes) != 1:
        raise ControlError(message)
    return nodes[0]


def _button(nodes, label):
    node = _one([n for n in nodes if label in _labels(n)],
                f"Expected one visible {label} control on TikTok Main.")
    if node.get("enabled") != "true" or node.get("clickable") != "true":
        raise ControlError(f"TikTok’s {label} control is unavailable.")
    return node


class Controls:
    def __init__(self, device, shell, package):
        if package not in _PACKAGES:
            raise ControlError("Select the TikTok package installed on Android Main.")
        self.device, self._shell, self.package = device, shell, package
        self._session = self._caption = None
        self._attempted = False

    def _run(self, *args):
        try:
            return self._shell(*args).strip()
        except Exception:
            raise ControlError("Cannot confirm Android state. Check the unlocked emulator.") from None

    def _focus(self, *, allow_launch=False):
        if self._run("am", "get-current-user") != "0":
            raise ControlError("Open Android Main before continuing.")
        raw = self._run("dumpsys", "window", "windows")
        windows = re.findall(r"(?m)^\s*mCurrentFocus\s*=([^\n]+)", raw)
        focus = _one(windows, "The active Android window is unclear.")
        match = re.search(r"\bu(\d+)\s+([a-zA-Z0-9._]+)/", focus)
        if not match or match[1] != "0":
            raise ControlError("Unlock Main and close other profiles or dialogs.")
        if match[2] != self.package:
            if allow_launch and match[2] not in _PACKAGES:
                return False
            raise ControlError("Keep TikTok in the foreground on Android Main.")
        if self._session:
            pid, started = self._session
            if time.monotonic() - started > 180 or self._pid() != pid:
                raise ControlError("The verified TikTok session changed or expired.")
        return True

    def check_session(self):
        if not self._session or self._attempted:
            raise ControlError("Verify Main before sharing.")
        self._focus()

    def _pid(self):
        rows = self._run("ps", "-A", "-o", "USER,PID,NAME")
        return _one(re.findall(
            rf"(?m)^\s*u0_a\d+\s+(\d+)\s+{re.escape(self.package)}\s*$", rows
        ), "Cannot identify a single Main TikTok process.")

    def _screen(self):
        self._focus()
        raw = self._run("uiautomator", "dump", "--compressed", "/dev/tty")
        try:
            root = ET.fromstring(raw[raw.index("<hierarchy"):raw.rindex("</hierarchy>") + 12])
        except (ValueError, ET.ParseError):
            raise ControlError("TikTok’s current screen could not be read.") from None
        self._focus()
        nodes = [n for n in root.iter("node") if n.get("visible-to-user") != "false" and _point(n)]
        if not nodes or any(n.get("package") != self.package for n in nodes):
            raise ControlError("Close overlays and keep TikTok visible on Main.")
        labels = set()
        for n in nodes:
            if "dialog" in n.get("class", "").lower():
                raise ControlError("Resolve the TikTok dialog on Main first.")
            if n.get("class") != "android.widget.EditText":
                labels.update(_labels(n))
        if any(_STOP.search(label) for label in labels):
            raise ControlError("TikTok needs attention on Main. Check for a prompt or warning.")
        if self._session:
            handles = {s for s in labels if re.fullmatch(r"@[\w.]+", s)}
            if handles - {_HANDLE}:
                raise ControlError("The account on screen does not match @getpurelabs.")
        return nodes, labels

    def _tap(self, node):
        self._focus()
        self._run("input", "tap", *_point(node))

    def verify_profile(self):
        self._session = self._caption = None
        if self._attempted:
            raise ControlError("This post was already attempted.")
        if not self._focus(allow_launch=True):
            self._run("am", "start", "--user", "0", "-W", "-a", "android.intent.action.MAIN",
                      "-c", "android.intent.category.LAUNCHER", "-p", self.package)
        nodes, labels = self._screen()
        if "Edit profile" not in labels:
            self._tap(_button(nodes, "Profile"))
            time.sleep(1)
            nodes, labels = self._screen()
        handles = [n for n in nodes if any(re.fullmatch(r"@[\w.]+", s) for s in _labels(n))]
        if len(handles) != 1 or _HANDLE not in _labels(handles[0]) or "Edit profile" not in labels:
            raise ControlError("Open the signed-in @getpurelabs profile on Main and verify Edit profile.")
        self._session = self._pid(), time.monotonic()

    @staticmethod
    def _editor(nodes):
        field = _one([n for n in nodes if n.get("class") == "android.widget.EditText"],
                     "Open the single TikTok caption editor.")
        if field.get("enabled") != "true" or field.get("password") == "true":
            raise ControlError("The caption editor is unavailable.")
        return field

    def _ready(self, caption, *, submitting=False):
        nodes, labels = self._screen()
        visibility = [n for n in nodes if _labels(n) & _PUBLIC and n.get("class") != "android.widget.EditText"]
        if len(visibility) != 1 or labels & {"Friends", "Only you", "Only me", "Followers", "Private"}:
            raise ControlError("Cannot confirm a public audience. Check TikTok’s visibility on Main.")
        if self._editor(nodes).get("text") != caption:
            raise ControlError("The displayed caption does not match the approved text.")
        if submitting:
            if "Promotional content" not in labels or "Paid partnership" in labels:
                raise ControlError("Check your own brand disclosure in TikTok on Main. No Post tap.")
        return _button(nodes, "Post")

    def prepare(self, caption: str):
        if not self._session or self._attempted or self._caption is not None:
            raise ControlError("Verify @getpurelabs on Main before opening one new share.")
        if (not isinstance(caption, str) or not caption.isprintable()
                or caption != caption.strip() or not 1 <= len(caption) <= 2200):
            raise ControlError("Use a single-line printable caption, up to 2200 characters.")
        previous = None
        for step in range(3):
            nodes, labels = self._screen()
            if "Post" in labels:
                break
            if step == 2 or labels == previous:
                raise ControlError("The video editor did not reach a distinct posting screen.")
            previous = labels
            self._tap(_button(nodes, "Next"))
            time.sleep(1)
        field = self._editor(nodes)
        if field.get("text") != caption:
            if not caption.isascii():
                raise ControlError("Paste the supplied caption on Main and review it there.")
            if field.get("text", "").rstrip(".… ") not in _HINTS or "%s" in caption:
                raise ControlError("Review the existing TikTok caption. No text was replaced.")
            self._tap(field)
            field = self._editor(self._screen()[0])
            if field.get("focused") != "true" or field.get("text", "").rstrip(".… ") not in _HINTS:
                raise ControlError("Cannot confirm an empty, focused caption editor.")
            self._focus()
            self._run("input", "text", caption.replace(" ", "%s"))
            if re.search(r"\bmInputShown=true\b", self._run("dumpsys", "input_method")):
                self._focus()
                self._run("input", "keyevent", "KEYCODE_BACK")
            time.sleep(0.5)
        self._ready(caption)
        self._caption = caption

    def post(self, caption: str) -> str:
        if not self._session or not self._caption or self._caption != caption or self._attempted:
            raise ControlError("No matching prepared post, or submission already attempted.")
        button = self._ready(caption, submitting=True)
        self._focus()
        self._attempted = True
        try:
            self._run("input", "tap", *_point(button))
            for _ in range(3):
                time.sleep(1)
                _, labels = self._screen()
                if "Post" not in labels and any(s.rstrip(".!") in _SUCCESS for s in labels):
                    return "Published"
        except ControlError:
            pass
        return "Unconfirmed"
