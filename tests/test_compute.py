import hashlib
import json
import os
import runpy
import sys
import threading
import time
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import granum
from granum import BoundingBoxes2D, Table, export_coco
from granum.compute import manager as compute
from granum.compute.contracts import ANNOTATIONS, BUNDLED, Parameter, PluginConflict, PluginError
from granum.compute.manager import PluginManager, atomic_json, validate_result
from granum.compute.sdk_wheel import build_sdk_wheel
from granum.core.index import Index
from granum.core.layout import ROW_CACHE_FILENAME
from granum.licensing import Licensing
from granum.service.app import create_app
from granum.service.auth import Principal, SharedAccess, password_hash, principal
from granum.service.compute import ComputeRequest
from granum.service.jobs import Job, JobRegistry
from granum.service.limits import WorkflowLimits
from granum_compute_sdk import Context, Sample
from granum_compute_sdk.annotations import run


def job():
    return Job(id="0123456789ab", kind="compute-run")


def annotation_table():
    return Table.from_dict_data({
        "image": ["first.png", "empty.png"],
        "boxes": [
            {"width": 100, "height": 100, "instances": [
                {"vertices": [0, 0, 10, 10], "label": 0, "iscrowd": False},
                {"vertices": [5, 0, 15, 10], "label": 0, "iscrowd": False},
                {"vertices": [0, 0, 100, 100], "label": 0, "iscrowd": True},
            ]},
            {"width": 100, "height": 100, "instances": []},
        ],
    }, schema={"boxes": BoundingBoxes2D.schema(["person"], instance_properties={"iscrowd": "bool"})}, project_name="people", dataset_name="train")


def recorded_manager(tmp_path):
    """Installation fixture for validation tests; it never executes the stub interpreter."""
    manager = PluginManager("test", root=tmp_path / "compute", catalogues=[])
    manifest = ANNOTATIONS.model_dump()
    revision = manager.catalogue()["plugins"][0]["revision"]
    record = {"manifest": manifest, "revision": revision, "environment": "a" * 32,
              "sdk_sha256": "0" * 64, "python": "test", "source": "bundled", "health": "ready"}
    executable = compute._python(manager.root / "environments" / record["environment"])
    executable.parent.mkdir(parents=True)
    executable.touch()
    atomic_json(manager.root / "installed" / "annotation-metrics.json", record)
    return manager


def good_result():
    return {"sample_ids": [1, 0], "columns": {
        "object_count": [0, 2], "small_object_count": [0, 2],
        "border_touch_count": [0, 2], "max_box_iou": [0.0, 1 / 3],
    }, "summary": {"images": 2}}


def test_result_joins_by_sample_id_instead_of_worker_order():
    values, summary = validate_result(ANNOTATIONS, 2, good_result())
    assert values["object_count"] == [2, 0]
    assert values["max_box_iou"] == pytest.approx([1 / 3, 0])
    assert summary == {"images": 2}


@pytest.mark.parametrize("ids", [[0, 0], [0], [0, 2], [False, 1], [0.0, 1], "01"])
def test_result_rejects_missing_duplicate_or_ambiguous_ids(ids):
    result = good_result()
    result["sample_ids"] = ids
    with pytest.raises(PluginError, match="exactly once"):
        validate_result(ANNOTATIONS, 2, result)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), 10**1000, True, "0.5", None])
def test_result_rejects_invalid_numbers(value):
    result = good_result()
    result["columns"]["max_box_iou"][0] = value
    with pytest.raises(PluginError, match="Invalid number"):
        validate_result(ANNOTATIONS, 2, result)


@pytest.mark.parametrize("change", ["extra_column", "short_column", "integer_overflow", "bad_summary"])
def test_result_enforces_the_declared_output_contract(change):
    result = good_result()
    if change == "extra_column":
        result["columns"]["surprise"] = [1, 2]
    elif change == "short_column":
        result["columns"]["object_count"] = [1]
    elif change == "integer_overflow":
        result["columns"]["object_count"][0] = 2**63
    else:
        result["summary"] = {"huge": "x" * 65536}
    with pytest.raises(PluginError):
        validate_result(ANNOTATIONS, 2, result)


