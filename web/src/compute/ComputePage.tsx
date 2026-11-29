import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { Job, ObjectEntry, ProjectSummary, TableMetadata } from "../api/types";
import { EmptyState, formatNumber, Icon, PageHeader, Progress } from "../components/ui";
import { routeHref } from "../router";
import { useStore } from "../store/store";
import type { ComputeCatalogue, ComputeManifest, ComputeResult, ParameterValue } from "./types";
import { ComputeSummary } from "./ComputeSummary";
import "./compute.css";

const message = (error: unknown) => error instanceof Error ? error.message : String(error);
const ACTIONS: Record<string, string> = {
  "compute-install": "Install", "compute-uninstall": "Uninstall", "compute-check": "Health check", "compute-run": "Analysis",
};

export function ComputePage({ project, table }: { project?: string; table?: string }) {
  const [catalogue, setCatalogue] = useState<ComputeCatalogue | null>(null);
  const [jobs, setJobs] = useState<Job<ComputeResult>[]>([]);
  const [selected, setSelected] = useState("");
  const [tab, setTab] = useState<"tools" | "activity">("tools");
  const [error, setError] = useState("");
  const [connectionError, setConnectionError] = useState("");
  const [pending, setPending] = useState(false);
  const [cancelling, setCancelling] = useState<string[]>([]);
  const [search, setSearch] = useState("");
  const mounted = useRef(false);
  const generation = useRef(0);
  const readOnly = useStore(state => state.licence?.mode === "read_only");

  const refresh = useCallback(async (force = false) => {
    const mine = ++generation.current;
    try {
      const [next, history] = await Promise.all([api.computeCatalogue(force), api.computeJobs()]);
      if (!mounted.current || mine !== generation.current) return;
      setCatalogue(next); setJobs(history); setConnectionError("");
      setCancelling(current => current.filter(id => history.some(job => job.id === id && job.status === "running")));
    } catch (reason) {
      if (mounted.current && mine === generation.current) setConnectionError(message(reason));
    }
  }, []);

  useEffect(() => {
    mounted.current = true;
    let stopped = false;
    let timer: number;
    const poll = async () => {
      await refresh();
      if (!stopped) timer = window.setTimeout(() => void poll(), 2000);
    };
    void poll();
    return () => { stopped = true; mounted.current = false; generation.current++; window.clearTimeout(timer); };
  }, [refresh]);

  const start = async (action: () => Promise<Job<ComputeResult>>) => {
    setPending(true); setError("");
    // Invalidate any poll that began before the operation was submitted.
    generation.current++;
    try {
      const job = await action();
      if (!mounted.current) return;
      setJobs(current => [job, ...current.filter(item => item.id !== job.id)]);
      setTab("activity");
      await refresh();
    } catch (reason) {
      if (mounted.current) setError(message(reason));
    } finally { if (mounted.current) setPending(false); }
  };

  const cancel = async (id: string) => {
    setError("");
    setCancelling(current => [...current, id]);
    try { await api.cancelJob(id); await refresh(); }
    catch (reason) { if (mounted.current) { setError(message(reason)); setCancelling(current => current.filter(value => value !== id)); } }
  };

  const installedById = new Map(catalogue?.installed.map(item => [item.id, item]));
  const listings = catalogue?.plugins ?? [];
  const tools = [
    ...listings.map(item => ({ id: item.id, manifest: item as ComputeManifest | undefined, available: item, installed: installedById.get(item.id) })),
    ...(catalogue?.installed ?? []).filter(item => !listings.some(available => available.id === item.id))
      .map(item => ({ id: item.id, manifest: item.manifest, available: undefined, installed: item })),
  ];
  const active = tools.find(item => item.id === selected) ?? tools[0];
  const busy = pending || jobs.some(job => job.status === "running" && job.context?.plugin === active?.id);
  const canManage = Boolean(catalogue?.can_manage) && !readOnly;
  const canRun = Boolean(catalogue?.can_run) && !readOnly;
  const running = jobs.filter(job => job.status === "running").length;

  return <div className="page compute-page">
    <PageHeader title="Compute" context={project ?? "Workspace"} subtitle="Turn dataset questions into repeatable analysis."
      actions={<button className="button" disabled={pending} onClick={() => void refresh(true)}><Icon name="refresh" />Refresh</button>} />
    <div className="compute-overview" aria-label="Compute overview">
      <span><strong>{tools.length}</strong> available tools</span>
      <span><strong>{catalogue?.installed.filter(item => item.health === "ready").length ?? 0}</strong> ready to run</span>
      <span><strong>{running}</strong> active jobs</span>
      <span className="compute-overview-note"><Icon name="layers" size={15} />Results saved as dataset versions</span>
    </div>
    {connectionError && <div className="form-error" role="alert">{connectionError} <button className="button small" onClick={() => void refresh()}>Retry connection</button></div>}
    {error && <div className="form-error" role="alert">{error} <button className="button small" onClick={() => setError("")}>Dismiss</button></div>}
    {!catalogue && !connectionError && <p role="status" className="muted"><span className="spinner" /> Loading compute tools…</p>}
    {catalogue && <>
      {catalogue.errors.length > 0 && <details className="compute-notice"><summary>{catalogue.errors.length} catalogue issue{catalogue.errors.length === 1 ? "" : "s"}</summary>
        {catalogue.errors.map((item, i) => <p key={i}><strong>{item.source}</strong>: {item.error}</p>)}
      </details>}
      {!catalogue.can_run && <p className="compute-notice">A reviewer or administrator can run analysis. Administrators manage plugin installations.</p>}
      <div className="compute-tabs" role="tablist" aria-label="Compute views" onKeyDown={event => {
        if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
        event.preventDefault();
        const next = event.key === "Home" ? "tools" : event.key === "End" ? "activity" : tab === "tools" ? "activity" : "tools";
        setTab(next); document.getElementById(`compute-${next}-tab`)?.focus();
      }}>
        <button role="tab" id="compute-tools-tab" aria-controls="compute-tools-panel" aria-selected={tab === "tools"} tabIndex={tab === "tools" ? 0 : -1} onClick={() => setTab("tools")}>Tools</button>
        <button role="tab" id="compute-activity-tab" aria-controls="compute-activity-panel" aria-selected={tab === "activity"} tabIndex={tab === "activity" ? 0 : -1} onClick={() => setTab("activity")}>Activity <span>{jobs.length}</span></button>
      </div>
      <div role="tabpanel" id="compute-tools-panel" aria-labelledby="compute-tools-tab" hidden={tab !== "tools"}>
        <div className="compute-layout">
          <aside className="compute-catalogue" aria-label="Compute tools">
            <label className="compute-search"><Icon name="search" size={16} /><input type="search" aria-label="Search compute tools" placeholder="Find a tool…" value={search} onChange={event => setSearch(event.target.value)} /></label>
            {tools.filter(item => `${item.manifest?.title ?? item.id} ${item.manifest?.description ?? ""}`.toLowerCase().includes(search.toLowerCase())).map(item =>
              <button key={item.id} className={`compute-tool${item.id === active?.id ? " selected" : ""}`} aria-pressed={item.id === active?.id} onClick={() => setSelected(item.id)}>
                <span className="compute-tool-icon"><Icon name="chart" size={20} /></span><span><strong>{item.manifest?.title ?? item.id}</strong><small>{item.installed ? healthLabel(item.installed.health) : "Available to install"}</small></span>
              </button>)}
            {tools.length === 0 && <p className="muted">No tools are available.</p>}
            {tools.length > 0 && !tools.some(item => `${item.manifest?.title ?? item.id} ${item.manifest?.description ?? ""}`.toLowerCase().includes(search.toLowerCase())) && <p className="muted">No matching tools.</p>}
          </aside>
          {active && <section className="compute-detail" aria-label={active.manifest?.title ?? active.id}>
            <div className="compute-detail-head"><div><span className="compute-eyebrow">{active.available?.source === "bundled" ? "Included with Granum" : "Workspace plugin"}</span>
              <h2>{active.manifest?.title ?? active.id}</h2></div><span className={`compute-state ${active.installed?.health === "ready" ? "ready" : ""}`}>{active.installed ? healthLabel(active.installed.health) : "Not installed"}</span></div>
            <p className="compute-description">{active.manifest?.description ?? "The installed plugin record could not be read. Restore its catalogue, then reinstall it."}</p>
            <div className="compute-plugin-meta"><span>Version {active.installed?.manifest?.version ?? active.manifest?.version ?? "unknown"}</span>
              <span title={active.available?.source ?? active.installed?.source}>{active.available?.source ?? active.installed?.source ?? "Catalogue unavailable"}</span></div>
            {active.installed?.health_error && <p className="form-error">{active.installed.health_error}</p>}
            {active.available && active.installed?.revision !== active.available.revision && active.installed && <p className="compute-notice">A different catalogue revision is available. Updating replaces this tool’s environment.</p>}
            <div className="compute-actions">
              {active.available && <button className={`button${active.installed?.health === "ready" ? "" : " primary"}`} disabled={!canManage || busy}
                onClick={() => void start(() => api.installCompute(active.id, active.available!.revision))}>
                <Icon name="download" />{!active.installed ? "Install tool" : active.installed.revision !== active.available.revision ? "Update tool" : "Reinstall"}</button>}
              {active.installed?.manifest && <>
                <button className="button" disabled={!canManage || busy} onClick={() => void start(() => api.checkCompute(active.id))}>Check environment</button>
                <button className="button subtle" disabled={!canManage || busy} onClick={() => {
                  if (window.confirm(`Uninstall ${active.installed?.manifest?.title}? Existing dataset results are kept.`)) void start(() => api.uninstallCompute(active.id));
                }}>Uninstall</button>
              </>}
            </div>
            {active.available?.source !== "bundled" && <p className="muted small">Plugins execute Python with the service account’s file and network access. Install only from a source you trust.</p>}
            {active.installed?.manifest && active.installed.revision ? <ComputeForm key={`${active.id}:${active.installed.revision}:${project ?? ""}:${table ?? ""}`}
              plugin={active.installed.manifest} revision={active.installed.revision} project={project} table={table}
              disabled={!canRun || busy || active.installed.health !== "ready"} onRun={start} /> :
              <div className="compute-setup"><Icon name="layers" size={26} /><h3>Ready when you are</h3><p>{canManage ? "Install this tool to choose a dataset and configure your analysis." : "Ask your workspace administrator to install this tool."}</p></div>}
          </section>}
        </div>
      </div>
      <div role="tabpanel" id="compute-activity-panel" aria-labelledby="compute-activity-tab" hidden={tab !== "activity"}>
        {jobs.length === 0 ? <EmptyState title="Your analyses will appear here"><p>Run a tool to see its progress, logs, and results.</p></EmptyState> :
          <div className="compute-jobs">{jobs.map(job => <article key={job.id} className="compute-job" aria-label={`${ACTIONS[job.kind] ?? job.kind}: ${job.context?.title ?? job.context?.plugin ?? job.id}`}>
            <div className="compute-job-head"><div><span className="compute-eyebrow">{ACTIONS[job.kind] ?? job.kind}</span><h3>{job.context?.title ?? job.context?.plugin ?? "Compute job"}</h3></div>
              <span className={`compute-state ${job.status === "done" ? "ready" : job.status === "failed" ? "failed" : ""}`}>{job.status === "done" ? "Completed" : job.status === "running" ? "Running" : job.status === "cancelled" ? "Cancelled" : "Failed"}</span></div>
            {job.context?.project && <p className="muted small">{job.context.project} / {job.context.table_name ?? "Dataset"}</p>}
            <div className="compute-job-progress"><span>{job.phase}</span><span>{job.total > 0 ? `${formatNumber(job.done)} / ${formatNumber(job.total)} · ` : ""}{Math.round(job.elapsed)}s</span></div>
            {job.status === "running" && <Progress done={job.done} total={job.total} />}
            {job.error && <p className="form-error">{job.error}</p>}
            {job.result?.columns && <p className="muted small">Added {job.result.columns.join(", ")}</p>}
            <div className="compute-actions">
              {job.result?.url && job.result.project && <a className="button primary" href={routeHref({ name: "table", project: job.result.project, url: job.result.url })}>Open result <Icon name="open" /></a>}
              {job.context?.table && job.context.project && <a className="button subtle" href={routeHref({ name: "table", project: job.context.project, url: job.context.table })}>Source version</a>}
              {job.status === "running" && (job.kind === "compute-run" ? canRun : canManage) && <button className="button" disabled={cancelling.includes(job.id)} onClick={() => void cancel(job.id)}>{cancelling.includes(job.id) ? "Cancelling…" : "Cancel job"}</button>}
            </div>
            {job.result?.summary && <details className="compute-log" open={job.result.summary.kind === "failure-slices"}><summary>Result summary</summary><ComputeSummary summary={job.result.summary} /></details>}
            <details className="compute-log"><summary>Job log · {job.id}</summary><pre>{job.log?.join("\n") || "No output recorded."}</pre></details>
          </article>)}</div>}
      </div>
    </>}
  </div>;
}

