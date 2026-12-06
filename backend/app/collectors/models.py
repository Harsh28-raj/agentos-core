"""Schema of `collectors.db` and the sample types (SPEC-P1.8 "Data model").

The package owns this file and creates its tables itself; the app's Alembic migrations never see them.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, Float, Index, Integer, MetaData, String, Table

metadata = MetaData()

system_samples = Table(
    "system_samples", metadata,
    Column("id", Integer, primary_key=True),
    Column("ts", Integer, nullable=False),  # Unix seconds, UTC
    Column("cpu_percent", Float, nullable=False),
    Column("ram_percent", Float, nullable=False),
    Column("ram_used_bytes", Integer, nullable=False),
    Column("ram_total_bytes", Integer, nullable=False),
    Column("disks", JSON, nullable=False),
    Column("battery_percent", Float, nullable=True),
    Column("battery_plugged", Boolean, nullable=True),
    Index("ix_system_samples_ts", "ts"),
)

# One row per process per scan (the top processes by CPU and by memory)
process_samples = Table(
    "process_samples", metadata,
    Column("id", Integer, primary_key=True),
    Column("ts", Integer, nullable=False),  # Unix seconds, UTC; shared by every row of one scan
    Column("pid", Integer, nullable=False),
    Column("name", String(260), nullable=False),
    Column("cpu_percent", Float, nullable=False),
    Column("rss_bytes", Integer, nullable=False),
    Index("ix_process_samples_ts", "ts"),
)

# One row per stretch of time one app (and one window title) was in front (SPEC-P6.4); titles only as keyed hashes
app_usage = Table(
    "app_usage", metadata,
    Column("id", Integer, primary_key=True),
    Column("ts", Integer, nullable=False),  # start, Unix seconds UTC (named ts so the retention job covers it)
    Column("end_ts", Integer, nullable=False),
    Column("app", String(260), nullable=False),
    Column("title_hash", String(32), nullable=False),
    Index("ix_app_usage_ts", "ts"),
)

TABLES = (system_samples, process_samples, app_usage)


@dataclass(frozen=True, slots=True)
class DiskUsage:
    mount: str
    total_bytes: int
    used_bytes: int
    percent: float


@dataclass(frozen=True, slots=True)
class SystemSample:
    ts: datetime  # timezone-aware UTC; stored with one-second precision
    cpu_percent: float
    ram_percent: float
    ram_used_bytes: int
    ram_total_bytes: int
    disks: tuple[DiskUsage, ...]
    battery_percent: float | None = None
    battery_plugged: bool | None = None


@dataclass(frozen=True, slots=True)
class ProcessUsage:
    pid: int
    name: str
    cpu_percent: float  # average since the previous scan, as a share of the whole machine (0-100) like Task Manager
    rss_bytes: int


@dataclass(frozen=True, slots=True)
class ProcessSnapshot:
    ts: datetime
    processes: tuple[ProcessUsage, ...]  # highest CPU first
