"""Daily, opt-in local answer samples. No remote model calls or search evidence.

Only the fixed public reference questions leave this process, one at a time,
via Ollama on IPv4 loopback. A generated URL can be fictitious. These records
are never inserted in the human-reviewed AI answers, link or campaign stores.
"""
import http.client
import json
import os
import re
import sqlite3
import threading
from collections import Counter, defaultdict
from contextlib import closing, contextmanager
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from . import ai_visibility as ai, site_graph, store


_FILE = "local_answers.sqlite"
_QUESTIONS = ai._PROMPTS
_RETAIN = 90
_MODELS = re.compile(r"(?:[A-Za-z0-9][\w.-]{0,39}/)?[A-Za-z0-9][\w.-]{0,63}(?::[A-Za-z0-9][\w.-]{0,55})?", re.A)
_HASH = re.compile("[a-f0-9]{64}")
_URL = re.compile(r"""(?<![^\s(\[<'"])(?:https?://|www\.)[^\s<>"'\])]+""", re.I)
_NAME = re.compile(r"(?<![\w@./-])(?:pure[ -]?labs(?:[ -]?research)?|getpurelabs)(?![\w@/-]|\.\w)", re.I)
_OFFLINE = "Start Ollama locally and check its installed models. No remote fallback is used."
_CHANGED = "The selected local model is missing or changed. Check the installed list and save again."
_FAILED = "Local answer unavailable. Check Ollama, local model support and available memory."
_STOPPED = "The schedule or selected model changed before all prompts were measured."


def _now():
    return datetime.now(ai._ZONE)


def _local(name):
    return (isinstance(name, str) and _MODELS.fullmatch(name) and ".." not in name
            and not re.search(r"cloud|remote|:local$|:latest:|(?:^|[./:_-])(?:api|token|password|secret)(?:$|[./:_-])",
                              name, re.I))


def _remote(data):
    return any(key.lower().startswith(("remote", "cloud")) for key in data)


def _tagged(label):
    return label if ":" in label else label + ":latest"


def _request(body=None):
    # No URL supplied by a caller, proxy environment, redirects, session,
    # credential lookup, model pull, tools, cookies or chat history.
    connection = http.client.HTTPConnection("127.0.0.1", 11434, timeout=50 if body else 3)
    try:
        if body is None:
            connection.request("GET", "/api/tags")
        else:
            connection.request("POST", "/api/generate", json.dumps(body),
                               {"Content-Type": "application/json"})
        response = connection.getresponse()
        limit = 128 * 1024 if body else 2 * 1024 * 1024
        if response.status != 200 or response.getheader("Content-Type", "").split(";")[0] != "application/json":
            raise ValueError
        raw = response.read(limit + 1)
        if len(raw) > limit:
            raise ValueError
        data = json.loads(raw)
        if not isinstance(data, dict) or "error" in data or _remote(data):
            raise ValueError
        return data
    except (ValueError, OSError, http.client.HTTPException, RecursionError):
        raise ValueError(_OFFLINE) from None
    finally:
        connection.close()


def _installed():
    items = _request().get("models")
    if not isinstance(items, list):
        raise ValueError(_OFFLINE)
    labels = Counter(_tagged(r["name"]).casefold() for r in items
                     if isinstance(r, dict) and isinstance(r.get("name"), str))
    result = {}
    for row in items:
        if not isinstance(row, dict):
            continue
        name, size, digest = row.get("name"), row.get("size"), row.get("digest")
        details = row.get("details")
        if (not _local(name) or row.get("model") != name or labels[_tagged(name).casefold()] != 1
                or not isinstance(details, dict) or details.get("format") != "gguf"
                or _remote(row) or _remote(details) or type(size) is not int or size < 1024 * 1024
                or not isinstance(digest, str) or not _HASH.fullmatch(digest)):
            continue
        result[name] = (digest, size)
    return result


def models(body):
    if not isinstance(body, dict) or body:
        raise ValueError("Use the local installed model list.")
    rows = sorted(_installed().items(), key=lambda pair: pair[1][1])
    return dict(provider="Ollama", models=[dict(model=name, size_mb=round(size / 1_000_000))
                                          for name, (_, size) in rows])