def test_parameter_types_ranges_and_defaults_are_enforced():
    spec = Parameter(label="Count", kind="integer", default=2, minimum=1, maximum=5)
    for value in (True, 0, 6, 1.5, "2", 10**1000):
        with pytest.raises(PluginError):
            spec.validate_value(value)
    with pytest.raises(PluginError, match="Unknown"):
        ANNOTATIONS.values({"shell": "echo nope"})
    with pytest.raises(PluginError):
        Parameter(label="Number", kind="number", default=0).validate_value(10**1000)
    assert ANNOTATIONS.values({})["small_area"] == 1024


def test_annotation_metrics_exclude_crowds_and_label_overlap_honestly():
    table = annotation_table()
    result = run(Context([Sample(i, {"annotations": row["boxes"]}) for i, row in enumerate(table)], ANNOTATIONS.values({}), {}))
    assert result.sample_ids == [0, 1]
    assert result.columns["object_count"] == [2, 0]
    assert result.columns["small_object_count"] == [2, 0]
    assert result.columns["border_touch_count"] == [2, 0]
    assert result.columns["max_box_iou"] == pytest.approx([1 / 3, 0])
    assert "does not measure" in result.summary["overlap_note"]


def test_real_isolated_install_run_check_and_uninstall(tmp_path):
    manager = PluginManager("test", root=tmp_path / "compute", catalogues=[])
    table = annotation_table()
    before = table.to_arrow()
    revision = manager.catalogue()["plugins"][0]["revision"]
    installed = manager.install("annotation-metrics", revision, job())
    executable = compute._python(manager.root / "environments" / installed["environment"])
    assert executable.exists()
    assert manager.check("annotation-metrics", job())["health"] == "ready"
    result = manager.run("annotation-metrics", table, {"annotations": "boxes"}, {}, "analysis", job(), revision=revision)
    derived = Table.from_url(result["url"])
    assert derived.parents == (table.url,)
    assert derived.to_arrow()["analysis_object_count"].to_pylist() == [2, 0]
    assert derived.to_arrow()["analysis_max_box_iou"].to_pylist() == pytest.approx([1 / 3, 0])
    assert Table.from_url(table.url).to_arrow().equals(before)
    assert not derived.schema["analysis_object_count"].writable
    provenance = derived.producer["args"]
    assert provenance["revision"] == revision and provenance["inputs"] == {"annotations": "boxes"}
    assert len(provenance["input_sha256"]) == len(provenance["output_sha256"]) == 64
    assert manager.list_installed()[0]["id"] == "annotation-metrics"
    manager.uninstall("annotation-metrics", job())
    assert not executable.exists() and manager.list_installed() == []
    assert Table.from_url(result["url"]).row_count == 2


def test_external_example_wheel_installs_offline_and_scores_real_rows(tmp_path):
    example = runpy.run_path(str(Path(__file__).parents[1] / "examples" / "09_compute_plugin.py"))
    catalogue = example["build_catalogue"](tmp_path / "catalogue")
    manager = PluginManager("test", root=tmp_path / "compute", catalogues=[str(catalogue)])
    listing = next(item for item in manager.catalogue()["plugins"] if item["id"] == "robust-outliers")
    manager.install(listing["id"], listing["revision"], job())
    table = Table.from_dict_data({"loss": [1.0, 1.1, .9, 1.2, 10.0]}, project_name="people", dataset_name="scores")
    result = manager.run(listing["id"], table, {"metric": "loss"}, {}, "outlier", job(), revision=listing["revision"])
    derived = Table.from_url(result["url"])
    assert derived.to_arrow()["outlier_review_candidate"].to_pylist() == [False, False, False, False, True]
    assert result["summary"]["candidates"] == 1
    assert "not confirmed errors" in result["summary"]["note"]
    constant = Table.from_dict_data({"loss": [1.0] * 3}, project_name="people", dataset_name="constant")
    current = job()
    with pytest.raises(PluginError, match="process failed"):
        manager.run(listing["id"], constant, {"metric": "loss"}, {}, "outlier", current)
    assert "zero median absolute deviation" in "\n".join(current.log)


