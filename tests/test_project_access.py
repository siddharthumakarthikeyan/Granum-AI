"""Project isolation through real storage and direct handlers; no HTTP transport here."""
import base64
import json
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi import HTTPException
from PIL import Image
from starlette.requests import Request
from typer.testing import CliRunner

import granum
from granum import Run, Table
from granum.cli.main import app as cli
from granum.core.access import ProjectAccessError, ProjectPolicy, project_policy
from granum.core.index import Index
from granum.core.layout import ProjectLayout
from granum.core.schemas import ImageSchema
from granum.importing import Source, run_preflight
from granum.service.app import ImportRequest, PreflightRequest, create_app
from granum.service.auth import Principal, SharedAccess, password_hash, principal
from granum.service.jobs import JobRegistry
from granum.service.scoped_index import ScopedIndex


@contextmanager
def account(name="alice", projects=("alpha",), roots=()):
    actor = Principal(name, "reviewer", frozenset(projects), tuple(map(str, roots)))
    identity = principal.set(actor)
    scope = project_policy.set(ProjectPolicy(granum.get_config().project_root, actor.projects))
    try:
        yield project_policy.get()
    finally:
        project_policy.reset(scope)
        principal.reset(identity)


def finish(job):
    deadline = time.monotonic() + 10
    while job.finished is None:
        assert time.monotonic() < deadline, f"Job did not finish: {job.to_dict()}"
        time.sleep(0.005)
    return job


