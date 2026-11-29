import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from granum.service.jobs import JobCapacityError, JobRegistry


def settle(jobs):
    deadline = time.monotonic() + 5
    while jobs._active:
        assert time.monotonic() < deadline
        time.sleep(.001)


def test_concurrent_admission_is_bounded_and_rejected_work_never_starts(tmp_path):
    jobs = JobRegistry(tmp_path, max_active=3)
    release = threading.Event()
    def submit(_):
        try:
            return jobs.start("compute-run", lambda job: release.wait(5), durable=True)
        except JobCapacityError:
            return None
    try:
        with ThreadPoolExecutor(max_workers=12) as pool:
            submitted = list(pool.map(submit, range(12)))
        assert sum(job is not None for job in submitted) == 3
        assert len(list(tmp_path.glob("*.json"))) == 3
        assert len(jobs._active) == 3
    finally:
        release.set()
        settle(jobs)
    retry = jobs.start("compute-run", lambda job: "finished")
    settle(jobs)
    assert retry.result == "finished"


def test_model_tasks_share_one_atomic_slot_including_embedding_and_installation():
    jobs = JobRegistry()
    release = threading.Event()
    jobs.start("embeddings", lambda job: release.wait(5))
    try:
        for kind in ("training", "screening", "segmentation", "prelabel", "training-install", "embeddings"):
            with pytest.raises(JobCapacityError, match="model task"):
                jobs.start(kind, lambda job: pytest.fail("No second model job may run"))
        jobs.start("preflight", lambda job: None)
    finally:
        release.set()
        settle(jobs)


def test_cancelled_work_keeps_its_slot_until_worker_exits():
    jobs = JobRegistry(max_active=1)
    release = threading.Event()
    job = jobs.start("preflight", lambda job: release.wait(5))
    job.cancel.set()
    try:
        with pytest.raises(JobCapacityError):
            jobs.start("preflight", lambda job: None)
    finally:
        release.set()
        settle(jobs)


def test_thread_start_failure_is_persisted_and_releases_capacity(tmp_path, monkeypatch):
    jobs = JobRegistry(tmp_path, max_active=1)
    def unavailable(self):
        raise RuntimeError("thread limit")
    monkeypatch.setattr(threading.Thread, "start", unavailable)
    job = jobs.start("compute-run", lambda job: pytest.fail("Never started"), durable=True)
    assert job.status == "failed" and "No work was performed" in job.error
    assert jobs.begin_shutdown() == []
    assert JobRegistry(tmp_path).get(job.id).status == "failed"


def test_adoption_tracks_already_running_workers_without_readmitting_them():
    jobs = JobRegistry(max_active=1)
    release = threading.Event()
    try:
        for _ in range(2):
            jobs.start("training", lambda job: release.wait(5), adopt=True)
        with pytest.raises(JobCapacityError):
            jobs.start("preflight", lambda job: None)
        assert len(jobs.begin_shutdown()) == 2
    finally:
        release.set()
        settle(jobs)
