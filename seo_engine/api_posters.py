"""High-concurrency multi-engine link posters."""
from __future__ import annotations

import asyncio
import html
import json
import os
import re
import secrets
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

from .anchor_match import any_link_matches, soup_has_link
from .imap_verifier import ImapVerifier
from .proxy_pool import get_httpx_client, get_playwright_proxy, reset_pool, use_pool
from .ruo_content import generate_ruo_copy
from antidetect.session_helpers import step_delay

MAX_CONCURRENCY = int(os.getenv("MAX_CONCURRENCY", "150"))
_semaphore = asyncio.Semaphore(MAX_CONCURRENCY)


@dataclass
class PostResult:
    success: bool
    url: str | None = None
    engine_type: str = ""
    error: str = ""
    submitted: bool = False


def _base(target):
    return target if isinstance(target, str) else target.get("url", "")


def _kind(target):
    return "generic" if isinstance(target, str) else target.get("engine_type", "generic")


def _ok_url(response, fallback):
    try:
        data = response.json()
        for key in ("url", "link", "html_url"):
            if isinstance(data, dict) and data.get(key):
                return data[key]
        if isinstance(data, dict) and isinstance(data.get("gist"), dict):
            return data["gist"].get("html_url")
    except Exception:
        pass
    return str(response.url) if str(response.url) else fallback


class TelegraphPoster:
    async def post(self, target, target_url, anchor_text, content_html):
        async with get_httpx_client() as client:
            account = await client.post("https://api.telegra.ph/createAccount", data={
                "short_name": "Molecule Dept. Research", "author_name": "Laboratory Evidence Index"})
            account.raise_for_status()
            token = account.json().get("result", {}).get("access_token")
            if not token:
                return PostResult(False, engine_type="telegraph", error="No Telegraph token")
            paragraphs = content_html.split("\n\n")[:4]
            content = [{"tag": "p", "children": [p]} for p in paragraphs]
            content.append({"tag": "p", "children": [{"tag": "a", "attrs": {"href": target_url}, "children": [anchor_text]}]})
            response = await client.post("https://api.telegra.ph/createPage", data={
                "access_token": token, "title": "RUO analytical evidence review",
                "author_name": "Laboratory Evidence Index", "content": json.dumps(content),
                "return_content": "false"})
            url = response.json().get("result", {}).get("url") if response.is_success else None
            return PostResult(bool(url), url, "telegraph", "" if url else response.text[:300])