@pytest.fixture
def workspace(isolated_project, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    data = tmp_path / "data"
    tables = {}
    for project, color in (("alpha", "red"), ("alphabet", "blue")):
        folder = data / project
        folder.mkdir(parents=True)
        path = folder / "image.png"
        Image.new("RGB", (16, 16), color).save(path)
        tables[project] = Table.from_dict_data(
            {"image": [str(path)], "label": [project]},
            schema={"image": ImageSchema(sample_type="url")},
            project_name=project, dataset_name="photos", table_name="train",
        )
    hashed = password_hash("project-test-password")
    access = SharedAccess({"admin": {"role": "admin", "password_hash": hashed},
                           "alice": {"role": "reviewer", "password_hash": hashed, "projects": ["alpha"]},
                           "bob": {"role": "reviewer", "password_hash": hashed, "projects": ["alphabet"]}})
    index = Index([isolated_project])
    index.refresh()
    app = create_app(index=index, config=granum.get_config(), access=access,
                     data_roots=[str(data)], serve_dashboard=False)
    endpoints = {route.path: route.endpoint for route in app.routes if hasattr(route, "endpoint")}
    return app, endpoints, tables, data, index


def test_index_lists_only_granted_projects_and_refresh_preserves_others(workspace):
    app, endpoints, tables, _, index = workspace
    with account() as scope:
        assert [p["name"] for p in endpoints["/api/projects"]()["projects"]] == ["alpha"]
        assert scope.touched == set()  # Filtering does not add unrelated job dependencies.
        assert [p["name"] for p in endpoints["/api/projects/summary"]()["projects"]] == ["alpha"]
        assert [p["name"] for p in endpoints["/api/library"]()["projects"]] == ["alpha"]
        assert endpoints["/api/access"]()["projects"] == ["alpha"]
        assert app.state.index.get(tables["alphabet"].url) is None
        assert app.state.index.refresh(force=True).objects_found == 1
        assert endpoints["/api/stats"]()["cache"] == {}
    assert len(index.entries()) == 2
    with account(projects=()):
        assert endpoints["/api/projects"]()["projects"] == []
        assert endpoints["/api/health"]()["roots"] == []


def test_private_objects_and_already_materialized_tables_are_refused(workspace):
    _, endpoints, tables, _, _ = workspace
    private = tables["alphabet"]
    private.to_arrow()
    with account():
        assert len(Table.from_url(tables["alpha"].url)) == 1
        for operation in (lambda: Table.from_url(private.url), lambda: private.to_arrow(),
                          lambda: endpoints["/api/table"](url=str(private.url)),
                          lambda: ProjectLayout(granum.get_config().project_root).dataset("alphabet", "photos")):
            with pytest.raises(ProjectAccessError):
                operation()


def test_foreign_metrics_links_cannot_be_hidden_by_a_warm_run_cache(workspace):
    _, endpoints, tables, _, index = workspace
    run = granum.init("alpha", "linked")
    run.add_metrics({"example_id": [0], "loss": [2.0]}, foreign_table_url=tables["alphabet"].url)
    index.refresh(force=True)
    endpoints["/api/run"](url=str(run.url))  # Administrator warms the cache.
    with account():
        with pytest.raises(HTTPException) as denied:
            endpoints["/api/run"](url=str(run.url))
        assert denied.value.status_code in (403, 404)
        with pytest.raises(ProjectAccessError):
            Run.from_url(run.url).metrics_tables()


def test_media_cache_cannot_cross_accounts(workspace):
    _, endpoints, tables, _, _ = workspace
    media = endpoints["/api/media"]
    public = tables["alpha"][0]["image"]
    private = tables["alphabet"][0]["image"]
    expected = media(url=private, size=None, project=None, dataset=None).body
    with account():
        assert media(url=public, size=None, project=None, dataset=None).body != expected
        with pytest.raises(HTTPException) as denied:
            media(url=private, size=None, project=None, dataset=None)
        assert denied.value.status_code == 403
    with account("bob", ("alphabet",)):
        assert media(url=private, size=None, project=None, dataset=None).body == expected
        with pytest.raises(HTTPException):
            media(url=public, size=None, project=None, dataset=None)
    with account():
        assert media(url=public, size=None, project=None, dataset=None).body


def test_symlinked_project_dataset_and_row_cache_cannot_escape_grants(workspace, tmp_path):
    _, _, tables, _, _ = workspace
    root = granum.get_config().project_root
    alias = root / "projects" / "alias"
    try:
        Path(alias.path).symlink_to((root / "projects" / "alphabet").path, target_is_directory=True)
    except OSError:
        pytest.skip("Creating symlinks requires platform privileges")
    linked = root / "projects" / "alpha" / "datasets" / "linked"
    Path(linked.path).symlink_to((root / "projects" / "alphabet" / "datasets" / "photos").path, target_is_directory=True)
    table = tables["alpha"]
    rows = Path((table.url / "row_cache.parquet").path)
    rows.unlink()
    rows.symlink_to((tables["alphabet"].url / "row_cache.parquet").path)
    with account(projects=("alpha", "alias")):
        with pytest.raises(ProjectAccessError):
            ProjectLayout(root).project("alias")
        with pytest.raises(ProjectAccessError):
            ProjectLayout(root).dataset("alpha", "linked")
        with pytest.raises(ProjectAccessError):
            table.to_arrow()


def test_job_scope_and_owner_survive_restart_and_workers_keep_the_policy(tmp_path):
    jobs = JobRegistry(tmp_path / "jobs")
    with account():
        project = finish(jobs.start("compute-run", lambda _: {"project": "alpha"}, durable=True, context={"project": "alpha"}))
        private = finish(jobs.start("preflight", lambda _: {"private": True}, durable=True))
        forbidden = finish(jobs.start("compute-run", lambda _: ProjectLayout(granum.get_config().project_root).project("alphabet"), durable=True))
        assert forbidden.status == "failed"
    # Wait for durable terminal checkpoints, which may finish just after job.finished.
    deadline = time.monotonic() + 5
    while jobs._active:
        assert time.monotonic() < deadline
        time.sleep(0.005)
    restored = JobRegistry(tmp_path / "jobs")
    with account("colleague"):
        assert restored.get_visible(project.id).result == {"project": "alpha"}
        assert restored.get_visible(private.id) is None
    with account("bob", ("alphabet",)):
        assert restored.all_visible() == []
    with account():
        assert restored.get_visible(private.id).result == {"private": True}
    with account(projects=()):
        assert restored.all_visible() == []


def test_unrelated_jobs_cannot_be_read_or_cancelled(workspace):
    app, endpoints, _, _, _ = workspace
    release = threading.Event()
    with account("bob", ("alphabet",)):
        job = app.state.jobs.start("compute-run", lambda _: release.wait(10), context={"project": "alphabet"})
    try:
        with account():
            for path in ("/api/jobs/{job_id}", "/api/jobs/{job_id}/cancel"):
                with pytest.raises(HTTPException) as denied:
                    endpoints[path](job.id)
                assert denied.value.status_code == 404
            assert not job.cancel.is_set()
    finally:
        release.set()
        finish(job)


def write_coco(folder, filename="image.png"):
    path = folder / "annotations.coco.json"
    path.write_text(json.dumps({"images": [{"id": 1, "file_name": filename, "width": 16, "height": 16}],
                                "annotations": [], "categories": [{"id": 0, "name": "person"}]}))
    return path


def test_assigned_import_folders_do_not_discover_sibling_datasets(workspace):
    _, endpoints, _, data, _ = workspace
    write_coco(data / "alpha")
    write_coco(data / "alphabet")
    with account(roots=(data / "alpha",)):
        result = endpoints["/api/import/browse"](path=str(data / "alpha"))
        assert result["parent"] is None
        assert len(result["detected"]) == 1
        assert result["detected"][0]["annotations"].startswith(str(data / "alpha") + "/")
        with pytest.raises(HTTPException):
            endpoints["/api/import/browse"](path=str(data / "alphabet"))
    with account():
        assert endpoints["/api/import/browse"](path=None)["entries"] == []


@pytest.mark.parametrize("media", ["full", "sample", "none"])
def test_media_authorized_before_any_decode_even_metadata_only(tmp_path, monkeypatch, media):
    path = write_coco(tmp_path, "../private.png")
    opened = []
    monkeypatch.setattr("granum.importing.preflight._check_media", lambda *args: opened.append(True))
    def reject(url):
        raise ProjectAccessError("outside assigned data")
    with pytest.raises(ProjectAccessError):
        run_preflight([Source("train", str(path))], media=media, validate_media=reject)
    assert not opened


def test_import_succeeds_in_assigned_project_and_rejects_escaping_media(workspace):
    app, endpoints, _, data, _ = workspace
    path = write_coco(data / "alpha")
    with account(roots=(data / "alpha",)):
        request = PreflightRequest(sources=[{"split": "train", "annotations": str(path)}])
        accepted = endpoints["/api/import/preflight"](request)
        checked = finish(app.state.jobs.get(accepted["id"]))
        assert checked.status == "done", checked.error
        with pytest.raises(ProjectAccessError):
            endpoints["/api/import/commit"](ImportRequest(preflight_job=checked.id, project_name="alphabet", dataset_name="new"))
        committed = endpoints["/api/import/commit"](ImportRequest(preflight_job=checked.id, project_name="alpha", dataset_name="new"))
        result = finish(app.state.jobs.get(committed["id"]))
        assert result.status == "done", result.error
        write_coco(data / "alpha", "../alphabet/image.png")
        checked = finish(app.state.jobs.get(endpoints["/api/import/preflight"](request)["id"]))
        assert checked.status == "failed" and "outside" in checked.error


def test_registry_authentication_and_cli_grants(tmp_path):
    hashed = password_hash("project-test-password")
    users = {"admin": {"role": "admin", "password_hash": hashed},
             "alice": {"role": "reviewer", "password_hash": hashed, "projects": ["alpha"], "data_roots": [str(tmp_path)]}}
    access = SharedAccess(users)
    header = base64.b64encode(b"alice:project-test-password")
    request = Request({"type": "http", "scheme": "https", "path": "/", "headers": [(b"authorization", b"Basic " + header)], "server": ("localhost", 443)})
    assert access.authenticate(request).projects == frozenset({"alpha"})
    path = tmp_path / "access.json"
    path.write_text(json.dumps({"version": 1, "users": users}))
    path.chmod(0o600)
    result = CliRunner().invoke(cli, ["access", "set-projects", "alice", "--file", str(path), "--project", "alphabet"])
    assert result.exit_code == 0, result.output
    updated = SharedAccess.from_file(path).users["alice"]
    assert updated["password_hash"] == hashed and updated["projects"] == ["alphabet"]
    assert updated["data_roots"] == []
    for grant in (["../alpha"], [""], "alpha", 7):
        with pytest.raises(ValueError):
            SharedAccess({**users, "alice": {**users["alice"], "projects": grant}})
    with pytest.raises(ValueError, match="administrators"):
        SharedAccess({"admin": {**users["admin"], "projects": []}})


def test_index_scope_is_context_local(workspace):
    from concurrent.futures import ThreadPoolExecutor

    _, _, _, _, original = workspace
    index = ScopedIndex(original)
    def read(name):
        with account(name, (name,)):
            return {entry.project_name for entry in index.entries()}
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert list(pool.map(read, ["alpha", "alphabet"] * 4)) == [{"alpha"}, {"alphabet"}] * 4


def test_transitive_foreign_links_and_cycles_fail_closed(workspace):
    from granum.core.objects.base import write_object_payload

    _, endpoints, tables, _, index = workspace
    parent = tables["alpha"]
    child = parent.apply_edits(values={"weight": {0: .5}})
    write_object_payload(parent.url, {**parent.to_dict(), "parents": [str(tables["alphabet"].url)]})
    index.refresh(force=True)
    with account():
        assert endpoints["/api/projects"]()["projects"] == []
        with pytest.raises(ProjectAccessError):
            Table.from_url(child.url)
    write_object_payload(parent.url, {**parent.to_dict(), "parents": [str(child.url)]})
    with account():
        with pytest.raises(ProjectAccessError, match="cyclic"):
            Table.from_url(child.url)


def test_long_revision_histories_do_not_exhaust_the_python_stack(isolated_project):
    parent = None
    for number in range(1100):
        location = Path(isolated_project) / "projects" / "alpha" / "revisions" / str(number)
        location.mkdir(parents=True)
        payload = {"project_name": "alpha", "parents": [str(parent)] if parent else []}
        (location / "object.granum.json").write_text(json.dumps(payload))
        parent = location
    with account() as policy:
        policy.object(granum.Url(parent), payload)
        assert len(policy._verified_links) == 1100


def test_project_access_http(workspace):
    """Full middleware integration for CI/hosts that permit TestClient's socket pair."""
    from fastapi.testclient import TestClient

    app, _, tables, _, _ = workspace
    api = TestClient(app, base_url="https://localhost")
    password = "project-test-password"
    own, other = tables["alpha"], tables["alphabet"]
    assert api.get("/api/projects", auth=("alice", password)).json()["projects"] == [{"name": "alpha", "tables": 1, "runs": 0}]
    assert api.get("/api/table", params={"url": str(own.url)}, auth=("alice", password)).status_code == 200
    assert api.get("/api/table", params={"url": str(other.url)}, auth=("alice", password)).status_code in (403, 404)
    image = other[0]["image"]
    assert api.get("/api/media", params={"url": image}, auth=("admin", password)).status_code == 200
    assert api.get("/api/media", params={"url": image}, auth=("alice", password)).status_code == 403
    response = api.get("/api/media", params={"url": image}, auth=("bob", password))
    assert response.status_code == 200 and response.headers["cache-control"] == "private, no-store"
