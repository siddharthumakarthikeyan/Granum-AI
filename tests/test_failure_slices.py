from dataclasses import asdict
from statistics import NormalDist

import pytest

from granum.compute.contracts import FAILURE_SLICES
from granum.compute.manager import validate_result
from granum_compute_sdk import Context, Sample
from granum_compute_sdk.failure_slices import run, wilson


def context(groups, parameters=None):
    samples = []
    for name, count, errors in groups:
        start = len(samples)
        samples.extend(Sample(start + i, {"group": name, "error": i < errors}) for i in range(count))
    return Context(samples, FAILURE_SLICES.values(parameters or {}), {})


def test_wilson_matches_nist_example_and_respects_probability_bounds():
    lower, upper = wilson(26, 200, NormalDist().inv_cdf(.95))
    assert lower == pytest.approx(.09577, abs=1e-5)
    assert lower < .13 < upper
    assert wilson(0, 100, 1.96)[0] == pytest.approx(0)
    assert wilson(100, 100, 1.96)[1] == pytest.approx(1)


def test_finds_a_clear_failure_group_and_attaches_the_evidence_to_its_rows():
    result = run(context([("night", 100, 40), ("day", 100, 5)]))
    assert result.columns["review_candidate"] == [True] * 100 + [False] * 100
    assert result.columns["rate_gap"][:100] == pytest.approx([.35] * 100)
    assert "40/100" in result.columns["evidence"][0] and "5/100" in result.columns["evidence"][0]
    assert result.summary["review_groups"] == 1
    validate_result(FAILURE_SLICES, 200, asdict(result))


def test_does_not_promote_a_tiny_group_with_a_perfect_failure_rate():
    result = run(context([("rare", 1, 1), ("normal", 100, 5)]))
    assert not any(result.columns["review_candidate"])
    assert "Too few samples" in result.columns["evidence"][0]


@pytest.mark.parametrize("errors", [0, 50, 100])
def test_equal_error_rates_never_produce_a_priority_group(errors):
    result = run(context([("a", 100, errors), ("b", 100, errors)]))
    assert not any(result.columns["review_candidate"])
    assert sum(result.columns["review_priority"]) == 0


def test_single_group_does_not_invent_a_comparison_rate():
    result = run(context([("only", 100, 80)]))
    assert result.summary["slices"][0]["comparison_error_rate"] is None
    assert not any(result.columns["review_candidate"])
    assert "no independent comparison" in result.columns["evidence"][0]


def test_user_gap_threshold_can_withhold_a_flag_even_when_intervals_separate():
    result = run(context([("a", 100, 40), ("b", 100, 5)], {"min_gap": .5}))
    assert not any(result.columns["review_candidate"])


@pytest.mark.parametrize("error", [1, 0, None, "true"])
def test_does_not_guess_the_meaning_of_non_boolean_outcomes(error):
    with pytest.raises(ValueError, match="boolean"):
        run(Context([Sample(0, {"group": "one", "error": error})], FAILURE_SLICES.values({}), {}))


@pytest.mark.parametrize("group", [None, True, "", "x" * 161])
def test_rejects_unusable_group_values(group):
    with pytest.raises(ValueError, match="group must"):
        run(Context([Sample(0, {"group": group, "error": False})], FAILURE_SLICES.values({}), {}))


def test_unique_ids_are_not_mistaken_for_meaningful_categories():
    with pytest.raises(ValueError, match="at most 50"):
        run(context([(str(i), 1, 1) for i in range(51)]))


def test_largest_group_report_fits_the_published_result_contract():
    data = context([(f"{i:02}" + "x" * 158, 20, 10) for i in range(50)])
    result = run(data)
    validate_result(FAILURE_SLICES, 1000, asdict(result))


def test_reordering_samples_keeps_identity_and_group_decisions():
    data = context([("night", 100, 40), ("day", 100, 5)])
    before = run(data)
    data.samples.reverse()
    after = run(data)
    assert after.sample_ids == before.sample_ids[::-1]
    assert after.columns["review_candidate"] == before.columns["review_candidate"][::-1]
    assert after.summary == before.summary


def test_categorical_groups_show_the_source_class_name_and_original_id():
    data = context([(7, 100, 40), (3, 100, 5)])
    data.source = {"schema": {"group": {"kind": "categorical_label", "value_map": {
        "7": {"internal_name": "truck", "display_name": "Heavy vehicle"},
        "3": {"internal_name": "car"},
    }}}}
    result = run(data)
    assert result.summary["slices"][0]["group"] == "Heavy vehicle (7)"
    assert "Heavy vehicle (7)" in result.columns["evidence"][0]