class GitHubPoster:
    async def post(self, target, target_url, anchor_text, content_html):
        token = os.getenv("GITHUB_TOKEN")
        if not token:
            return PostResult(False, engine_type="github", error="GITHUB_TOKEN is not configured")
        body = content_html + f"\n\n[{anchor_text}]({target_url})\n"
        async with get_httpx_client() as client:
            response = await client.post("https://api.github.com/gists", headers={
                "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
                json={"description": "RUO analytical evidence review", "public": True,
                      "files": {"ruo-evidence-review.md": {"content": body}}})
            url = response.json().get("html_url") if response.is_success else None
            return PostResult(bool(url), url, "github", "" if url else response.text[:300])


_SITEKEY_PATTERNS = (
    re.compile(r'data-sitekey=["\']([^"\']+)', re.I),
    re.compile(r'[?&]k=([A-Za-z0-9_\-]{20,})'),
    re.compile(r'render=([A-Za-z0-9_\-]{20,})'),
    re.compile(r'sitekey\s*:\s*["\']([^"\']+)', re.I),
)
_CAPTCHA_KINDS = (
    ("turnstile", re.compile(r"cf-turnstile|challenges\.cloudflare\.com/turnstile", re.I)),
    ("hcaptcha", re.compile(r"h-captcha|hcaptcha\.com", re.I)),
    ("recaptcha_v2", re.compile(r"g-recaptcha|recaptcha/api|google\.com/recaptcha", re.I)),
)


def _captcha_kind(markup: str) -> str | None:
    for kind, pattern in _CAPTCHA_KINDS:
        if pattern.search(markup):
            return kind
    return None


def _captcha_sitekey(markup: str) -> str | None:
    for pattern in _SITEKEY_PATTERNS:
        found = pattern.search(markup)
        if found:
            return found.group(1)
    return None


async def _captcha_fields(page_url: str, soup) -> dict:
    """Detect recaptcha/hcaptcha/turnstile on the page and solve via CapSolver/2Captcha."""
    if not (os.getenv("CAPSOLVER_API_KEY") or os.getenv("CAPTCHA_API_KEY") or os.getenv("TWOCAPTCHA_API_KEY")):
        return {}
    markup = str(soup)
    kind = _captcha_kind(markup)
    if not kind:
        return {}
    sitekey = _captcha_sitekey(markup)
    if not sitekey:
        return {}
    try:
        from antidetect.captcha_adapter import resolve_captcha
        res = await resolve_captcha(kind, page_url, sitekey)
    except Exception:
        return {}
    if res.get("status") == "success" and res.get("captcha_text"):
        field = {"recaptcha_v2": "g-recaptcha-response", "hcaptcha": "h-captcha-response", "turnstile": "cf-turnstile-response"}[kind]
        return {field: res["captcha_text"]}
    return {}


async def _page_has_anchor(client, page_url: str, target_url: str) -> bool:
    """Return true only when the original page publicly contains the target link."""
    from bs4 import BeautifulSoup
    try:
        response = await client.get(page_url)
        if response.status_code != 200:
            return False
        return soup_has_link(BeautifulSoup(response.text, "html.parser"), str(response.url), target_url)
    except Exception:
        pass
    return False


class WordPressPoster:
    async def post(self, target, target_url, anchor_text, content_html):
        base = _base(target)
        link = f'<a href="{html.escape(target_url, quote=True)}">{html.escape(anchor_text)}</a>'
        async with get_httpx_client() as client:
            root = base.split("/wp-json")[0].split("/xmlrpc.php")[0].rstrip("/")
            username = target.get("username", os.getenv("WP_USERNAME", "")) if isinstance(target, dict) else os.getenv("WP_USERNAME", "")
            password = target.get("password", os.getenv("WP_APP_PASSWORD", "")) if isinstance(target, dict) else os.getenv("WP_APP_PASSWORD", "")
            if username and password:
                response = await client.post(root + "/wp-json/wp/v2/posts", auth=(username, password), json={
                    "title": "RUO analytical evidence review", "content": content_html + "\n" + link,
                    "status": "publish"})
                if response.is_success:
                    return PostResult(True, _ok_url(response, base), "wordpress")
            from bs4 import BeautifulSoup
            page_resp = await client.get(base)
            soup = BeautifulSoup(page_resp.text, "html.parser")
            form = next((f for f in soup.find_all("form") if f.find("textarea", {"name": "comment"})), None)
            post_url = urljoin(base, form["action"]) if (form and form.get("action")) else (root + "/wp-comments-post.php")
            payload = {
                "comment": content_html + "\n" + link, "author": "Laboratory Evidence Index",
                "email": "research@lab-index.org", "url": target_url,
                "author_url": target_url, "submit": "Post Comment"
            }
            if form:
                for inp in form.find_all("input", {"type": "hidden"}):
                    if inp.get("name"):
                        payload[inp["name"]] = inp.get("value", "")
            payload.update(await _captcha_fields(base, soup))
            response = await client.post(post_url, data=payload)
            if response.status_code >= 400:
                return PostResult(False, engine_type="wordpress", error=response.text[:300])
            if await _page_has_anchor(client, base, target_url):
                return PostResult(True, base, "wordpress")
            return PostResult(False, base, "wordpress", "Comment not visible on original page", True)


class MediaWikiPoster:
    async def post(self, target, target_url, anchor_text, content_html):
        base = _base(target)
        api = base if "api.php" in base else urljoin(base.rstrip("/") + "/", "api.php")
        async with get_httpx_client() as client:
            username = target.get("username", os.getenv("MW_USERNAME", "")) if isinstance(target, dict) else os.getenv("MW_USERNAME", "")
            password = target.get("password", os.getenv("MW_PASSWORD", "")) if isinstance(target, dict) else os.getenv("MW_PASSWORD", "")
            if not username or not password:
                verifier = ImapVerifier()
                try:
                    alias = verifier.new_alias()
                    username = "PureResearch" + secrets.token_hex(4)
                    password = secrets.token_hex(12)
                    create_token_response = await client.get(api, params={
                        "action": "query", "meta": "tokens", "type": "createaccount", "format": "json"})
                    create_token = create_token_response.json().get("query", {}).get("tokens", {}).get("createaccounttoken")
                    created = await client.post(api, data={
                        "action": "createaccount", "username": username, "password": password,
                        "retype": password, "email": alias, "createtoken": create_token,
                        "reason": "Laboratory evidence contributions", "format": "json"})
                    create_result = created.json().get("createaccount", {})
                    if create_result.get("status") not in ("PASS", "NEEDED"):
                        return PostResult(False, engine_type="mediawiki", error=created.text[:300])
                    verified_url = await verifier.wait_and_verify(alias, timeout=90)
                    if verified_url:
                        await client.get(verified_url)
                except Exception as exc:
                    return PostResult(False, engine_type="mediawiki", error=f"Registration failed: {exc}")
            token_response = await client.get(api, params={"action": "query", "meta": "tokens", "type": "login", "format": "json"})
            login_token = token_response.json().get("query", {}).get("tokens", {}).get("logintoken")
            if login_token:
                await client.post(api, data={"action": "login", "lgname": username, "lgpassword": password,
                    "lgtoken": login_token, "format": "json"})
            token_response = await client.get(api, params={"action": "query", "meta": "tokens", "format": "json"})
            csrf = token_response.json().get("query", {}).get("tokens", {}).get("csrftoken")
            if not csrf:
                return PostResult(False, engine_type="mediawiki", error="No MediaWiki edit token")
            title = "RUO analytical evidence review " + secrets.token_hex(4)
            response = await client.post(api, data={"action": "edit", "title": title,
                "text": content_html + f"\n[{target_url} {anchor_text}]", "summary": "Analytical evidence",
                "token": csrf, "format": "json"})
            result = response.json().get("edit", {}) if response.is_success else {}
            if result.get("result") == "Success":
                page = result.get("title", title)
                host = urlsplit(base)
                url = f"{host.scheme}://{host.netloc}/wiki/{page.replace(' ', '_')}"
                return PostResult(True, url, "mediawiki")
            return PostResult(False, engine_type="mediawiki", error=response.text[:300])


class GenericFormPoster:
    async def post(self, target, target_url, anchor_text, content_html):
        from bs4 import BeautifulSoup
        base = _base(target)
        link = f'<a href="{html.escape(target_url, quote=True)}">{html.escape(anchor_text)}</a>'
        message = content_html + "\n" + link
        async with get_httpx_client() as client:
            page = await client.get(base)
            soup = BeautifulSoup(page.text, "html.parser")
            forms = [f for f in soup.find_all("form") if f.find("textarea")]
            if not forms:
                return PostResult(False, engine_type="form", error="No postable form with textarea on page")
            form = forms[0]
            action = urljoin(base, form.get("action") or "") or base
            data = {}
            for inp in form.find_all("input"):
                name = inp.get("name")
                if not name:
                    continue
                itype = (inp.get("type") or "text").lower()
                if itype in ("submit", "button", "image"):
                    continue
                if itype in ("checkbox", "radio"):
                    if inp.has_attr("checked"):
                        data[name] = inp.get("value", "on")
                    continue
                tname = name.lower()
                if itype == "email" or "mail" in tname:
                    data[name] = "research@lab-index.org"
                elif itype == "url" or any(x in tname for x in ("url", "site", "website", "homepage")):
                    data[name] = target_url
                elif itype == "password":
                    data[name] = ""
                else:
                    data[name] = inp.get("value") or "Laboratory Evidence Index"
            for ta in form.find_all("textarea"):
                data[ta.get("name") or "comment"] = message
            data.update(await _captcha_fields(base, soup))
            response = await client.post(action, data=data)
            if response.status_code >= 400:
                return PostResult(False, engine_type="form", error=response.text[:300])
            if await _page_has_anchor(client, base, target_url):
                return PostResult(True, base, "form")
            return PostResult(False, base, "form", "Form submission not visible on original page", True)


class PlaywrightWeb2Poster(GenericFormPoster):
    async def post(self, target, target_url, anchor_text, content_html):
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            return await super().post(target, target_url, anchor_text, content_html)
        proxy = get_playwright_proxy("tier1_isp")
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True, proxy=proxy)
                page = await browser.new_page()
                await page.goto(_base(target), wait_until="domcontentloaded", timeout=30000)
                await step_delay(2, 2)
                if await _page_shows_link(page, target_url):
                    await browser.close()
                    return PostResult(True, page.url, "playwright")
                submitted = False
                if await page.locator("textarea").count():
                    await page.locator("textarea").first.fill(f"{content_html}\n{anchor_text}: {target_url}")
                    submitted = True
                for sel, val in [
                    ("input[name*=author i], input[name*=name i]", "Laboratory Evidence Index"),
                    ("input[type=email], input[name*=mail i]", "research@lab-index.org"),
                    ("input[type=url], input[name*=url i], input[name*=web i]", target_url),
                ]:
                    loc = page.locator(sel).first
                    if await loc.count():
                        await loc.fill(val)
                submit = page.locator("button[type=submit], input[type=submit], button:has-text('Submit')").first
                if await submit.count() and submitted:
                    await submit.click()
                    await page.wait_for_load_state("domcontentloaded")
                else:
                    await browser.close()
                    return PostResult(False, engine_type="playwright", error="No submit control on postable form")
                if await _page_shows_link(page, target_url):
                    url = page.url
                    await browser.close()
                    return PostResult(True, url, "playwright")
                await browser.close()
                return PostResult(False, page.url, "playwright", "Submission not visible on original page", True)
        except Exception:
            return await super().post(target, target_url, anchor_text, content_html)