def _evidence(answer):
    """Allow only plain, public, owned HTTPS paths. Treat output as untrusted text."""
    if not isinstance(answer, str) or not answer.strip() or len(answer) > 16000:
        raise ValueError
    urls = []
    for match in _URL.finditer(answer):
        raw = match.group().rstrip(".,!;")
        try:
            url = ai._url(raw)
            host = urlsplit(url).hostname
        except ValueError:
            continue
        if (host in (ai._SITE, "www." + ai._SITE, ai._BLOG)
                and site_graph._safe(url, "https://" + host + "/") and url not in urls):
            urls.append(url)
    # Never include URLs, emails, HTML, long numbers, instructions, or raw
    # model text in a report excerpt. Retain only literal matched brand text.
    clean = _URL.sub(" ", answer)
    match = next((m for m in _NAME.finditer(clean) if m.group().isascii()), None)
    excerpt = match.group() if match else ""
    if not excerpt and urls:
        excerpt = urlsplit(urls[0]).hostname
    return dict(mentioned=bool(match), direct=any(urlsplit(u).hostname != ai._BLOG for u in urls),
                wordpress=any(urlsplit(u).hostname == ai._BLOG for u in urls), urls=urls, excerpt=excerpt)


def _sample(model, digest, question):
    if _installed().get(model, (None,))[0] != digest:
        raise ValueError(_CHANGED)
    # Include the tag even on versions that hide :latest from /api/tags.
    # Old daemons must fail on a second suffix, never select a "local" tag.
    pinned = _tagged(model) + ":local"
    data = _request(dict(model=pinned, prompt=question, stream=False, keep_alive="30s", think=False,
                         options=dict(temperature=0, num_ctx=1536, num_predict=192)))
    if (data.get("model") not in (model, _tagged(model), pinned) or data.get("done") is not True
            or _remote(data) or data.get("done_reason") not in ("stop", "length")):
        raise ValueError
    return dict(**_evidence(data.get("response")), truncated=data["done_reason"] == "length")


