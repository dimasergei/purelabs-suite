#!/usr/bin/env python3
"""Headless Linux entrypoint for the PURE tiered link engine."""
import asyncio
import logging
import os

import uvicorn

from autopilot import engine
from dashboard.app import app

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)


async def main():
    if os.getenv("AUTOSTART", "false").lower() == "true":
        await engine.start()
    server = uvicorn.Server(uvicorn.Config(
        app,
        host=os.getenv("DASHBOARD_HOST", "127.0.0.1"),
        port=int(os.getenv("DASHBOARD_PORT", "8000")),
        log_level=os.getenv("LOG_LEVEL", "info"),
    ))
    try:
        await server.serve()
    finally:
        await engine.stop()


if __name__ == "__main__":
    asyncio.run(main())
