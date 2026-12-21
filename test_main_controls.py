"""Android controls exercised against synthetic screens, never a live device."""
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from mobile_bot.main_controls import Controls, ControlError

PKG = "com.zhiliaoapp.musically"
CAPTION = "Check the denominator. #research"
HANDLE = "@getpurelabs"


def node(text, x=0, cls="TextView", **attrs):
    props = {"package": PKG, "text": text, "class": "android.widget." + cls,
             "bounds": f"[{x},20][{x+10},30]", "enabled": "true", "clickable": "true"}
    return ET.Element("node", {**props, **attrs})


def editor(text=CAPTION, visibility="Everyone", **attrs):
    return [node(text, 20, "EditText", **attrs), node("Post", 30), node(visibility, 40), node("Promotional content", 70)]


class MainControls(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("mobile_bot.main_controls.time.sleep"))
        self.owner = "0"
        self.focus = f"u0 {PKG}/.Main"
        self.pid = "621"
        self.profile = [node(HANDLE), node("Edit profile")]
        self.screens = [self.profile]
        self.commands = []
        self.post_error = None
        self.ctrl = Controls(object(), self.shell, PKG)

    def shell(self, *args):
        self.commands.append(args)
        if args == ("am", "get-current-user"):
            return self.owner
        if args[:2] == ("am", "start"):
            self.focus = f"u0 {PKG}/.Main"
            return "Status: ok"
        if args[:2] == ("dumpsys", "window"):
            return f"mFocusedApp=ActivityRecord{{u0 {PKG}/.Main}}\n mCurrentFocus=Window{{ab {self.focus}}}"
        if args[:2] == ("dumpsys", "input_method"):
            return "mInputShown=true"
        if args[0] == "ps":
            return f"u10_a222 722 {PKG}\nu0_a222 {self.pid} {PKG}\nu0_a223 23 {PKG}:worker"
        if args[0] == "uiautomator":
            screen = self.screens.pop(0) if len(self.screens) > 1 else self.screens[0]
            if isinstance(screen, str):
                return screen
            root = ET.Element("hierarchy")
            root.extend(screen)
            return ET.tostring(root, encoding="unicode") + "UI dump complete"
        if args[0] == "input":
            if self.post_error and args[2] == "35":
                raise self.post_error
            return ""
        self.fail(f"Unexpected command {args[0]}")

    def taps(self):
        return [cmd[2] for cmd in self.commands if cmd[:2] == ("input", "tap")]

    def prepared(self):
        self.ctrl.verify_profile()
        self.screens = [editor()]
        self.ctrl.prepare(CAPTION)

    def test_foreground_profile_two_steps_and_typed_caption(self):
        self.focus = "u0 launcher/.Home"
        self.screens = [[node("Profile", 10)], self.profile]
        self.ctrl.verify_profile()
        self.assertTrue(any(c[:4] == ("am", "start", "--user", "0") for c in self.commands))
        self.screens = [[node("Next", 50), node("Trim")], [node("Next", 60), node("Edit")],
                        editor("Describe your post..."), editor("", focused="true"), editor()]
        self.ctrl.prepare(CAPTION)
        self.assertEqual(self.taps(), ["15", "55", "65", "25"])
        self.assertIn(("input", "text", CAPTION.replace(" ", "%s")), self.commands)
        self.assertIn(("input", "keyevent", "KEYCODE_BACK"), self.commands)
        self.screens = [editor(), [node("Uploading")], [node("Your video has been posted!")]]
        self.assertEqual(self.ctrl.post(CAPTION), "Published")
        with self.assertRaises(ControlError):
            self.ctrl.post(CAPTION)
        self.assertEqual(self.taps().count("35"), 1)

    def test_no_island_or_wrong_account(self):
        for focus, owner in ((f"u10 {PKG}/.Main", "0"), (self.focus, "10"), ("unknown", "0")):
            self.focus, self.owner = focus, owner
            with self.assertRaises(ControlError):
                self.ctrl.verify_profile()
        self.focus, self.owner = f"u0 {PKG}/.Main", "0"
        for screen in ([node("@getpurelabs2"), node("Edit profile")], [node(HANDLE)],
                       self.profile + [node("@different")], [node("Profile"), node("Profile")],
                       [node(HANDLE, **{"visible-to-user": "false"}), node("Edit profile")]):
            self.screens = [screen]
            with self.assertRaises(ControlError):
                self.ctrl.verify_profile()
        self.assertEqual(self.taps(), [])
        self.assertFalse(any(c[:2] == ("am", "start") for c in self.commands))
        with self.assertRaises(ControlError):
            Controls(object(), self.shell, PKG + ".other")

    def test_incomplete_share_or_user_interruption_never_posts(self):
        with self.assertRaises(ControlError):
            self.ctrl.prepare(CAPTION)
        self.ctrl.verify_profile()
        for bad in ("", " ", "multi\nline", "💬", "ab" * 1101):
            with self.assertRaises(ControlError):
                self.ctrl.prepare(bad)
        for screen in (editor("different text"), editor("", password="true"),
                       [node("Next"), node("Next")], editor() + [node("Security check")],
                       editor() + [node("Extra", cls="Dialog")], "unexpected private content"):
            self.screens = [screen]
            with self.assertRaises(ControlError) as err:
                self.ctrl.prepare(CAPTION)
            self.assertNotIn("private content", str(err.exception))
        self.assertEqual(self.taps(), [])

    def test_public_audience_and_caption_must_survive_a_fresh_recheck(self):
        self.prepared()
        for screen in (editor("changed"), editor(visibility="Friends"), editor() + [node("Only you")],
                       editor() + [node("Post")], editor() + [node("@someone")],
                       editor() + [node("Verify your identity")], editor() + [node("More", package="other")],
                       [node("Post", enabled="false"), node(CAPTION, 20, "EditText"), node("Everyone")]):
            self.screens = [screen]
            with self.assertRaises(ControlError):
                self.ctrl.post(CAPTION)
        with self.assertRaises(ControlError):
            self.ctrl.post("other")
        self.pid = "715"
        with self.assertRaises(ControlError):
            self.ctrl.post(CAPTION)
        self.assertEqual(self.taps(), [])

    def test_no_post_when_disclosure_is_missing_or_ambiguous(self):
        self.prepared()
        for screen in [editor()[:-1], editor() + [node("Paid partnership")]]:
            self.screens = [screen]
            with self.assertRaisesRegex(ControlError, "disclosure"):
                self.ctrl.post(CAPTION)
        self.assertEqual(self.taps(), [])

    def test_never_retries_ambiguous_post(self):
        self.prepared()
        self.screens = [editor(), [node("Upload processing")]]
        self.assertEqual(self.ctrl.post(CAPTION), "Unconfirmed")
        with self.assertRaises(ControlError):
            self.ctrl.post(CAPTION)
        self.assertEqual(self.taps(), ["35"])
        self.assertFalse(any(c[:2] == ("input", "text") for c in self.commands))

    def test_transport_error_after_tap_is_indeterminate(self):
        self.prepared()
        self.post_error = TimeoutError("private details")
        self.assertEqual(self.ctrl.post(CAPTION), "Unconfirmed")
        with self.assertRaises(ControlError):
            self.ctrl.verify_profile()
        self.assertEqual(self.taps(), ["35"])