async def _page_shows_link(page, target_url: str) -> bool:
    try:
        hrefs = await page.eval_on_selector_all("a[href]", "els => els.map(e => e.getAttribute('href'))")
    except Exception:
        return False
    return any_link_matches(hrefs, page.url, target_url)


def _markdown_body(anchor_text: str, target_url: str, content_html: str) -> str:
    text = re.sub(r"<[^>]+>", " ", content_html or "").strip()
    text = re.sub(r"\s+", " ", text)
    return f"{text}\n\n[{anchor_text}]({target_url})\n"


class WriteAsPoster:
    async def post(self, target, target_url, anchor_text, content_html):
        body = _markdown_body(anchor_text, target_url, content_html)
        async with get_httpx_client() as client:
            response = await client.post("https://write.as/api/posts", json={"body": body})
            if response.status_code >= 300:
                return PostResult(False, engine_type="writeas",
                                  error=f"write.as status {response.status_code}")
            data = response.json().get("data", {}) or {}
            slug = data.get("slug")
            if not slug or slug == "contentisblocked":
                return PostResult(False, engine_type="writeas", error="write.as returned no slug")
            return PostResult(True, f"https://write.as/{slug}", "writeas")


class RentryPoster:
    async def post(self, target, target_url, anchor_text, content_html):
        body = _markdown_body(anchor_text, target_url, content_html)
        async with get_httpx_client() as client:
            page = await client.get("https://rentry.co/")
            match = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page.text or "")
            if not match:
                return PostResult(False, engine_type="rentry", error="rentry csrf token not found")
            code = re.sub(r"[^a-z0-9]", "", secrets.token_urlsafe(8).lower())[:8]
            response = await client.post(
                "https://rentry.co/api/new",
                data={"csrfmiddlewaretoken": match.group(1), "url": code,
                      "edit_code": secrets.token_urlsafe(16), "text": body},
                headers={"Referer": "https://rentry.co/"})
            if response.status_code >= 300:
                return PostResult(False, engine_type="rentry",
                                  error=f"rentry status {response.status_code}")
            data = response.json() or {}
            if str(data.get("status", "200")) != "200":
                return PostResult(False, engine_type="rentry", error=str(data)[:200])
            url = data.get("url")
            if not url:
                return PostResult(False, engine_type="rentry", error=str(data)[:200])
            return PostResult(True, url, "rentry")


POSTERS = {
    "telegraph": TelegraphPoster(), "github": GitHubPoster(), "wordpress": WordPressPoster(),
    "mediawiki": MediaWikiPoster(), "playwright": PlaywrightWeb2Poster(),
    "form": GenericFormPoster(), "forum": GenericFormPoster(), "generic": GenericFormPoster(),
    "writeas": WriteAsPoster(), "rentry": RentryPoster(),
}


async def post_link(target, target_url: str, anchor_text: str, content_html: str | None = None,
                    pool: str | None = None):
    kind = _kind(target)
    if kind not in POSTERS:
        return PostResult(False, engine_type=kind, error=f"Unsupported engine: {kind}")
    content_html = content_html or generate_ruo_copy(target_url, anchor_text)
    token = use_pool(pool) if pool else None
    try:
        async with _semaphore:
            return await POSTERS[kind].post(target, target_url, anchor_text, content_html)
    except Exception as exc:
        return PostResult(False, engine_type=kind, error=str(exc)[:300])
    finally:
        if token is not None:
            reset_pool(token)
