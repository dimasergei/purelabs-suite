"""Read-only keyword exploration, page planning and heading evidence from local data."""
import re
from collections import Counter, defaultdict

from . import competitive, organic_intel as organic, search_gaps as saved

_SITE = "getpurelabs.com"
_ORDER = ("exact", "phrase", "broad", "related")
_QUESTION = re.compile(r"^(?:how|what|when|where|why|who|which|can|could|do|does|did|is|are|should|will)\b")
_FAMILIES = (
    {"record", "documentation", "notebook", "logbook", "recordkeeping"},
    {"provenance", "traceability", "lineage", "tracing", "trace"},
    {"report", "reporting", "certificate", "coa"},
    {"worksheet", "template", "checklist", "exercise"},
    {"convert", "converter", "conversion"},
    {"reproducibility", "replication", "reproduce"},
)


def _clean(raw):
    term = saved._term(raw)
    if not term or not re.search(r"[^\W_]", term) or competitive._sensitive(term):
        return ""
    return term


def _terms(value):
    if not isinstance(value, str) or len(value) > 500:
        raise ValueError("Use up to five comma-separated phrases.")
    terms = [_clean(t) for t in value.split(",")] if value.strip() else []
    if len(terms) > 5 or not all(terms):
        raise ValueError("Use up to five public phrases without private identifiers.")
    return list(dict.fromkeys(terms))


def _words(term):
    return tuple(re.findall(r"[^\W_]+", term))


def _stem(word):
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "is", "us")):
        return word[:-1]
    return word


def _match(term, seed, origins):
    query, wanted = _words(term), _words(seed)
    if " " + " ".join(wanted) + " " in " " + " ".join(query) + " ":
        return "exact"
    if Counter(wanted) <= Counter(query):
        return "phrase"
    if Counter(map(_stem, wanted)) <= Counter(map(_stem, query)):
        return "broad"
    left, right = (set(map(_stem, words)) - saved._STOP for words in (wanted, query))
    if seed in origins or left & right or any(left & fam and right & fam for fam in _FAMILIES):
        return "related"
    return ""


def _intent(term):
    for pattern, label in ((r"\b(buy|order|subscribe|download|signup)\b", "transactional"),
                           (r"\b(review|best|pricing|price|vs|alternative|compare)\b", "commercial"),
                           (r"\b(login|official site|sign in|homepage)\b", "navigational")):
        if re.search(pattern, term):
            return label
    if _QUESTION.search(term) or re.search(r"\b(example|guide|meaning|definition|tutorial|template)\b", term):
        return "informational"
    return "unclassified"


