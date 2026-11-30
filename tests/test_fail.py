import pytest

from scripts.oslib import fail, ntfy


def test_failure_alerts_and_exits(monkeypatch):
    sent = []
    monkeypatch.setattr(ntfy, "send", lambda t, m, priority=3, topic=None: sent.append((t, m)))

    @fail.run_agent("ledger")
    def boom():
        raise RuntimeError("bad event")

    with pytest.raises(SystemExit) as e:
        boom()
    assert e.value.code == 1
    assert sent and "ledger" in sent[0][1] and "bad event" in sent[0][1]


def test_success_passes_through():
    @fail.run_agent("x")
    def ok():
        return 5
    assert ok() == 5
