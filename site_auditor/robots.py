"""Public crawl policy for PureLabsAudit, including wildcards and most-specific rules."""

from fnmatch import fnmatchcase
from urllib.parse import unquote, urlsplit

AGENT = "PureLabsAudit"


class Robots:
    def __init__(self, body):
        self.maps = []
        groups = {}
        delays = {}
        names = []
        started = False
        for line in body.splitlines():
            raw, _, value = line.split("#", 1)[0].partition(":")
            key = raw.strip().lower()
            value = value.strip()
            if key == "sitemap" and value:
                self.maps.append(value)
            elif key == "user-agent":
                if started:
                    names = []
                    started = False
                names.append(value.lower())
                groups.setdefault(value.lower(), [])
            elif key == "crawl-delay" and names:
                try:
                    seconds = float(value)
                except ValueError:
                    continue
                if seconds > 0:
                    started = True
                    for name in names:
                        delays[name] = max(delays.get(name, 0), seconds)
            elif key in ("allow", "disallow"):
                started = True
                if not value:
                    continue
                # Only * and the trailing $ have special meaning in robots.txt.
                pattern = (
                    value.removesuffix("$") if value.endswith("$") else value + "*"
                )
                pattern = unquote(pattern).replace("[", "[[]").replace("?", "[?]")
                for name in names:
                    groups[name].append(
                        (len(value.rstrip("$")), key == "allow", pattern)
                    )
        self.delay = delays.get(AGENT.lower(), delays.get("*", 0))
        self.rules = groups.get(AGENT.lower(), groups.get("*", []))

    def allows(self, url):
        parts = urlsplit(url)
        path = unquote(parts.path + ("?" + parts.query if parts.query else ""))
        best = max(
            (
                (n, allow)
                for n, allow, pattern in self.rules
                if fnmatchcase(path, pattern)
            ),
            default=(0, True),
        )
        return best[1]
