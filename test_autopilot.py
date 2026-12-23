import asyncio
from autopilot.engine import Autopilot


def test_worker_starts_and_stops_cleanly(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKER_INTERVAL", "1")
    worker = Autopilot()
    worker.queue.db_path = tmp_path / "worker.db"

    async def run():
        async def noop():
            return {}
        worker.queue.run_cycle = noop
        worker._harvested = True
        await worker.start()
        assert worker.running
        await worker.stop()
        assert not worker.running

    asyncio.run(run())
