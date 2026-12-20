import asyncio
import os
import re
import time
from typing import Any
import httpx

HERO_SMS_STUB_URL = "https://hero-sms.com/stubs/handler_api.php"
FIVE_SIM_BASE_URL = "https://5sim.net/v1/user"


def _resolve_creds(provider: str | None = None, api_key: str | None = None) -> tuple[str, str]:
    return (provider or os.getenv("SMS_API_PROVIDER") or "5sim").strip().lower(), (api_key or os.getenv("SMS_API_KEY") or "").strip()


def _extract_code(text: str) -> str | None:
    m = re.search(r"\b(\d{4,8})\b", text or "")
    return m.group(1) if m else None


async def request_number(country: str, service: str, provider: str | None = None, api_key: str | None = None, operator: str = "any") -> dict[str, Any]:
    resolved_provider, key = _resolve_creds(provider, api_key)
    if not key:
        return {"status": "manual_required", "provider": resolved_provider or None, "activation_id": None, "phone": None}
    async with httpx.AsyncClient(timeout=20.0) as client:
        if resolved_provider in ("5sim", "fivesim"):
            resp = await client.get(f"{FIVE_SIM_BASE_URL}/buy/activation/{country}/{operator}/{service}", headers={"Authorization": f"Bearer {key}", "Accept": "application/json"})
            resp.raise_for_status()
            data = resp.json()
            return {"status": "ready", "provider": "5sim", "activation_id": str(data.get("id", "")), "phone": data.get("phone")}
        resp = await client.get(HERO_SMS_STUB_URL, params={"api_key": key, "action": "getNumber", "service": service, "country": country})
        resp.raise_for_status()
        body = resp.text.strip()
        if not body.startswith("ACCESS_NUMBER:"):
            return {"status": "error", "provider": resolved_provider, "error": body}
        _, activation_id, phone = body.split(":", 2)
        return {"status": "ready", "provider": resolved_provider, "activation_id": activation_id, "phone": phone}


async def poll_otp(activation_id: str, provider: str | None = None, api_key: str | None = None, timeout_s: int = 90, poll_interval: float = 5.0) -> dict[str, Any]:
    resolved_provider, key = _resolve_creds(provider, api_key)
    if not key:
        return {"status": "manual_required", "provider": resolved_provider or None, "code": None}
    deadline = time.monotonic() + timeout_s
    async with httpx.AsyncClient(timeout=20.0) as client:
        while time.monotonic() < deadline:
            if resolved_provider in ("5sim", "fivesim"):
                resp = await client.get(f"{FIVE_SIM_BASE_URL}/check/{activation_id}", headers={"Authorization": f"Bearer {key}", "Accept": "application/json"})
                resp.raise_for_status()
                data = resp.json()
                sms_list = data.get("sms") or []
                if sms_list:
                    latest = sms_list[-1]
                    code = latest.get("code") or _extract_code(latest.get("text", ""))
                    if code:
                        return {"status": "received", "provider": "5sim", "code": str(code), "text": latest.get("text", "")}
                if data.get("status") in ("CANCELED", "TIMEOUT", "BANNED"):
                    return {"status": "canceled", "provider": "5sim", "code": None}
            else:
                resp = await client.get(HERO_SMS_STUB_URL, params={"api_key": key, "action": "getStatus", "id": activation_id})
                resp.raise_for_status()
                body = resp.text.strip()
                if body.startswith("STATUS_OK:"):
                    return {"status": "received", "provider": resolved_provider, "code": body.split(":", 1)[1].strip()}
                if body in ("STATUS_CANCEL", "NO_ACTIVATION"):
                    return {"status": "canceled", "provider": resolved_provider, "code": None}
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            await asyncio.sleep(min(poll_interval, remaining))
    return {"status": "timeout", "provider": resolved_provider, "code": None}
