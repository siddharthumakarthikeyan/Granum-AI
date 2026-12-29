"""Write THIRD_PARTY_NOTICES.md from each package's own published licence metadata.

Granum reaches third-party code three ways, and the obligations differ for each:

* bundled   -- shipped inside the Windows installer and the Linux AppImage;
* add-on    -- installed by the user into the separate training environment, from PyPI,
               when they choose "Install training support" (``granum.addons``);
* optional  -- imported only if the user has installed it themselves (SDK integrations).

The licence text shown is whatever the package declares (installed metadata first, then
PyPI). It is a starting point for review, not legal advice: a declared licence does not say
what a particular way of using the package obliges a distributor to do.

    python tools/third_party_notices.py            # print
    python tools/third_party_notices.py --write    # update THIRD_PARTY_NOTICES.md
    python tools/third_party_notices.py --offline  # installed metadata only
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from importlib import metadata
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUTPUT = REPO / "THIRD_PARTY_NOTICES.md"

#: package -> how Granum uses it. Keep in step with pyproject.toml, packaging/ and addons.py.
COMPONENTS: dict[str, list[tuple[str, str]]] = {
    "bundled": [
        ("pyarrow", "table storage"), ("fsspec", "storage backends"), ("pydantic", "request and config models"),
        ("typer", "command line"), ("pyyaml", "configuration"), ("numpy", "arrays"),
        ("cryptography", "licence signatures"), ("filelock", "workspace lock"),
        ("fastapi", "local service"), ("uvicorn", "local service"), ("pandas", "table interchange"),
        ("pillow", "image reading and thumbnails"),
        ("PySide6-Essentials", "desktop window (Qt)"), ("PySide6-Addons", "desktop window (Qt WebEngine)"),
    ],
    "add-on": [
        ("torch", "training and inference"), ("torchvision", "classifier, segmentation and embedding models"),
        ("ultralytics", "YOLO, RT-DETR and SAM: training, screening, pre-labelling, mask prompts"),
        ("pycocotools", "detection metrics"),
    ],
    "optional": [
        ("rfdetr", "RF-DETR training"), ("opencv-python-headless", "vision formats"),
        ("umap-learn", "embedding reduction"), ("pacmap", "embedding reduction"),
        ("pywebview", "fallback window"), ("lightning", "SDK integration"),
        ("transformers", "SDK integration"), ("datasets", "SDK integration"), ("accelerate", "SDK integration"),
        ("detectron2", "SDK integration"), ("super-gradients", "SDK integration"),
        ("s3fs", "S3 storage"), ("gcsfs", "GCS storage"), ("adlfs", "Azure storage"),
    ],
}

HEADINGS = {
    "bundled": "Bundled in the installers",
    "add-on": "Installed by the user as the training add-on",
    "optional": "Used only if the user installs it",
}


def _declared(fields: dict[str, object]) -> tuple[str, str]:
    """(licence, version) from metadata-shaped fields; licence is '' when nothing is declared."""
    expression = str(fields.get("license_expression") or fields.get("License-Expression") or "").strip()
    licence = str(fields.get("license") or fields.get("License") or "").strip()
    classifiers = fields.get("classifiers") or fields.get("Classifier") or []
    named = [str(c).split("::")[-1].strip() for c in classifiers if str(c).startswith("License ::")]
    # A whole licence text pasted into the field is not a name; fall back to the classifiers.
    short = licence if licence and len(licence) <= 80 and "\n" not in licence else ""
    return expression or short or "; ".join(named), str(fields.get("version") or fields.get("Version") or "")


def _installed(name: str) -> tuple[str, str] | None:
    try:
        found = metadata.metadata(name)
    except metadata.PackageNotFoundError:
        return None
    fields: dict[str, object] = {key: found.get(key) for key in ("License-Expression", "License", "Version")}
    fields["Classifier"] = found.get_all("Classifier") or []
    return _declared(fields)


def _published(name: str) -> tuple[str, str] | None:
    try:
        with urllib.request.urlopen(f"https://pypi.org/pypi/{name}/json", timeout=20) as response:  # noqa: S310
            return _declared(json.load(response)["info"])
    except (urllib.error.URLError, TimeoutError, KeyError, ValueError):
        return None


def rows(offline: bool) -> dict[str, list[tuple[str, str, str, str]]]:
    out: dict[str, list[tuple[str, str, str, str]]] = {}
    for group, components in COMPONENTS.items():
        out[group] = []
        for name, use in components:
            found = _installed(name)
            source = "installed"
            if (found is None or not found[0]) and not offline:
                published = _published(name)
                if published is not None and published[0]:
                    found, source = published, "PyPI"
            licence = found[0] if found and found[0] else "not declared; check the project"
            out[group].append((name, use, licence, source if found and found[0] else "-"))
    return out


def render(table: dict[str, list[tuple[str, str, str, str]]]) -> str:
    lines = [
        "# Third-party notices",
        "",
        "Generated by `tools/third_party_notices.py` from each package's own declared licence",
        "(installed metadata, otherwise PyPI). Regenerate it when dependencies change. It lists",
        "what is declared; it is not legal advice. See `docs/third-party.md` for how each group",
        "reaches a user and the questions that are still open.",
        "",
    ]
    for group, entries in table.items():
        lines += [f"## {HEADINGS[group]}", "", "| Package | Used for | Declared licence | Read from |", "|---|---|---|---|"]
        lines += [f"| {name} | {use} | {licence} | {source} |" for name, use, licence, source in entries]
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--write", action="store_true", help=f"write {OUTPUT.name} instead of printing")
    parser.add_argument("--offline", action="store_true", help="use installed metadata only; do not ask PyPI")
    args = parser.parse_args(argv)
    text = render(rows(args.offline))
    if args.write:
        OUTPUT.write_text(text)
        print(f"wrote {OUTPUT}")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
