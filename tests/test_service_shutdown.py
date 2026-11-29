"""Closing the desktop or upgrading cannot race an admitted background job."""
import threading
import time

import pytest

from granum.service.jobs import JobRegistry, ServiceStopping


def test_idle_shutdown_prevents_new_work_and_does_not_write_a_job(tmp_path):
    jobs = JobRegistry(tmp_path)
    assert jobs.begin_shutdown() == []
    with pytest.raises(ServiceStopping, match="shutting down"):
        jobs.start("compute", lambda _: pytest.fail("A stopped engine must not start work"), durable=True)
    assert jobs.all() == []
    assert list(tmp_path.iterdir()) == []


def test_active_work_and_its_final_checkpoint_both_prevent_shutdown(tmp_path, monkeypatch):
    jobs = JobRegistry(tmp_path)
    finish_work = threading.Event()
    checkpoint_started = threading.Event()
    finish_checkpoint = threading.Event()
    checkpoint = jobs._checkpoint

    def blocked_checkpoint(job):
        if job.status != "running":
            checkpoint_started.set()
            assert finish_checkpoint.wait(5)
        checkpoint(job)

    monkeypatch.setattr(jobs, "_checkpoint", blocked_checkpoint)
    job = jobs.start("compute", lambda _: finish_work.wait(5), durable=True)
    try:
        assert jobs.begin_shutdown() == ["compute"]
        assert not job.cancel.is_set()
        finish_work.set()
        assert checkpoint_started.wait(5)
        assert jobs.begin_shutdown() == ["compute"]
        finish_checkpoint.set()
        deadline = time.monotonic() + 5
        while jobs.begin_shutdown():
            assert time.monotonic() < deadline
            time.sleep(0.001)
        assert job.status == "done" and (tmp_path / f"{job.id}.json").is_file()
        with pytest.raises(ServiceStopping):
            jobs.start("import", lambda _: None)
    finally:
        finish_work.set()
        finish_checkpoint.set()
