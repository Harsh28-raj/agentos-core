"""Core scheduler (SPEC-P1.8): interval, jitter, overlap skip, error isolation, clean stop. A fake sleep records the
requested delays and only yields to the event loop, so nothing waits for real time."""
import asyncio
import random

import pytest

from app.scheduler import Scheduler


class FakeSleep:
    def __init__(self):
        self.delays: list[float] = []

    async def __call__(self, delay: float) -> None:
        self.delays.append(delay)
        await asyncio.sleep(0)


class CountingJob:
    def __init__(self):
        self.calls = 0

    async def run(self) -> None:
        self.calls += 1


async def until(predicate, steps: int = 2000) -> None:
    for _ in range(steps):
        if predicate():
            return
        await asyncio.sleep(0)
    raise AssertionError("condition not reached")


def run(coro):
    return asyncio.run(asyncio.wait_for(coro, timeout=5))


def test_runs_at_start_then_every_interval():
    async def main():
        sleep = FakeSleep()
        scheduler, job = Scheduler(sleep=sleep), CountingJob()
        scheduler.register("tick", job, interval_s=30)
        await scheduler.start()
        await until(lambda: job.calls >= 3)
        await scheduler.stop()
        return sleep.delays, job.calls, scheduler.jobs()["tick"]

    delays, calls, state = run(main())
    assert delays[0] == 0.0  # no jitter: first run right away
    assert set(delays[1:]) == {30.0}
    assert state.runs == calls and state.failures == 0 and state.skipped == 0


def test_jitter_stays_within_bounds():
    async def main():
        sleep = FakeSleep()
        scheduler, job = Scheduler(sleep=sleep, uniform=random.Random(7).uniform), CountingJob()
        scheduler.register("tick", job, interval_s=30, jitter_s=5)
        await scheduler.start()
        await until(lambda: job.calls >= 50)
        await scheduler.stop()
        return sleep.delays

    delays = run(main())
    assert 0.0 <= delays[0] <= 5.0
    assert all(30.0 <= d <= 35.0 for d in delays[1:])
    assert len(set(delays[1:])) > 1  # actually random


def test_tick_is_skipped_while_previous_run_is_active():
    release = None

    class SlowJob:
        def __init__(self):
            self.started = 0

        async def run(self) -> None:
            self.started += 1
            await release.wait()

    async def main():
        nonlocal release
        release = asyncio.Event()
        scheduler, job = Scheduler(sleep=FakeSleep()), SlowJob()
        scheduler.register("slow", job, interval_s=1)
        await scheduler.start()
        await until(lambda: scheduler.jobs()["slow"].skipped >= 3)
        assert job.started == 1 and scheduler.jobs()["slow"].is_running
        release.set()
        await until(lambda: job.started >= 2)  # runs again once the first run finished
        await scheduler.stop()
        return scheduler.jobs()["slow"]

    state = run(main())
    assert state.skipped >= 3 and state.failures == 0


def test_failing_job_is_logged_and_does_not_stop_the_scheduler(caplog):
    class Boom:
        def __init__(self):
            self.calls = 0

        async def run(self) -> None:
            self.calls += 1
            raise RuntimeError("collector broke")

    async def main():
        scheduler, boom, ok = Scheduler(sleep=FakeSleep()), Boom(), CountingJob()
        scheduler.register("boom", boom, interval_s=1)
        scheduler.register("ok", ok, interval_s=1)
        await scheduler.start()
        await until(lambda: boom.calls >= 3 and ok.calls >= 3)
        await scheduler.stop()
        return scheduler.jobs()

    with caplog.at_level("ERROR", logger="app.scheduler.scheduler"):
        jobs = run(main())
    assert jobs["boom"].failures == jobs["boom"].runs >= 3  # it kept running after each failure
    assert jobs["ok"].failures == 0 and jobs["ok"].runs >= 3
    assert "scheduled job 'boom' failed" in caplog.text and "collector broke" in caplog.text


def test_stop_cancels_loops_and_running_jobs():
    cancelled = []

    class Forever:
        async def run(self) -> None:
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                cancelled.append(True)
                raise

    async def main():
        # real sleep: the loop then waits 1 h between ticks and must still stop at once
        scheduler = Scheduler()
        scheduler.register("forever", Forever(), interval_s=3600)
        await scheduler.start()
        await until(lambda: scheduler.jobs()["forever"].is_running)
        await scheduler.stop(timeout_s=1)
        leftovers = [t for t in asyncio.all_tasks() if t.get_name().startswith(("scheduler:", "job:"))]
        return scheduler.jobs()["forever"], leftovers

    state, leftovers = run(main())
    assert cancelled == [True] and not leftovers
    assert not state.is_running and state.runs == 0  # a cancelled run does not count as finished


def test_register_validates_and_can_add_jobs_while_running():
    scheduler = Scheduler(sleep=FakeSleep())
    scheduler.register("a", CountingJob(), interval_s=1)
    with pytest.raises(ValueError):
        scheduler.register("a", CountingJob(), interval_s=1)
    with pytest.raises(ValueError):
        scheduler.register("b", CountingJob(), interval_s=0)
    with pytest.raises(ValueError):
        scheduler.register("c", CountingJob(), interval_s=1, jitter_s=-1)

    async def main():
        await scheduler.start()
        with pytest.raises(RuntimeError):
            await scheduler.start()
        late = CountingJob()
        scheduler.register("late", late, interval_s=1)
        await until(lambda: late.calls >= 1)
        await scheduler.stop()

    run(main())


def test_scheduler_is_off_in_server_mode(client):
    """The Render demo runs in server mode: no scheduler, no host metrics, no collectors.db."""
    from app.core import config

    assert config.MODE == "server" and config.SCHEDULER_ENABLED is False
    assert client.app.state.background is None


def test_scheduler_default_follows_the_mode(monkeypatch):
    from app.core import config

    monkeypatch.delenv("SCHEDULER_ENABLED", raising=False)
    assert config._bool("SCHEDULER_ENABLED", True) is True  # desktop default
    monkeypatch.setenv("SCHEDULER_ENABLED", "false")
    assert config._bool("SCHEDULER_ENABLED", True) is False  # explicit opt-out wins
