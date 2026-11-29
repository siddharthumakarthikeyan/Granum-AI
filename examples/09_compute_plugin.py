"""Build an offline catalogue for an independent numeric-outlier plugin.

    python examples/09_compute_plugin.py /tmp/granum-example-catalogue

Set GRANUM_COMPUTE_CATALOGS to the printed catalogue path before starting the
service. Install "Robust numeric outliers" in Compute, then map a numeric column.
This example needs only Python's standard library and the bundled compute SDK.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
import statistics
import zipfile
from pathlib import Path

from granum_compute_sdk import Context, Result


def run(context: Context) -> Result:
    """Rank unusual metric values using median absolute deviation (MAD).

    A high score is a review signal, not proof of a label or prediction error.
    Losses should come from the same model, task, split and evaluation settings.
    """
    values = [sample.values["metric"] for sample in context.samples]
    if any(type(value) not in (int, float) or not math.isfinite(value) for value in values):
        raise ValueError("Choose a metric with finite numeric values in every row")
    center = statistics.median(values)
    deviation = statistics.median(abs(value - center) for value in values)
    if deviation == 0:
        raise ValueError("The metric has zero median absolute deviation; normalized outlier scores are undefined")
    scores = [0.67448975 * abs(value - center) / deviation for value in values]
    candidates = [score > context.parameters["threshold"] for score in scores]
    context.progress(len(values), len(values), "Scored metric outliers")
    return Result(
        sample_ids=[sample.id for sample in context.samples],
        columns={"score": scores, "review_candidate": candidates},
        summary={"median": center, "median_absolute_deviation": deviation,
                 "candidates": sum(candidates), "note": "Outliers are review candidates, not confirmed errors."},
    )


def build_catalogue(directory: Path) -> Path:
    """Package this module as a reproducible pure-Python wheel, without downloads.

    Larger plugins can use their usual Python build system. List every dependency
    wheel in the catalogue: Granum deliberately never resolves packages online.
    """
    directory.mkdir(parents=True, exist_ok=True)
    distribution = "granum_example_outliers-1.0.0"
    info = f"{distribution}.dist-info"
    files = {
        "granum_example_outliers.py": Path(__file__).read_bytes(),
        f"{info}/METADATA": b"Metadata-Version: 2.1\nName: granum-example-outliers\nVersion: 1.0.0\nRequires-Python: >=3.10\nRequires-Dist: granum-compute-sdk==0.1.0\n",
        f"{info}/WHEEL": b"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
    }
    records = [f"{name},sha256={base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b'=').decode()},{len(data)}" for name, data in files.items()]
    files[f"{info}/RECORD"] = ("\n".join([*records, f"{info}/RECORD,,"]) + "\n").encode()
    wheel = directory / f"{distribution}-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        for name, data in sorted(files.items()):
            archive.writestr(zipfile.ZipInfo(name), data)
    manifest = {
        "protocol": 1, "id": "robust-outliers", "version": "1.0.0",
        "title": "Robust numeric outliers",
        "description": "Rank unusually high or low metric values for review using median absolute deviation. Scores are review signals, not confirmed errors. A constant metric cannot be scored.",
        "entrypoint": "granum_example_outliers:run",
        "inputs": {"metric": ["float32", "int64"]},
        "parameters": {"threshold": {"label": "Review score threshold", "kind": "number",
                                     "default": 3.5, "minimum": 1, "maximum": 100}},
        "outputs": {"score": "number", "review_candidate": "boolean"},
        "wheels": [{"url": wheel.name, "sha256": hashlib.sha256(wheel.read_bytes()).hexdigest()}],
    }
    target = directory / "catalogue.json"
    target.write_text(json.dumps({"version": 1, "plugins": [manifest]}, indent=2) + "\n", encoding="utf-8")
    return target.resolve()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    print(build_catalogue(parser.parse_args().directory))