def _collect(domain, country, notes):
    sources, origins, imports, performance = defaultdict(set), defaultdict(set), {}, {}

    def add(raw, source):
        q = _clean(raw)
        if q and (len(sources) < 10000 or q in sources):
            sources[q].add(source)
            return q
        return ""

    def native(db):
        for row in saved._rows(db, """SELECT keyword FROM trackers
                WHERE active=1 AND lower(domain) IN (?,?) AND (?='' OR country=?)
                ORDER BY id DESC LIMIT 5000""", domain, "www." + domain, country, country):
            add(row["keyword"], "Tracker")
        if not country and domain == _SITE:
            for row in saved._rows(db, """SELECT keyword,kind,value FROM research
                    WHERE kind IN ('Suggestions','Questions') AND length(value)<=250
                    ORDER BY rowid DESC LIMIT 5000"""):
                q = add(row["value"], row["kind"])
                if q and (parent := _clean(row["keyword"])):
                    origins[q].add(parent)
        for row in saved._rows(db, """SELECT request,payload FROM intel_cache
                WHERE length(request)<=4096 AND length(payload)<=65536 AND request LIKE '%"keywords"%'
                ORDER BY rowid DESC LIMIT 200"""):
            req, data = saved._json(row["request"]), saved._json(row["payload"])
            if not isinstance(req, dict) or req.get("tool") != "keywords" or not isinstance(data, dict):
                continue
            if req.get("domain") and saved._host(req.get("domain")) != domain:
                continue
            if country and req.get("country", "US") != country:
                continue
            parent = add(req.get("keyword"), "Saved search")
            for name in ("People Also Ask", "Google Autocomplete", "Ideas"):
                if parent and isinstance(data.get(name), list):
                    for item in data[name][:30]:
                        if isinstance(item, dict) and (q := add(item.get("keyword"), name)):
                            origins[q].add(parent)

    def console(db):
        for name, raw in saved._rows(db, """SELECT name,measures FROM performance
                WHERE kind='queries' ORDER BY name LIMIT 10000"""):
            rows = saved._json(raw)
            if isinstance(rows, list) and rows and isinstance(rows[0], dict):
                if q := add(name, "Search Console"):
                    performance[q] = {k: rows[0].get(k) for k in ("impressions", "clicks")}

    def panel(db):
        # Collapse repeated hosts within a single measured panel. Never combine markets.
        for r in saved._rows(db, """SELECT keyword,day,source,channel,engine,country,device,location,depth,
                max(volume) volume,max(difficulty) difficulty,max(cpc) cpc,max(currency) currency,
                max(intent) intent FROM observations WHERE (?='' OR country=?)
                GROUP BY keyword,day,source,channel,engine,country,device,location,depth
                ORDER BY day DESC,keyword,source,channel,engine,country,device,location,depth LIMIT 10000""",
                country, country):
            if competitive._sensitive(r["source"]) or competitive._sensitive(r["location"]):
                continue
            q = add(r["keyword"], "Competitive export")
            if q and q not in imports:
                imports[q] = dict(r)

    saved._read("seo.sqlite", native, None, notes)
    if domain == _SITE and not country:
        saved._read("search-console.sqlite", console, None, notes)
    if domain == _SITE:
        for row in saved._read("organic.sqlite", lambda db: saved._rows(db,
                """SELECT keyword FROM ranks WHERE (?='' OR country=?) GROUP BY keyword
                   ORDER BY max(day) DESC,keyword LIMIT 5000""", country, country), [], notes):
            add(row["keyword"], "Rank import")
    saved._read(competitive._FILE, panel, None, notes)
    day, pages = saved._read("audit.sqlite", lambda db: saved._headings(db, domain), (None, {}), notes)
    pages = {url: words for url, words in pages.items() if organic._public(url)}
    if not country:
        for url in pages:
            slug = url.rstrip("/").rsplit("/", 1)[-1]
            if re.fullmatch(r"[a-z]+(?:-[a-z]+){1,10}", slug):
                add(slug.replace("-", " "), "URL phrase")
    if len(sources) == 10000:
        notes.append("The local vocabulary reached 10,000 terms. Later sources may be incomplete.")
    return sources, origins, imports, performance, day, pages


def _strategy(ideas):
    groups, plans, actions = [], [], []
    buckets = defaultdict(list)
    for row in ideas:
        buckets[row["group"]].append(row)
    for group, members in sorted(buckets.items(), key=lambda p: (-len(p[1]), p[0])):
        editorial = [r for r in members if not organic._EXCLUDE.search(r["keyword"])
                     and r["intent"] not in ("transactional", "navigational", "commercial")
                     and (not r["url"] or not organic._EXCLUDE.search(r["url"]))]
        pillar = min(editorial, key=lambda r: (r["question"], r["words"], r["keyword"]), default=None)
        groups.append(dict(group=group, keywords=len(members), questions=sum(r["question"] for r in members),
                           missing=sum(r["coverage"] == "missing terms" for r in members),
                           pillar=pillar["keyword"] if pillar else "", url=pillar["url"] if pillar else ""))
        if not pillar:
            continue
        for row in [pillar] + [r for r in editorial if r != pillar]:
            kind, task = organic._format(row["keyword"])
            action = {"matched": "Review existing page", "overlap": "Check competing pages",
                      "missing terms": "Assess coverage", "unmeasured": "Audit first"}[row["coverage"]]
            plans.append(dict(group=group, role="Pillar" if pillar is row else "Supporting topic",
                              keyword=row["keyword"], action=action, url=row["url"],
                              pillar=pillar["keyword"], pillar_url=pillar["url"], format=kind, assignment=task))
            if row["coverage"] == "missing terms" and len(actions) < 8:
                actions.append(dict(title=action, detail=f"{row['keyword']} · {task}",
                                    priority="medium" if row["question"] else "low", url=row["url"]))
    return groups, plans, actions


