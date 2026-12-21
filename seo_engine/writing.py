"""One-shot local editorial review. Drafts never enter the crawl queue or storage."""

import re
from collections import Counter
from urllib.parse import urljoin

from markdown_it import MarkdownIt

from . import content_planner, search_gaps

_ROOT = "https://getpurelabs.com/"
_WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*")
_AUDIENCES = {"general": (24, 110), "students": (20, 85), "technical": (32, 150)}
_FILLERS = re.compile(r"\b(?:in order to|it is important to note that|basically|very|really|actually)\b", re.I)
_HYPE = re.compile(r"\b(?:guaranteed|world[- ]class|revolutionary|unbeatable|best ever|game[- ]chang(?:er|ing))\b", re.I)
_VAGUE = {"here", "this", "link", "click", "click here", "read more", "learn more", "more", "source"}
_MAX_ROWS = 100


def _words(text):
    return _WORD.findall(text.casefold().replace("’", "'"))


def _validate(value):
    if not isinstance(value, dict) or set(value) - {"text", "title", "description", "keywords", "audience"}:
        raise ValueError("Provide text and optional title, description, keywords and audience.")
    def field(raw, limit):
        if (not isinstance(raw, str) or len(raw) > limit
                or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]", raw)):
            raise ValueError(f"Use valid text fields of up to {limit:,} characters.")
        return raw.strip()
    text = field(value.get("text"), 50000)
    title = field(value.get("title", ""), 200)
    description = field(value.get("description", ""), 400)
    audience = field(value.get("audience", "general"), 20)
    if not text or len(text.splitlines()) > 2500:
        raise ValueError("Enter a draft of up to 2,500 lines.")
    if audience not in _AUDIENCES:
        raise ValueError("Choose general, students or technical.")
    raw = value.get("keywords", [])
    if isinstance(raw, str):
        raw = [k for k in re.split(r"[,\n]", field(raw, 1600)) if k.strip()]
    if not isinstance(raw, list) or len(raw) > 15:
        raise ValueError("Use up to 15 target phrases.")
    targets = {}
    for item in raw:
        phrase = field(item, 80)
        key = tuple(_words(phrase))
        if not key or re.search(r"[@<>]|://", phrase):
            raise ValueError("Use target phrases without links or markup.")
        targets.setdefault(key, phrase)
    return text, title, description, audience, targets


def _syllables(word):
    # English vowel-group estimate with a silent-e adjustment. Never a pronunciation lookup.
    n = len(re.findall(r"[aeiouy]+", word))
    return max(1, n - int(bool(re.search(r"[^aeiouyl]e$", word))))


def _related(terms, linked, notes):
    if not terms:
        return []
    day, pages = search_gaps._read("audit.sqlite", lambda db: search_gaps._headings(
        db, "getpurelabs.com"), (None, {}), notes)
    if not pages:
        notes.append("Run a homepage audit to compare public teaching pages.")
        return []
    related = []
    for url, headings in pages.items():
        shared = headings & terms
        if (content_planner._asset(url) and url.rstrip("/") not in linked and len(shared) >= 2
                and not re.search(r"/(?:login|account|api|auth|secret|[0-9a-f]{24,})(?:[-/]|$)", url)):
            related.append(dict(url=url, terms=", ".join(sorted(shared)[:8]), matches=len(shared)))
    notes.append(f"Related pages share title or heading terms with the draft in the {day or 'latest'} "
                 "completed site sample. Check intent and live destinations before linking.")
    return sorted(related, key=lambda r: (-r["matches"], r["url"]))[:5]


def _link(href, label, line, linked):
    try:
        host, safe = search_gaps._location(urljoin(_ROOT, href)) if href and len(href) <= 2048 else ("", "")
    except ValueError:
        host, safe = "", ""
    internal = host in {"getpurelabs.com", "www.getpurelabs.com"}
    kind = "internal" if internal else "external" if host else "other"
    if safe and internal:
        linked.add(safe.rstrip("/"))
    if not safe:
        status = "Check destination"
    elif not label or label.casefold() in _VAGUE or "://" in label:
        status = "Describe destination"
    else:
        status = "Unchecked"
    # Do not return URLs with tracking parameters, user information or raw link markup.
    anchor = label[:80] if not re.search(r"[<>@]|://", label) else "Review anchor"
    return dict(line=line, kind=kind, anchor=anchor, status=status)