@contextmanager
def _db(write=False):
    path = store.ROOT / _FILE
    if path.is_symlink() or path.exists() and not path.is_file():
        raise ValueError("Check the private answer database.")
    if not path.exists() and not write:
        yield None
        return
    fd = os.open(path, os.O_NOFOLLOW | (os.O_RDWR | os.O_CREAT if write else os.O_RDONLY), 0o600)
    try:
        st = os.fstat(fd)
        if st.st_nlink != 1 or st.st_uid != os.getuid():
            raise ValueError("Use a private answer database owned by this user.")
        if write:
            os.fchmod(fd, 0o600)
    finally:
        os.close(fd)
    uri = path.resolve().as_uri() + ("?mode=rw" if write else "?mode=ro")
    with closing(sqlite3.connect(uri, uri=True, timeout=4)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        if write:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS config(id INTEGER PRIMARY KEY, model TEXT, digest TEXT, enabled INT)")
            db.execute("""CREATE TABLE IF NOT EXISTS runs(
                id INTEGER PRIMARY KEY, day TEXT, model TEXT, digest TEXT, started TEXT,
                automatic INT, finished TEXT, reason TEXT)""")
            db.execute("""CREATE TABLE IF NOT EXISTS samples(
                run INTEGER, prompt TEXT, stamp TEXT, result TEXT, reason TEXT,
                PRIMARY KEY(run,prompt))""")
        else:
            db.execute("BEGIN")
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='config' AND type='table'").fetchone():
                yield None
                return
        yield db


def _config(db):
    cfg = db.execute("SELECT * FROM config WHERE id=1").fetchone() if db is not None else None
    if not cfg:
        return "", "", False
    if (cfg["model"] or cfg["digest"]) and (not _local(cfg["model"]) or not _HASH.fullmatch(cfg["digest"])):
        raise ValueError("Check the saved local model.")
    return cfg["model"], cfg["digest"], bool(cfg["enabled"])


def configure(body):
    if (not isinstance(body, dict) or set(body) - {"model", "enabled"}
            or type(body.get("enabled")) is not bool or not isinstance(body.get("model", ""), str)):
        raise ValueError("Select a local model and choose whether to sample daily.")
    enabled = body["enabled"]
    with _db() as db:
        old, digest, was_enabled = _config(db)
    model = body.get("model", old)
    if not model and not enabled:
        digest = ""
    elif not _local(model):
        raise ValueError("Choose an installed local model first.")
    elif model != old or enabled or ("model" in body and not was_enabled):
        digest = _installed().get(model, ("",))[0]
        if not digest:
            raise ValueError(_CHANGED)
    with _db(True) as db:
        db.execute("INSERT OR REPLACE INTO config VALUES(1,?,?,?)", (model, digest, enabled))
    return snapshot()


def _active(run, now):
    if not run or run["finished"]:
        return False
    return 0 <= now.timestamp() - datetime.fromisoformat(run["started"]).timestamp() < 12 * 60


def _state(db, now, model, digest, enabled):
    today = now.date().isoformat()
    latest = db.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 1").fetchone() if db is not None else None
    same = db.execute("SELECT * FROM runs WHERE model=? AND digest=? ORDER BY id DESC LIMIT 1",
                      (model, digest)).fetchone() if db is not None else None
    running = _active(latest, now)
    due = not running and (not same or same["day"] < today)
    retry = bool(not running and same and same["day"] == today and (same["reason"] or not same["finished"]) and
                 db.execute("SELECT count(*) FROM runs WHERE day=? AND model=? AND digest=?",
                            (today, model, digest)).fetchone()[0] < 2)
    return dict(running=running, due=bool(enabled and model and due), can_start=bool(model and (due or retry)),
                last_run=same["started"] if same else None,
                next_date=(now.date() + timedelta(days=int(not due))).isoformat() if enabled else None)


def _finish(run, reason):
    with _db(True) as db:
        db.execute("UPDATE runs SET finished=?,reason=? WHERE id=? AND finished IS NULL",
                   (_now().isoformat(timespec="seconds"), reason, run))


def _run(run, model, digest, automatic):
    reason = _FAILED
    try:
        for question in _QUESTIONS:
            with _db() as db:
                selected, pin, enabled = _config(db)
                if (selected, pin) != (model, digest) or (automatic and not enabled):
                    reason = _STOPPED
                    break
                active = db.execute("SELECT * FROM runs WHERE id=?", (run,)).fetchone()
                if not _active(active, _now()):
                    break
            outcome = None
            try:
                outcome = json.dumps(_sample(model, digest, question))
            except Exception as exc:
                # Never log or echo model responses, network errors or database paths.
                reason = _CHANGED if str(exc) == _CHANGED else _FAILED
            with _db(True) as db:
                db.execute("""INSERT INTO samples SELECT ?,?,?,?,?
                    WHERE EXISTS (SELECT 1 FROM runs WHERE id=? AND finished IS NULL)""",
                           (run, question, _now().isoformat(timespec="seconds"), outcome,
                            "" if outcome else reason, run))
            if not outcome:
                break
        else:
            reason = ""
    except (OSError, sqlite3.Error, ValueError):
        reason = _FAILED
    finally:
        try:
            _finish(run, reason)
        except (OSError, sqlite3.Error, ValueError):
            pass  # A stale run is reported as interrupted and cannot hold the queue forever.


def _start(automatic):
    now = _now()
    with _db(True) as db:
        model, digest, enabled = _config(db)
        state = _state(db, now, model, digest, enabled)
        if not state["due" if automatic else "can_start"]:
            if automatic:
                return
            raise ValueError("Choose an installed model. A panel can run once daily with one retry after failure.")
        db.execute("UPDATE runs SET finished=?, reason=? WHERE finished IS NULL", (now.isoformat(), _FAILED))
        run = db.execute("""INSERT INTO runs(day,model,digest,started,automatic)
            VALUES(?,?,?,?,?)""", (now.date().isoformat(), model, digest,
                                   now.isoformat(timespec="seconds"), automatic)).lastrowid
        db.execute("DELETE FROM runs WHERE id<=?", (run-_RETAIN,))
        db.execute("DELETE FROM samples WHERE run NOT IN (SELECT id FROM runs)")
    try:
        threading.Thread(target=_run, args=(run, model, digest, automatic),
                         name="local-answer-panel", daemon=True).start()
    except RuntimeError:
        _finish(run, _FAILED)
        raise ValueError("Local answer worker unavailable.") from None


def tick():
    """The dashboard worker checks this independently of paid and network jobs."""
    with _db() as db:
        if db is None:
            return
        model, digest, enabled = _config(db)
        if not enabled or not _state(db, _now(), model, digest, enabled)["due"]:
            return
    _start(True)


def start(body):
    if not isinstance(body, dict) or set(body) != {"confirmed"} or body["confirmed"] is not True:
        raise ValueError("Confirm a local sample of the fixed educational questions.")
    with _db() as db:
        if not _config(db)[0]:
            raise ValueError("Save an installed model before running a panel.")
    _start(False)
    return snapshot()


def _rate(count, denominator):
    return round(100 * count / denominator, 2) if denominator else None


def _metrics(rows):
    measured = [row for row in rows if row["status"] == "measured"]
    count = len(measured)
    mentions = sum(r["mentioned"] for r in measured)
    direct = sum(r["direct"] for r in measured)
    return dict(measured=count, failed=sum(row["status"] == "failed" for row in rows),
                unmeasured=sum(row["status"] == "unmeasured" for row in rows),
                mentions=mentions if count else None, direct=direct if count else None,
                wordpress=sum(r["wordpress"] for r in measured) if count else None,
                mention_rate_pct=_rate(mentions, count), direct_rate_pct=_rate(direct, count))


def _rows(day, model, records):
    for i, question in enumerate(_QUESTIONS):
        sample = records.get(question)
        common = dict(provider="Ollama", model=model, day=day, prompt=question, branded=i == len(_QUESTIONS)-1,
                      observed_at=sample["stamp"] if sample else None)
        if sample and sample["result"]:
            yield dict(**common, status="measured", reason="", **json.loads(sample["result"]))
        else:
            yield dict(**common, status="failed" if sample else "unmeasured",
                       mentioned=None, direct=None, wordpress=None, truncated=None, urls=[], excerpt="",
                       reason=sample["reason"] if sample else "")


def _overlap(days):
    """Count exact common URLs only for prompts with observations in both samples."""
    results = []
    for current, previous in zip(days, days[1:]):
        left, right = set(), set()
        n = 0
        for a, b in zip(current, previous):
            if a["status"] == b["status"] == "measured":
                n += 1
                left.update(a["urls"])
                right.update(b["urls"])
        if n:
            results.append(dict(day=current[0]["day"], previous_day=previous[0]["day"],
                                matched_prompts=n, common_urls=sorted(left & right),
                                current_only=sorted(left - right), previous_only=sorted(right - left),
                                overlap_pct=_rate(len(left & right), len(left | right))))
    return results


def snapshot(domain=ai._SITE):
    """Read only. No model discovery, inference or worker start on a dashboard GET."""
    if domain != ai._SITE:
        raise ValueError("Local questions cover getpurelabs.com only.")
    now = _now()
    with _db() as db:
        model, digest, enabled = _config(db)
        state = _state(db, now, model, digest, enabled)
        runs = list(db.execute("""SELECT * FROM runs WHERE model=? AND digest=? ORDER BY id DESC""",
                               (model, digest))) if db is not None else []
        data = defaultdict(dict)
        if runs:
            for record in db.execute("""SELECT * FROM samples WHERE run IN
                    (SELECT id FROM runs WHERE model=? AND digest=?)""", (model, digest)):
                data[record["run"]][record["prompt"]] = record
    daily, days, observations, seen = [], [], [], set()
    for run in runs:
        if run["day"] in seen:
            continue  # Latest attempt per model version and local day.
        seen.add(run["day"])
        rows = list(_rows(run["day"], model, data[run["id"]]))
        reason = run["reason"] or ""
        if not run["finished"] and not _active(run, now):
            reason = "Interrupted. The previous worker did not finish."
        daily.append(dict(day=run["day"], provider="Ollama", model=model, automatic=bool(run["automatic"]),
                          started=run["started"], finished=run["finished"], reason=reason, **_metrics(rows)))
        days.append(rows)
        observations.extend(rows)
    prompts = days[0] if days else list(_rows(None, model, {}))
    metrics = _metrics(prompts)
    frequency = [dict(prompt=p["prompt"], branded=p["branded"],
                      **_metrics([day[i] for day in days])) for i, p in enumerate(prompts)]
    counts = Counter(url for row in observations for url in row["urls"])
    answers = sum(row["status"] == "measured" for row in observations)
    urls = [dict(url=url, destination="WordPress" if urlsplit(url).hostname == ai._BLOG else "Direct",
                 answers=count, frequency_pct=_rate(count, answers)) for url, count in counts.most_common()]
    segments = [dict(segment=label, **_metrics([r for r in prompts if r["branded"] == branded]))
                for branded, label in ((False, "Educational"), (True, "Branded"))]
    status = "Running" if state["running"] else "Daily" if enabled else "Manual" if model else "Off"
    summary = f"Ollama · {status} · {metrics['measured']}/{len(_QUESTIONS)} measured · {metrics['failed']} failed"
    return dict(summary=summary, metrics=metrics, config=dict(enabled=enabled, model=model), state=state,
                prompts=prompts, observations=observations, frequency=frequency, daily=daily, urls=urls,
                segments=segments, overlap=_overlap(days), opportunities=[],
                notes=[
                    "Local Ollama answers only. Generated URLs can be fictitious. No remote AI visibility, "
                    "verified citations or earned links are inferred.",
                    "Choose a locally installed GGUF model. Ollama must support the :local model suffix. "
                    "Five fixed public questions run sequentially with a limit of 192 generated tokens each.",
                    "Mentions count literal brand text outside URLs. Direct and WordPress count separate answers "
                    "with a matching public HTTPS path. Truncated answers include only the observed prefix.",
                    f"The most recent {_RETAIN} runs are kept locally across models. The selected model version "
                    "uses its latest attempt per Toronto date. Rates use only measured answers. URL overlap "
                    "compares the intersection and union for prompts measured on both dates.",
                    "Daily sampling requires the dashboard running. One manual retry is available after failure. "
                    "A model update requires saving the selection again.",
                ])