def explore(seed="", mode="all", questions=False, country="", intent="", include="", exclude="",
            min_volume=None, max_difficulty=None, domain=_SITE):
    domain = competitive._host(domain)
    seeds, include, exclude = map(_terms, (seed, include, exclude))
    if (mode not in ("all", *_ORDER) or type(questions) is not bool
            or not isinstance(country, str) or not re.fullmatch(r"(?:[a-zA-Z]{2})?", country)
            or intent not in ("", "unclassified", *competitive._INTENTS.values())
            or any(x is not None and (type(x) not in (float, int) or not 0 <= x <= cap)
                   for x, cap in ((min_volume, 100_000_000_000), (max_difficulty, 100)))):
        raise ValueError("Check match mode, country, intent and metric ranges.")
    notes = [
        "Exact keeps words together in order. Phrase allows reordered words. Broad also includes simple "
        "plural variants. Related uses saved suggestions, shared words and a small English topic glossary.",
        "Metric filters exclude missing measurements. Values use one latest export panel per keyword, "
        "breaking ties alphabetically. Panel details identify its market. No totals across countries.",
        "Country filters omit URL phrases and sources without a country. Search Console counts come "
        "from its first supplied query period and never imply a URL association.",
        "Intent is a wording heuristic unless supplied. Groups and page roles are editorial suggestions. "
        "Page matches compare title and heading terms across up to 1,000 audited pages.",
        "The local sample includes up to 5,000 trackers, 5,000 suggestions, 200 cached searches, "
        "5,000 ranked terms, 10,000 query rows and 10,000 competitive panels. Tables preview 1,000 rows."
    ]
    sources, origins, imports, performance, day, pages = _collect(domain, country.upper(), notes)
    postings = defaultdict(set)
    for url, words in pages.items():
        for w in words:
            postings[w].add(url)
    ideas, overlap = [], []
    for term, labels in sources.items():
        question = bool(term.endswith("?") or _QUESTION.search(term) or labels & {"Questions", "People Also Ask"})
        if (questions and not question or any(v not in term for v in include) or any(v in term for v in exclude)):
            continue
        attr = imports.get(term, {})
        label = attr.get("intent") or _intent(term)
        if (intent and label != intent or min_volume is not None and
                (attr.get("volume") is None or attr["volume"] < min_volume) or max_difficulty is not None and
                (attr.get("difficulty") is None or attr["difficulty"] > max_difficulty)):
            continue
        match = "all"
        if seeds:
            matches = [_match(term, value, origins[term]) for value in seeds]
            match = next((k for k in _ORDER if k in matches), "")
            if not match or (mode == "related" and match != "related"):
                continue
            if mode in _ORDER[:3] and _ORDER.index(match) > _ORDER.index(mode):
                continue
        tokens = saved._tokens(term)
        candidates = sorted(set.intersection(*(postings[w] for w in tokens))) if tokens else []
        coverage = ("unmeasured" if not pages or not tokens else "overlap" if len(candidates) > 1 else
                    "matched" if candidates else "missing terms")
        if len(candidates) > 1 and len(overlap) < 1000:
            overlap.append(dict(keyword=term, matches=len(candidates), url=candidates[0], other_url=candidates[1]))
        panel = " · ".join(str(attr[k]) for k in competitive._MARKET) if attr else ""
        ideas.append(dict(keyword=term, group="", match=match, intent=label, question=question,
                          **{k: attr.get(k) for k in ("volume", "difficulty", "cpc", "currency")},
                          coverage=coverage, url=candidates[0] if candidates else "", words=len(_words(term)),
                          source=" · ".join(sorted(labels)), intent_source="Export" if attr.get("intent") else "Wording",
                          panel=panel, day=attr.get("day"), **performance.get(term, {})))
    themes = dict(organic._themes({r["keyword"]: organic._topic_terms(r["keyword"]) for r in ideas}))
    for row in ideas:
        row["group"] = themes[row["keyword"]] or row["keyword"]
    ideas.sort(key=lambda r: (not r["question"], r["coverage"] != "missing terms", r["keyword"]))
    groups, plans, actions = _strategy(ideas)
    metrics = dict(keywords=len(ideas), questions=sum(r["question"] for r in ideas), topics=len(groups),
                   missing=sum(r["coverage"] == "missing terms" for r in ideas),
                   with_volume=sum(r["volume"] is not None for r in ideas))
    return dict(summary=f"{len(ideas):,} local keywords · {metrics['questions']:,} questions · "
                        f"{len(groups):,} groups · {metrics['with_volume']:,} with volume.",
                metrics=metrics, notes=notes, ideas=ideas[:1000], groups=groups[:1000],
                strategy=plans[:1000], overlap=overlap, opportunities=actions, audit_day=day)


def snapshot(domain=_SITE):
    return explore(domain=domain)