def analyze(value):
    """Evaluate a plain text or Markdown draft in memory, without saving or sending."""
    text, title, description, audience, targets = _validate(value)
    sentence_limit, paragraph_limit = _AUDIENCES[audience]
    suggestions, links, outline, paragraphs, notes = [], [], [], [], []
    linked, prior, metadata = set(), {}, Counter()
    priority = {"high": 0, "medium": 1, "low": 2}

    def suggest(area, location, detail, level="medium"):
        suggestions.append(dict(priority=level, area=area, location=location, detail=detail))

    try:
        tokens = MarkdownIt("commonmark", {"maxNesting": 16}).parse(text)
    except (ValueError, RecursionError, OverflowError):
        raise ValueError("Simplify the Markdown nesting and try again.") from None
    h1s = 0
    last_level = 0
    for i, block in enumerate(tokens):
        if block.type == "html_block":
            metadata["html"] += 1
        if block.type != "inline":
            continue
        start = line = block.map[0] + 1
        parts = []
        begin = 0
        for t in block.children or ():
            if t.type == "text":
                parts.append(t.content)
            elif t.type in ("softbreak", "hardbreak"):
                parts.append(" ")
                line += 1
            elif t.type == "image":
                metadata["images"] += 1
                if not t.content.strip():
                    metadata["empty_alt"] += 1
                    suggest("Images", f"Line {line}", "Check whether this image needs a text alternative.")
            elif t.type == "link_open":
                href, begin, first = t.attrGet("href") or "", len(parts), line
            elif t.type == "link_close":
                link = _link(href, "".join(parts[begin:]).strip(), first, linked)
                links.append(link)
                if link["status"] != "Unchecked":
                    suggest("Links", f"Line {first}", link["status"] + ". Review the destination and anchor text.")
            elif t.type == "html_inline":
                metadata["html"] += 1
        raw = " ".join("".join(parts).split())
        words = _words(raw)
        if tokens[i-1].type == "heading_open":
            tag = tokens[i-1].tag
            level = int(tag[1])
            h1s += int(level == 1)
            if level > last_level + 1:
                suggest("Structure", f"Line {start}", f"Review the jump to {tag.upper()}. Check the heading hierarchy.")
            if not words:
                suggest("Structure", f"Line {start}", "Give this heading a descriptive label.")
            last_level = level
            outline.append(dict(line=start, heading=tag.upper(), words=len(words), terms=words))
        elif words:
            paragraphs.append((start, raw, words))

    body = [w for _, _, words in paragraphs for w in words]
    total = len(body)
    if not total:
        raise ValueError("Include prose outside headings, code or HTML blocks.")
    if not title:
        suggest("Title", "Page title", "Write a distinct search title that names the reader’s task.", "high")
    elif len(title) > 60:
        suggest("Title", "Page title", "Review the first 60 characters and move the key distinction earlier.")
    if not description or len(description) > 160:
        suggest("Description", "Search snippet", "Summarize the benefit and scope in one concise sentence.")
    if h1s != 1:
        suggest("Structure", "Headings", f"Found {h1s} H1 headings. Check for one main heading in the final page.", "high")
    if total >= 300 and not any(r["heading"] == "H2" for r in outline):
        suggest("Structure", "Headings", "Break the longer draft into sections with descriptive H2 headings.")
    if not linked:
        suggest("Links", "Body", "Check whether a related guide helps the reader complete the next step.", "low")
    if not any(r["kind"] == "external" for r in links):
        suggest("Sources", "Body", "If the draft relies on outside evidence, cite the original public source.", "low")

    sentences, repeats = 0, 0
    for start, raw, words in paragraphs:
        location = f"Line {start}"
        if len(words) > paragraph_limit:
            suggest("Readability", location, f"At {len(words)} words, split this paragraph at a change of idea.")
        for sentence in re.split(r"(?<=[.!?])\s+", raw):
            key = tuple(_words(sentence))
            if not key:
                continue
            sentences += 1
            if len(key) > sentence_limit:
                metadata["long"] += 1
                suggest("Readability", location, f"Review the {len(key)}-word sentence. Separate the action from its explanation.")
            if len(key) >= 8:
                if key in prior:
                    repeats += 1
                    suggest("Repetition", location, f"This sentence also appears near line {prior[key]}. Check whether both are needed.")
                prior.setdefault(key, start)
        for pattern, name, advice in ((_HYPE, "promotion", "Replace the claim with verifiable evidence."),
                                      (_FILLERS, "filler", "Try removing the filler and reread the sentence.")):
            matches = pattern.findall(raw)
            if matches:
                metadata[name] += len(matches)
                suggest("Tone", location, f"Review “{matches[0]}”. {advice}", "low")
        if audience != "technical":
            acronyms = re.findall(r"\b[A-Z]{3,7}\b", raw)
            if acronyms:
                suggest("Audience", location, f"Check that {acronyms[0]} is defined on first use.", "low")
    title_terms, desc_terms = _words(title), _words(description)
    contexts = [row.pop("terms") for row in outline]
    keywords = []
    for target, phrase in targets.items():
        # Do not join unrelated blocks to manufacture a phrase match.
        def occurrences(words):
            n = len(target)
            return sum(tuple(words[i:i+n]) == target for i in range(len(words)-n+1))
        opening, remaining = 0, 100
        for _, _, words in paragraphs:
            opening += occurrences(words[:remaining])
            remaining -= min(remaining, len(words))
            if not remaining:
                break
        hits = sum(occurrences(w) for _, _, w in paragraphs)
        row = dict(keyword=phrase, primary=not keywords, title=occurrences(title_terms),
                   description=occurrences(desc_terms), headings=sum(occurrences(h) for h in contexts),
                   opening=opening, body=hits)
        if row["primary"] and title and not row["title"]:
            suggest("Keywords", "Title", "Check that the title communicates the primary query naturally.")
        if not hits:
            suggest("Keywords", "Body", f"Check whether the draft answers “{phrase}”. Allow natural synonyms.")
        elif hits >= 4 and hits * len(target) / total > .05:
            suggest("Keywords", "Body", f"Review repeated uses of “{phrase}” for readability.")
        keywords.append(row)
    readable = total >= 50 and sentences >= 3 and sum(w.isascii() and w.isalpha() for w in body) >= total * .8
    mean = total / sentences
    ease = round(206.835 - 1.015 * mean - 84.6 * sum(map(_syllables, body)) / total, 1) if readable else None
    terms = search_gaps._tokens(" ".join([title, *targets.values(), *(" ".join(h) for h in contexts)]))
    related = _related(terms, linked, notes)
    metrics = dict(words=total, audience=audience, sentences=sentences, words_per_sentence=round(mean, 1),
                   reading_ease_estimate=ease, long_sentences=metadata["long"], repeated_sentences=repeats,
                   promotional_phrases=metadata["promotion"], filler_phrases=metadata["filler"],
                   title_characters=len(title), description_characters=len(description), headings=len(outline),
                   internal_links=sum(l["kind"] == "internal" for l in links),
                   external_links=sum(l["kind"] == "external" for l in links),
                   images=metadata["images"], empty_alt=metadata["empty_alt"], suggestions=len(suggestions))
    notes.extend([
        "English reading ease uses estimated syllables and needs 50 words and three sentences. Tone uses phrase matches.",
        f"Review thresholds for this audience are {sentence_limit} words per sentence and {paragraph_limit} per paragraph.",
        "Body counts omit headings and code. Opening covers up to 100 words. Keywords count consecutive word matches.",
        "Markdown links are classified locally. Destinations, originality and search rankings remain unverified.",
    ])
    if metadata["html"]:
        notes.append("HTML markup was detected. Use Markdown for accurate structure and link checks.")
    if any(len(rows) > _MAX_ROWS for rows in (outline, suggestions, links)):
        notes.append("Each table shows up to 100 examples.")
    suggestions.sort(key=lambda r: priority[r["priority"]])
    return dict(summary=f"{total} words · {len(suggestions)} suggestions for review", metrics=metrics,
                notes=notes, suggestions=suggestions[:_MAX_ROWS], keywords=keywords,
                outline=outline[:_MAX_ROWS], links=links[:_MAX_ROWS], related=related)
