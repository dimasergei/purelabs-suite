"""Citation competition within the local, manually confirmed AI answer panel.

Read only. No SERP data, implicit brand mentions, provider requests or estimated
market reach. A cited host is a source of information, not necessarily a rival.
"""
from collections import Counter, defaultdict
from datetime import datetime
from itertools import combinations
from urllib.parse import urlsplit

from . import ai_visibility as ai

_SITE, _BLOG = ai._SITE, ai._BLOG
_PREVIEW = 250


def _host(url):
    return urlsplit(url).hostname.removeprefix("www.")


def _role(host):
    if host == _SITE:
        return "Pure"
    if host == _BLOG:
        return "Owned WordPress"
    if host.endswith(("." + _SITE, "." + _BLOG)):
        return "Owned subdomain"
    return "Other source"


def _sample(items, at_limit):
    """Select one current and at most one prior answer per exact question and provider."""
    histories = defaultdict(list)
    for item in items:
        histories[item["provider"], item["prompt"]].append(item)
    # A tied timestamp could straddle the 1,000-record boundary. Avoid
    # choosing a winner there using the answer URL as the deciding vote.
    edge = min(r["observed_at"] for r in items) if at_limit and items else None
    current, pairs, ambiguous = [], [], 0
    for rows in histories.values():
        rows.sort(key=lambda r: r["observed_at"], reverse=True)
        stamps = Counter(row["observed_at"] for row in rows)
        if rows[0]["observed_at"] == edge or stamps[rows[0]["observed_at"]] != 1:
            ambiguous += 1
            continue
        latest = rows[0]
        current.append(latest)
        if len(rows) > 1 and rows[1]["observed_at"] != edge and stamps[rows[1]["observed_at"]] == 1:
            pairs.append((latest, rows[1]))
    current.sort(key=lambda r: r["observed_at"], reverse=True)
    pairs.sort(key=lambda pair: pair[0]["observed_at"], reverse=True)
    return current, pairs, ambiguous


def _votes(rows):
    """One vote per answer with sources, split among its distinct hosts."""
    votes, count = Counter(), 0
    for row in rows:
        hosts = row["hosts"]
        if hosts:
            count += 1
            for host in hosts:
                votes[host] += 1 / len(hosts)
    return votes, count


def _matched(pairs):
    # Removing a source-free answer from only one side changes the denominator.
    # Use just pairs with sources on both sides for this share comparison.
    common = [(now, prev) for now, prev in pairs if now["hosts"] and prev["hosts"]]
    if not common:
        return [], 0, None
    current, n = _votes(now for now, _ in common)
    previous, _ = _votes(prev for _, prev in common)
    hosts = set(current) | set(previous) | {_SITE}
    ordered = sorted(hosts, key=lambda h: (h != _SITE, -abs(current[h] - previous[h]), h))
    rows = [dict(host=h, role=_role(h), pairs=n, previous_pct=ai._pct(previous[h], n),
                 balanced_share_pct=ai._pct(current[h], n),
                 change_pp=ai._pct(current[h] - previous[h], n)) for h in ordered[:_PREVIEW]]
    return rows, n, rows[0]["change_pp"]


def _stats(rows):
    votes, count = _votes(rows)
    direct = sum(_SITE in row["hosts"] for row in rows)
    return dict(answers=len(rows), with_sources=count, direct=direct,
                wordpress=sum(_BLOG in row["hosts"] for row in rows),
                mentions=sum(row["mentioned"] for row in rows),
                citation_rate_pct=ai._pct(direct, len(rows)),
                balanced_share_pct=ai._pct(votes[_SITE], count))


def _breakdown(rows, key):
    groups = defaultdict(list)
    for r in rows:
        groups[r[key]].append(r)
    return [{key: name, **_stats(group)} for name, group in sorted(groups.items())]