function healthLabel(health: string) {
  return health === "ready" ? "Ready" : health === "failed" ? "Needs attention" : health === "missing environment" ? "Environment missing" : "Needs repair";
}

export function ComputeForm({ plugin, revision, project: initialProject = "", table: initialTable = "", disabled, onRun }: {
  plugin: ComputeManifest; revision: string; project?: string; table?: string; disabled: boolean;
  onRun: (action: () => Promise<Job<ComputeResult>>) => Promise<void>;
}) {
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [project, setProject] = useState(initialProject);
  const [tables, setTables] = useState<ObjectEntry[]>([]);
  const [table, setTable] = useState(initialTable);
  const [metadata, setMetadata] = useState<TableMetadata | null>(null);
  const [inputs, setInputs] = useState<Record<string, string>>({});
  const [values, setValues] = useState<Record<string, ParameterValue>>(() => Object.fromEntries(Object.entries(plugin.parameters).map(([key, spec]) => [key, spec.default])));
  const [prefix, setPrefix] = useState(plugin.id.replaceAll("-", "_").slice(0, 32));
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [tablesReady, setTablesReady] = useState(false);
  // Catalogue polling returns new objects; only a changed contract may reset mappings.
  const inputKinds = JSON.stringify(plugin.inputs);

  useEffect(() => {
    let alive = true;
    void api.projects().then(next => { if (alive) setProjects(next); }).catch(reason => { if (alive) setError(message(reason)); });
    return () => { alive = false; };
  }, [retry]);
  useEffect(() => {
    let alive = true;
    setTables([]); setTablesReady(false); setMetadata(null); setError("");
    if (project) void api.tables(project).then(next => { if (alive) { setTables(next.filter(item => item.type === "table")); setTablesReady(true); } })
      .catch(reason => { if (alive) setError(message(reason)); });
    return () => { alive = false; };
  }, [project, retry]);
  useEffect(() => {
    let alive = true;
    setMetadata(null); setInputs({});
    if (table && tables.some(item => item.url === table)) void api.table(table).then(next => {
      if (!alive) return;
      if (next.project_name !== project) { setError("This version belongs to another project. Choose a version from this project."); return; }
      setMetadata(next);
      setInputs(Object.fromEntries(Object.entries(plugin.inputs).map(([alias, kinds]) => [alias, next.columns.find(column => kinds.includes(column.kind))?.name ?? ""])));
    }).catch(reason => { if (alive) setError(message(reason)); });
    return () => { alive = false; };
  }, [table, tables, project, inputKinds]);

  const problem = !metadata ? "Choose a dataset version to run this analysis." :
    metadata.row_count < 1 || metadata.row_count > 100000 ? "Choose a version with 1–100,000 rows." :
    Object.entries(plugin.inputs).some(([alias, kinds]) => !metadata.columns.some(column => column.name === inputs[alias] && kinds.includes(column.kind))) ? "Map every input to a compatible dataset column." :
    !/^[A-Za-z][A-Za-z0-9_]{0,31}$/.test(prefix) ? "Use a prefix starting with a letter, up to 32 letters, numbers or underscores." :
    Object.keys(plugin.outputs).some(key => metadata.columns.some(column => column.name === `${prefix}_${key}`)) ? "These output columns already exist. Choose a different prefix." :
    parameterProblem(plugin, values);

  return <form className="compute-form" aria-label="Configure analysis" onSubmit={event => {
    event.preventDefault();
    if (disabled || problem || error || !metadata) return;
    void onRun(() => api.runCompute({ plugin: plugin.id, revision, table: metadata.url, inputs, parameters: values, prefix }));
  }}>
    <h3>Run analysis</h3>
    {error && <p className="form-error" role="alert">{error} <button type="button" className="button small" onClick={() => { setError(""); setRetry(value => value + 1); }}>Retry loading</button></p>}
    <div className="compute-fields">
      <label className="field">Project<div className="select-wrap"><select aria-label="Analysis project" value={project} disabled={disabled} onChange={event => { setProject(event.target.value); setTable(""); setMetadata(null); }}>
        <option value="">Choose project</option>{projects.map(item => <option key={item.name} value={item.name}>{item.name}</option>)}</select></div></label>
      <label className="field">Dataset version<div className="select-wrap"><select aria-label="Dataset version" value={table} disabled={disabled || !project || !tablesReady} onChange={event => { setTable(event.target.value); setMetadata(null); setError(""); }}>
        <option value="">{project && !tablesReady ? "Loading versions…" : "Choose version"}</option>{tables.map(item => <option key={item.url} value={item.url}>{item.dataset_name} / {item.name} · {formatNumber(item.row_count)} rows</option>)}</select></div></label>
    </div>
    {tablesReady && tables.length === 0 && <p className="muted">This project has no dataset versions yet.</p>}
    {tablesReady && table && !tables.some(item => item.url === table) && <p className="form-error">The requested dataset version is unavailable. Choose another version.</p>}
    {metadata && <p className="compute-source"><Icon name="datasets" size={15} /><span>{formatNumber(metadata.row_count)} rows · <a href={routeHref({ name: "table", project, url: metadata.url })}>Inspect source version</a></span></p>}
    {metadata && <fieldset disabled={disabled}><legend>Inputs</legend><div className="compute-fields">{Object.entries(plugin.inputs).map(([alias, kinds]) =>
      <label className="field" key={alias}>{alias}<div className="select-wrap"><select aria-label={`Input ${alias}`} value={inputs[alias] ?? ""} onChange={event => setInputs(current => ({ ...current, [alias]: event.target.value }))}>
        <option value="">Choose column</option>{metadata.columns.filter(column => kinds.includes(column.kind)).map(column => <option key={column.name}>{column.name}</option>)}</select></div><small className="muted">{kinds.join(", ")}</small></label>)}</div></fieldset>}
    {Object.keys(plugin.parameters).length > 0 && <fieldset disabled={disabled}><legend>Parameters</legend><div className="compute-fields">{Object.entries(plugin.parameters).map(([key, spec]) =>
      <label className="field" key={key}>{spec.label}{spec.kind === "boolean" ? <input type="checkbox" checked={values[key] === true} onChange={event => setValues(current => ({ ...current, [key]: event.target.checked }))} /> :
        spec.kind === "choice" ? <div className="select-wrap"><select value={String(values[key])} onChange={event => setValues(current => ({ ...current, [key]: event.target.value }))}>{spec.choices.map(choice => <option key={choice}>{choice}</option>)}</select></div> :
          <input type={spec.kind === "string" ? "text" : "number"} maxLength={spec.kind === "string" ? 2000 : undefined} min={spec.minimum ?? undefined} max={spec.maximum ?? undefined} step={spec.kind === "integer" ? 1 : "any"}
            value={String(values[key] ?? "")} onChange={event => { const value = event.target.value; setValues(current => ({ ...current, [key]: spec.kind === "string" || value === "" ? value : Number(value) })); }} />}</label>)}</div></fieldset>}
    <fieldset disabled={disabled}><legend>Results</legend><label className="field">Output prefix<input type="text" value={prefix} maxLength={32} onChange={event => setPrefix(event.target.value)} /></label>
      <div className="compute-output-list">{Object.keys(plugin.outputs).map(key => <code key={key}>{prefix}_{key}</code>)}</div></fieldset>
    <p className="muted small">Creates a new dataset version with these columns and the analysis settings. Your source version is preserved.</p>
    {problem && <p className="compute-form-hint" role="status">{problem}</p>}
    <button className="button primary" type="submit" disabled={disabled || Boolean(problem) || Boolean(error)}><Icon name="play" />Run analysis</button>
  </form>;
}

export function parameterProblem(plugin: ComputeManifest, values: Record<string, ParameterValue>): string | null {
  for (const [key, spec] of Object.entries(plugin.parameters)) {
    const value = values[key];
    if (spec.kind === "integer" || spec.kind === "number") {
      if (typeof value !== "number" || !Number.isFinite(value) || (spec.kind === "integer" && !Number.isSafeInteger(value)) ||
        (spec.minimum !== null && value < spec.minimum) || (spec.maximum !== null && value > spec.maximum)) return `Enter a valid value for ${spec.label}.`;
    } else if (spec.kind === "boolean" ? typeof value !== "boolean" : typeof value !== "string" || value.length > 2000 || (spec.kind === "choice" && !spec.choices.includes(value))) {
      return `Enter a valid value for ${spec.label}.`;
    }
  }
  return null;
}
