import asyncio
import base64
import hmac
import html
import imaplib
import json
import random
import re
import ssl
import time
from email import policy
from email.parser import BytesParser
from email.utils import getaddresses
from urllib.parse import urlsplit
from xmlrpc.client import dumps

import httpx
from bs4 import BeautifulSoup, NavigableString
from defusedxml import ElementTree
from markdown_it import MarkdownIt

from antidetect import profile_manager
from antidetect.session_helpers import navigate, step_delay

from . import store, wordpress

MARKDOWN = MarkdownIt("commonmark", {"html": False}).enable("table")
REQUIRED = {
    "wordpress": ["WP_SITE", "WP_USER", "WP_APP_PASSWORD"],
    "wordpress_xmlrpc": ["WP_SITE", "WP_USER", "WP_APP_PASSWORD"],
    "ghost": ["GHOST_URL", "GHOST_ADMIN_KEY"],
    "webhook": ["WEBHOOK_URL"],
    "blogger": ["BLOGGER_ID", "BLOGGER_TOKEN"],
    "telegraph": ["TELEGRAPH_TOKEN"],
    "medium": [],
    "indexnow": ["INDEXNOW_KEY"],
    "rss": ["RSS_FEED"],
}
lock = asyncio.Lock()


def requirements():
    if wordpress.hosted(store.setting("WP_SITE")):
        return {**REQUIRED, "wordpress": ["WP_SITE", "WP_COM_TOKEN"]}
    return REQUIRED


def required(name):
    value = store.setting(name)
    if not value:
        raise ValueError(
            "Configure "
            + store.ALIASES.get(name.upper(), name.upper())
            + " in Settings"
        )
    return value


def export(draft, kind):
    title, meta, body = draft["title"], draft["meta"], draft["body"]
    if kind == "md":
        return f"---\ndescription: {json.dumps(meta, ensure_ascii=False)}\n---\n\n# {title}\n\n{body}\n"
    return (
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>'
        + html.escape(title)
        + '</title><meta name="description" content="'
        + html.escape(meta)
        + '"><article><h1>'
        + html.escape(title)
        + "</h1>"
        + MARKDOWN.render(body)
        + "</article></html>"
    )


def nodes(tag):
    output = []
    for child in tag.children:
        if isinstance(child, NavigableString):
            if str(child).strip() or child.parent.name != "[document]":
                output.append(str(child))
            continue
        name = {"h1": "h3", "h2": "h3", "h5": "h4", "h6": "h4"}.get(
            child.name, child.name
        )
        if name not in "p a strong em ol ul li h3 h4 br pre code blockquote hr".split():
            output.extend(nodes(child))
            continue
        obj = dict(tag=name, children=nodes(child))
        if name == "a":
            obj["attrs"] = {"href": child.get("href", "")}
        output.append(obj)
    return output


def ghost_token():
    identifier, _, secret = required("GHOST_ADMIN_KEY").partition(":")
    if not identifier or not re.fullmatch(r"[a-fA-F0-9]{64}", secret):
        raise ValueError("Check GHOST_ADMIN_KEY format.")

    def encode(raw):
        return base64.urlsafe_b64encode(raw).rstrip(b"=")

    now = int(time.time())
    header = {"alg": "HS256", "kid": identifier, "typ": "JWT"}
    claims = {"iat": now, "exp": now + 240, "aud": "/admin/"}
    payload = b".".join(encode(json.dumps(part).encode()) for part in (header, claims))
    signature = hmac.digest(bytes.fromhex(secret), payload, "sha256")
    return (payload + b"." + encode(signature)).decode("ascii")


def endpoint(name):
    value = required(name)
    parsed = urlsplit(value)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.fragment
    ):
        raise ValueError(f"Configure a secure HTTPS endpoint in {name}")
    return value


def inject_anchor(draft, anchor, target):
    if not anchor and not target:
        return draft
    parsed = urlsplit(target)
    if (
        not anchor.strip()
        or parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or re.search(r"[\s<>\\]", target)
    ):
        raise ValueError("Supply both an anchor and a public HTTPS destination")
    label = re.sub(r"([\\`*_{}\[\]<>])", r"\\\1", anchor.strip())
    link = f"[{label}](<{target}>)"
    body = draft["body"]
    if "{{anchor}}" in body:
        body = body.replace("{{anchor}}", link)
    else:
        body += "\n\n" + link
    return {**draft, "body": body}


