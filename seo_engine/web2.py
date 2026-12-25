"""Playwright signup and posting flows for free web 2.0 platforms.

Datacenter proxies only, so Instagram and TikTok are out; these are the
platforms that still give a followed or dofollow link from a free account.
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager

from playwright.async_api import async_playwright

from .proxy_pool import get_playwright_proxy

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

SIGNUP_URLS = {
    "tumblr": "https://www.tumblr.com/register",
    "wordpress": "https://wordpress.com/start/account/user",
}

NEW_POST_URLS = {
    "tumblr": "https://www.tumblr.com/new/text",
    "wordpress": "https://wordpress.com/post",
}


@asynccontextmanager
async def _page(proxy: str | None = None, headless: bool | None = None):
    if headless is None:
        headless = os.getenv("WEB2_HEADLESS", "1") != "0"
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            headless=headless, args=["--disable-blink-features=AutomationControlled"])
        settings = {"server": proxy} if proxy else get_playwright_proxy("tier2_dc")
        context = await browser.new_context(
            proxy=settings, user_agent=UA, viewport={"width": 1366, "height": 900})
        page = await context.new_page()
        page.set_default_timeout(45000)
        try:
            yield page
        finally:
            await context.close()
            await browser.close()


async def signup_tumblr(email: str, username: str, password: str, proxy: str | None = None) -> dict:
    async with _page(proxy) as page:
        await page.goto(SIGNUP_URLS["tumblr"], wait_until="domcontentloaded")
        await page.fill('input[name="email"], input#signup_email', email)
        await page.fill('input[name="password"], input#signup_password', password)
        await page.click('button[type="submit"]')
        await page.wait_for_timeout(4000)
        await page.goto("https://www.tumblr.com/settings/blog", wait_until="domcontentloaded")
        blog = await page.get_attribute('link[rel="canonical"]', "href") or ""
        return {"ok": bool(blog), "blog_url": blog or None, "username": username}


async def signup_wordpress(email: str, username: str, password: str, proxy: str | None = None) -> dict:
    async with _page(proxy) as page:
        await page.goto(SIGNUP_URLS["wordpress"], wait_until="domcontentloaded")
        await page.fill('input#email, input[name="email"]', email)
        await page.click('button[type="submit"]')
        await page.wait_for_timeout(3000)
        for selector in ('input#username', 'input[name="username"]'):
            if await page.locator(selector).count():
                await page.fill(selector, username)
                break
        for selector in ('input#password', 'input[name="password"]'):
            if await page.locator(selector).count():
                await page.fill(selector, password)
                break
        await page.click('button[type="submit"]')
        await page.wait_for_timeout(5000)
        return {"ok": True, "blog_url": None, "username": username}


async def post_tumblr(blog_url: str | None, title: str, body_html: str, proxy: str | None = None) -> dict:
    async with _page(proxy) as page:
        await page.goto(NEW_POST_URLS["tumblr"], wait_until="domcontentloaded")
        await page.click('[contenteditable="true"]')
        await page.keyboard.type(title)
        await page.keyboard.press("Enter")
        await page.evaluate(
            "html => navigator.clipboard.writeText(html)", body_html)
        await page.keyboard.press("Control+V")
        await page.wait_for_timeout(1500)
        await page.click('button[data-testid="publish"]')
        await page.wait_for_timeout(4000)
        return {"ok": True, "url": page.url}


async def post_wordpress(blog_url: str, title: str, body_html: str, proxy: str | None = None) -> dict:
    base = (blog_url or "").rstrip("/")
    async with _page(proxy) as page:
        await page.goto(f"{base}/wp-admin/post-new.php", wait_until="domcontentloaded")
        await page.wait_for_timeout(3000)
        await page.fill('textarea.wp-block-post-title, h1[contenteditable="true"]', title)
        await page.click('.block-editor-default-block-appender__content, [data-type="core/paragraph"]')
        await page.keyboard.type(body_html)
        await page.click('button.editor-post-publish-button')
        await page.wait_for_timeout(4000)
        return {"ok": True, "url": page.url}


FLOWS = {
    "tumblr": (signup_tumblr, post_tumblr),
    "wordpress": (signup_wordpress, post_wordpress),
}
