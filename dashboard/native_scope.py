"""Reviewed v1 capability scope for the local Native Companion service.

No wildcard route forwarding. Extend only by reviewing endpoint inputs,
outputs, side effects and existing owner confirmation, then changing this
manifest with regression tests.
"""
import re

VERSION = 1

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


def permitted(method, path):
    """Match a decoded canonical route; caller also checks its raw path."""
    if method == "GET":
        return path in _READS or bool(_AUDIT_READ.fullmatch(path))
    if method == "POST":
        return path in _WRITES or bool(_AUDIT_STOP.fullmatch(path))
    return False