async def api_publish(platform, draft):
    title = draft["title"]
    body = MARKDOWN.render(draft["body"])
    async with httpx.AsyncClient(timeout=40, trust_env=False) as client:
        headers = {
            "User-Agent": random.choice(
                ["PureLabsPublisher/1.0", "PureLabsPublisher/1.1"]
            )
        }
        if platform == "ghost":
            headers["Authorization"] = "Ghost " + ghost_token()
            response = await client.post(
                endpoint("GHOST_URL").rstrip("/") + "/ghost/api/admin/posts/",
                headers=headers,
                params={"source": "html"},
                json={"posts": [{"title": title, "html": body, "status": "published"}]},
            )
            return response.raise_for_status().json()["posts"][0]["url"]
        if platform == "webhook":
            token = store.setting("WEBHOOK_TOKEN")
            if token:
                headers["Authorization"] = "Bearer " + token
            response = await client.post(
                endpoint("WEBHOOK_URL"),
                headers=headers,
                json={
                    "title": title,
                    "html": body,
                    "markdown": draft["body"],
                    "status": "published",
                },
            )
            result = response.raise_for_status().json()
            return result.get("url") or result["link"]
        if platform == "wordpress_xmlrpc":
            site = endpoint("WP_SITE").rstrip("/")
            payload = dumps(
                (
                    1,
                    required("WP_USER"),
                    required("WP_APP_PASSWORD"),
                    {
                        "post_title": title,
                        "post_content": body,
                        "post_status": "publish",
                    },
                ),
                methodname="wp.newPost",
            )
            response = await client.post(
                site + "/xmlrpc.php",
                content=payload.encode(),
                headers={**headers, "Content-Type": "text/xml"},
            )
            tree = ElementTree.fromstring(response.raise_for_status().content)
            item = tree.find("params/param/value")
            post_id = "".join(item.itertext()).strip() if item is not None else ""
            if not post_id.isdigit():
                raise ValueError("WordPress did not return a post ID")
            return site + "/?p=" + post_id
        if platform == "wordpress":
            site = endpoint("WP_SITE")
            root, auth, extra = wordpress.connection(site, store.setting)
            if store.setting("WP_SITE") != site:
                raise ValueError("WordPress site changed. Review settings before publishing.")
            r = await client.post(
                root + "/posts",
                headers={**headers, **extra},
                auth=auth,
                follow_redirects=False,
                json=dict(
                    title=title, content=body, excerpt=draft["meta"], status="publish"
                ),
            )
            return r.raise_for_status().json()["link"]
        if platform == "blogger":
            r = await client.post(
                "https://www.googleapis.com/blogger/v3/blogs/"
                + required("BLOGGER_ID")
                + "/posts",
                headers={"Authorization": "Bearer " + required("BLOGGER_TOKEN")},
                json=dict(title=title, content=body),
                params={"isDraft": "false"},
            )
            return r.raise_for_status().json()["url"]
        if platform != "telegraph":
            raise ValueError("Unsupported platform")
        r = await client.post(
            "https://api.telegra.ph/createPage",
            headers=headers,
            data=dict(
                title=title,
                access_token=required("TELEGRAPH_TOKEN"),
                content=json.dumps(
                    nodes(BeautifulSoup(body, "html.parser")), ensure_ascii=False
                ),
            ),
        )
        obj = r.raise_for_status().json()
        if not obj.get("ok"):
            raise ValueError("Telegraph rejected this draft")
        return obj["result"]["url"]


