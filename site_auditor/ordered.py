"""Bounded page inspection with one writer in discovery order."""

import asyncio
from collections import deque


async def run(worker, jobs, on_page=None):
    """Commit a prefix of jobs even when later inspections finish first.

    Bound *all* outstanding results, including completed pages behind a slow
    first response. Stop or failure drains the remaining tasks before the
    browser closes and before the report can add Uncrawled placeholders.
    """
    from .crawler import Crawler

    if (not worker.fast or worker.page_workers <= 1
            or getattr(worker.visit, "__func__", None) is not Crawler.visit):
        for url, depth in jobs:
            page = await worker.visit(url, depth)
            if on_page:
                on_page(page, depth)
        return

    pending = deque()

    async def commit():
        depth, page, task = pending.popleft()
        if task is not None:
            page = await task
            worker.save_page(page)
        if on_page:
            on_page(page, depth)

    try:
        for url, depth in jobs:
            # Replaying 50,000 checkpoint entries needs no new tasks.
            page = worker.prepare_page(url, depth)
            task = asyncio.create_task(worker.inspect_page(url, depth)) if page is None else None
            pending.append((depth, page, task))
            if len(pending) >= worker.page_workers:
                await commit()
        while pending:
            await commit()
    finally:
        unfinished = [task for _, _, task in pending if task is not None]
        for task in unfinished:
            task.cancel()
        if unfinished:
            await asyncio.gather(*unfinished, return_exceptions=True)
