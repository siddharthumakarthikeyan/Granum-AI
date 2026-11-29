# Granum product quality targets

Granum's product target is a dependable workflow from raw data to measured model improvement.
Feature breadth, useful analysis and operational reliability must be qualified together. The
[feature inventory](feature-coverage.json) records implemented and remaining capabilities; an
implementation entry alone does not establish customer readiness or competitive superiority.

## Complete customer workflows

Each supported task needs a reproducible workflow through import, inspection, analysis, review,
correction, immutable version creation, training or prediction integration, evaluation, comparison
and export. Detection, classification, segmentation, oriented boxes and pose need separate fixtures
and real-data evidence. Multimodal, video, point-cloud and retrieval workflows need explicit contracts
and qualification before they can be advertised as complete.

| Area | Required evidence |
|---|---|
| Import and validation | Detect unsupported formats, malformed fields, missing media, invalid geometry, unknown classes, duplicates and split leakage before publication; preserve the supplied files. |
| Exploration | Stable row identity through filtering, sorting, sampling and linked views; clear indication of limits and omitted data. |
| Annotation and review | Reload and failed-save recovery, stale-edit conflicts, undo, review attribution, immutable commits and geometry-preserving export. |
| Intelligent analysis | Reproducible findings, underlying samples and counts, appropriate uncertainty, no unsupported accuracy claims, and useful abstention when evidence is weak. |
| Training and evaluation | Exact source versions, validated class maps, compatible task/model combinations, checkpoint selection, independent evaluation and retained per-sample metrics. |
| Comparison | Matched evaluation populations, fixed budgets, task-appropriate metrics, paired repeated runs and reporting of regressions. |
| Plugins and automation | Pinned code/dependencies, capability checks, bounded input/output, cancellation, no publication of invalid results and explicit restart recovery. |
| Teams and operations | Role enforcement, audit/backup/restore, supported storage concurrency, upgrade tests and platform-specific release evidence. |

## Dataset handling contract

“Any dataset” is a target for expanding supported formats, tasks and scale. Every operation needs an
explicit contract. Within it, complete the requested operation and preserve identity and provenance.
Outside it, explain the unsupported field, task or limit before producing a misleading partial result.
Never silently truncate a dataset, reinterpret unknown labels or report an incomplete analysis as success.

Test empty sets, missing and corrupt media, zero-area and out-of-bounds geometry, sparse classes,
null/nonfinite metrics, duplicate IDs, non-ASCII names, long paths, cancellation and interrupted writes.
Estimate materialization from file metadata before loading large row caches. Resource budgets are
operation-specific; raising a limit requires a workload benchmark rather than a blanket capacity claim.

An analysis failure must preserve the source version. A completed publication must remain discoverable
even if a later index refresh fails. Retrying an interrupted job requires inspecting existing outputs
so a repeated action does not silently duplicate or replace work.

## Intelligence acceptance criteria

Rank problems by reproducible evidence and let the user inspect why each sample or group was selected.
Use observed outcomes and reviewed labels to evaluate recommendation quality. Measure confirmed useful
findings per fixed review budget, reviewer time and subsequent held-out performance. Treat correlations,
outliers and model disagreements as review signals until verified.

Failure slice analysis currently compares supplied boolean outcomes across one categorical column.
It reports support, rates and adjusted Wilson intervals, withholding flags for undersupported or
ambiguous groups. The automatic discovery tool now searches two mapped features and their interactions,
freezes candidates, and checks a separate confirmation partition. Its bounded real-data POC and
synthetic scale evidence are in [readiness](readiness-poc.md). Broad automatic feature selection,
hidden-correlation checks and demonstrated reviewer usefulness remain open. An assistant that
recommends actions should eventually invoke these checked tools, cite the underlying versions and
respect the same access and mutation rules; fluent explanations alone do not establish correctness.

The existing [COCO report](coco-people-validation-2026-10-19.json) records a tested error-guided recipe
that underperformed uniform selection. Improving that result requires a new paired experiment with a
fixed review/training budget, common seeds and a held-out set untouched during selection. Preserve the
negative result when reporting subsequent experiments.

## Measured accuracy intervention — 7 November 2026

A validation-selected inference resolution change (640 to 960), with unchanged pretrained
YOLO11n weights, improved overall COCO person AP from 54.58 to 56.54 on the existing
500-image evaluation set. Small-person AP increased 8.90 points, but large-person AP
fell 7.54 points. Repeated warmed inference took 2.05 times as long on 64 validation
images. The 1280 candidate was rejected on validation because overall AP regressed.

This is an exploratory inference-setting result, not improved training or data selection.
The evaluation set was used in earlier experiments and failure discovery; it is not a
fresh customer holdout. Preserve the previous negative training result. Customer claims
require a frozen intervention on fresh customer data, acceptable slice regressions and
an agreed latency budget. See [evidence](accuracy-intervention-2026-11-07.json) and the
chart in `data/qualification/resolution-2026-11-07/comparison.pdf`.

## Competitive benchmarks

| Comparison target | Relevant capabilities to benchmark |
|---|---|
| [3LC](https://docs.3lc.ai/3lc/latest/index.html) | Linking samples to model performance, revisions, vision tasks and framework integrations. |
| [FiftyOne](https://docs.voxel51.com/plugins/index.html) | Exploration, embeddings, model evaluation and extensibility. |
| [Encord](https://encord.com/active/) | Data/label quality, failure discovery and active-learning workflows. |
| [Roboflow](https://roboflow.com/) | Onboarding, annotation, workflow composition and deployment. |

Compare the same customer task, data, hardware, review budget and evaluation criteria. Record task
completion time, confirmed findings, failed operations, recovery effort, model quality and total cost.
A feature checkbox or a synthetic success case cannot establish the overall ranking.

## Work order

1. Finish fresh desktop qualification for the new Compute workflow. Targeted HTTP permission tests
   and the Compute browser workflow passed on 7 November; see
   [verification](compute-verification-2026-11-07.json). Actual Electron interaction and fresh
   Linux/Windows install, upgrade, recovery and uninstall checks remain outstanding.
2. Qualify the supported task workflows and strengthen failure recovery, resource handling and
   installation/update behavior. Keep the matrix current with exact test commands and artifacts.
3. Improve evidence-based recommendations using paired real-data experiments and reviewer feedback.
   Add automatic failure discovery only with false-positive and sparse-data evaluations.
4. Complete the separately tracked breadth gaps: enterprise SSO/project isolation, remote scheduling,
   video and 3D data, retrieval relationships and additional model/framework support.
5. Publish competitive claims only for measured tasks, versions and workloads after the
   [release qualification](release-qualification.md) checks pass.
