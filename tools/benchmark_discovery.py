"""Measure one bounded discovery workload; synthetic rows are not real-data evidence."""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import threading
import time
from pathlib import Path

import psutil

import granum
from granum.compute.contracts import PluginError
from granum.compute.manager import PluginManager, atomic_json
from granum.service.jobs import Job


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=100_000)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not 1000 <= args.rows <= 100_000:
        parser.error("rows must be between 1,000 and 100,000")
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    granum.set_config(granum.Config.load(overrides={"project-root-url": str(root / "workspace")}, use_env=False, use_config_files=False))
    from granum.licensing import Licensing, set_licensing

    set_licensing(Licensing.open())
    rng = random.Random(98213)
    columns = {key: [] for key in ("sample_key", "partition", "error", "feature_a", "feature_b")}
    for at in range(args.rows):
        camera, light = rng.randrange(10), rng.randrange(10)
        values = (str(at), "discovery" if at < args.rows // 2 else "confirmation",
                  rng.random() < (.8 if camera == 3 and light == 7 else .05), str(camera), str(light))
        for name, value in zip(columns, values):
            columns[name].append(value)
    source = granum.Table.from_dict_data(columns, project_name="synthetic-scale", dataset_name="diagnostics")
    row_cache = Path(source.url.path) / "row_cache.parquet"
    checksum = hashlib.sha256(row_cache.read_bytes()).hexdigest()
    manager = PluginManager(str(root / "workspace"), root=root / "compute", catalogues=[])
    revision = next(p["revision"] for p in manager.catalogue()["plugins"] if p["id"] == "failure-discovery")
    manager.install("failure-discovery", revision, Job(id="0123456789ab", kind="compute-install"))
    process, stop = psutil.Process(), threading.Event()
    peak = [0]
    def sample_memory():
        while not stop.is_set():
            total = 0
            for candidate in [process, *process.children(recursive=True)]:
                try:
                    total += candidate.memory_info().rss
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
            peak[0] = max(peak[0], total)
            stop.wait(.05)
    monitor = threading.Thread(target=sample_memory, daemon=True)
    monitor.start()
    began = time.perf_counter()
    try:
        result = manager.run("failure-discovery", source, {name: name for name in columns}, {}, "measured",
                             Job(id="fedcba987654", kind="compute-run"), revision=revision)
    finally:
        elapsed = time.perf_counter() - began
        stop.set()
        monitor.join()
    derived = granum.Table.from_url(result["url"])
    assert derived.to_arrow().select(source.columns).equals(source.to_arrow())
    assert hashlib.sha256(row_cache.read_bytes()).hexdigest() == checksum
    too_large = granum.Table.from_dict_data({"value": list(range(100_001))}, project_name="synthetic-scale", dataset_name="over-limit")
    try:
        manager.preflight("failure-discovery", too_large, {name: name for name in columns}, {}, "refused")
    except PluginError as exc:
        refusal = str(exc)
        assert "100,000" in refusal and "rows" in refusal, refusal
    else:
        raise AssertionError("Over-limit table was unexpectedly accepted")
    report = {"scope": "Synthetic scale workload, not an accuracy or real-dataset benchmark", "rows": args.rows, "seed": 98213,
              "wall_seconds": round(elapsed, 3), "sampled_peak_process_tree_rss_bytes": peak[0],
              "memory_scope": "Sum of parent/child RSS sampled every 50 ms during analysis; includes host source materialization; shared pages can be double-counted.",
              "source_sha256": checksum, "plugin_revision": revision, "source_and_identity_preserved": True,
              "conditions_searched": result["summary"]["conditions_searched"], "review_groups": result["summary"]["review_groups"],
              "over_limit_refusal": refusal, "result": result,
              "limits": "One local run. Does not qualify concurrent users, arbitrary data shapes, HTTP, desktop rendering or remote workers."}
    atomic_json(root / "report.json", report)
    print(json.dumps({key: report[key] for key in ("rows", "wall_seconds", "sampled_peak_process_tree_rss_bytes", "conditions_searched", "review_groups", "over_limit_refusal")}))


if __name__ == "__main__":
    main()
