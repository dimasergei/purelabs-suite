import asyncio
import random
from xmlrpc.client import dumps
from defusedxml import ElementTree
import html
import json
import re
from urllib.parse import urlsplit

import httpx
from bs4 import BeautifulSoup, NavigableString
from markdown_it import MarkdownIt
from playwright.async_api import expect
from antidetect import profile_manager
from antidetect.session_helpers import navigate, step_delay
from . import store

MARKDOWN = MarkdownIt("commonmark",{"html":False}).enable("table")
REQUIRED = {"wordpress":["WP_SITE","WP_USER","WP_APP_PASSWORD"],
            "blogger":["BLOGGER_ID","BLOGGER_TOKEN"],"telegraph":["TELEGRAPH_TOKEN"],
            "medium":[],"indexnow":["INDEXNOW_KEY"],"rss":["RSS_FEED"]}
lock = asyncio.Lock()


def required(name):
    value = store.setting(name)
    if not value:
        raise ValueError("Configure "+name+" in data/seo-config.json")
    return value


def export(draft, kind):
    title, meta, body = draft["title"],draft["meta"],draft["body"]
    if kind=="md":
        return f"---\ndescription: {json.dumps(meta,ensure_ascii=False)}\n---\n\n# {title}\n\n{body}\n"
    return ('<!doctype html><html lang="en"><meta charset="utf-8"><title>'+html.escape(title)+
            '</title><meta name="description" content="'+html.escape(meta)+'"><article><h1>'+
            html.escape(title)+'</h1>'+MARKDOWN.render(body)+'</article></html>')


def nodes(tag):
    output = []
    for child in tag.children:
        if isinstance(child,NavigableString):
            if str(child).strip() or child.parent.name!="[document]":
                output.append(str(child))
            continue
        name = {"h1":"h3","h2":"h3","h5":"h4","h6":"h4"}.get(child.name,child.name)
        if name not in "p a strong em ol ul li h3 h4 br pre code blockquote hr".split():
            output.extend(nodes(child))
            continue
        obj = dict(tag=name,children=nodes(child))
        if name=="a":
            obj["attrs"]={"href":child.get("href","")}
        output.append(obj)
    return output


async def api_publish(platform,draft):
    title = draft["title"]
    body = MARKDOWN.render(draft["body"])
    async with httpx.AsyncClient(timeout=40,trust_env=False) as client:
        if platform=="wordpress":
            site = required("WP_SITE").rstrip("/")
            if not site.startswith("https://"):
                raise ValueError("WP_SITE must use HTTPS")
            r = await client.post(site+"/wp-json/wp/v2/posts",
                auth=(required("WP_USER"),required("WP_APP_PASSWORD")),
                json=dict(title=title,content=body,excerpt=draft["meta"],status="publish"))
            return r.raise_for_status().json()["link"]
        if platform=="blogger":
            r = await client.post("https://www.googleapis.com/blogger/v3/blogs/"+required("BLOGGER_ID")+"/posts",
                headers={"Authorization":"Bearer "+required("BLOGGER_TOKEN")},
                json=dict(title=title,content=body),params={"isDraft":"false"})
            return r.raise_for_status().json()["url"]
        if platform!="telegraph":
            raise ValueError("Unsupported platform")
        r = await client.post("https://api.telegra.ph/createPage",data=dict(
            title=title,access_token=required("TELEGRAPH_TOKEN"),
            content=json.dumps(nodes(BeautifulSoup(body,"html.parser")),ensure_ascii=False)))
        obj = r.raise_for_status().json()
        if not obj.get("ok"):
            raise ValueError("Telegraph rejected this draft")
        return obj["result"]["url"]


