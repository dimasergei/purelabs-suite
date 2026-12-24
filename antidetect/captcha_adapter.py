"""CAPTCHA solving adapters: local OCR, CapSolver, and 2Captcha-compatible API."""
from __future__ import annotations

import asyncio
import base64
import os
from typing import Any

import httpx

try:
    import ddddocr  # type: ignore
except ImportError:
    ddddocr = None

_TWOCAPTCHA_METHODS = {
    "userrecaptcha": "userrecaptcha",
    "recaptcha": "userrecaptcha",
    "recaptcha_v2": "userrecaptcha",
    "auto": "userrecaptcha",
    "hcaptcha": "hcaptcha",
    "turnstile": "turnstile",
    "cloudflare": "turnstile",
}


def _decode_image(image_b64: str | bytes | None) -> bytes | None:
    if not image_b64:
        return None
    if isinstance(image_b64, bytes):
        return image_b64
    return base64.b64decode(image_b64.split(",", 1)[-1])


def _twocaptcha_key() -> str:
    return (os.getenv("TWOCAPTCHA_API_KEY") or os.getenv("CAPTCHA_API_KEY") or "").strip()


async def resolve_captcha(
    kind: str,
    page_url: str,
    sitekey: str | None = None,
    image_b64: str | bytes | None = None,
    max_polls: int = 24,
    poll_interval: float = 5.0,
) -> dict[str, Any]:
    capsolver_key = os.getenv("CAPSOLVER_API_KEY", "").strip()
    twocaptcha_key = _twocaptcha_key()
    image_bytes = _decode_image(image_b64)
    if ddddocr is not None and image_bytes:
        try:
            text = ddddocr.DdddOcr(show_ad=False).classification(image_bytes)
            if text:
                return {"status": "success", "captcha_text": text, "provider": "ddddocr"}
        except Exception:
            pass
    if not sitekey:
        return {"status": "manual_required", "provider": None}
    async with httpx.AsyncClient(timeout=20.0) as client:
        if capsolver_key and kind in ("capsolver", "recaptcha_v2", "recaptcha", "auto", "hcaptcha", "turnstile"):
            try:
                task_type = {"hcaptcha": "HCaptchaTaskProxyLess", "turnstile": "CloudflareTurnstileTaskProxyLess"}.get(kind, "ReCaptchaV2TaskProxyLess")
                create = await client.post(
                    "https://api.capsolver.com/createTask",
                    json={"clientKey": capsolver_key, "task": {"type": task_type, "websiteURL": page_url, "websiteKey": sitekey}},
                )
                task_id = create.json().get("taskId")
                if task_id:
                    for _ in range(max_polls):
                        await asyncio.sleep(poll_interval)
                        body = (await client.get("https://api.capsolver.com/getTaskResult", params={"clientKey": capsolver_key, "taskId": task_id})).json()
                        if body.get("status") == "ready":
                            solution = body.get("solution", {})
                            token = solution.get("gRecaptchaResponse") or solution.get("token")
                            if token:
                                return {"status": "success", "captcha_text": token, "provider": "capsolver"}
                        if body.get("status") == "failed":
                            break
            except Exception:
                pass
        if twocaptcha_key:
            try:
                method = _TWOCAPTCHA_METHODS.get(kind, "userrecaptcha")
                params = {"key": twocaptcha_key, "method": method, "pageurl": page_url, "json": 1}
                if method == "userrecaptcha":
                    params["googlekey"] = sitekey
                else:
                    params["sitekey"] = sitekey
                created = (await client.post("https://2captcha.com/in.php", params=params)).json()
                task_id = created.get("request") if created.get("status") == 1 else None
                if task_id:
                    for _ in range(max_polls):
                        await asyncio.sleep(poll_interval)
                        body = (await client.get("https://2captcha.com/res.php", params={"key": twocaptcha_key, "action": "get", "id": task_id, "json": 1})).json()
                        if body.get("status") == 1:
                            return {"status": "success", "captcha_text": body.get("request"), "provider": "2captcha"}
                        if body.get("request") not in ("CAPCHA_NOT_READY",):
                            break
            except Exception:
                pass
    return {"status": "manual_required", "provider": None}