async def medium(draft, profile):
    try:
        from playwright.async_api import expect
    except ImportError as exc:
        raise ValueError("Install Playwright for Medium publishing") from exc

    manager = profile_manager.manager
    if manager.get(profile)["network"] == "phone":
        raise ValueError("Use a desktop profile behind Proton VPN to publish")
    ctx = manager.active.get(profile) or await manager.launch(
        profile, profile_manager.Launch()
    )
    page = await ctx.new_page()
    await step_delay(3, 6)
    await navigate(
        page,
        "https://medium.com/new-story",
        lambda msg: store.log("Medium", msg),
        vpn_confirmed=True,
    )
    if urlsplit(page.url).hostname != "medium.com":
        raise ValueError("Sign in to Medium with this profile first")
    editor = page.locator('[contenteditable="true"]').first
    await editor.wait_for(timeout=12000)
    await editor.click()
    await page.keyboard.insert_text(draft["title"])
    await page.keyboard.press("Enter")
    body = MARKDOWN.render(draft["body"])
    await page.evaluate(
        """html=>{
        const data=new DataTransfer();
        data.setData('text/html',html);
        document.activeElement.dispatchEvent(new ClipboardEvent('paste',
          {clipboardData:data,bubbles:true,cancelable:true}));
    }""",
        body,
    )
    text = BeautifulSoup(body, "html.parser").get_text(" ", strip=True)
    await expect(page.locator("body")).to_contain_text(text[:50])
    await expect(
        page.locator('a[href^="https://getpurelabs.com"]').first
    ).to_be_attached()
    await step_delay(3, 6)
    await page.get_by_role("button", name="Publish", exact=True).first.click(
        timeout=8000
    )
    await step_delay(3, 6)
    await page.get_by_role("button", name="Publish now", exact=True).click(timeout=8000)
    await page.wait_for_url(
        re.compile(
            r"https://(?:[\w-]+\.)?medium\.com/(?!p/|new-story).+-[a-f0-9]{10,}"
        ),
        timeout=20000,
    )
    return page.url.split("?")[0]


async def publish(key, platform, profile, anchor="", target=""):
    async with lock:
        draft = inject_anchor(store.draft(key), anchor, target)
        if store.query(
            "SELECT 1 FROM publications WHERE draft=? AND platform=?", key, platform
        ):
            raise ValueError("Already published to this platform")
        if platform == "medium":
            if not profile:
                raise ValueError("Select a signed-in browser profile")
            url = await medium(draft, profile)
        else:
            url = await api_publish(platform, draft)
        if (
            urlsplit(url).scheme not in ("http", "https")
            or not urlsplit(url).hostname
            or urlsplit(url).username is not None
        ):
            raise ValueError(
                "No public URL returned. Check the platform before retrying."
            )
        store.query("INSERT INTO publications VALUES(?,?,?)", key, platform, url)
        store.log("Published", f"#{key} · {platform} · {urlsplit(url).hostname}")
        return {"url": url}


async def notify(kind, url):
    host = store.setting("SITE_HOST", "getpurelabs.com")
    target = {"indexnow": url, "xmlrpc": f"https://{host}/"}.get(kind)
    if kind == "rss":
        target = required("RSS_FEED")
    parsed = urlsplit(target)
    if (
        parsed.scheme != "https"
        or parsed.hostname != host
        or parsed.username is not None
        or parsed.fragment
        or parsed.port not in (443, None)
    ):
        raise ValueError(f"Use a published HTTPS URL on {host} without a fragment")
    if kind == "indexnow":
        key = required("INDEXNOW_KEY")
        if not re.fullmatch("[a-zA-Z0-9-]{8,128}", key):
            raise ValueError("Invalid IndexNow key format")
        endpoints = ["https://api.indexnow.org/indexnow"]
        payload = {"json": dict(host=host, key=key, urlList=[target])}
    elif kind == "rss":
        endpoints = store.setting("RSS_HUBS") or [
            store.setting("RSS_HUB", "https://pubsubhubbub.appspot.com/")
        ]
        payload = {"data": {"hub.mode": "publish", "hub.url": target}}
    else:
        endpoints = required("XMLRPC_ENDPOINTS")
        payload = {
            "content": dumps(
                ("PureLabs", target), methodname="weblogUpdates.ping"
            ).encode(),
            "headers": {"Content-Type": "text/xml"},
        }
    if not isinstance(endpoints, list) or not 1 <= len(endpoints) <= 10:
        raise ValueError("Configure a list of 1–10 HTTPS endpoints")
    for endpoint in endpoints:
        dest = urlsplit(endpoint)
        if dest.scheme != "https" or not dest.hostname or dest.username is not None:
            raise ValueError("Invalid HTTPS ping endpoint")
    results = []
    async with httpx.AsyncClient(timeout=25, trust_env=False) as client:
        for endpoint in dict.fromkeys(endpoints):
            if results:
                await asyncio.sleep(random.uniform(3, 7))
            result = dict(host=urlsplit(endpoint).hostname, status=None, ok=False)
            try:
                response = await client.post(endpoint, **payload)
                result["status"] = response.status_code
                response.raise_for_status()
                if kind == "xmlrpc":
                    tree = ElementTree.fromstring(response.content)
                    if (
                        tree.tag != "methodResponse"
                        or tree.find("params/param") is None
                        or tree.find("fault") is not None
                    ):
                        raise ValueError("XML-RPC response rejected")
                    for member in tree.findall(".//member"):
                        if member.findtext("name") == "flerror" and "".join(
                            member.find("value").itertext()
                        ).strip().lower() in ("1", "true"):
                            raise ValueError("XML-RPC ping rejected")
                result["ok"] = True
            except (
                httpx.HTTPError,
                ValueError,
                ElementTree.ParseError,
                AttributeError,
            ) as exc:
                result["error"] = type(exc).__name__
            results.append(result)
            store.log(
                kind,
                f"{result['host']} · HTTP {result['status'] or 'unreachable'} · {result.get('error', 'submitted')}",
            )
    if not any(r["ok"] for r in results):
        raise ValueError(
            "Submission failed · "
            + ", ".join(f"{r['host']} {r['status'] or r['error']}" for r in results)
        )
    return {"status": next(r["status"] for r in results if r["ok"]), "results": results}


