"""Render silent editorial examples offline with python -m autopilot.research_shorts."""

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

from PIL import Image, ImageDraw, ImageFont

from .editorial import ARTICLES

DEFAULT_DIR = Path(__file__).resolve().parents[1] / "data" / "research_shorts"
SIZE = (1080, 1920)
FPS = 24
CREAM, PAPER, INK = "#F8F4E9", "#FFFEF9", "#171817"
BLUE, MARK, RULE = "#193FC8", "#C9E0FF", "#B9BDD0"


class Scene(NamedTuple):
    seconds: int
    headline: str
    emphasis: str
    tab: str
    figure: str
    note: str


# Each spread is a worked example. The two-line notes stay clear of player controls.
STORIES = {
    "trace-a-research-record": (
        Scene(6, "Where did this", "table come from?", "Screenshot", "crop",
              "Someone cropped out the title.\nWhat clues are left?"),
        Scene(6, "Two reports,", "one table.", "Meeting files", "compare",
              "Both reports have the same\nheadings and page counts."),
        Scene(7, "Look below", "the last row.", "Footnotes", "footnotes",
              "Only report 16 shares the\nscreenshot’s footnote."),
        Scene(7, "A likely", "source.", "Handoff note", "handoff",
              "The footnote points to a page.\nIt can’t tell us who edited the crop."),
    ),
    "keep-a-correction-log": (
        Scene(5, "What did", "“fixed” fix?", "Index log", "fixed",
              "A vague note leaves the next\nreviewer guessing."),
        Scene(7, "Minutes", "or agenda?", "Appendix", "compare_titles",
              "The appendix lists plans.\nThe index needs a correction."),
        Scene(7, "Keep both", "versions.", "Change log", "changes",
              "The editor updates the index\nand keeps the old wording on file."),
        Scene(7, "Did the change", "reach every copy?", "Copy check", "copies",
              "A second reviewer checks both\ncopies, then closes the entry."),
    ),
    "compare-a-supplier-summary-with-the-report": (
        Scene(6, "How much", "does ‘every’ cover?", "Supplier summary", "summary",
              "This sentence makes a claim\nabout the entire archive."),
        Scene(7, "Now read", "the report.", "Original report", "original",
              "The report covers only the\nentries reviewers chose."),
        Scene(6, "There’s one", "more limit.", "Footnote 1", "quarter",
              "Even in the first quarter, we\ndon’t know how many they chose."),
        Scene(7, "What can", "we say?", "Review note", "scope",
              "The report leaves the other\nentries unaccounted for."),
    ),
    "distinguish-dates-in-an-archive": (
        Scene(6, "December", "or February?", "One report", "filed",
              "The report covers December.\nIt was filed in February."),
        Scene(8, "One record,", "four dates.", "Timeline", "dates",
              "A cover, delivery message and\nfiling log explain the dates."),
        Scene(6, "March 4", "or April 3?", "Loose sheet", "date_note",
              "This date has two readings.\nWhat happened that day?"),
        Scene(7, "Two searches,", "one file.", "Archive index", "searches",
              "Label each date by its event.\nKeep the loose date unresolved."),
    ),
}

FONTS = {
    "display": ("Georgia.ttf", "LiberationSerif-Regular.ttf", "DejaVuSerif.ttf"),
    "italic": ("Georgia Italic.ttf", "LiberationSerif-Italic.ttf", "DejaVuSerif-Italic.ttf", "DejaVuSerif.ttf"),
    "body": ("Arial.ttf", "LiberationSans-Regular.ttf", "DejaVuSans.ttf"),
    "bold": ("Arial Bold.ttf", "LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf"),
    "mono": ("Courier New Bold.ttf", "LiberationMono-Bold.ttf", "DejaVuSansMono-Bold.ttf"),
}


