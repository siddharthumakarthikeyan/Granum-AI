"""Reproducible local POC on existing real data; preserves sources and old results.

No downloads, new model training, HTTP transport, desktop launch or client outreach.
Recorded model predictions are explicitly distinguished from fresh workflow checks.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import platform
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import granum
from granum.compute.contracts import FAILURE_DISCOVERY
from granum.compute.manager import PluginManager, atomic_json
from granum.formats.coco import export_coco
from granum.importing import PreflightError, Source, import_coco, run_preflight
from granum.importing.preflight import Cancelled
from granum.service.jobs import Job


def digest(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def job():
    return Job(id="0123456789ab", kind="compute-run")


def equivalent(left, right):
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(equivalent(left[key], right[key]) for key in left)
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(equivalent(a, b) for a, b in zip(left, right))
    if type(left) in (float, int) and type(right) in (float, int):
        return math.isclose(left, right, rel_tol=0, abs_tol=1e-8)
    return left == right


def roundtrip(table, destination, image_folder):
    path = export_coco(table, destination, weight_threshold=None)
    reread = granum.Table.from_coco(path, image_folder, project_name="roundtrip", dataset_name=table.project_name, table_name=table.name)
    before, after = table.to_arrow(), reread.to_arrow()
    for column in ("image", "image_id", "bbs", "coco_image"):
        left, right = before.column(column).to_pylist(), after.column(column).to_pylist()
        if column == "coco_image":
            left, right = [json.loads(v) for v in left], [json.loads(v) for v in right]
        if not equivalent(left, right):
            raise AssertionError(f"Roundtrip changed {table.project_name}/{table.name}: {column}")
    return {"rows": len(table), "sha256": digest(path), "geometry_ids_media_and_image_metadata_preserved": True, "coordinate_tolerance": 1e-8}


def real_dataset(name, sources, output, manager):
    started = time.perf_counter()
    original = {source.annotations: digest(source.annotations) for source in sources}
    report = run_preflight(sources, media="full")
    atomic_json(output / f"{name}-preflight.json", report.to_dict())
    # Keep source annotations where the existing preflight offers that explicit
    # option. No label correction or reviewer judgment is claimed by this POC.
    choices = {finding.code: "keep" for finding in report.findings if any(option.id == "keep" for option in finding.options)}
    imported = import_coco(report, project_name=name, dataset_name="images", resolutions=choices)
    result = {"source_sha256": original, "images": report.summary["images"], "annotations": report.summary["boxes"],
              "preflight_verdict": report.verdict, "findings": [{"code": f.code, "severity": f.severity, "count": f.count} for f in report.findings],
              "effects": imported.effects, "tables": imported.tables, "roundtrips": {}}
    tables = [granum.Table.from_url(item["url"]) for item in imported.tables]
    for table in tables:
        source_folder = next(source.image_folder for source in sources if source.split == table.name)
        result["roundtrips"][table.name] = roundtrip(table, output / "exports" / f"{name}-{table.name}.json", source_folder)
    source = tables[0]
    source_rows = source.to_arrow()
    computed = manager.run("annotation-metrics", source, {"annotations": "bbs"}, {}, "poc", job())
    derived = granum.Table.from_url(computed["url"])
    assert derived.to_arrow().select(source_rows.column_names).equals(source_rows)
    assert granum.Table.from_url(source.url).to_arrow().equals(source_rows)
    columns = derived.to_arrow().select(["poc_object_count", "poc_small_object_count", "poc_border_touch_count"]).to_pydict()
    result["analysis"] = {"source": str(source.url), "derived": str(derived.url), "rows": len(derived),
                          "small_objects": sum(columns["poc_small_object_count"]), "border_touches": sum(columns["poc_border_touch_count"]),
                          "maximum_objects_in_one_image": max(columns["poc_object_count"], default=0),
                          "source_and_row_identity_unchanged": True}
    edited = derived.apply_edits(values={"weight": {0: .5}})
    assert granum.Table.from_url(derived.url)[0]["weight"] == 1.0
    assert granum.Table.from_url(edited.url)[0]["weight"] == .5
    result["immutable_edit"] = {"source": str(derived.url), "edited": str(edited.url), "original_preserved": True,
                                "purpose": "Controlled write/reopen exercise, not a human label correction."}
    assert original == {source.annotations: digest(source.annotations) for source in sources}
    result["source_files_unchanged"] = True
    result["wall_seconds"] = round(time.perf_counter() - started, 3)
    return result


def discovery(coco, manifest, output, manager):
    prior_path = coco / "results" / "report.json"
    prior = json.loads(prior_path.read_text())
    # Predeclared run: no selection of the best seed or best confirmation result.
    run_record = next(record for record in prior["runs"] if record["condition"] == "uniform" and record["seed"] == 0)
    run = granum.Run.from_url(run_record["run_url"])
    metrics = [table for table in run.metrics_tables() if table.constants.get("split") == "test"]
    if len(metrics) != 1:
        raise ValueError("Expected one frozen test-metrics table for uniform seed 0")
    table = metrics[0]
    source = table.input_table()
    source_rows, measured = source.to_arrow().to_pylist(), table.to_arrow().to_pylist()
    if {row["example_id"] for row in measured} != set(range(len(source_rows))) or len(measured) != len(source_rows):
        raise ValueError("Recorded predictions do not cover each source sample exactly once")
    by_id = {row["example_id"]: row for row in measured}
    identities = {row["id"]: row["sha256"] for row in manifest["images"] if row["split"] == "test"}
    keys = [identities[row["image_id"]] for row in source_rows]
    if len(set(keys)) != len(keys):
        raise ValueError("Repeated media identity in diagnostic partitions")
    discovery_keys = set(sorted(keys)[:len(keys) // 2])
    observations = {key: [] for key in ("sample_key", "partition", "error", "object_count", "smallest_relative_area")}
    for row, key, at in zip(source_rows, keys, range(len(source_rows))):
        geometry = row["bbs"]
        boxes = [box for box in geometry["instances"] if not box.get("iscrowd")]
        areas = [(b["vertices"][2] - b["vertices"][0]) * (b["vertices"][3] - b["vertices"][1]) / (geometry["width"] * geometry["height"]) for b in boxes]
        observations["sample_key"].append(key)
        observations["partition"].append("discovery" if key in discovery_keys else "confirmation")
        observations["error"].append(bool(by_id[at]["fp"] > 0 or by_id[at]["fn"] > 0))
        observations["object_count"].append(len(boxes))
        observations["smallest_relative_area"].append(min(areas) if areas else None)
    inputs = granum.Table.from_dict_data(observations, project_name="coco-people-poc", dataset_name="frozen-model-diagnostics", table_name="observations")
    result = manager.run("failure-discovery", inputs, {"error": "error", "partition": "partition", "sample_key": "sample_key",
        "feature_a": "object_count", "feature_b": "smallest_relative_area"}, {}, "discovered", job())
    atomic_json(output / "discovery-evidence.json", result)
    return {"prior_report_sha256": digest(prior_path), "recorded_run": str(run.url),
            "recorded_metrics_sha256": digest(Path(table.url.path) / "row_cache.parquet"),
            "source": str(inputs.url), "result": result, "parameters": FAILURE_DISCOVERY.values({}),
            "outcome": "At least one false positive or false negative at recorded operating confidence 0.25.",
            "partition_rule": "Sort unique image SHA-256 values; first half discovery, remaining half confirmation.",
            "qualification": "Fresh analysis of previously recorded model predictions. No fresh inference, training or final model-selection test. Statistical independence beyond unique media has not been verified.",
            "previous_training_experiment": {"source": str(prior_path), "paired_seeds": 3,
                "mean_ap_delta": prior["selection_effect"]["mean_ap_delta"],
                "runs": [{"name": r["name"], "condition": r["condition"], "seed": r["seed"], "AP": r["official_coco"]["AP"]} for r in prior["runs"]]}}


def faults(output, source_image):
    folder = output / "fault-fixtures"
    folder.mkdir()
    base = {"images": [{"id": 1, "file_name": str(source_image), "width": 640, "height": 480}],
            "categories": [{"id": 1, "name": "person"}],
            "annotations": [{"id": 1, "image_id": 1, "category_id": 1, "bbox": [1, 1, 20, 20]}]}
    results = []
    for name, mutate in (
        ("non-object-annotation", lambda d: d["annotations"].append(None)),
        ("ambiguous-category", lambda d: d["categories"].append({"id": 1, "name": "car"})),
        ("invalid-dimensions", lambda d: d["images"][0].update(width=[])),
        ("invalid-id", lambda d: d["annotations"][0].update(id=[])),
    ):
        document = copy.deepcopy(base)
        mutate(document)
        path = folder / f"{name}.json"
        atomic_json(path, document)
        before = digest(path)
        report = run_preflight([Source("train", str(path))], media="none")
        assert report.verdict == "block"
        try:
            import_coco(report, project_name=f"must-not-publish-{name}")
        except PreflightError:
            pass
        else:
            raise AssertionError("Malformed import unexpectedly published")
        assert digest(path) == before
        results.append({"case": name, "outcome": "refused before publication", "source_preserved": True})
    path = folder / "corrupt-and-missing.json"
    corrupt = folder / "broken.png"
    corrupt.write_bytes(b"corrupt image fixture")
    document = copy.deepcopy(base)
    document["images"] = [{"id": 1, "file_name": str(corrupt), "width": 20, "height": 20},
                          {"id": 2, "file_name": str(folder / "missing.png"), "width": 20, "height": 20}]
    atomic_json(path, document)
    report = run_preflight([Source("train", str(path))])
    assert report.finding("media.missing").count == report.finding("media.unreadable").count == 1
    results.append({"case": "corrupt-and-missing-media", "outcome": "both reported with explicit repair choices", "source_preserved": True})
    cancel = threading.Event()
    cancel.set()
    try:
        run_preflight([Source("train", str(path))], cancel=cancel)
    except Cancelled:
        results.append({"case": "cancellation", "outcome": "stopped before publication", "source_preserved": True})
    else:
        raise AssertionError("Cancellation ignored")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--coco", type=Path, default=Path("data/qualification/coco-person"))
    parser.add_argument("--aerial", type=Path, required=True, help="Existing crowded aerial COCO dataset with train/valid folders")
    parser.add_argument("--output", type=Path, required=True, help="New output folder; existing evidence is never overwritten")
    args = parser.parse_args()
    coco, aerial, output = args.coco.resolve(), args.aerial.resolve(), args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    granum.set_config(granum.Config.load(overrides={"project-root-url": str(output / "workspace")}, use_config_files=False, use_env=False))
    from granum.licensing import Licensing, set_licensing

    set_licensing(Licensing.open())
    report = {"created_utc": datetime.now(timezone.utc).isoformat(), "status": "running",
              "python": sys.version.split()[0], "platform": platform.platform(), "output": str(output),
              "scope": "Internal technical POC; no desktop/HTTP qualification or competitive ranking.", "datasets": {}}
    try:
        print("Verifying existing COCO media against its recorded source manifest", flush=True)
        manifest = json.loads((coco / "manifest.json").read_text())
        for record in manifest["images"]:
            if digest(coco / record["path"]) != record["sha256"]:
                raise ValueError(f"Source media changed: {record['path']}")
        report["coco_manifest"] = {"sha256": digest(coco / "manifest.json"), "media_verified": len(manifest["images"])}
        manager = PluginManager(str(output / "workspace"), root=output / "compute", catalogues=[])
        for identifier in ("annotation-metrics", "failure-discovery"):
            revision = next(p["revision"] for p in manager.catalogue()["plugins"] if p["id"] == identifier)
            manager.install(identifier, revision, job())
        for name, sources in (
            ("coco-people-poc", [Source(split, str(coco / f"{split}.json"), str(coco / "images" / ("val2017" if split == "test" else "train2017"))) for split in ("train", "valid", "test")]),
            ("crowded-aerial-poc", [Source(split, str(aerial / split / "_annotations.coco.json"), str(aerial / split)) for split in ("train", "valid")]),
        ):
            print(f"Preflight, import, roundtrip, compute and immutable edit: {name}", flush=True)
            report["datasets"][name] = real_dataset(name, sources, output, manager)
            atomic_json(output / "report.json", report)
        print("Automatic failure discovery on frozen COCO predictions", flush=True)
        report["discovery"] = discovery(coco, manifest, output, manager)
        print("Malformed data and cancellation exercises", flush=True)
        report["fault_cases"] = faults(output, coco / manifest["images"][0]["path"])
        from granum.core.index import Index
        from granum.service.app import create_app

        index = Index([output / "workspace"])
        index.refresh()
        app = create_app(index=index, serve_dashboard=False)
        endpoints = {route.path: route.endpoint for route in app.routes if hasattr(route, "endpoint")}
        began = time.perf_counter()
        summaries = endpoints["/api/projects/summary"]()
        galleries = {name: len(endpoints["/api/images"](project=name, dataset="images")["images"]) for name in report["datasets"]}
        report["direct_handlers"] = {"project_summaries": len(summaries["projects"]), "gallery_images": galleries,
                                     "wall_seconds": round(time.perf_counter() - began, 3), "http_transport_tested": False}
        report["remaining_release_gates"] = ["HTTP/middleware and real Electron UI on permitted hosts", "Fresh Linux and Windows installer/upgrade qualification",
            "SSO, remote scheduling, video, point clouds and retrieval workflows", "Broader GPU/task qualification and independent reviewer usefulness study",
            "Signing, distribution and a scoped customer pilot"]
        report["status"] = "passed"
    except Exception as exc:
        report["status"], report["failure"] = "failed", f"{type(exc).__name__}: {exc}"
        raise
    finally:
        report["code_sha256"] = {str(Path(module.__file__).resolve()): digest(module.__file__)
                                 for name, module in list(sys.modules.items()) if name.startswith(("granum.", "granum_compute_sdk"))
                                 and getattr(module, "__file__", "") and str(module.__file__).endswith(".py")}
        report["runner_sha256"] = digest(__file__)
        atomic_json(output / "report.json", report)
    print(json.dumps({"status": report["status"], "report": str(output / "report.json"),
                      "real_images": sum(d["images"] for d in report["datasets"].values()),
                      "confirmed_review_groups": report["discovery"]["result"]["summary"]["review_groups"]}), flush=True)


if __name__ == "__main__":
    main()