def confirmation_links(raw, recipient, target_domain):
    message = BytesParser(policy=policy.default).parsebytes(raw)
    headers = [
        str(v)
        for h in ("To", "Delivered-To", "X-Original-To")
        for v in message.get_all(h, [])
    ]
    if recipient.casefold() not in {
        addr.casefold() for _, addr in getaddresses(headers)
    }:
        return []
    found = []
    for part in message.walk():
        if (
            part.get_content_type() not in ("text/plain", "text/html")
            or part.get_content_disposition() == "attachment"
        ):
            continue
        try:
            body = part.get_content()
        except (LookupError, UnicodeError):
            continue
        if part.get_content_type() == "text/html":
            pairs = [
                (tag["href"], tag.get_text(" ", strip=True))
                for tag in BeautifulSoup(body, "html.parser").select("a[href]")
            ]
        else:
            pairs = [
                (url.rstrip(".,)"), "")
                for url in re.findall(r'https://[^\s<>"\']+', body)
            ]
        for url, label in pairs:
            try:
                parsed = urlsplit(url)
                if (
                    parsed.scheme == "https"
                    and parsed.hostname == target_domain.lower()
                    and parsed.username is None
                    and parsed.port in (None, 443)
                    and not re.search(r"[\s\\]", url)
                    and not re.search(
                        "reset|unsubscribe|deactivat|password",
                        parsed.path + " " + label,
                        re.I,
                    )
                    and re.search(
                        "confirm|verif|activat",
                        parsed.path + " " + parsed.query + " " + label,
                        re.I,
                    )
                ):
                    found.append(url)
            except ValueError:
                continue
    return list(dict.fromkeys(found))


def poll_mail(recipient):
    host, user, password, domain = [
        required(name)
        for name in ("imap_host", "imap_user", "imap_password", "target_domain")
    ]
    with imaplib.IMAP4_SSL(
        host, ssl_context=ssl.create_default_context(), timeout=15
    ) as box:
        box.login(user, password)
        if box.select("INBOX", readonly=True)[0] != "OK":
            raise ValueError("Cannot open inbox")
        status, data = box.uid("search", None, "UNSEEN", "SMALLER", "1000000")
        if status != "OK":
            raise ValueError("Inbox search failed")
        for uid in reversed(data[0].split()[-30:]):
            status, items = box.uid("fetch", uid, "(BODY.PEEK[])")
            if status == "OK":
                for item in items:
                    if isinstance(item, tuple):
                        links = confirmation_links(item[1], recipient, domain)
                        if links:
                            return links
    return []


async def poll_confirmation(recipient, attempts):
    for i in range(attempts):
        if i:
            await asyncio.sleep(random.uniform(3, 7))
        links = await asyncio.to_thread(poll_mail, recipient)
        if links:
            return links
    return []


async def verify_confirmation(recipient, attempts):
    from . import keyword_research

    links = await poll_confirmation(recipient, attempts)
    if len(links) != 1:
        return "Review inbox" if links else "No confirmation found"
    link = links[0]
    if await keyword_research.public_host(link) != required("target_domain").lower():
        raise ValueError("Confirmation host mismatch")
    async with httpx.AsyncClient(
        timeout=15, trust_env=False, follow_redirects=False
    ) as client:
        await keyword_research.fetch(client, link, (3, 7))
    return "Confirmation request accepted"
