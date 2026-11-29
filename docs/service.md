# Service and CLI

## Commands

```bash
granum open [--browser] [--no-window]              # open the Granum window (starting the service if needed)
granum app install [--port N] [--no-autostart] [--no-launcher]
granum app status
granum app stop                                    # idle-only shutdown; refuses active work
granum app uninstall                               # removes service and launcher; data is kept
granum version
granum service [--open] [--host 127.0.0.1] [--port 8000] [--data-root DIR]... [--allow-host H]... [--allow-origin O]...
               [--scan-interval S] [--watch/--no-watch] [--cache-size BYTES] [--cache-timeout S]
granum import coco SPLIT=PATH... --project NAME [--dataset NAME] [--media full|sample|none]
                   [--choose CODE=OPTION]... [--check-only] [--fail-on block|warn|never] [--json]
granum thumbnails create <table-or-run-url>
granum config show | path | validate
```

Global options go before the command: `granum --project-root-url /data/granum service`.

## Configuration

Settings resolve, highest priority first, from command-line flags, environment variables, the project, user and system config files (`granum config path`), then built-in defaults. `granum config show` reports where each value came from.

| Setting | Environment variable | Default |
|---|---|---|
| `project-root-url` | `GRANUM_PROJECT_ROOT_URL` | `~/granum` |
| `service.port` | `GRANUM_SERVICE_PORT` | `8000` |
| `service.data-roots` | `GRANUM_SERVICE_DATA_ROOTS` | your home folder |
| `service.allowed-origins` | `GRANUM_SERVICE_ALLOWED_ORIGINS` | none |
| `service.max-active-jobs` | `GRANUM_SERVICE_MAX_ACTIVE_JOBS` | `4` (range 1–64) |
| `log-level` | `GRANUM_LOG_LEVEL` | `WARNING` |
| `log-file` | `GRANUM_LOG_FILE` | none |

The project root may be a local path or an fsspec URL (`s3://`, `gs://`, `az://`) with the matching extra installed.

## Running as an app

`./install.sh` (or `granum app install`) sets Granum up to run without a terminal:

| Piece | File | Notes |
|---|---|---|
| Background service | `~/.config/systemd/user/granum.service` | Starts at login, restarts on failure. Manage with `systemctl --user status granum` (or `restart`, `stop`) |
| Launcher | `~/.local/share/applications/granum.desktop` | Runs `granum open`, which shows Granum in its own window |
| Desktop storage | Electron's `Granum` user-data directory (normally `~/.config/Granum`) | Persistent workspace profile, window geometry and desktop log |
| Log | `~/.local/state/granum/service.log` | Service output |
| Project root | `~/.config/granum/config.granum.yaml` | Pinned at install, so the service, launcher and terminal always use the same data |

Installing again checks for idle shutdown before rewriting these files and starting the service;
active jobs prevent replacement. Project data is never modified. The
service works in `~/granum-training` (beside the project root), so pretrained weights the trainer
downloads are kept there.

The service starts when you log in. To keep it running when you are logged out (for example on a
shared workstation), enable lingering once: `sudo loginctl enable-linger $USER`.

The `.deb` and Windows installer provide the desktop and terminal launchers. Their engine starts on
demand; installing a systemd user service is optional. Closing the desktop leaves active work running.
On Windows it requests an idle-only engine shutdown. No macOS desktop package is provided.

The standalone shell uses Electron; `granum open` never automatically opens a browser. `--browser`
is an explicit compatibility option, and `--no-window` starts only the local engine. The pip package
and SDK remain usable without Electron. See [Desktop setup](desktop.md).

## Security model

Local-only service use keeps data on the configured machine. Cloud roots and explicitly configured
shared access transfer data to the destinations/users you choose.

- **Paths**: every client-supplied URL is checked before it is opened. Object URLs must sit under a
  scan root, media URLs must be referenced by an indexed table or a running preflight, and import
  sources must sit under a data root.
- **Local access**: a service on 127.0.0.1 is still reachable from any web page open in the browser.
  Requests must carry a loopback `Host` (defeating DNS rebinding), cross-origin requests are refused
  unless allowed with `--allow-origin`, and writes must be JSON.
- **Local mode** rejects non-loopback peers. **Shared mode** requires authenticated HTTPS and assigns
  workspace-wide roles; author names come from the authenticated account. Non-loopback startup without
  the registry and TLS fails closed. Optional exact project grants restrict data and jobs; legacy
  accounts without grants retain workspace-wide access. See the migration instructions in hardening.
  SSO and operating-system isolation are not implemented.

See [Operational hardening](hardening.md) for account provisioning, TLS, audit failures, backup/restore,
stale-edit handling and unsupported NFS/cloud concurrency. `/api/access` reports the access scope;
`/api/health` includes build identity and defensive view budgets.

Background admission reserves capacity atomically. Training, screening, prelabeling, segmentation,
embedding and training-dependency installation share one model slot. A busy service refuses new work
with HTTP 429 and `Retry-After: 5`; no job or partial output is created. Cancellation retains its slot
until the worker and final checkpoint finish. Surviving trainer processes are adopted after restart
and count against new admission. This is bounded local execution, not a remote scheduler or durable queue.

## REST API

Interactive documentation is served at `http://127.0.0.1:8000/docs`.

