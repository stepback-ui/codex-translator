from __future__ import annotations

import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from runtime_manager import (  # noqa: E402
    IdleShutdownPolicy,
    LocalActivity,
    ManagedProcess,
    contains_language,
    restart_delay,
)


def test_local_activity_handles_multiple_windows_and_crash_expiry() -> None:
    now = [10.0]
    activity = LocalActivity(ttl_seconds=90, clock=lambda: now[0])
    activity.heartbeat("window-one")
    activity.heartbeat("window-two")
    assert activity.snapshot() == (2, True)

    activity.release("window-one")
    assert activity.snapshot() == (1, True)
    now[0] += 91
    assert activity.snapshot() == (0, True)


def test_idle_shutdown_waits_for_last_window_and_refresh_grace() -> None:
    now = [100.0]
    policy = IdleShutdownPolicy(grace_seconds=5, clock=lambda: now[0])

    assert policy.update(2, True) is False
    assert policy.update(0, True) is False
    now[0] += 4
    assert policy.update(1, True) is False
    assert policy.update(0, True) is False
    now[0] += 6
    assert policy.update(0, True) is True


def test_restart_backoff_stops_after_three_failures(tmp_path: Path) -> None:
    process = ManagedProcess("api", [], {}, tmp_path)
    assert [restart_delay(index) for index in range(1, 5)] == [1.0, 3.0, 10.0, None]

    for _ in range(4):
        process.record_failure()
    assert process.disabled is True
    process.retry()
    assert process.disabled is False
    assert process.failure_count == 0

    process.mark_ready()
    assert process.ready_once is True


def test_bidirectional_smoke_validation_checks_target_scripts() -> None:
    assert contains_language("你好", "zh") is True
    assert contains_language("hello", "en") is True
    assert contains_language("hello", "zh") is False