def _overlap(rows):
    """Compare providers only where the latest answers cover the same question and Toronto date."""
    by_provider = defaultdict(dict)
    for row in rows:
        day = datetime.fromisoformat(row["observed_at"]).astimezone(ai._ZONE).date()
        by_provider[row["provider"]][row["prompt"], day] = row["hosts"]
    comparisons = []
    for left, right in combinations(sorted(by_provider), 2):
        a, b = by_provider[left], by_provider[right]
        common = sorted(a.keys() & b.keys())
        if not common:
            continue
        direct_a = sum(_SITE in a[k] for k in common)
        direct_b = sum(_SITE in b[k] for k in common)
        both = sum(_SITE in a[k] and _SITE in b[k] for k in common)
        overlap = [len(a[k] & b[k]) / len(a[k] | b[k]) for k in common if a[k] and b[k]]
        comparisons.append(dict(provider_a=left, provider_b=right, matched_prompts=len(common),
                                both_cite_pure=both, only_a=direct_a - both, only_b=direct_b - both,
                                neither=len(common) - direct_a - direct_b + both,
                                citation_rate_a_pct=ai._pct(direct_a, len(common)),
                                citation_rate_b_pct=ai._pct(direct_b, len(common)),
                                both_with_sources=len(overlap), host_overlap_pct=ai._pct(sum(overlap), len(overlap))))
    return comparisons


def _sources(rows):
    votes, count = _votes(rows)
    hosts, pages = defaultdict(list), defaultdict(list)
    for row in rows:
        for h in row["hosts"]:
            hosts[h].append(row)
        for url in row["cited_urls"]:
            pages[url].append(row)
    ordered = sorted(hosts, key=lambda h: (-votes[h], -len(hosts[h]), h))
    # Keep Pure visible even when its share is outside the leading hosts.
    shown = ordered[:_PREVIEW]
    if _SITE in hosts and _SITE not in shown:
        shown[-1] = _SITE
    shares = []
    for host in shown:
        matches = hosts[host]
        shares.append(dict(host=host, role=_role(host), answers=len(matches),
                           balanced_share_pct=ai._pct(votes[host], count),
                           citation_rate_pct=ai._pct(len(matches), len(rows)),
                           providers=len({r["provider"] for r in matches}),
                           prompts=len({r["prompt"] for r in matches}),
                           alongside_pure=sum(_SITE in r["hosts"] for r in matches)
                           if _role(host) == "Other source" else None,
                           latest=matches[0]["observed_at"], answer_url=matches[0]["answer_url"]))
    urls = sorted(pages, key=lambda url: (-len(pages[url]), url))
    citations = [dict(source_url=url, role=_role(_host(url)), answers=len(pages[url]),
                      providers=len({r["provider"] for r in pages[url]}),
                      prompts=len({r["prompt"] for r in pages[url]}),
                      latest=pages[url][0]["observed_at"], answer_url=pages[url][0]["answer_url"])
                 for url in urls[:_PREVIEW]]
    return shares, citations, len(hosts), len(pages)


def _changes(pairs):
    """A source page switch on one host does not imply loss of that host."""
    changes, gained, lost, total = [], 0, 0, 0
    for now, prev in pairs:
        gained += _SITE in now["hosts"] and _SITE not in prev["hosts"]
        lost += _SITE not in now["hosts"] and _SITE in prev["hosts"]
        current, previous = set(now["cited_urls"]), set(prev["cited_urls"])
        total += len(current ^ previous)
        if len(changes) >= _PREVIEW:
            continue
        for url in sorted(current ^ previous, key=lambda s: (_host(s) != _SITE, s)):
            host = _host(url)
            change = "gained" if url in current else "lost"
            changes.append(dict(provider=now["provider"], prompt=now["prompt"], role=_role(host),
                                page_change=change, source_url=url,
                                host_change="retained" if host in now["hosts"] & prev["hosts"] else change,
                                observed_at=now["observed_at"], previous_at=prev["observed_at"],
                                answer_url=now["answer_url"], previous_url=prev["answer_url"]))
            if len(changes) >= _PREVIEW:
                break
    return changes, gained, lost, total


