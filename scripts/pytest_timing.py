"""Pytest plugin that writes one machine-readable session timing summary.

The plugin is loaded by :mod:`scripts.verify_benchmark` through ``PYTEST_PLUGINS``.
It deliberately writes only from the controller process; xdist worker reports are
forwarded to the controller and retain their worker id.
"""

from __future__ import annotations

import json
import os
from collections import defaultdict
from pathlib import Path

import pytest

_ROOT_CONFIG: pytest.Config | None = None


def pytest_configure(config: pytest.Config) -> None:
    """Mark the outer session so in-process pytester runs cannot overwrite it."""
    global _ROOT_CONFIG
    if _ROOT_CONFIG is None:
        _ROOT_CONFIG = config
    config._vocal_timing_root = config is _ROOT_CONFIG  # type: ignore[attr-defined]
    config._vocal_timing_phases = defaultdict(float)  # type: ignore[attr-defined]
    config._vocal_timing_items = defaultdict(float)  # type: ignore[attr-defined]
    config._vocal_timing_workers = defaultdict(  # type: ignore[attr-defined]
        lambda: {"reports": 0, "call_items": 0, "wall_seconds": 0.0}
    )


@pytest.hookimpl(hookwrapper=True, tryfirst=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[None]
) -> object:
    """Mark reports from the outer session, including reports sent by xdist."""
    outcome = yield
    report = outcome.get_result()
    report._vocal_timing_outer = bool(  # type: ignore[attr-defined]
        getattr(item.config, "_vocal_timing_root", False)
    )


@pytest.hookimpl(trylast=True)
def pytest_runtest_logreport(report: pytest.TestReport) -> None:  # type: ignore[no-redef]
    config = _ROOT_CONFIG
    if config is None or not getattr(report, "_vocal_timing_outer", False):
        return
    if not getattr(config, "_vocal_timing_root", False):
        return
    phase = report.when
    duration = float(report.duration)
    config._vocal_timing_phases[phase] += duration
    config._vocal_timing_items[report.nodeid] += duration
    worker_id = str(getattr(report, "worker_id", "serial"))
    worker = config._vocal_timing_workers[worker_id]
    worker["reports"] += 1
    worker["wall_seconds"] += duration
    if phase == "call":
        worker["call_items"] += 1


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """Write the outer controller's aggregate after all reports arrive."""
    global _ROOT_CONFIG
    config = session.config
    try:
        if not getattr(config, "_vocal_timing_root", False):
            return
        if hasattr(config, "workerinput"):
            return
        output = os.environ.get("VOCAL_PYTEST_TIMING_FILE")
        if not output:
            return

        reporter = config.pluginmanager.get_plugin("terminalreporter")
        stats = reporter.stats if reporter is not None else {}
        phases = dict(config._vocal_timing_phases)
        items = dict(config._vocal_timing_items)
        workers = {
            worker_id: {
                **values,
                "wall_seconds": round(float(values["wall_seconds"]), 6),
            }
            for worker_id, values in config._vocal_timing_workers.items()
        }
        deselected = len(stats.get("deselected", []))
        report_collected = len(items) + deselected
        terminal_collected = getattr(reporter, "_numcollected", 0)
        payload = {
            # xdist's controller-side ``session.testscollected`` can lag the
            # terminal inventory. ``_numcollected`` is the value pytest uses
            # in its own summary; retain both lower-level values for audits.
            "collected": terminal_collected or report_collected or session.testscollected,
            "session_collected": session.testscollected,
            "unique_report_items": len(items),
            "passed": len(stats.get("passed", [])),
            "skipped": len(stats.get("skipped", [])),
            "deselected": deselected,
            "failed": len(stats.get("failed", [])),
            "errors": len(stats.get("error", [])),
            "xfailed": len(stats.get("xfailed", [])),
            "xpassed": len(stats.get("xpassed", [])),
            "exit_status": int(exitstatus),
            "phase_wall_seconds": {
                phase: round(float(phases.get(phase, 0.0)), 6)
                for phase in ("setup", "call", "teardown")
            },
            "slowest_item": (
                {"nodeid": max(items, key=items.get), "wall_seconds": round(max(items.values()), 6)}
                if items
                else None
            ),
            "worker_distribution": workers,
            "slowest_worker": (
                {
                    "worker_id": max(workers, key=lambda worker: workers[worker]["wall_seconds"]),
                    **workers[max(workers, key=lambda worker: workers[worker]["wall_seconds"])],
                }
                if workers
                else None
            ),
        }
        path = Path(output)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, sort_keys=True) + "\n")
    finally:
        if config is _ROOT_CONFIG:
            _ROOT_CONFIG = None
