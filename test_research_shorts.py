"""Local-only checks for the editorial MP4 renderer."""

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import ImageChops

from autopilot import research_shorts as shorts


class ResearchShorts(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory())) / "clips"
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("No DNS")))

    def test_each_article_has_four_animated_spreads(self):
        self.assertEqual(list(shorts.STORIES), [a["slug"] for a in shorts.ARTICLES])
        for issue, scenes in enumerate(shorts.STORIES.values()):
            self.assertEqual(len(scenes), 4)
            for step, scene in enumerate(scenes):
                with self.subTest(figure=scene.figure):
                    self.assertGreaterEqual(scene.seconds, 5)
                    self.assertEqual(len(scene.note.splitlines()), 2)
                    opening = shorts._frame(issue, step, scene, 0)
                    held = shorts._frame(issue, step, scene, 3)
                    self.assertEqual(held.size, (1080, 1920))
                    diff = ImageChops.difference(opening, held)
                    self.assertTrue(diff.crop((0, 315, 1080, 625)).getbbox())
                    self.assertTrue(diff.crop((0, 630, 1080, 1300)).getbbox())
                    # Keep the moving folder clear of the note and the bottom clear for player UI.
                    for frame, gap in ((opening, 1300), (held, 1260)):
                        self.assertEqual(len(frame.crop((0, gap, 1080, gap + 12)).getcolors()), 1)
                        self.assertEqual(len(frame.crop((0, 1520, 1080, 1920)).getcolors()), 1)

    def test_order_resume_and_damaged_output_recovery(self):
        def encode(path, issue, scenes):
            self.assertIs(scenes, shorts.STORIES[path.stem])
            path.write_bytes(f"video {issue}".encode())

        with patch.object(shorts, "_render", side_effect=encode) as render:
            paths = shorts.render_all(self.directory)
            self.assertEqual([p.stem for p in paths], [a["slug"] for a in shorts.ARTICLES])
            self.assertEqual(render.call_count, 4)
            before = {p: p.stat().st_mtime_ns for p in self.directory.iterdir()}
            render.reset_mock()
            self.assertEqual(shorts.render_all(self.directory), paths)
            self.assertEqual(before, {p: p.stat().st_mtime_ns for p in self.directory.iterdir()})
            render.assert_not_called()
            paths[1].with_suffix(".txt").unlink()
            paths[3].write_bytes(b"truncated")
            self.assertEqual(shorts.render_all(self.directory), paths)
            render.assert_called_once()
            self.assertEqual(paths[3].read_bytes(), b"video 3")
            for article, path in zip(shorts.ARTICLES, paths):
                self.assertEqual(path.with_suffix(".txt").read_text("utf-8").strip(), article["caption"])

    def test_interrupted_render_keeps_existing_file(self):
        def interrupt(path, *_):
            path.write_bytes(b"partial")
            raise RuntimeError("stopped")

        self.directory.mkdir()
        original = self.directory / (shorts.ARTICLES[0]["slug"] + ".mp4")
        original.write_bytes(b"earlier export")
        with patch.object(shorts, "_render", side_effect=interrupt), self.assertRaises(RuntimeError):
            shorts.render_all(self.directory)
        self.assertEqual(original.read_bytes(), b"earlier export")
        self.assertEqual(list(self.directory.iterdir()), [original])

    def test_local_h264_encoder_smoke(self):
        self.directory.mkdir()
        path = self.directory / "sample.mp4"
        opening = next(iter(shorts.STORIES.values()))[0]
        with patch.object(shorts, "FPS", 3):
            shorts._render(path, 0, [opening._replace(seconds=1)])
        self.assertIn(b"avc1", path.read_bytes())
        subprocess.run([shorts._encoder(), "-v", "error", "-xerror", "-i", path,
                        "-map", "0:v:0", "-f", "null", "-"], check=True, timeout=20)