| Area | Endpoints |
|---|---|
| Meta | `GET /api/health`, `GET /api/stats`, `POST /api/reindex` |
| Projects | `GET /api/projects`, `GET /api/projects/{project}/tables`, `.../runs`, `.../lineage`, `.../imports`, `.../imports/{id}`, `POST /api/projects/{project}/rename`, `POST /api/projects/{project}/delete` |
| Tables | `GET /api/table`, `GET /api/table/rows`, `GET /api/table/arrow`, `GET /api/table/sample`, `POST /api/table/commit` |
| Runs | `GET /api/run`, `GET /api/run/joined`, `GET /api/run/learning`, `GET /api/run/image-rounds` |
| Media | `GET /api/media` (with optional `size` for thumbnails) |
| Import | `GET /api/import/browse`, `POST /api/import/preflight`, `POST /api/import/commit` |
| Jobs | `GET /api/jobs/{id}`, `POST /api/jobs/{id}/cancel` |
| Compute | `GET /api/compute`, `GET /api/compute/jobs`, `POST /api/compute/install`, `.../check`, `.../uninstall`, `.../run` |
| Review and shipping | `GET /api/qa`, `GET /api/qa/version`, `GET /api/qa/image`, `POST /api/qa/status`, `POST /api/qa/comment`, `POST /api/qa/isolate`, `POST /api/qa/return`, `POST /api/qa/delete`, `POST /api/qa/ship` |
| Curation | `GET /api/reviews`, `POST /api/reviews`, `GET /api/reviews/history`, `POST /api/datasets/remove`, `GET /api/datasets/removed`, `POST /api/datasets/restore` |
| Training | `GET /api/training/status`, `POST /api/training` |

Legacy example: ship one set after every image is marked reviewed. This does **not** approve the release.
Current approval is a separate `POST /api/qa/approve` operation over exact reviewed contents; approved-only
training requests `release_id` and `require_approved: true`.

```bash
curl -s "http://127.0.0.1:8000/api/qa?project=aerial&dataset=human_aerial" | jq '.ready'
curl -s -X POST http://127.0.0.1:8000/api/qa/ship \
     -H 'Content-Type: application/json' \
     -d '{"project": "aerial", "dataset": "human_aerial", "author": "ana", "note": "batch 1",
          "sets": {"train": "<url of the train version to ship>"}}'   # omit "sets" to ship the newest version of every set'
```

`POST /api/training` returns `409` for any version that has not been shipped.

## Training jobs

`POST /api/training` starts `python -m granum.training.train` on the service's machine, one job at a time.
Trainings outlive the service: each trainer runs in its own session with its output in
`~/.local/state/granum/training/*.log`, the installed service stops only itself on restart (`KillMode=process`),
and a restarted service reconnects to trainers that are still running, so progress, the log and Cancel keep
working. A dashboard run whose trainer died while no service was watching is marked **Interrupted**. Progress, phase and log lines are available from `GET /api/jobs/{id}`, and cancelling
terminates the process and marks the run cancelled. Supported families are listed by
`GET /api/training/status` with whether each is installed and the GPU found.

## Compute plugins

Compute plugins run on the service host in a dedicated Python environment per installation.
The bundled **Annotation metrics** and **Failure slice analysis** tools install without downloads. Set `GRANUM_COMPUTE_CATALOGS`
before service startup to a comma-separated list of absolute local catalogue paths, local `file:`
URLs or HTTPS URLs. Relative wheel URLs resolve against the catalogue location. HTTPS catalogues
must reference HTTPS wheels. The dashboard cannot register arbitrary catalogue locations.

Catalogues use `{"version": 1, "plugins": [<manifest>]}`. Every external plugin lists all its
dependency wheels and SHA-256 hashes. Granum verifies hashes, installs with `--no-index --no-deps`,
checks dependencies and imports the entry point before activating the installation. Pip 23 or newer
is a host dependency; it targets a pip-free virtual environment, including in desktop builds that
omit `ensurepip`. A failed update keeps the previous installation. Duplicate plugin IDs disable
installation of that ID. External wheels cannot replace the bundled SDK.

Plugins are trusted Python code with the service account's filesystem and network permissions.
The virtual environment isolates dependencies, not privileges. Configure only catalogues you trust.
There is no remote worker scheduler, container security boundary or public marketplace in this release.

`GET /api/compute` returns manifests, catalogue revisions, installed-environment health, source errors
and `can_manage`/`can_run`. Revisions include both the manifest and SDK bytes, so a worker-code update
requires a refreshed installation choice. Install requests include `plugin` and the displayed `revision`. Check
and uninstall requests include `plugin`. Run requests include:

```json
{
  "plugin": "annotation-metrics",
  "revision": "<64-character revision from the installed record>",
  "table": "<exact source table URL>",
  "inputs": {"annotations": "bbs"},
  "parameters": {"small_area": 1024, "border_margin": 1},
  "prefix": "inspection"
}
```

Stale catalogue or installation revisions return `409`; invalid mappings and parameters return
`400`; shared-role and path restrictions return `403`. Management requires an administrator;
reviewers can run installed tools and cancel analysis jobs. Only administrators can cancel
environment changes. Read-only licensing prevents mutations through the existing service policy.

Accepted operations return a job record. Poll `GET /api/jobs/{id}` or `GET /api/compute/jobs` for
progress and bounded logs. The registry retains recent history (up to 32 restored jobs, shared
with other job kinds), checkpoints accepted and terminal states, and marks unfinished work as
interrupted after restart. In-flight progress and logs are not crash-persistent. Compute workers
are not reattached or automatically replayed. Inspect installations and dataset versions before
retrying interrupted operations. Cancellation cannot undo an already published result.

One operation per plugin is allowed at a time. Source Parquet metadata is checked before loading
rows: the whole table must fit the 128 MiB uncompressed materialization budget, plus any stricter
service limits. Jobs accept 1–100,000 source rows, up to 64 MiB of
selected Arrow data, serialized input and serialized output, and a 64 KiB summary. A compute
subprocess has a one-hour deadline. Results must identify every source row exactly once and match
the declared output types. Valid results produce a new table version with source identity, plugin
and SDK fingerprints, parameters, mappings, input/output hashes and a summary recorded as provenance.