def test_import_compute_edit_export_roundtrip_preserves_sources_and_geometry(tmp_path):
    from PIL import Image

    from granum.importing import Source, import_coco, run_preflight

    images = tmp_path / "images"
    images.mkdir()
    for i in range(2):
        Image.new("RGB", (32, 24), (i * 100, 40, 80)).save(images / f"{i}.png")
    document = {"images": [{"id": i + 11, "file_name": f"{i}.png", "width": 32, "height": 24} for i in range(2)],
                "categories": [{"id": 7, "name": "part"}],
                "annotations": [{"id": 21, "image_id": 11, "category_id": 7, "bbox": [1, 2, 5, 6], "area": 30, "iscrowd": 0}]}
    annotations = images / "annotations.json"
    annotations.write_text(json.dumps(document))
    before = {path.name: path.read_bytes() for path in images.iterdir()}
    report = run_preflight([Source("train", str(annotations))], media="full")
    imported = import_coco(report, project_name="workflow")
    table = Table.from_url(imported.tables[0]["url"])
    manager = PluginManager("test", root=tmp_path / "compute", catalogues=[])
    listing = manager.catalogue()["plugins"][0]
    manager.install(listing["id"], listing["revision"], job())
    result = manager.run(listing["id"], table, {"annotations": "bbs"}, {}, "inspection", job())
    derived = Table.from_url(result["url"])
    assert derived.to_arrow()["inspection_object_count"].to_pylist() == [1, 0]
    boxes = derived[0]["bbs"]
    boxes["instances"][0]["vertices"] = [1, 2, 7, 8]
    edited = derived.apply_edits(values={"bbs": {0: boxes}})
    exported = export_coco(edited, tmp_path / "export" / "annotations.json", image_strategy="copy")
    reread = Table.from_coco(exported, exported.parent, project_name="roundtrip")
    assert reread[0]["bbs"]["instances"][0]["vertices"] == [1, 2, 7, 8]
    assert reread[1]["bbs"]["instances"] == []
    assert table[0]["bbs"]["instances"][0]["vertices"] == [1, 2, 6, 8]
    assert {path.name: path.read_bytes() for path in images.iterdir()} == before


def test_invalid_results_never_publish_a_table(tmp_path, monkeypatch):
    manager = recorded_manager(tmp_path)
    table = annotation_table()

    def bad_worker(command, **kwargs):
        result = good_result()
        result["sample_ids"] = [0, 0]
        Path(command[-1]).write_text(json.dumps(result))

    monkeypatch.setattr(compute, "_process", bad_worker)
    before = set(Path(str(table.url)).parent.iterdir())
    with pytest.raises(PluginError, match="exactly once"):
        manager.run("annotation-metrics", table, {"annotations": "boxes"}, {}, "analysis", job())
    assert set(Path(str(table.url)).parent.iterdir()) == before


def test_preflight_refuses_wrong_types_collisions_and_stale_plugin(tmp_path):
    manager = recorded_manager(tmp_path)
    table = annotation_table()
    with pytest.raises(PluginError, match="Map every"):
        manager.preflight("annotation-metrics", table, {"annotations": "image"}, {}, "analysis")
    with pytest.raises(PluginConflict, match="changed"):
        manager.preflight("annotation-metrics", table, {"annotations": "boxes"}, {}, "analysis", revision="f" * 64)
    collision = table.add_column("analysis_object_count", [0, 0])
    with pytest.raises(PluginError, match="already exist"):
        manager.preflight("annotation-metrics", collision, {"annotations": "boxes"}, {}, "analysis")


def test_source_budget_is_checked_before_loading_rows(tmp_path, monkeypatch):
    manager = recorded_manager(tmp_path)
    table = annotation_table()
    monkeypatch.setattr(compute, "MAX_SOURCE_BYTES", 1)

    def unexpected_load(self):
        pytest.fail("oversized rows must not be materialized")

    monkeypatch.setattr(Table, "to_arrow", unexpected_load)
    with pytest.raises(PluginError, match="materialization budget"):
        manager.preflight("annotation-metrics", table, {"annotations": "boxes"}, {}, "analysis")


def test_unreadable_row_cache_returns_a_recovery_message(tmp_path):
    manager = recorded_manager(tmp_path)
    table = annotation_table()
    Path((table.url / ROW_CACHE_FILENAME).path).write_bytes(b"corrupt cache")
    with pytest.raises(PluginError, match="restore it or choose"):
        manager.preflight("annotation-metrics", table, {"annotations": "boxes"}, {}, "analysis")


