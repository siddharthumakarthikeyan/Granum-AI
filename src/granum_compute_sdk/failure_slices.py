"""Exploratory group diagnostics, with support checks and adjusted Wilson intervals.

Intervals follow https://www.itl.nist.gov/div898/handbook/prc/section2/prc241.htm.
The normal quantile uses a Bonferroni allocation across two intervals per group.
Wilson coverage is approximate; these are review signals, not causal conclusions.
"""
from __future__ import annotations

import math
from statistics import NormalDist

from . import Context, Result


def wilson(errors: int, samples: int, z: float) -> tuple[float, float]:
    if samples == 0:
        return 0., 1.
    rate = errors / samples
    scale = 1 + z * z / samples
    center = (rate + z * z / (2 * samples)) / scale
    radius = z * math.sqrt(rate * (1 - rate) / samples + z * z / (4 * samples * samples)) / scale
    return max(0., center - radius), min(1., center + radius)


def run(context: Context) -> Result:
    groups: dict[str | int, list[int]] = {}
    for sample in context.samples:
        error, group = sample.values["error"], sample.values["group"]
        if type(error) is not bool:
            raise ValueError(f"Sample {sample.id}: error must be a boolean; true means a model error")
        if type(group) not in (str, int) or isinstance(group, str) and (not group.strip() or len(group) > 160):
            raise ValueError(f"Sample {sample.id}: group must be an integer or a nonempty string of at most 160 characters")
        counts = groups.setdefault(group, [0, 0])
        counts[0] += 1
        counts[1] += error
        if len(groups) > 50:
            raise ValueError("Choose a grouping column with at most 50 categories; do not use unique sample IDs")
    if not groups:
        raise ValueError("Choose a table with observed error outcomes")
    total, errors = len(context.samples), sum(counts[1] for counts in groups.values())
    z = NormalDist().inv_cdf(1 - .05 / (4 * len(groups)))
    minimum, min_gap = context.parameters["min_samples"], context.parameters["min_gap"]
    group_schema = context.source.get("schema", {}).get("group", {})
    class_names = group_schema.get("value_map", {}) if group_schema.get("kind") == "categorical_label" else {}
    results = {}
    for group, (count, failed) in groups.items():
        other_count, other_errors = total - count, errors - failed
        rate = failed / count
        other_rate = other_errors / other_count if other_count else None
        lower, upper = wilson(failed, count, z)
        other_lower, other_upper = wilson(other_errors, other_count, z)
        gap = rate - other_rate if other_rate is not None else 0.
        supported = min(count, other_count) >= minimum
        candidate = supported and gap >= min_gap and lower > other_upper
        if not other_count:
            reason = "Only one group; no independent comparison group."
        elif not supported:
            reason = f"Too few samples: need at least {minimum} in both the group and its comparison."
        elif gap < min_gap:
            reason = "The observed gap is below the configured review threshold."
        elif lower <= other_upper:
            reason = "The adjusted intervals overlap; the observed gap has limited support."
        else:
            reason = "Higher error rate with separated adjusted intervals. Inspect these samples and validate on fresh held-out data."
        label = str(group)
        entry = class_names.get(str(group), {})
        name = entry.get("display_name") or entry.get("internal_name")
        if isinstance(name, str) and name:
            label = f"{name[:120]} ({group})"
        evidence = f"{label}: {failed}/{count} errors ({rate:.1%})"
        if other_rate is not None:
            evidence += f" versus {other_errors}/{other_count} ({other_rate:.1%}) in the other groups"
        results[group] = {"group": label, "samples": count, "errors": failed, "error_rate": rate,
                          "comparison_samples": other_count, "comparison_error_rate": other_rate,
                          "interval_low": lower, "interval_high": upper,
                          "comparison_interval_low": other_lower, "comparison_interval_high": other_upper,
                          "rate_gap": gap, "review_candidate": candidate,
                          "review_priority": max(0., lower - other_upper) * count if candidate else 0.,
                          "evidence": f"{evidence}. {reason}"}
    columns = {key: [] for key in ("error_rate", "rate_gap", "review_priority", "review_candidate", "evidence")}
    for sample in context.samples:
        for key in columns:
            columns[key].append(results[sample.values["group"]][key])
    context.progress(total, total, "Compared failure slices")
    slices = sorted(results.values(), key=lambda row: (-row["review_priority"], -row["rate_gap"], row["group"]))
    return Result([sample.id for sample in context.samples], columns, {
        "kind": "failure-slices", "samples": total, "errors": errors,
        "review_groups": sum(row["review_candidate"] for row in slices), "slices": slices,
        "method": "Wilson intervals with a Bonferroni allocation across two intervals per group; approximate coverage.",
        "note": "Exploratory associations, not causes or confirmed label errors. Use independent samples from one evaluation split and model; confirm selected groups on fresh held-out data. Granum does not verify those conditions from these columns.",
    })
