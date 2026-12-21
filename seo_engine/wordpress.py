"""WordPress REST destinations. Only WordPress.com receives OAuth tokens."""

import re
from urllib.parse import urlsplit

from .indexnow import valid_host

PUBLIC_API = "https://public-api.wordpress.com"


def hosted(site):
    try:
        return (urlsplit(site).hostname or "").endswith(".wordpress.com")
    except ValueError:
        return False


def valid_base(value):
    try:
        parsed = urlsplit(value)
        if hosted(value) and (
            parsed.path not in ("", "/")
            or parsed.port not in (None, 443)
            or not valid_host(parsed.hostname)
            or parsed.hostname in ("www.wordpress.com", "public-api.wordpress.com")
        ):
            return False
        return (
            parsed.scheme == "https"
            and parsed.hostname
            and parsed.hostname != "wordpress.com"
            and parsed.username is None
            and parsed.port != 0
            and not re.search(r"[\s\\?#]", value)
            and not re.search(r"/(?:wp-admin|wp-json|wp-login\.php)(?:/|$)", parsed.path, re.I)
        )
    except ValueError:
        return False


def connection(site, setting):
    """Return REST root, basic authentication and extra headers, without fallback."""
    if not valid_base(site):
        raise ValueError("Save the HTTPS WordPress site URL in Settings.")
    if hosted(site):
        token = setting("WP_COM_TOKEN")
        if not token or not re.fullmatch(r"[\x21-\x7e]+", token):
            raise ValueError("Save your WordPress.com OAuth access token in Settings.")
        host = urlsplit(site).hostname
        return f"{PUBLIC_API}/wp/v2/sites/{host}", None, {"Authorization": "Bearer " + token}

    user, password = setting("WP_USER"), setting("WP_APP_PASSWORD")
    if not (user and password):
        raise ValueError("Save the WordPress username and application password in Settings.")
    return site.rstrip("/") + "/wp-json/wp/v2", (user, password), {}
