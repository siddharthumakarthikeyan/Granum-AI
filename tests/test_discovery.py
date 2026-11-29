import copy
import random
from dataclasses import asdict

import pytest

from granum import Table
from granum.compute.contracts import FAILURE_DISCOVERY
from granum.compute.manager import PluginManager, validate_result
from granum.service.jobs import Job
from granum_compute_sdk import Context, Sample
from granum_compute_sdk.discovery import run


def fixture(*, confirm_shift=False, numeric=False):
    samples = []
    for partition in ("discovery", "confirmation"):
        for camera in ("a", "b"):
            for weather in ("dark", "light"):
                for at in range(100):
                    failed = at < (85 if camera == "a" and weather == "dark" else 5)
                    if confirm_shift and partition == "confirmation":
                        failed = at < 5
                    identity = len(samples)
                    samples.append(Sample(identity, {"sample_key": f"image-{identity}", "partition": partition,
                        "feature_a": at if numeric else camera, "feature_b": weather, "error": failed}))
    return Context(samples, FAILURE_DISCOVERY.values({}), {})


def test_discovers_interaction_and_checks_it_on_independent_confirmation():
    data = fixture()
    result = run(data)
    assert result.summary["review_groups"] >= 1
    pair = next(row for row in result.summary["slices"] if len(row["conditions"]) == 2)
    assert pair["samples"] == 100 and pair["errors"] == 85
    assert pair["comparison_samples"] == 300 and pair["comparison_error_rate"] == .05
    assert pair["review_candidate"]
    assert "discovery 85/100" in pair["evidence"] and "confirmation 85/100" in pair["evidence"]
    assert result.sample_ids == list(range(800))
    validate_result(FAILURE_DISCOVERY, len(data.samples), asdict(result))


def test_discovery_only_pattern_does_not_become_a_review_flag():
    result = run(fixture(confirm_shift=True))
    assert result.summary["selected_candidates"] > 0
    assert result.summary["review_groups"] == 0
    assert not any(result.columns["review_candidate"])


def test_confirmation_cannot_change_candidate_selection_or_numeric_cut_points():
    data = fixture(numeric=True)
    before = run(data)
    for sample in data.samples:
        if sample.values["partition"] == "confirmation":
            sample.values.update(feature_a=1_000_000, error=not sample.values["error"])
    after = run(data)
    assert before.summary["selected_candidates"] > 0
    assert [r["conditions"] for r in before.summary["slices"]] == [r["conditions"] for r in after.summary["slices"]]
    assert [r["discovery_gap"] for r in before.summary["slices"]] == [r["discovery_gap"] for r in after.summary["slices"]]
    assert after.summary["review_groups"] == 0


def test_shuffling_preserves_identity_and_results():
    data = fixture()
    before = run(data)
    random.Random(7).shuffle(data.samples)
    after = run(data)
    assert after.summary == before.summary
    by_id = dict(zip(before.sample_ids, before.columns["evidence"]))
    assert after.columns["evidence"] == [by_id[identity] for identity in after.sample_ids]


@pytest.mark.parametrize("field,value,reason", [
    ("sample_key", "image-0", "Repeated sample"),
    ("error", 1, "boolean"), ("partition", "test", "Partition"),
    ("feature_a", float("nan"), "finite"), ("sample_key", None, "Sample keys"),
    ("feature_a", {}, "finite"),
])
def test_bad_inputs_fail_before_publication(field, value, reason):
    data = fixture()
    data.samples[-1].values[field] = value
    with pytest.raises(ValueError, match=reason):
        run(data)


def test_mapped_outcome_and_features_must_be_distinct():
    data = fixture()
    data.source["input_columns"] = {"error": "failed", "feature_a": "failed"}
    with pytest.raises(ValueError, match="distinct columns"):
        run(data)


def test_missing_values_are_explicit_and_high_cardinality_is_reported():
    data = fixture()
    for sample in data.samples:
        sample.values["feature_a"] = f"serial-{sample.id}"
        if sample.values["feature_b"] == "dark":
            sample.values["feature_b"] = None
    result = run(data)
    assert "categorical search omitted" in result.summary["omitted"][0]
    assert any("is missing" in row["group"] for row in result.summary["slices"])
    assert all(all(p["feature"] == "feature_b" for p in row["conditions"]) for row in result.summary["slices"])


def test_abstains_on_sparse_confirmation_and_uninformative_data():
    data = fixture()
    sparse = copy.deepcopy(data)
    sparse.samples = [s for s in sparse.samples if s.values["partition"] == "discovery" or s.id < 410]
    with pytest.raises(ValueError, match="Both discovery and confirmation"):
        run(sparse)
    for sample in data.samples:
        sample.values["error"] = False
    result = run(data)
    assert result.summary["selected_candidates"] == result.summary["review_groups"] == 0


def test_no_flags_in_repeated_fixed_seed_null_experiments():
    flagged_experiments = 0
    for seed in range(20):
        data, rng = fixture(), random.Random(seed)
        for sample in data.samples:
            sample.values["error"] = rng.random() < .2
        flagged_experiments += bool(run(data).summary["review_groups"])
    # Regression check on these fixtures, not a general statistical guarantee.
    assert flagged_experiments <= 1


def test_actual_plugin_installation_publishes_identity_and_evidence(tmp_path):
    data = fixture()
    table = Table.from_dict_data({key: [sample.values[key] for sample in data.samples] for key in data.samples[0].values},
                                 project_name="discovery", dataset_name="observations")
    original = table.to_arrow()
    manager = PluginManager("discovery-test", root=tmp_path / "compute", catalogues=[])
    revision = next(plugin["revision"] for plugin in manager.catalogue()["plugins"] if plugin["id"] == "failure-discovery")
    manager.install("failure-discovery", revision, Job(id="0123456789ab", kind="compute-install"))
    result = manager.run("failure-discovery", table, {name: name for name in FAILURE_DISCOVERY.inputs}, {}, "discovered",
                         Job(id="fedcba987654", kind="compute-run"), revision=revision)
    derived = Table.from_url(result["url"])
    assert derived.to_arrow().select(original.column_names).equals(original)
    assert "discovered_review_candidate" not in Table.from_url(table.url).columns
    assert result["summary"]["review_groups"] > 0
    assert derived.producer["args"]["revision"] == revision
