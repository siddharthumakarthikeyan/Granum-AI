# Measured readiness POC — 26 October 2026

Granum now has bounded automatic failure discovery, project grants, atomic local job admission and
stricter import validation. The real-data workflow below passed. **This is an internal technical POC;
it does not close every product gap or qualify a customer release.** No clients have been contacted.

The [verification record](readiness-verification-2026-10-26.json) pins evidence and code hashes.
Local artifacts are under `data/qualification/readiness-2026-10-26-final/`:

- `report.json`: inputs, parameters, source fingerprints, per-split checks and limitations.
- `brief/Granum-technical-POC.pdf`: three-page measured demonstration, including negative results.
- `brief/page-1.png` through `page-3.png`: inspected previews of the PDF.
- `discovery-evidence.json`: the actual frozen candidates and confirmation results.
- `workspace/`, exports and preflight reports: inspectable immutable versions and round trips.
- `checks/`: retained backend and frontend JUnit results.

## Gaps addressed

| Change | Behavior and evidence | Boundary |
|---|---|---|
| Project grants | Exact project names constrain API listings, metadata, tables, lineage, run metrics, media caches, import roots and job visibility. Direct tests include symlinks, cached objects, transitive links, cycles, 1,100-object histories and worker context. | An API boundary for authenticated accounts, not an OS sandbox for plugins. Legacy accounts without a `projects` field remain unrestricted until migrated. Actual HTTP middleware tests await execution. |
| Local job admission | A configurable 1–64 active-job limit defaults to four. Model jobs share one slot. Admission is atomic; cancellation retains the slot until the worker exits. Excess work gets HTTP 429 rather than starting. | There is no waiting queue or remote/distributed scheduler. Adopted trainers retain their existing work and count against new admission. |
| Automatic failure discovery | Fits conditions on two supplied features, freezes selected candidates and checks a separate confirmation partition. Shows support, error rates, adjusted intervals, omissions and reasons to withhold a flag. | At most 100,000 rows. Distinct mappings and unique sample keys are required; hidden correlations, outcome leakage and human usefulness are not automatically established. |
| Import resilience | Strict bounded JSON, structural and geometry validation, absolute/Unicode media references, real first-frame decoding, cancellation and explicit capacity failures. Malformed structures fail before split publication. | COCO JSON is limited to 128 MiB per file; preflight decodes at most 64 MiB compressed and 40 million pixels per image. Oversized unchecked media blocks full validation instead of being called corrupt. Restricted accounts currently import COCO only. |
| Permission guidance | The dashboard displays project scope, prevents imports into unassigned projects, explains read-only roles and limits example creation to eligible accounts. | Frontend unit tests and production build passed; real Electron interaction remains unqualified. |

Use [shared-access migration](hardening.md) to assign existing accounts explicitly. Ordinary trusted
SDK calls have no project policy. Installed plugins retain the host account's permissions.

## Real datasets and difficult cases

| Dataset | Images | Annotations | Exercised splits | Difficult data observed |
|---|---:|---:|---|---|
| Existing COCO people qualification subset | 1,700 | 5,018 | Train 1,000; validation 200; test 500 | 340 unannotated images, 374 tiny boxes; up to 13 objects in an analyzed training image |
| Existing crowded aerial sample | 110 | 5,538 | Train 80; validation 30 | Duplicate category names, ignore regions, tiny objects; up to 181 objects in an analyzed training image |

All 1,810 images completed full first-frame decoding. Both datasets completed preflight, import,
actual isolated-plugin annotation analysis, an immutable edit/reopen and five total COCO split
export/reimport checks. Image references, IDs, image metadata and box coordinates were checked;
coordinate tolerance was `1e-8`. Source annotation files remained byte-identical. The COCO media
manifest verified all 1,700 image hashes. Explicit keep choices preserved the aerial labels and
reported its warnings. The controlled edit changed a weight; it was not a human label correction.

Six separate fault exercises covered non-object annotations, ambiguous categories, invalid dimensions,
invalid IDs, corrupt/missing media and cancellation. Invalid inputs were refused before publication;
repairable media issues were reported with choices. The broader regression suite also covers
nonfinite values, enormous integers, duplicate JSON keys, truncated JPEGs, media capacity limits,
Unicode paths and malformed later splits without partial earlier publication.

These inputs are challenging within a bounded computer-vision workflow. They do not establish
universal dataset support, million-image capacity or robustness for every format/task.

## Intelligence results

Fresh analysis used 500 previously recorded predictions from `uniform-seed-0`, split by unique image
SHA-256 into 250 discovery and 250 confirmation samples. An error meant at least one false positive
or false negative at the previously recorded operating confidence of 0.25. The supplied features
were object count and smallest relative object area.

The tool searched 39 conditions, found 15 eligible candidates and froze six before reading confirmation
outcomes. Five conditions passed the confirmation rule; one was withheld because adjusted intervals
overlapped. Conditions overlap and are not five independent discoveries. For example, images with
more than one object had 117/119 errors in confirmation versus 91/131 in their complement.

