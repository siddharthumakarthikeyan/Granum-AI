"""Bad inputs produce reviewable refusals before any dataset is published."""
import copy
import json
import threading
from pathlib import Path

import pytest
from PIL import Image

from granum import Table
from granum.errors import TableError
from granum.formats.exchange import folders_to_coco, voc_to_coco
from granum.importing import PreflightError, Source, import_coco, run_preflight
from granum.importing.preflight import Cancelled


def document():
    return {"images": [{"id": 1, "file_name": "日本語 image.png", "width": 20, "height": 20}],
            "categories": [{"id": 0, "name": "person"}],
            "annotations": [{"id": 1, "image_id": 1, "category_id": 0, "bbox": [1, 1, 3, 3]}]}


CASES = [
    ("annotations", None), ("categories", None), ("images", None),
    ("annotations", {"id": [], "image_id": 1, "category_id": 0, "bbox": [1, 1, 3, 3]}),
    ("annotations", {"id": 2, "image_id": 1, "category_id": [], "bbox": [1, 1, 3, 3]}),
    ("annotations", {"id": 2, "image_id": 1, "category_id": 0, "area": "wrong", "bbox": [1, 1, 3, 3]}),
    ("annotations", {"id": 2, "image_id": 1, "category_id": 0, "iscrowd": "false", "bbox": [1, 1, 3, 3]}),
    ("images", {"id": float("inf"), "file_name": "a.png", "width": 20, "height": 20}),
    ("images", {"id": 2**70, "file_name": "a.png", "width": 20, "height": 20}),
    ("images", {"id": True, "file_name": "a.png", "width": 20, "height": 20}),
    ("images", {"id": 2, "file_name": None, "width": 20, "height": 20}),
    ("images", {"id": 2, "file_name": "a.png", "width": [], "height": 20}),
    ("images", {"id": 2, "file_name": "a\0.png", "width": 20, "height": 20}),
    ("categories", {"id": [], "name": "person"}),
    ("categories", {"id": 0, "name": "truck"}),
    ("categories", {"id": 2**40, "name": "truck"}),
]


@pytest.mark.parametrize("field,value", CASES)
def test_structural_corruption_is_reported_and_cannot_publish_even_an_earlier_good_split(tmp_path, isolated_project, field, value):
    good, bad = tmp_path / "good.json", tmp_path / "bad.json"
    content = document()
    good.write_text(json.dumps(content))
    content[field].append(copy.deepcopy(value))
    bad.write_text(json.dumps(content))
    original = bad.read_bytes()
    report = run_preflight([Source("train", str(good)), Source("valid", str(bad))], media="none")
    assert report.verdict == "block"
    assert any(f.code == "coco.unreadable" and not f.options for f in report.findings)
    with pytest.raises(PreflightError):
        import_coco(report, project_name="blocked")
    with pytest.raises(TableError):
        Table.from_coco(bad, project_name="raw-blocked")
    assert bad.read_bytes() == original
    assert not list(Path(isolated_project).rglob("object.granum.json"))


@pytest.mark.parametrize("bbox", [[1, 2, 3], [1, 2, 10**400, 1], [1e308, 1, 1e308, 10], [1, 2, -3, 4], [1, True, 2, 3]])
def test_bad_geometry_is_resolvable_and_never_reaches_arrow(tmp_path, bbox):
    content = document()
    content["annotations"][0]["bbox"] = bbox
    path = tmp_path / "bad-box.json"
    path.write_text(json.dumps(content))
    report = run_preflight([Source("train", str(path))], media="none")
    assert report.finding("annotations.invalid_bbox") is not None
    result = import_coco(report, project_name="repaired")
    assert result.effects["boxes_dropped_invalid"] == 1
    assert not Table.from_url(result.tables[0]["url"])[0]["bbs"]["instances"]
    with pytest.raises(TableError, match="bbox"):
        Table.from_coco(path, project_name="raw")


