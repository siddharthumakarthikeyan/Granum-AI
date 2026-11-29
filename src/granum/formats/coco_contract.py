"""COCO structural validation before interpretation or publication, with bounded reads."""
from __future__ import annotations

import json
import math
from typing import Any

from granum.core.url import Url

MAX_ANNOTATION_BYTES = 128 * 1024 * 1024


def valid_bbox(box: Any) -> bool:
    if not isinstance(box, list) or len(box) != 4:
        return False
    if any(type(v) not in (int, float) or abs(v) > 1.7976931348623157e308 or not math.isfinite(v) for v in box):
        return False
    x, y, width, height = map(float, box)
    return width >= 0 and height >= 0 and all(math.isfinite(v) for v in (x + width, y + height, width * height))


def read_coco(url: Url) -> Any:
    def constant(value):
        raise ValueError(f"Non-finite JSON number {value}; use finite numbers or null where supported")

    def pairs(items):
        result = dict(items)
        if len(result) != len(items):
            raise ValueError("Repeated JSON object key; make each field unambiguous")
        return result

    with url.fs.open(url.path, "rb") as stream:
        payload = stream.read(MAX_ANNOTATION_BYTES + 1)
    if len(payload) > MAX_ANNOTATION_BYTES:
        raise ValueError(f"Annotation JSON exceeds the {MAX_ANNOTATION_BYTES // 1024 // 1024} MiB read budget; split it into smaller annotation files")
    return json.loads(payload, parse_constant=constant, object_pairs_hook=pairs)


def structural_problems(coco: Any, *, limit: int = 12) -> list[str]:
    """Report malformed records rather than allowing conversion/indexing exceptions.

    Geometry issues that preflight can resolve are left to its existing findings.
    Unknown category references and duplicate image/annotation IDs likewise retain
    their explicit repair choices. Category declarations must be unambiguous.
    """
    if not isinstance(coco, dict):
        return ["The root must be a COCO object"]
    missing = [key for key in ("images", "annotations", "categories") if not isinstance(coco.get(key), list)]
    if missing:
        return [f"{key}: expected a list" for key in missing]
    problems = []

    def integer(value, bits=64):
        return type(value) is int and -(2**(bits - 1)) <= value < 2**(bits - 1)

    def finite(value):
        return type(value) in (int, float) and abs(value) <= 1.7976931348623157e308 and math.isfinite(value)

    for collection in ("categories", "images", "annotations"):
        categories = set()
        for at, item in enumerate(coco[collection]):
            path = f"{collection}[{at}]"
            if not isinstance(item, dict):
                problems.append(f"{path}: expected an object")
            elif collection == "categories":
                if not integer(item.get("id"), 32) or not isinstance(item.get("name"), str) or not item["name"].strip():
                    problems.append(f"{path}: requires a 32-bit integer id and nonempty name")
                elif item["id"] in categories:
                    problems.append(f"{path}.id: repeated category id {item['id']}; choose one definition")
                else:
                    categories.add(item["id"])
            elif collection == "images":
                if not integer(item.get("id")):
                    problems.append(f"{path}.id: expected a 64-bit integer")
                name = item.get("file_name")
                if not isinstance(name, str) or not name.strip() or "\0" in name or len(name) > 4096:
                    problems.append(f"{path}.file_name: expected a nonempty path up to 4096 characters without null bytes")
                for dimension in ("width", "height"):
                    if not finite(item.get(dimension)) or not 0 < item[dimension] <= 1_000_000:
                        problems.append(f"{path}.{dimension}: expected a positive finite image dimension up to 1,000,000")
            else:
                for key, bits in (("image_id", 64), ("category_id", 32)):
                    if not integer(item.get(key), bits):
                        problems.append(f"{path}.{key}: expected a {bits}-bit integer")
                if "id" in item and not integer(item["id"]):
                    problems.append(f"{path}.id: expected a 64-bit integer when supplied")
                if "area" in item and (not finite(item["area"]) or item["area"] < 0):
                    problems.append(f"{path}.area: expected a finite nonnegative number")
                if "iscrowd" in item and (type(item["iscrowd"]) not in (int, bool) or item["iscrowd"] not in (0, 1)):
                    problems.append(f"{path}.iscrowd: expected 0 or 1")
            if len(problems) >= limit:
                return problems[:limit] + ["More malformed fields may remain; rerun after correcting these."]
    return problems
