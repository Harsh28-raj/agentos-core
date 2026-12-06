"""Laptop health rules (FINAL_PLAN §6.2, SPEC-P2.5): findings over the core's collector samples and platform facts.

Self-contained (D-33): imports only itself and the standard library; the host passes the inputs in
(`HealthInputs`), typed structurally so this package never imports the collectors or the platform layer.
AgentOS's glue (reading collectors.db, asking the OS) is app/core/health_sources.py.
"""
from .report import HealthInputs, build_report
from .rules import Finding, Severity

__all__ = ["Finding", "HealthInputs", "Severity", "build_report"]
