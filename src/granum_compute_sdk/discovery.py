"""Bounded failure discovery with a separate, untouched confirmation partition.

Search conditions and numeric cut points use discovery rows only. The selected
family is frozen before confirmation outcomes are inspected. Wilson intervals
have approximate coverage; associations are review evidence, never causes.
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from itertools import product
from statistics import NormalDist
from typing import Any

from . import Context, Result
from .failure_slices import wilson


@dataclass(frozen=True)
class Predicate:
    feature: str
    op: str
    value: Any
    label: str

    def matches(self, values: dict[str, Any]) -> bool:
        value = values[self.feature]
        if self.op == "missing":
            return value is None
        if value is None:
            return False
        if self.op == "eq":
            return type(value) is type(self.value) and value == self.value
        return value <= self.value if self.op == "le" else value > self.value


def predicates(feature: str, values: list[Any], schema: dict, label: str) -> tuple[list[Predicate], list[str]]:
    present = [value for value in values if value is not None]
    result = [Predicate(feature, "missing", None, f"{label} is missing")] if len(present) != len(values) else []
    if not present:
        return result, [f"{label}: all discovery values are missing."]
    categorical = schema.get("kind") in {"string", "bool", "categorical_label"} or any(type(v) in (str, bool) for v in present)
    if categorical:
        unique = sorted(set(present), key=lambda value: (type(value).__name__, str(value)))
        if len(unique) > 20:
            return result, [f"{label}: categorical search omitted ({len(unique)} values; maximum 20)."]
        names = schema.get("value_map", {}) if schema.get("kind") == "categorical_label" else {}
        for value in unique:
            entry = names.get(str(value), {})
            name = entry.get("display_name") or entry.get("internal_name") or str(value)
            result.append(Predicate(feature, "eq", value, f"{label} = {name}"))
    else:
        ordered = sorted(present)
        # Fixed quantile positions, fitted to discovery only, including tied values.
        thresholds = sorted({ordered[int((len(ordered) - 1) * q)] for q in (.25, .5, .75)})
        for threshold in thresholds:
            for op, symbol in (("le", "≤"), ("gt", ">")):
                result.append(Predicate(feature, op, threshold, f"{label} {symbol} {threshold:g}"))
    return result, []


def counts(rows, conditions):
    membership = bytearray(all(p.matches(row.values) for p in conditions) for row in rows)
    count = sum(membership)
    errors = sum(row.values["error"] for row, member in zip(rows, membership) if member)
    return membership, count, errors


def run(context: Context) -> Result:
    params = context.parameters
    minimum, gap_required = params["min_samples"], params["min_gap"]
    seen = set()
    partitions = {"discovery": [], "confirmation": []}
    mappings = context.source.get("input_columns", {})
    if mappings and len(set(mappings.values())) != len(mappings):
        raise ValueError("Map error, partition, sample key and both features to distinct columns to avoid target leakage.")
    for row in context.samples:
        values = row.values
        if type(values["error"]) is not bool:
            raise ValueError(f"Sample {row.id}: error must be boolean; true means a model error")
        partition = values["partition"]
        if not isinstance(partition, str) or partition not in partitions:
            raise ValueError("Partition values must be exactly discovery or confirmation")
        key = values["sample_key"]
        if type(key) not in (str, int) or not str(key).strip() or len(str(key)) > 200:
            raise ValueError("Sample keys must be nonempty strings or integers of at most 200 characters")
        if str(key) in seen:
            raise ValueError("Repeated sample key: use one independent observation per key, with no duplicates across partitions")
        seen.add(str(key))
        for name in ("feature_a", "feature_b"):
            value = values[name]
            if value is not None and (type(value) not in (str, bool, int, float)
                    or isinstance(value, str) and len(value) > 160
                    or type(value) in (int, float) and (abs(value) > 1.7976931348623157e308 or not math.isfinite(value))):
                raise ValueError(f"{name}: use finite scalars or null for missing values; text is limited to 160 characters")
        partitions[partition].append(row)
    discovery, confirmation = partitions["discovery"], partitions["confirmation"]
    if min(len(discovery), len(confirmation)) < 2 * minimum:
        raise ValueError(f"Both discovery and confirmation need at least {2 * minimum} independent samples")
    schema = context.source.get("schema", {})
    features, notes = [], []
    for feature in ("feature_a", "feature_b"):
        values = [row.values[feature] for row in discovery]
        kinds = {type(row.values[feature]) for row in context.samples if row.values[feature] is not None}
        # Numeric mixtures are fine; mixing categories and numbers is ambiguous.
        if len(kinds) > 1 and not kinds <= {int, float}:
            raise ValueError(f"{feature}: use one consistent scalar type")
        made, omitted = predicates(feature, values, schema.get(feature, {}), mappings.get(feature, feature))
        features.append(made)
        notes.extend(omitted)
    conditions = [(predicate,) for feature in features for predicate in feature]
    if params["interactions"]:
        conditions.extend(product(*features))
    failed = sum(row.values["error"] for row in discovery)
    candidates, fingerprints = [], set()
    for at, condition in enumerate(conditions):
        membership, count, errors = counts(discovery, condition)
        fingerprint = hashlib.sha256(membership).digest()
        other = len(discovery) - count
        if min(count, other) < minimum or fingerprint in fingerprints:
            continue
        fingerprints.add(fingerprint)
        gap = errors / count - (failed - errors) / other
        if gap >= gap_required:
            candidates.append({"conditions": condition, "discovery_samples": count, "discovery_errors": errors,
                               "discovery_gap": gap, "rank": gap * math.sqrt(min(count, other)),
                               "group": " and ".join(p.label for p in condition)})
        if at % 20 == 0:
            context.progress(at, len(conditions), "Searching discovery partition")
    candidates.sort(key=lambda item: (-item["rank"], len(item["conditions"]), item["group"]))
    selected = candidates[:params["max_candidates"]]
    # Freeze the family before looking at any confirmation error counts.
    z = NormalDist().inv_cdf(1 - .05 / (4 * max(1, len(selected))))
    total_errors = sum(row.values["error"] for row in confirmation)
    slices = []
    flagged = [False] * len(context.samples)
    priorities = [0.] * len(context.samples)
    evidence = ["No selected condition met the confirmation criteria for this sample."] * len(context.samples)
    for candidate in selected:
        condition = candidate["conditions"]
        _, count, errors = counts(confirmation, condition)
        other, other_errors = len(confirmation) - count, total_errors - errors
        rate, other_rate = errors / count if count else 0., other_errors / other if other else None
        low, high = wilson(errors, count, z)
        other_low, other_high = wilson(other_errors, other, z)
        gap = rate - other_rate if other_rate is not None else 0.
        supported = min(count, other) >= minimum and gap >= gap_required and low > other_high
        reason = ("Insufficient confirmation support." if min(count, other) < minimum else
                  "The confirmation gap is below the review threshold." if gap < gap_required else
                  "Adjusted confirmation intervals overlap." if low <= other_high else
                  "Supported on the separate confirmation partition. Inspect the examples before taking action.")
        statement = (f"{candidate['group']}: discovery {candidate['discovery_errors']}/{candidate['discovery_samples']} errors; "
                     f"confirmation {errors}/{count} versus {other_errors}/{other} in the complement. {reason}")
        priority = (low - other_high) * count if supported else 0.
        slices.append({key: value for key, value in candidate.items() if key not in {"conditions", "rank"}} | {
            "conditions": [{"feature": p.feature, "operator": p.op, "value": p.value} for p in condition],
            "samples": count, "errors": errors, "error_rate": rate,
            "comparison_samples": other, "comparison_error_rate": other_rate,
            "interval_low": low, "interval_high": high, "comparison_interval_low": other_low, "comparison_interval_high": other_high,
            "rate_gap": gap, "review_candidate": supported, "review_priority": priority, "evidence": statement,
        })
        if supported:
            for at, row in enumerate(context.samples):
                if all(p.matches(row.values) for p in condition) and priority > priorities[at]:
                    flagged[at], priorities[at], evidence[at] = True, priority, statement
    context.progress(len(context.samples), len(context.samples), "Checked frozen candidates on confirmation data")
    summary = {
        "kind": "failure-discovery", "samples": len(context.samples), "discovery_samples": len(discovery),
        "confirmation_samples": len(confirmation), "conditions_searched": len(conditions),
        "eligible_candidates": len(candidates), "selected_candidates": len(selected),
        "review_groups": sum(row["review_candidate"] for row in slices), "slices": slices, "omitted": notes,
        "method": "Numeric quartiles and one/two-feature conditions fitted on discovery only. Frozen candidates checked using Wilson intervals with a Bonferroni allocation over both intervals per selected condition; approximate coverage.",
        "note": "Associations, not causes or verified label errors. Use independent observations and one frozen model/outcome definition. Unique keys catch repeated IDs, not hidden correlations or outcome leakage. Do not repeatedly tune against confirmation results; reserve a fresh test set for final model evaluation.",
    }
    # Keep the SDK usable independently of the host's output-size validation.
    if len(json.dumps(summary)) > 64 * 1024:
        raise ValueError("Discovery evidence exceeds 64 KiB; use shorter feature labels or fewer candidates")
    return Result([row.id for row in context.samples], {"review_candidate": flagged, "review_priority": priorities, "evidence": evidence}, summary)