@lru_cache(maxsize=128)
def _font(face, size):
    for name in FONTS[face]:
        mac = Path("/System/Library/Fonts/Supplemental") / name
        try:
            return ImageFont.truetype(str(mac) if mac.is_file() else name, size)
        except OSError:
            pass
    raise RuntimeError("Install the system Georgia and Arial fonts or Liberation or DejaVu fonts.")


def _text(draw, x, y, text, size, face="body", color=INK, width=820):
    font = _font(face, size)
    extent = font.getlength(text)
    if extent > width:
        font = _font(face, int(size * width / extent))
    draw.text((x, y), text, font=font, fill=color, anchor="ls")
    return round(font.getlength(text))


def _ease(t, start, duration=.45):
    position = min(1, max(0, (t - start) / duration))
    return 1 - (1 - position) ** 3


def _mark(d, x, y, length, amount, height=54, color=MARK):
    if amount:
        end = x + round(length * amount)
        d.polygon([(x, y - height), (end, y - height - 4), (end - 4, y), (x - 4, y + 4)], color)


def _table(d, x, y, width, footnote, t):
    small = width < 400
    size = 40 if small else 52
    gap = 83 if small else 92
    for i, (name, count) in enumerate((("Folder", "Pages"), ("East", "12"), ("West", "18"))):
        line = y + i * gap
        d.line((x, line + 23, x + width, line + 23), RULE, 2)
        for j, word in enumerate((name, count)):
            _text(d, x + j * int(width * .58), line, word, size, "bold" if not i else "body",
                  width=width * .42)
    if footnote:
        baseline = y + gap * 3
        _mark(d, x, baseline + 9, min(415, width), _ease(t, 1.5), 43 if small else 56)
        _text(d, x, baseline, "* Includes covers", 50, "italic", width=width)


