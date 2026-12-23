"""Reviewed v1 capability scope for the local Native Companion service.

No wildcard route forwarding. Extend only by reviewing endpoint inputs,
outputs, side effects and existing owner confirmation, then changing this
manifest with regression tests.
"""
import re

VERSION = 2

_READS = frozenset({
    "/openapi.json",
    "/api/audit",
    "/api/autopilot",
    "/api/seo/state",
    "/api/seo/indexing",
    "/api/seo/intel/ranks",
    "/api/ads",
    "/jobs",
    "/api/outreach",
    "/api/mobile/queue",
    "/api/antidetect/profiles",
    "/api/settings",
})
_WRITES = frozenset({
    "/api/intelligence/command",
    "/api/audit",
})
_AUDIT_READ = re.compile(r"/api/audit/[0-9]+(?:/(?:page|diff))?")
_AUDIT_STOP = re.compile(r"/api/audit/[0-9]+/stop")


def _permitted_v1(method, path):
    """Match a decoded canonical route; caller also checks its raw path."""
    if method == "GET":
        return path in _READS or bool(_AUDIT_READ.fullmatch(path))
    if method == "POST":
        return path in _WRITES or bool(_AUDIT_STOP.fullmatch(path))
    return False

# Exact reviewed companion/suite-manifest.cjs (PURE 31c5b498), 140 enabled operations.
# The model never selects arbitrary URLs, methods or credentials. Dynamic selectors
# are canonical ASCII resource IDs or explicit action enums validated by the app.
_V2_EXACT = frozenset({
    ("GET", "/api/ads"),
    ("GET", "/api/antidetect/logs"),
    ("GET", "/api/antidetect/profiles"),
    ("GET", "/api/audit"),
    ("GET", "/api/autopilot"),
    ("GET", "/api/autopilot/overview"),
    ("GET", "/api/campaigns"),
    ("GET", "/api/domains"),
    ("GET", "/api/domains/harvest"),
    ("GET", "/api/intelligence"),
    ("GET", "/api/mobile/devices"),
    ("GET", "/api/mobile/logs"),
    ("GET", "/api/mobile/queue"),
    ("GET", "/api/mobile/tiktok/main"),
    ("GET", "/api/outreach"),
    ("GET", "/api/outreach/diversity"),
    ("GET", "/api/seo/indexing"),
    ("GET", "/api/seo/intel/ranks"),
    ("GET", "/api/seo/logs"),
    ("GET", "/api/seo/research"),
    ("GET", "/api/seo/state"),
    ("GET", "/api/settings"),
    ("GET", "/api/video/files"),
    ("GET", "/api/workflows"),
    ("GET", "/jobs"),
    ("POST", "/api/ads/capture"),
    ("POST", "/api/ads/watch"),
    ("POST", "/api/audit"),
    ("POST", "/api/autopilot/run"),
    ("POST", "/api/autopilot/schedule"),
    ("POST", "/api/campaigns"),
    ("POST", "/api/domains"),
    ("POST", "/api/domains/bulk"),
    ("POST", "/api/domains/check"),
    ("POST", "/api/domains/harvest"),
    ("POST", "/api/intelligence/ai"),
    ("POST", "/api/intelligence/ai/bing"),
    ("POST", "/api/intelligence/ai/search-samples"),
    ("POST", "/api/intelligence/answers"),
    ("POST", "/api/intelligence/archive_index/import"),
    ("POST", "/api/intelligence/archive_index/lookup"),
    ("POST", "/api/intelligence/archive_index/search"),
    ("POST", "/api/intelligence/backlink_audit/browse"),
    ("POST", "/api/intelligence/backlink_audit/decision"),
    ("POST", "/api/intelligence/competitive"),
    ("POST", "/api/intelligence/console"),
    ("POST", "/api/intelligence/delivery"),
    ("POST", "/api/intelligence/delivery/generate"),
    ("POST", "/api/intelligence/domain"),
    ("POST", "/api/intelligence/experiments"),
    ("POST", "/api/intelligence/extraction"),
    ("POST", "/api/intelligence/inbox/configure"),
    ("POST", "/api/intelligence/inbox/read"),
    ("POST", "/api/intelligence/inspections/import"),
    ("POST", "/api/intelligence/lab/analyze"),
    ("POST", "/api/intelligence/links"),
    ("POST", "/api/intelligence/local_answers/configure"),
    ("POST", "/api/intelligence/local_answers/models"),
    ("POST", "/api/intelligence/local_answers/start"),
    ("POST", "/api/intelligence/logs"),
    ("POST", "/api/intelligence/magic"),
    ("POST", "/api/intelligence/maps"),
    ("POST", "/api/intelligence/model_panel/configure"),
    ("POST", "/api/intelligence/model_panel/list"),
    ("POST", "/api/intelligence/model_panel/start"),
    ("POST", "/api/intelligence/open_graph/cancel"),
    ("POST", "/api/intelligence/open_graph/discard"),
    ("POST", "/api/intelligence/open_graph/download"),
    ("POST", "/api/intelligence/open_graph/search"),
    ("POST", "/api/intelligence/open_graph/start"),
    ("POST", "/api/intelligence/open_graph/status"),
    ("POST", "/api/intelligence/paired_google"),
    ("POST", "/api/intelligence/perception"),
    ("POST", "/api/intelligence/perception/filter"),
    ("POST", "/api/intelligence/portfolio_watch/configure"),
    ("POST", "/api/intelligence/portfolio_watch/search"),
    ("POST", "/api/intelligence/positions/export"),
    ("POST", "/api/intelligence/prompts"),
    ("POST", "/api/intelligence/provider_index/import"),
    ("POST", "/api/intelligence/provider_index/quote"),
    ("POST", "/api/intelligence/provider_index/refresh"),
    ("POST", "/api/intelligence/provider_index/search"),
    ("POST", "/api/intelligence/public_rank/refresh"),
    ("POST", "/api/intelligence/pulse/capture"),
    ("POST", "/api/intelligence/pulse/configure"),
    ("POST", "/api/intelligence/rankings"),
    ("POST", "/api/intelligence/references/search"),
    ("POST", "/api/intelligence/register"),
    ("POST", "/api/intelligence/release/compare"),
    ("POST", "/api/intelligence/social"),
    ("POST", "/api/intelligence/sync"),
    ("POST", "/api/intelligence/tasks"),
    ("POST", "/api/intelligence/tasks/history"),
    ("POST", "/api/intelligence/traffic"),
    ("POST", "/api/intelligence/verification"),
    ("POST", "/api/intelligence/web_index"),
    ("POST", "/api/intelligence/writing"),
    ("POST", "/api/outreach/citations"),
    ("POST", "/api/outreach/harvest"),
    ("POST", "/api/seo/drafts"),
    ("POST", "/api/seo/indexing"),
    ("POST", "/api/seo/intel"),
    ("POST", "/api/seo/intel/optimizer"),
    ("POST", "/api/seo/research"),
    ("POST", "/api/video/batch-matrix"),
    ("POST", "/api/video/compose"),
    ("POST", "/api/video/ingest"),
    ("POST", "/jobs"),
    ("PUT", "/api/outreach/diversity"),
})
_V2_DYNAMIC = (
    ("DELETE", re.compile(r"/api/ads/watch/[0-9]+")),
    ("DELETE", re.compile(r"/api/mobile/queue/[A-Za-z0-9_-]{1,180}")),
    ("DELETE", re.compile(r"/api/seo/intel/ranks/[0-9]+")),
    ("GET", re.compile(r"/api/audit/[0-9]+")),
    ("GET", re.compile(r"/api/audit/[0-9]+/diff")),
    ("GET", re.compile(r"/api/audit/[0-9]+/page")),
    ("GET", re.compile(r"/api/audit/[0-9]+/rendering")),
    ("GET", re.compile(r"/api/mobile/devices/[A-Za-z0-9_.-]{1,180}/network")),
    ("GET", re.compile(r"/api/seo/drafts/[0-9]+")),
    ("GET", re.compile(r"/api/video/[A-Za-z0-9_-]{1,180}/karaoke")),
    ("POST", re.compile(r"/api/ads/[A-Za-z0-9_-]{1,180}/brief")),
    ("POST", re.compile(r"/api/ads/[A-Za-z0-9_-]{1,180}/remix")),
    ("POST", re.compile(r"/api/antidetect/profiles/[A-Za-z0-9_-]{1,180}/close")),
    ("POST", re.compile(r"/api/audit/[0-9]+/complete-sitemap")),
    ("POST", re.compile(r"/api/audit/[0-9]+/resume")),
    ("POST", re.compile(r"/api/audit/[0-9]+/retry-rendering")),
    ("POST", re.compile(r"/api/audit/[0-9]+/stop")),
    ("POST", re.compile(r"/api/campaigns/[0-9]+/(?:generate|publish|discover)")),
    ("POST", re.compile(r"/api/campaigns/[0-9]+/schedule")),
    ("POST", re.compile(r"/api/intelligence/market_answers/(?:configure|start|free|semrush)")),
    ("POST", re.compile(r"/api/outreach/prospects/[0-9]+/check")),
    ("POST", re.compile(r"/api/outreach/prospects/[0-9]+/draft")),
    ("POST", re.compile(r"/api/outreach/prospects/[0-9]+/sequence")),
    ("POST", re.compile(r"/api/outreach/prospects/[0-9]+/stop")),
    ("POST", re.compile(r"/api/seo/drafts/[0-9]+/publish/(?:medium|wordpress|wordpress_xmlrpc|ghost|webhook|blogger|telegraph)")),
    ("POST", re.compile(r"/api/seo/indexing/[0-9]+/(?:retry|cancel)")),
    ("POST", re.compile(r"/api/seo/notify/(?:indexnow|rss|xmlrpc)")),
    ("POST", re.compile(r"/api/settings/test/[A-Za-z0-9_-]{1,80}")),
    ("PUT", re.compile(r"/api/ads/[A-Za-z0-9_-]{1,180}")),
    ("PUT", re.compile(r"/api/outreach/prospects/[0-9]+")),
    ("PUT", re.compile(r"/api/seo/drafts/[0-9]+")),
)


def permitted(method, path, version=1):
    """Separate v1 and owner-granted v2 scopes; deny unknown versions and paths."""
    if version not in (1, 2):
        return False
    if _permitted_v1(method, path):
        return True
    return version == 2 and ((method, path) in _V2_EXACT or any(
        method == verb and expression.fullmatch(path) for verb, expression in _V2_DYNAMIC
    ))
