"""Background scheduler for periodic site recrawls and dead-link pruning."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from app.crawler import WebCrawler
from app.db import (
    create_crawl_job,
    get_connection,
    get_crawl_schedule,
    list_due_schedules,
    update_crawl_schedule,
    utc_now_iso,
)


class CrawlScheduler:
    """Periodically triggers due crawl schedules and updates next_run_at timestamps."""

    def __init__(
        self,
        db_path: Path | str,
        *,
        poll_interval_seconds: int = 60,
        allow_private_hosts: bool = False,
        crawl_delay_seconds: float = 0.35,
    ) -> None:
        self.db_path = db_path
        self.poll_interval_seconds = max(1, int(poll_interval_seconds))
        self.allow_private_hosts = allow_private_hosts
        self.crawl_delay_seconds = crawl_delay_seconds
        self._task: asyncio.Task | None = None
        self._stop_event = asyncio.Event()

    async def run_schedule_by_id(
        self, schedule_id: int, *, client: httpx.AsyncClient | None = None
    ) -> dict | None:
        """Execute a single crawl schedule now and compute its next_run_at."""
        with get_connection(self.db_path) as conn:
            sched = get_crawl_schedule(conn, schedule_id)
        if not sched:
            return None

        with get_connection(self.db_path) as conn:
            job_id = create_crawl_job(
                conn,
                seed_url=sched["seed_url"],
                max_pages=sched["max_pages"],
                max_depth=sched["max_depth"],
                same_domain_only=bool(sched["same_domain_only"]),
                use_sitemap=bool(sched["use_sitemap"]),
            )

        crawler = WebCrawler(
            self.db_path,
            allow_private_hosts=self.allow_private_hosts,
            crawl_delay_seconds=self.crawl_delay_seconds,
        )
        result = await crawler.run_crawl_job(
            job_id,
            sched["seed_url"],
            max_pages=sched["max_pages"],
            max_depth=sched["max_depth"],
            same_domain_only=bool(sched["same_domain_only"]),
            use_sitemap=bool(sched["use_sitemap"]),
            prune_dead_links=bool(sched["prune_dead_links"]),
            client=client,
        )

        now_dt = datetime.now(timezone.utc).replace(microsecond=0)
        next_dt = now_dt + timedelta(hours=max(1, int(sched["interval_hours"])))
        with get_connection(self.db_path) as conn:
            update_crawl_schedule(
                conn,
                schedule_id,
                last_run_at=now_dt.isoformat(),
                next_run_at=next_dt.isoformat(),
                last_status=str(result.get("status", "completed")),
                last_pruned=int(result.get("pages_pruned", 0)),
            )

        return {"schedule_id": schedule_id, "job_id": job_id, **result}

    async def run_due_schedules_once(
        self, *, client: httpx.AsyncClient | None = None
    ) -> list[dict]:
        """Run all enabled schedules whose next_run_at is due."""
        now_iso = utc_now_iso()
        with get_connection(self.db_path) as conn:
            due = list_due_schedules(conn, now_iso)

        outcomes: list[dict] = []
        for sched in due:
            try:
                res = await self.run_schedule_by_id(int(sched["id"]), client=client)
                if res is not None:
                    outcomes.append(res)
            except Exception as exc:
                outcomes.append(
                    {
                        "schedule_id": sched["id"],
                        "status": "failed",
                        "error": str(exc),
                    }
                )
        return outcomes

    async def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                await self.run_due_schedules_once()
            except Exception:
                pass
            try:
                await asyncio.wait_for(
                    self._stop_event.wait(), timeout=self.poll_interval_seconds
                )
            except asyncio.TimeoutError:
                continue

    def start(self) -> None:
        """Start background polling task if not already running."""
        if self._task is None or self._task.done():
            self._stop_event.clear()
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        """Stop background polling task cleanly."""
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
