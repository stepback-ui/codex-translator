from __future__ import annotations

from app.runtime import ClientActivityRegistry


def test_activity_registry_expires_crashed_clients_and_tracks_history() -> None:
    now = [100.0]
    activity = ClientActivityRegistry(ttl_seconds=90, clock=lambda: now[0])

    assert activity.snapshot() == (0, False)
    activity.heartbeat("first-client")
    activity.heartbeat("second-client")
    assert activity.snapshot() == (2, True)

    activity.release("first-client")
    assert activity.snapshot() == (1, True)

    now[0] += 91
    assert activity.snapshot() == (0, True)