async def medium(draft,profile):
    manager = profile_manager.manager
    ctx = manager.active.get(profile) or await manager.launch(profile,profile_manager.Launch())
    page = await ctx.new_page()
    await step_delay(3,6)
    await navigate(page,"https://medium.com/new-story",lambda msg:store.log("Medium",msg),vpn_confirmed=True)
    if urlsplit(page.url).hostname!="medium.com":
        raise ValueError("Sign in to Medium with this profile first")
    editor = page.locator('[contenteditable="true"]').first
    await editor.wait_for(timeout=12000)
    await editor.click()
    await page.keyboard.insert_text(draft["title"])
    await page.keyboard.press("Enter")
    body = MARKDOWN.render(draft["body"])
    await page.evaluate("""html=>{
        const data=new DataTransfer();
        data.setData('text/html',html);
        document.activeElement.dispatchEvent(new ClipboardEvent('paste',
          {clipboardData:data,bubbles:true,cancelable:true}));
    }""",body)
    text = BeautifulSoup(body,"html.parser").get_text(" ",strip=True)
    await expect(page.locator("body")).to_contain_text(text[:50])
    await expect(page.locator('a[href^="https://getpurelabs.com"]').first).to_be_attached()
    await step_delay(3,6)
    await page.get_by_role("button",name="Publish",exact=True).first.click(timeout=8000)
    await step_delay(3,6)
    await page.get_by_role("button",name="Publish now",exact=True).click(timeout=8000)
    await page.wait_for_url(re.compile(r"https://(?:[\w-]+\.)?medium\.com/(?!p/|new-story).+-[a-f0-9]{10,}"),timeout=20000)
    return page.url.split("?")[0]


async def publish(key,platform,profile):
    async with lock:
        draft = store.draft(key)
        if store.query("SELECT 1 FROM publications WHERE draft=? AND platform=?",key,platform):
            raise ValueError("Already published to this platform")
        if platform=="medium":
            if not profile:
                raise ValueError("Select a signed-in browser profile")
            url = await medium(draft,profile)
        else:
            url = await api_publish(platform,draft)
        if urlsplit(url).scheme not in ("http","https"):
            raise ValueError("No public URL returned. Check the platform before retrying.")
        store.query("INSERT INTO publications VALUES(?,?,?)",key,platform,url)
        store.log("Published",f"#{key} · {platform} · {urlsplit(url).hostname}")
        return {"url":url}


async def notify(kind, url):
    host = store.setting("SITE_HOST", "getpurelabs.com")
    target = {"indexnow":url, "xmlrpc":f"https://{host}/"}.get(kind)
    if kind == "rss":
        target = required("RSS_FEED")
    parsed = urlsplit(target)
    if (parsed.scheme != "https" or parsed.hostname != host or parsed.username is not None
            or parsed.fragment or parsed.port not in (443, None)):
        raise ValueError(f"Use a published HTTPS URL on {host} without a fragment")
    if kind == "indexnow":
        key = required("INDEXNOW_KEY")
        if not re.fullmatch("[a-zA-Z0-9-]{8,128}", key):
            raise ValueError("Invalid IndexNow key format")
        endpoints = ["https://api.indexnow.org/indexnow"]
        payload = {"json":dict(host=host, key=key, urlList=[target])}
    elif kind == "rss":
        endpoints = store.setting("RSS_HUBS") or [store.setting("RSS_HUB", "https://pubsubhubbub.appspot.com/")]
        payload = {"data":{"hub.mode":"publish", "hub.url":target}}
    else:
        endpoints = required("XMLRPC_ENDPOINTS")
        payload = {"content":dumps(("PureLabs", target), methodname="weblogUpdates.ping").encode(),
                   "headers":{"Content-Type":"text/xml"}}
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
                    if tree.tag != "methodResponse" or tree.find("params/param") is None or tree.find("fault") is not None:
                        raise ValueError("XML-RPC response rejected")
                    for member in tree.findall(".//member"):
                        if member.findtext("name") == "flerror" and "".join(member.find("value").itertext()).strip().lower() in ("1","true"):
                            raise ValueError("XML-RPC ping rejected")
                result["ok"] = True
            except (httpx.HTTPError, ValueError, ElementTree.ParseError, AttributeError) as exc:
                result["error"] = type(exc).__name__
            results.append(result)
            store.log(kind, f"{result['host']} · HTTP {result['status'] or 'unreachable'} · {result.get('error', 'submitted')}")
    if not any(r["ok"] for r in results):
        raise ValueError("Submission failed · " + ", ".join(f"{r['host']} {r['status'] or r['error']}" for r in results))
    return {"status":next(r["status"] for r in results if r["ok"]), "results":results}