def test_plugin_lock_excludes_other_managers(tmp_path):
    first = recorded_manager(tmp_path)
    second = PluginManager("test", root=first.root, catalogues=[])
    with first.locked("annotation-metrics"), pytest.raises(PluginConflict, match="another operation"):
        with second.locked("annotation-metrics"):
            pytest.fail("lock should be exclusive")


def test_sdk_wheel_is_reproducible(tmp_path):
    a, b = (build_sdk_wheel(tmp_path / name).read_bytes() for name in ("one", "two"))
    assert hashlib.sha256(a).digest() == hashlib.sha256(b).digest()


def test_catalogue_revision_includes_the_worker_sdk(tmp_path, monkeypatch):
    manager = PluginManager("test", root=tmp_path / "compute", catalogues=[])
    before = manager.catalogue()["plugins"][0]
    monkeypatch.setattr(compute, "sdk_wheel_bytes", lambda: b"different worker code")
    after = manager.catalogue(refresh=True)["plugins"][0]
    assert before["revision"] != after["revision"]
    assert before["sdk_sha256"] != after["sdk_sha256"]
    with pytest.raises(PluginConflict, match="SDK changed"):
        manager.install(after["id"], after["revision"], job())
    assert manager.list_installed() == []


def test_catalogue_duplicate_ids_fail_closed_and_invalid_catalogue_is_reported(tmp_path):
    manifest = ANNOTATIONS.model_dump()
    manifest.update(id="external", wheels=[{"url": "external-1.0.0-py3-none-any.whl", "sha256": "0" * 64}])
    path = tmp_path / "catalogue.json"
    path.write_text(json.dumps({"version": 1, "plugins": [manifest, manifest]}))
    manager = PluginManager("test", root=tmp_path / "compute", catalogues=[str(path), str(tmp_path / "missing")])
    result = manager.catalogue()
    assert [item["id"] for item in result["plugins"]] == [manifest.id for manifest in BUNDLED]
    assert len(result["errors"]) == 2


def test_checksum_failure_keeps_previous_installation(tmp_path):
    manager = recorded_manager(tmp_path)
    before = manager.installed("annotation-metrics")
    wheel = tmp_path / "analysis-1.0.0-py3-none-any.whl"
    wheel.write_bytes(b"incorrect bytes")
    selected = {**ANNOTATIONS.model_dump(), "source": "test", "revision": "f" * 64,
                "sdk_sha256": manager.catalogue()["plugins"][0]["sdk_sha256"],
                "wheels": [{"url": str(wheel), "sha256": "0" * 64}]}
    manager._catalogue_cache = (time.monotonic(), {"plugins": [selected], "errors": []})
    with pytest.raises(PluginError, match="Checksum"):
        manager.install("annotation-metrics", selected["revision"], job())
    assert manager.installed("annotation-metrics") == before
    assert len(list((manager.root / "environments").iterdir())) == 1


def test_failure_slice_analysis_runs_through_the_isolated_worker(tmp_path):
    manager = PluginManager("test", root=tmp_path / "compute", catalogues=[])
    listing = next(item for item in manager.catalogue()["plugins"] if item["id"] == "failure-slices")
    manager.install(listing["id"], listing["revision"], job())
    table = Table.from_dict_data({
        "camera": ["night"] * 100 + ["day"] * 100,
        "error": [True] * 40 + [False] * 60 + [True] * 5 + [False] * 95,
    }, project_name="people", dataset_name="outcomes")
    result = manager.run(listing["id"], table, {"error": "error", "group": "camera"}, {}, "slices", job(), revision=listing["revision"])
    derived = Table.from_url(result["url"])
    assert derived.to_arrow()["slices_review_candidate"].to_pylist() == [True] * 100 + [False] * 100
    assert result["summary"]["review_groups"] == 1
    assert result["summary"]["slices"][0]["group"] == "night"
    assert derived.producer["args"]["sdk_sha256"] == listing["sdk_sha256"]


def test_health_failure_remains_visible_and_blocks_runs(tmp_path, monkeypatch):
    manager = recorded_manager(tmp_path)

    def failed(*args, **kwargs):
        raise PluginError("dependency is damaged")

    monkeypatch.setattr(compute, "_process", failed)
    with pytest.raises(PluginError, match="dependency"):
        manager.check("annotation-metrics", job())
    assert manager.list_installed()[0]["health"] == "failed"
    with pytest.raises(PluginError, match="Check or reinstall"):
        manager.preflight("annotation-metrics", annotation_table(), {"annotations": "boxes"}, {}, "analysis")