def test_duplicate_json_keys_and_oversized_documents_fail_with_actionable_messages(tmp_path, monkeypatch):
    from granum.formats import coco_contract

    path = tmp_path / "input.json"
    path.write_text('{"images": [], "images": [], "annotations": [], "categories": []}')
    report = run_preflight([Source("train", str(path))], media="none")
    assert "Repeated JSON object key" in report.findings[0].detail
    monkeypatch.setattr(coco_contract, "MAX_ANNOTATION_BYTES", 100)
    path.write_text(json.dumps(document()))
    report = run_preflight([Source("train", str(path))], media="none")
    assert "read budget" in report.findings[0].detail


def test_missing_and_corrupt_images_are_reported_and_originals_preserved(tmp_path):
    content = document()
    content["images"].append({"id": 2, "file_name": "broken.png", "width": 20, "height": 20})
    path = tmp_path / "data.json"
    path.write_text(json.dumps(content))
    corrupt = tmp_path / "broken.png"
    corrupt.write_bytes(b"not an image")
    report = run_preflight([Source("train", str(path))])
    assert report.finding("media.missing").count == 1
    assert report.finding("media.unreadable").count == 1
    assert corrupt.read_bytes() == b"not an image"


def test_converter_absolute_paths_complete_preflight_import_and_reopen(tmp_path):
    folder = tmp_path / "分類 dataset"
    for label in ("cat", "dog"):
        (folder / label).mkdir(parents=True)
        Image.new("RGB", (20, 20), "red" if label == "cat" else "blue").save(folder / label / "a.png")
    payload = folders_to_coco(folder)
    path = folder / "converted.json"
    path.write_text(json.dumps(payload))
    report = run_preflight([Source("train", str(path))])
    assert report.finding("media.missing") is None
    result = import_coco(report, project_name="classified")
    imported = Table.from_url(result.tables[0]["url"])
    assert len(imported) == 2
    assert all(Path(row["image"]).is_file() for row in imported)
    voc = tmp_path / "voc"
    voc.mkdir()
    Image.new("RGB", (20, 20)).save(voc / "photo.png")
    (voc / "photo.xml").write_text('<annotation><filename>photo.png</filename><size><width>20</width><height>20</height></size><object><name>person</name><bndbox><xmin>1</xmin><ymin>1</ymin><xmax>5</xmax><ymax>5</ymax></bndbox></object></annotation>')
    path = voc / "converted.json"
    path.write_text(json.dumps(voc_to_coco(voc)))
    report = run_preflight([Source("train", str(path))])
    assert report.finding("media.missing") is None
    assert import_coco(report, project_name="voc").tables[0]["rows"] == 1


def test_cancellation_during_media_check_preserves_sources(tmp_path):
    path = tmp_path / "input.json"
    path.write_text(json.dumps(document()))
    cancelled = threading.Event()
    def progress(phase, done, total):
        if phase == "Reading images":
            cancelled.set()
    with pytest.raises(Cancelled):
        run_preflight([Source("train", str(path))], cancel=cancelled, progress=progress)
    assert path.is_file()


def test_truncated_jpeg_is_not_accepted_just_because_its_header_is_readable(tmp_path):
    picture = tmp_path / "truncated.jpg"
    Image.new("RGB", (100, 100), "green").save(picture)
    picture.write_bytes(picture.read_bytes()[:-20])
    content = document()
    content["images"][0].update(file_name=picture.name, width=100, height=100)
    path = tmp_path / "input.json"
    path.write_text(json.dumps(content))
    report = run_preflight([Source("train", str(path))])
    assert report.finding("media.unreadable").count == 1


@pytest.mark.parametrize("limit", ["MAX_MEDIA_BYTES", "MAX_MEDIA_PIXELS"])
def test_media_budgets_block_without_misclassifying_or_excluding_valid_images(tmp_path, monkeypatch, limit):
    from granum.importing import preflight

    content = document()
    Image.new("RGB", (20, 20)).save(tmp_path / content["images"][0]["file_name"])
    path = tmp_path / "input.json"
    path.write_text(json.dumps(content))
    monkeypatch.setattr(preflight, limit, 10)
    report = run_preflight([Source("train", str(path))])
    assert report.finding("media.unchecked").count == 1
    assert report.finding("media.unreadable") is None
    with pytest.raises(PreflightError, match="Media checks could not complete"):
        import_coco(report, project_name="must-not-exclude-valid-data")