def _figure(d, kind, t):
    """Ink inside a 768 × 472 sheet. All diagram values are illustrative."""
    if kind == "crop":
        _table(d, 80, 113, 605, True, t)
        for x, h in ((34, 1), (732, -1)):
            for y, v in ((34, 1), (438, -1)):
                d.line([(x + 53*h, y), (x, y), (x, y + 53*v)], BLUE, 5)
    elif kind == "compare":
        d.line((384, 28, 384, 445), RULE, 2)
        for i in (0, 1):
            x = 33 + i * 384
            _text(d, x, 68, f"REPORT {15 + i}", 36, "mono", BLUE)
            _table(d, x, 158, 315, i == 1, t)
    elif kind in ("fixed", "date_note"):
        for y in range(80, 470, 75):
            d.line((0, y, 767, y), "#D5DAE8", 2)
        d.line((68, 0, 68, 471), "#A0B8F4", 3)
        note = "Fixed on Monday." if kind == "fixed" else "03/04/26"
        _text(d, 108, 144, "REVIEWER’S NOTE" if kind == "fixed" else "FOUND IN FOLDER",
              36, "mono", BLUE)
        length = _text(d, 105, 290, note, 114, "italic", width=605)
        _mark(d, 105, 315, length, _ease(t, 1.0), 8, BLUE)
    elif kind in ("summary", "original", "scope"):
        lines, focus = {
            "summary": (("Every archive entry", "has a source", "document."), 0),
            "original": (("Each entry selected", "for review had a", "source document."), 0),
            "scope": (("Every first-quarter", "entry we reviewed", "had a source", "document."), 1),
        }[kind]
        _text(d, 47, 125, "“", 157, "display", BLUE)
        spacing = 81 if len(lines) == 4 else 94
        for i, line in enumerate(lines):
            y = 163 + spacing * i + round(30 * (1 - _ease(t, .4 + i * .12)))
            if i == focus:
                _mark(d, 55, y + 15, 645, _ease(t, 1.4), 69)
            _text(d, 60, y, line, 75, "display", width=555 if i == len(lines) - 1 else 645)
        _text(d, 634, 451, "”", 136, "display", BLUE)
    elif kind == "quarter":
        _text(d, 55, 104, "Entries were selected", 67, "display", width=650)
        _text(d, 55, 180, "from the first quarter.", 67, "display", width=650)
        for i in range(4):
            x = 55 + 166*i
            y = 255 + round(30 * (1 - _ease(t, .55 + i * .12)))
            selected = i == 0 and t >= 1.4
            d.rectangle((x, y, x + 149, y + 140), BLUE if selected else CREAM)
            _text(d, x + 29, y + 91, f"Q{i + 1}", 62, "bold", PAPER if selected else INK, 100)
    elif kind == "dates":
        d.line((70, 68, 70, 396), RULE, 4)
        d.line((70, 68, 70, 68 + round(328 * min(1, max(0, (t - .65) / 1.8)))), BLUE, 5)
        rows = (("Covers", "Dec 2025"), ("Issued", "12 Jan 2026"),
                ("Received", "15 Jan 2026"), ("Filed", "2 Feb 2026"))
        for i, (event, when) in enumerate(rows):
            y = 68 + i * 109
            d.ellipse((54, y - 16, 86, y + 16), BLUE if t >= .65 + i * .6 else RULE)
            _text(d, 117, y + 16, event, 46, width=235)
            _text(d, 373, y + 16, when, 50, "bold", BLUE, 350)
    else:
        pairs = {
            "footnotes": (("SCREENSHOT", "* Includes covers"), ("REPORT 16  /  PAGE 4", "* Includes covers")),
            "handoff": (("LIKELY SOURCE", "Report 16, page 4"), ("EDIT HISTORY", "Unknown")),
            "compare_titles": (("INDEX ENTRY", "Meeting minutes"), ("TITLE PAGE", "Meeting agenda")),
            "changes": (("REV 3  /  PREVIOUS", "Meeting minutes"), ("REV 4  /  CORRECTED", "Meeting agenda")),
            "copies": (("SHARED INDEX", "Meeting agenda"), ("MEETING DIGEST", "Meeting agenda")),
            "filed": (("REPORT TITLE", "December 2025 review"), ("FILED", "2 February 2026")),
            "searches": (("COVERAGE  /  DEC 2025", "Record 42"), ("FILING  /  FEB 2026", "Record 42")),
        }[kind]
        d.line((50, 236, 718, 236), RULE, 2)
        for i, (label, line) in enumerate(pairs):
            y = 90 + 208*i + round(25 * (1 - _ease(t, .42 + i * .23)))
            _text(d, 58, y, label, 38, "mono", BLUE, 645)
            if i or kind in ("footnotes", "copies", "searches"):
                _mark(d, 53, y + 102, 660, _ease(t, 1 + .5 * i), 74)
            _text(d, 57, y + 86, line, 81, "display", width=650)
            if not i and kind in ("changes", "compare_titles"):
                _mark(d, 53, y + 68, 595, _ease(t, .9), 6, BLUE)