@pytest.mark.skipif(os.name == "nt", reason="POSIX process-group regression")
def test_cancellation_kills_a_silent_worker_that_ignores_sigterm(tmp_path):
    current = job()
    ready = tmp_path / "ready"
    script = "import pathlib,signal,sys,time; signal.signal(signal.SIGTERM,signal.SIG_IGN); pathlib.Path(sys.argv[1]).touch(); time.sleep(60)"

    def cancel_when_ready():
        deadline = time.monotonic() + 5
        while not ready.exists() and time.monotonic() < deadline:
            time.sleep(.01)
        current.cancel.set()

    canceller = threading.Thread(target=cancel_when_ready)
    canceller.start()
    start = time.monotonic()
    with pytest.raises(PluginError, match="cancelled"):
        compute._process([sys.executable, "-I", "-c", script, str(ready)], cwd=tmp_path, job=current)
    canceller.join(timeout=5)
    assert ready.exists() and time.monotonic() - start < 10


def wait(current):
    deadline = time.monotonic() + 10
    while (current.status == "running" or current.finished is None) and time.monotonic() < deadline:
        time.sleep(.01)
    assert current.status != "running"
    return current


def test_published_result_survives_late_cancel_and_restart(tmp_path):
    registry = JobRegistry(tmp_path)

    def work(current):
        current.log.append("Saved version")
        current.committed = True
        current.cancel.set()
        return {"url": "saved-version"}

    current = wait(registry.start("compute-run", work, durable=True, context={"plugin": "annotation-metrics", "project": "people"}))
    assert current.status == "done"
    # The terminal checkpoint is written after the finished timestamp.
    deadline = time.monotonic() + 5
    path = tmp_path / f"{current.id}.json"
    while json.loads(path.read_text())["status"] == "running" and time.monotonic() < deadline:
        time.sleep(.01)
    restored = JobRegistry(tmp_path).get(current.id)
    assert restored.result == {"url": "saved-version"}
    assert restored.context == current.context and list(restored.log) == ["Saved version"]


def test_restart_marks_unfinished_job_interrupted_without_replaying(tmp_path):
    registry = JobRegistry(tmp_path)
    current = job()
    current.durable = True
    registry._checkpoint(current)
    restored = JobRegistry(tmp_path).get(current.id)
    assert restored.status == "failed" and restored.phase == "Interrupted"
    assert "restarted" in restored.error


