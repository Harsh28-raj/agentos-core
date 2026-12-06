"""Collectors: host data sampled by the core scheduler into `collectors.db` (SPEC-P1.8, FINAL_PLAN §3 rule 7).

A self-contained package (D-33): it imports only itself, the standard library, SQLAlchemy, anyio and psutil. The app
creates and tunes the SQLite engine and passes it in; this package never imports `app.*`.
"""
from .app_usage import AppInterval, AppSampler, AppUsageCollector, hash_title, summarize
from .base import Collector, ScheduledJob
from .jobs import CollectJob, CollectorOptions, CollectorsRuntime, RetentionJob
from .models import DiskUsage, ProcessSnapshot, ProcessUsage, SystemSample
from .store import CollectorStore
from .system import ProcessCollector, SystemCollector
from .writer import BatchPolicy, BatchWriter

DB_FILENAME = "collectors.db"

__all__ = [
    "DB_FILENAME", "AppInterval", "AppSampler", "AppUsageCollector", "BatchPolicy", "BatchWriter", "CollectJob",
    "Collector", "CollectorOptions", "CollectorStore",
    "CollectorsRuntime", "DiskUsage", "ProcessCollector", "ProcessSnapshot", "ProcessUsage", "RetentionJob",
    "ScheduledJob", "SystemCollector", "SystemSample", "hash_title", "summarize",
]
