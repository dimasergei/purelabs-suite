"""Private offline CLI verification."""
import contextlib
import csv
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from dashboard import intelligence
from seo_engine import export_reports as cli

URL = "https://getpurelabs.com/research-documentation/report-traceability"


class Reports(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.dest = self.folder / "selected.zip"
        self.out = self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.err = self.enterContext(contextlib.redirect_stderr(io.StringIO()))
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("Offline")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("Offline")))
        self.reader = self.enterContext(patch.object(intelligence, "_reports", return_value={
            "graph": {"summary": "secret", "metrics": {"pages": 1, "api_key": 123, "token": "secret"},
                      "pages": [{"url": URL, "depth": 1, "text": "secret", "cookie": 120,
                                 "private_key": 4, "title": "=secret", "token": 32},
                                {"url": URL + "?secret=yes", "depth": 2, "draft": {"data": "secret"}}]},
            "console": {"pages": [], "metrics": {"visits": None}},
            "coverage": {"error": "secret", "metrics": {"pages": 1001}},
            "writing": {"draft": "secret"},
            "ai": {"observations": [{"prompt": "secret"}], "metrics": {"answers": 555}}
        }))
        self.args = ["--reports", "graph,console,coverage", "--output", str(self.dest)]

    def test_private_zip_and_manifest(self):
        self.assertEqual(cli.main(self.args + ["--limit", "1"]), 0)
        self.reader.assert_called_once_with()
        self.assertEqual(self.dest.stat().st_mode & 0o777, 0o600)
        with ZipFile(self.dest) as archive:
            self.assertIsNone(archive.testzip())
            data = json.loads(archive.read("reports.json"))
            manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual(manifest["selected"], ["graph", "console", "coverage"])
            reports = manifest["reports"]
            self.assertTrue(reports["graph"]["tables"]["pages"]["truncated"])
            self.assertEqual(reports["console"]["status"], "unmeasured")
            self.assertEqual(reports["coverage"]["status"], "unavailable")
            self.assertEqual(data["graph"]["tables"]["pages"], [{"url": URL, "depth": 1}])
            self.assertEqual(data["graph"]["metrics"], {"pages": 1})
            self.assertNotIn("ai", data)
            for file in archive.namelist():
                self.assertNotIn(b"secret", archive.read(file))
            rows = list(csv.DictReader(io.StringIO(archive.read("graph/pages.csv").decode("utf-8-sig"))))
            self.assertEqual(rows, [{"url": URL, "depth": "1"}])

    def test_spreadsheet_safety(self):
        cells = [" =cmd", "\u200b-1", "\t\r@cmd", "\u00a0\u2060＋cmd", "\n＝cmd", "\ufeff＋cmd", "+cmd"]
        body = cli._csv([dict(zip(cells, cells))]).decode("utf-8-sig")
        for row in csv.reader(io.StringIO(body)):
            self.assertEqual(row, ["'" + v for v in cells])
        self.assertEqual(cli._cell(-9), -9)

    def test_invalid_selections_do_not_load_reports(self):
        for case in ("", "graph,", "graph, graph", "writing", "all", "../logs", "drafts"):
            with self.assertRaises(SystemExit) as outcome:
                cli.main(["--reports", case, "--output", str(self.dest)])
            self.assertEqual(outcome.exception.code, 2)
        for n in ("0", "1001"):
            with self.assertRaises(SystemExit):
                cli.main(self.args + ["--limit", n])
        self.assertEqual(cli.main(["--list"]), 0)
        self.assertEqual(set(cli._TABLES), (intelligence.READERS.keys() - {"writing"}) | {"briefs", "priorities", "tasks"})
        self.reader.assert_not_called()

    def test_preexisting_files_and_dangling_symlinks(self):
        self.dest.write_bytes(b"before")
        self.assertEqual(cli.main(self.args), 1)
        self.assertEqual(self.dest.read_bytes(), b"before")
        self.dest.unlink()
        self.dest.symlink_to(self.folder / "missing")
        self.assertEqual(cli.main(self.args), 1)
        self.assertTrue(self.dest.is_symlink())
        self.reader.assert_not_called()

    def test_racing_writer_wins_and_partial_files_removed(self):
        link = os.link

        def concurrent(src, dst, **kwargs):
            self.dest.write_bytes(b"other")
            return link(src, dst, **kwargs)

        with patch.object(os, "link", side_effect=concurrent):
            self.assertEqual(cli.main(self.args), 1)
        self.assertEqual(self.dest.read_bytes(), b"other")
        self.assertEqual(list(self.folder.iterdir()), [self.dest])

    def test_failure_is_private_and_atomic(self):
        with patch.object(cli, "_MAX_SIZE", 5):
            self.assertEqual(cli.main(self.args), 1)
        self.reader.side_effect = RuntimeError("secret")
        self.assertEqual(cli.main(self.args), 1)
        self.assertNotIn("secret", self.err.getvalue())
        self.assertFalse(list(self.folder.iterdir()))


if __name__ == "__main__":
    unittest.main()