@pytest.fixture
def compute_app(tmp_path, isolated_project, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    table = annotation_table()
    index = Index([isolated_project])
    index.refresh()
    hashed = password_hash("compute-test-password")
    access = SharedAccess({role: {"role": role, "password_hash": hashed} for role in ("admin", "reviewer", "annotator", "viewer")})
    app = create_app(index=index, config=granum.get_config(), access=access, licensing=Licensing.open(), allowed_hosts=["testserver"], serve_dashboard=False)
    manager = recorded_manager(tmp_path)
    monkeypatch.setattr(app.state.compute, "root", manager.root)
    return app, table, manager, index


@pytest.mark.parametrize("role", ["viewer", "annotator", "reviewer", "admin"])
def test_compute_role_policy(role):
    for action in ("install", "check", "uninstall", "run"):
        permitted = role == "admin" or role == "reviewer" and action == "run"
        if permitted:
            SharedAccess.authorize(Principal(role, role), "POST", f"/api/compute/{action}")
        else:
            with pytest.raises(HTTPException) as denied:
                SharedAccess.authorize(Principal(role, role), "POST", f"/api/compute/{action}")
            assert denied.value.status_code == 403


def test_compute_handlers_preserve_boundaries_context_and_published_results(compute_app, monkeypatch):
    """Direct handler coverage; HTTP/middleware integration has its own test below."""
    app, table, manager, index = compute_app
    endpoints = {route.path: route.endpoint for route in app.routes if hasattr(route, "endpoint")}
    payload = {"plugin": "annotation-metrics", "revision": manager.installed("annotation-metrics")["revision"],
               "table": str(table.url), "inputs": {"annotations": "boxes"}, "prefix": "analysis"}
    token = principal.set(Principal("reviewer", "reviewer"))
    try:
        catalogue = endpoints["/api/compute"]()
        assert catalogue["can_run"] and not catalogue["can_manage"]
        for update, status in (({"revision": "f" * 64}, 409), ({"table": "/etc"}, 403)):
            with pytest.raises(HTTPException) as rejected:
                endpoints["/api/compute/run"](ComputeRequest(**{**payload, **update}))
            assert rejected.value.status_code == status

        def publish(*args, **kwargs):
            args[5].committed = True
            return {"url": str(table.url), "project": "people"}

        def index_failure(**kwargs):
            raise OSError("index unavailable")

        monkeypatch.setattr(app.state.compute, "run", publish)
        monkeypatch.setattr(index, "refresh", index_failure)
        response = endpoints["/api/compute/run"](ComputeRequest(**payload))
        current = wait(app.state.jobs.get(response["id"]))
        assert current.status == "done" and current.result["url"] == str(table.url)
        assert "index refresh failed" in "\n".join(current.log)
        assert endpoints["/api/compute/jobs"]()[0]["context"]["table"] == str(table.url)
        endpoints["/api/jobs/{job_id}/cancel"](current.id)
        assert not current.cancel.is_set()
        managed = Job(id="fedcba987654", kind="compute-install")
        app.state.jobs._jobs[managed.id] = managed
        with pytest.raises(HTTPException) as denied:
            endpoints["/api/jobs/{job_id}/cancel"](managed.id)
        assert denied.value.status_code == 403 and not managed.cancel.is_set()
    finally:
        principal.reset(token)


@pytest.mark.parametrize("limits", [WorkflowLimits(rows=1), WorkflowLimits(uncompressed_bytes=1)])
def test_compute_handler_honors_service_resource_budgets(compute_app, limits):
    _, table, manager, index = compute_app
    app = create_app(index=index, config=granum.get_config(), limits=limits, licensing=Licensing.open(), serve_dashboard=False)
    app.state.compute.root = manager.root
    endpoint = next(route.endpoint for route in app.routes if route.path == "/api/compute/run")
    with pytest.raises(HTTPException) as refused:
        endpoint(ComputeRequest(plugin="annotation-metrics", revision=manager.installed("annotation-metrics")["revision"],
                                table=str(table.url), inputs={"annotations": "boxes"}))
    assert refused.value.status_code == 413
    assert not any(current.kind == "compute-run" for current in app.state.jobs.all())


def test_compute_api_permissions_revision_and_source_boundaries(compute_app, monkeypatch):
    app, table, manager, _ = compute_app
    api = TestClient(app, base_url="https://testserver")
    payload = {"plugin": "annotation-metrics", "revision": manager.installed("annotation-metrics")["revision"],
               "table": str(table.url), "inputs": {"annotations": "boxes"}, "prefix": "analysis"}
    auth = ("reviewer", "compute-test-password")
    assert api.get("/api/compute", auth=auth).json()["can_run"] is True
    assert api.get("/api/compute", auth=auth).json()["can_manage"] is False
    assert api.post("/api/compute/install", auth=auth, json={}).status_code == 403
    assert api.post("/api/compute/run", auth=("viewer", auth[1]), json=payload).status_code == 403
    assert api.post("/api/compute/run", auth=auth, json={**payload, "revision": "f" * 64}).status_code == 409
    assert api.post("/api/compute/run", auth=auth, json={**payload, "table": "/etc"}).status_code == 403
    monkeypatch.setattr(app.state.compute, "run", lambda *args, **kwargs: {"url": str(table.url), "project": "people"})
    response = api.post("/api/compute/run", auth=auth, json=payload)
    assert response.status_code == 200, response.text
    current = wait(app.state.jobs.get(response.json()["id"]))
    assert current.status == "done" and current.context["table"] == str(table.url)
    assert api.get("/api/compute/jobs", auth=auth).json()[0]["context"]["project"] == "people"
    managed = Job(id="fedcba987654", kind="compute-install")
    app.state.jobs._jobs[managed.id] = managed
    assert api.post(f"/api/jobs/{managed.id}/cancel", auth=auth).status_code == 403
    assert not managed.cancel.is_set()
    assert api.post(f"/api/jobs/{managed.id}/cancel", auth=("admin", auth[1])).status_code == 200