def _frame(issue, step, scene, t):
    page = Image.new("RGB", SIZE, CREAM)
    d = ImageDraw.Draw(page)
    # Three offset leaves form the masthead mark.
    for offset in (0, 21, 42):
        x = 90 + offset
        d.polygon([(x, 194), (x + 13, 194), (x + 28, 146), (x + 15, 146)], BLUE)
    _text(d, 185, 184, "PURE LABS RESEARCH", 41, "bold", width=525)
    _text(d, 781, 184, f"Nº 0{issue + 1}", 36, "mono", BLUE, 140)
    d.line((90, 221, 923, 221), INK, 3)
    _text(d, 90, 292, "ILLUSTRATIVE EXAMPLE", 35, "mono", BLUE)
    _text(d, 85 + round(57 * (1 - _ease(t, 0))), 416, scene.headline, 135, "display")
    _text(d, 85, 561 + round(26 * (1 - _ease(t, .1))), scene.emphasis, 141, "italic", BLUE)

    # A die-cut folder, stacked sheets and a moving highlight on the top sheet.
    y = 635 + round(44 * (1 - _ease(t, .1, .58)))
    d.rectangle((105, y + 88, 945, y + 613), "#DDDACE")
    d.polygon([(90, y), (555, y), (629, y + 67), (930, y + 67),
               (930, y + 598), (90, y + 598)], BLUE)
    _text(d, 130, y + 50, scene.tab.upper(), 37, "mono", PAPER, 414)
    d.rectangle((137, y + 100, 907, y + 577), "#93AFF5")
    paper = Image.new("RGB", (768, 472), PAPER)
    _figure(ImageDraw.Draw(paper), scene.figure, t)
    page.paste(paper, (126, y + 91))
    for i, line in enumerate(scene.note.splitlines()):
        drift = round(32 * (1 - _ease(t, .65 + i * .09)))
        _text(d, 90, 1340 + 70*i + drift, line, 59, width=830)
    for i in range(4):
        x = 90 + 212*i
        d.rectangle((x, 1505, x + 194, 1513), BLUE if i < step else RULE)
    return page


def _encoder():
    try:
        from imageio_ffmpeg import get_ffmpeg_exe
        return get_ffmpeg_exe()
    except (ImportError, RuntimeError):
        path = shutil.which("ffmpeg")
        if not path:
            raise RuntimeError("No local FFmpeg found. Install the project requirements.") from None
        return path


def _render(path, issue, scenes):
    args = [_encoder(), "-hide_banner", "-loglevel", "error", "-nostdin", "-f", "rawvideo",
            "-pixel_format", "rgb24", "-video_size", f"{SIZE[0]}x{SIZE[1]}", "-framerate", str(FPS),
            "-i", "pipe:0", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "17",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path)]
    with subprocess.Popen(args, stdin=subprocess.PIPE) as proc:
        for step, scene in enumerate(scenes):
            for frame in range(FPS * scene.seconds):
                # Hold the finished spread still to leave time for reading.
                if frame <= FPS * 3:
                    page = _frame(issue, step, scene, frame / FPS)
                x = 90 + 212 * step
                length = round(194 * (frame + 1) / (FPS * scene.seconds))
                ImageDraw.Draw(page).rectangle((x, 1505, x + length, 1513), BLUE)
                proc.stdin.write(page.tobytes())
        proc.stdin.close()
        if proc.wait():
            raise RuntimeError(f"FFmpeg failed to render {path.name}")


def _digest(video):
    with video.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def render_all(directory: Path) -> list[Path]:
    """Render in editorial order, reusing intact clips and repairing missing sidecars."""
    directory.mkdir(parents=True, exist_ok=True)
    index = directory / ".renders.json"
    try:
        prior = json.loads(index.read_text("utf-8"))
    except (FileNotFoundError, ValueError):
        prior = {}
    hashes = prior if isinstance(prior, dict) else {}
    version = _digest(Path(__file__))
    outputs = []
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        work = Path(tmp)
        for issue, article in enumerate(ARTICLES):
            slug = article["slug"]
            video = directory / f"{slug}.mp4"
            caption = video.with_suffix(".txt")
            if not (video.is_file() and hashes.get(slug) == [version, _digest(video)]):
                # Only a successful encode can replace an existing file.
                staged = work / video.name
                _render(staged, issue, STORIES[slug])
                hashes[slug] = [version, _digest(staged)]
                staged.replace(video)
                pending = work / index.name
                pending.write_text(json.dumps(hashes, sort_keys=True), "utf-8")
                pending.replace(index)
            text = article["caption"] + "\n"
            if not caption.is_file() or caption.read_bytes() != text.encode():
                pending = work / caption.name
                pending.write_text(text, "utf-8")
                pending.replace(caption)
            outputs.append(video)
    return outputs


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="?", default=DEFAULT_DIR)
    target = parser.parse_args().directory.resolve()
    render_all(target)
    print(target)