def _gaps(rows, pairs):
    """Prioritize lost citations and recurring questions with an outside source."""
    lost = {now["answer_url"] for now, prev in pairs
            if _SITE in prev["hosts"] and _SITE not in now["hosts"]}
    results = []
    for row in rows:
        if _SITE in row["hosts"]:
            continue
        others = [u for u in row["cited_urls"] if _role(_host(u)) == "Other source"]
        if not others and not row["mentioned"] and row["answer_url"] not in lost:
            continue
        if row["answer_url"] in lost:
            reason, action = "Direct citation lost", "Compare the two public answers and recheck the cited page."
        elif row["mentioned"]:
            reason, action = "Mention without direct citation", "Check which claim needs a primary source."
        else:
            reason, action = "Other sources cited", "Review the cited evidence for an unanswered teaching need."
        results.append(dict(provider=row["provider"], prompt=row["prompt"], segment=row["segment"],
                            reason=reason, other_hosts=len({_host(url) for url in others}),
                            example_source=others[0] if others else None, wordpress=_BLOG in row["hosts"],
                            observed_at=row["observed_at"], answer_url=row["answer_url"], next_step=action))
    frequency = Counter(r["prompt"] for r in results)
    for row in results:
        row["providers_with_gap"] = frequency[row["prompt"]]
    results.sort(key=lambda r: (r["answer_url"] not in lost, r["segment"] == "branded",
                                -r["providers_with_gap"], r["reason"], r["prompt"], r["provider"]))
    actions, seen = [], set()
    for row in results:
        if row["prompt"] in seen:
            continue
        seen.add(row["prompt"])
        actions.append(dict(title=row["reason"], url=row["answer_url"],
                            detail=f'{row["provider"]} · {row["prompt"]} · {row["next_step"]}',
                            priority="high" if row["answer_url"] in lost else "medium"))
        if len(actions) == 12:
            break
    return results, actions


def snapshot(domain="getpurelabs.com") -> dict:
    """Summarize the last observed answer for each provider and exact prompt."""
    if not isinstance(domain, str) or domain.lower().removeprefix("www.") != _SITE:
        raise ValueError("AI share uses the getpurelabs.com answer ledger only.")
    items, ignored, _ = ai._rows()
    rows, pairs, ambiguous = _sample(items, len(items) + ignored >= ai._WINDOW)
    for row in rows + [prev for _, prev in pairs]:
        row["hosts"] = ai._hosts(row)
        row["segment"] = "branded" if ai._BRAND.search(row["prompt"]) else "unbranded"
    shares, pages, hosts, urls = _sources(rows)
    changes, gained, lost, count = _changes(pairs)
    matched, usable, delta = _matched(pairs)
    gaps, actions = _gaps(rows, pairs)
    coverage = [dict(prompt=r["prompt"], provider=r["provider"], segment=r["segment"],
                     direct=_SITE in r["hosts"], wordpress=_BLOG in r["hosts"], mentioned=r["mentioned"],
                     hosts=len(r["hosts"]), observed_at=r["observed_at"], answer_url=r["answer_url"])
                for r in rows]
    metrics = dict(**_stats(rows), gaps=len(gaps), matched_pairs=len(pairs), share_pairs=usable,
                   share_change_pp=delta, gained=gained, lost=lost, hosts=hosts, pages=urls,
                   changed_sources=count)
    summary = ("AI share unmeasured. Record reviewed public answers in AI citations."
               if not rows else "AI share unmeasured. No sources in the latest answers."
               if not metrics["with_sources"] else
               f'{metrics["balanced_share_pct"]}% of citation weight across {metrics["with_sources"]} '
               f'answers with sources. {metrics["direct"]} of {len(rows)} latest answers cite Pure directly.')
    notes = [
        "Share change uses the same provider and exact prompt with citations in both adjacent answers. "
        "Gains and losses count direct host changes across all matched pairs, including answers without sources.",
        "A source change describes two observed answers. It does not establish a changed backlink or a market trend. "
        "Check the observation times, locale and model settings before interpreting differences.",
        "Provider overlap compares latest answers to identical prompts on the same Toronto date. "
        "Host overlap averages shared hosts divided by all distinct hosts when both answers cite sources.",
        "Only an explicit brand mention counts. WordPress and subdomains stay separate. Other sources may be "
        "reference materials. Gap examples use one of the recorded URLs. Tables show up to 250 examples each.",
    ]
    if ignored or ambiguous:
        notes.append(f"Excluded {ignored} invalid observations and {ambiguous} latest answers with ambiguous "
                     "ordering or a reporting-window boundary. Check the original evidence.")
    return dict(summary=summary, metrics=metrics, opportunities=actions, citation_gaps=gaps[:_PREVIEW],
                host_share=shares, provider_share=_breakdown(rows, "provider"),
                segment_share=_breakdown(rows, "segment"), provider_overlap=_overlap(rows),
                prompt_coverage=coverage[:_PREVIEW],
                source_changes=changes, cited_pages=pages, matched_hosts=matched, notes=notes,
                method="Latest distinct observation per provider and exact prompt among the last 1,000 reviewed "
                       "public answers. Each answer with sources splits one vote equally across distinct hosts "
                       "after removing www. Citation rate uses all latest answers. No model calls or inferred answers.")