The confirmation rule combines minimum support and minimum rate gap with nonoverlapping Wilson
intervals, allocating error across both intervals for every frozen condition. Coverage is approximate;
see the [NIST binomial-proportion interval reference](https://www.itl.nist.gov/div898/handbook/prc/section2/prc241.htm).
Unique hashes address repeated media, not scene correlations or leakage through feature choice.
Do not repeatedly tune against confirmation. A new untouched test set is needed for subsequent model
selection. No fresh inference, training or reviewer usefulness study ran in this POC.

The previous three-paired-seed training experiment remains **−2.66 mean AP points** for the tested
error-guided selection recipe against uniform selection. These diagnostics do not overturn that
negative result or support a claim of improved model accuracy.

## Scale and regression evidence

A separate synthetic workload processed **100,000 rows in 2.345 seconds**, searching 120 conditions
and identifying the planted two-feature interaction. Sampled parent/child RSS peaked at 333,484,032
bytes (about 318 MiB). Sampling was every 50 ms during analysis; RSS includes host materialization
and may double-count shared pages. Source bytes and row identity were preserved; 100,001 rows were
refused clearly. See `data/qualification/discovery-scale-2026-10-26-verified/report.json`.
This is one local synthetic run, not a latency guarantee or an accuracy benchmark.

| Check in this milestone | Result |
|---|---|
| Relevant backend/core/import/access/jobs/compute regression | 365 passed; one Windows-path test skipped on Linux; three HTTP tests deselected |
| Frontend source suite | 242 passed across 27 files |
| Ruff on backend, tests and the three new POC tools | Passed |
| Application TypeScript and production dashboard build | Passed; existing large-bundle warning remains |
| Browser-test TypeScript | Passed; browser execution not performed |
| Real-data POC, six fault exercises and synthetic scale workload | Passed within the limits above |
| HTTP integration, actual Electron and fresh platform installations | Not executed successfully in this restricted session |

The session prevents local socket/GUI operation. Direct handler checks are useful but do not replace
middleware, transport or real desktop tests. Existing installers predate these source changes and must
be rebuilt and qualified before distribution. Earlier qualification reports remain historical evidence,
not proof that every previous test passed on this source revision.

## Reproduce without changing a user's workspace

Run from the repository with its development dependencies installed and the existing dataset files
available. Choose fresh output directories; the runners refuse to overwrite prior evidence. No dataset
download, public deployment or customer contact is performed.

```bash
env XDG_CONFIG_HOME=/tmp/granum-poc/config \
    XDG_DATA_HOME=/tmp/granum-poc/data \
    XDG_STATE_HOME=/tmp/granum-poc/state \
    .venv/bin/python tools/run_readiness_poc.py \
    --aerial /home/siddharth/winvm/shared/datasets/aerial_small \
    --output data/qualification/readiness-rerun

env MPLCONFIGDIR=/tmp/granum-poc/matplotlib \
    .venv/bin/python tools/render_readiness_poc.py \
    data/qualification/readiness-rerun/report.json \
    --output data/qualification/readiness-rerun/brief

env XDG_CONFIG_HOME=/tmp/granum-poc/config \
    XDG_DATA_HOME=/tmp/granum-poc/data \
    XDG_STATE_HOME=/tmp/granum-poc/state \
    .venv/bin/python tools/benchmark_discovery.py \
    --output data/qualification/discovery-scale-rerun
```

## Demonstration and customer gates

The technical demonstration can now show a malformed input refused, an aerial preflight warning,
an imported training table, derived annotation diagnostics, supported/withheld failure conditions,
an immutable edit and a verified export round trip. Use the saved PDF and evidence for review now.
A live desktop demonstration needs the actual launch checks below.

Before offering an installer to a pilot customer, complete fresh Linux and Windows installation,
launch, import/edit/reload, recovery, upgrade and uninstall on supported hosts. Execute the HTTP
project-access and browser workflows, verify package/source identities and qualify signing and
distribution. [Release qualification](release-qualification.md) retains the concrete checklist.

Product work still includes enterprise SSO, remote scheduling, video, point clouds, retrieval,
broader task/model/GPU qualification and evidence of reviewer benefit. Pilot scope must explicitly
exclude unfinished capabilities. See the [feature inventory](feature-coverage.json); no competitor
ranking or full feature equivalence has been established.

After those gates, seek three computer-vision design partners with COCO-compatible data, an existing
model and a person responsible for reviewing errors. Start with one dataset and one task per pilot.
Agree on the source version, permitted data handling, fixed review budget, baseline process and
acceptance measures before analysis:

1. Complete import → inspect → review → immutable version → export with no lost source data.
2. Record confirmed useful findings per 100 reviewed samples and time per confirmed finding, compared
   with the team's existing process on comparable samples. Keep reviewer decisions independent of
   how candidates were ranked where feasible.
3. Record failures, recoverability and assistance required; retain failures in the final report.
4. If measuring model improvement, use equal training/review budgets, paired seeds and a new untouched
   held-out set. Publish regressions and uncertainty alongside gains.

Draft outreach for review after qualification:

> We're building Granum, a desktop tool for inspecting vision datasets and tracing model failures
> back to reviewable samples. We have an internal demonstration on 1,810 images, including crowded
> aerial data. We're looking for three teams to evaluate one dataset and one review workflow with us.
> The pilot would measure useful findings and reviewer time against your current process. Would a
> short technical demonstration be relevant to your team?

This is an unsent draft. There are no customer commitments, delivery promises or model-improvement
claims attached to the current evidence.
