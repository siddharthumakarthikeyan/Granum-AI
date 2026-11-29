import { formatNumber } from "../components/ui";

interface SliceRow {
  group: string;
  samples: number;
  errors: number;
  error_rate: number;
  comparison_samples: number;
  comparison_error_rate: number | null;
  interval_low: number;
  interval_high: number;
  comparison_interval_low: number;
  comparison_interval_high: number;
  rate_gap: number;
  review_candidate: boolean;
  evidence: string;
}

const percent = (value: number) => `${(value * 100).toFixed(1)}%`;
const label = (key: string) => key.replaceAll("_", " ").replace(/^./, letter => letter.toUpperCase());

function isSliceRow(value: unknown): value is SliceRow {
  if (!value || typeof value !== "object") return false;
  const row = value as Record<string, unknown>;
  return typeof row.group === "string" && typeof row.evidence === "string" && typeof row.review_candidate === "boolean" &&
    ["samples", "errors", "error_rate", "comparison_samples", "interval_low", "interval_high", "comparison_interval_low", "comparison_interval_high", "rate_gap"]
      .every(key => typeof row[key] === "number" && Number.isFinite(row[key])) &&
    (row.comparison_error_rate === null || typeof row.comparison_error_rate === "number" && Number.isFinite(row.comparison_error_rate));
}

export function ComputeSummary({ summary }: { summary: Record<string, unknown> }) {
  if (["failure-slices", "failure-discovery"].includes(String(summary.kind)) && Array.isArray(summary.slices) && summary.slices.every(isSliceRow) &&
    typeof summary.method === "string" && typeof summary.note === "string") {
    return <section className="compute-slice-report" aria-label="Failure slice results">
      <p>{summary.kind === "failure-discovery" ? "Conditions were selected on discovery data. The rates below use the separate confirmation partition; each condition is compared with its complement." : "Groups are compared with all other rows in this version."} Expand a group to read its evidence.</p>
      {summary.kind === "failure-discovery" && <p className="muted small">Discovery: {formatNumber(Number(summary.discovery_samples))} samples · Confirmation: {formatNumber(Number(summary.confirmation_samples))} samples · {formatNumber(Number(summary.conditions_searched))} conditions searched · {formatNumber(Number(summary.selected_candidates))} frozen candidates</p>}
      {summary.kind === "failure-discovery" && summary.slices.length === 0 && <p>No condition met the discovery support and error-gap thresholds. No review flags were created.</p>}
      {Array.isArray(summary.omitted) && summary.omitted.filter((value): value is string => typeof value === "string").map((note, index) => <p className="compute-notice" key={index}>{note}</p>)}
      <div className="compute-report-scroll"><table>
        <caption>{summary.kind === "failure-discovery" ? "Confirmation error rates and adjusted uncertainty intervals" : "Observed error rates and adjusted uncertainty intervals"}</caption>
        <thead><tr><th scope="col">Group</th><th scope="col">Errors / samples</th><th scope="col">Error rate</th><th scope="col">Other groups</th><th scope="col">Gap</th><th scope="col">Assessment</th></tr></thead>
        <tbody>{summary.slices.map((row, index) => <tr key={index}>
          <th scope="row"><details><summary>{row.group}</summary><p>{row.evidence}</p></details></th>
          <td>{formatNumber(row.errors)} / {formatNumber(row.samples)}</td>
          <td>{percent(row.error_rate)}<small>Interval {percent(row.interval_low)}–{percent(row.interval_high)}</small></td>
          <td>{row.comparison_error_rate === null ? "Unavailable" : <>{percent(row.comparison_error_rate)}<small>{formatNumber(row.comparison_samples)} samples · {percent(row.comparison_interval_low)}–{percent(row.comparison_interval_high)}</small></>}</td>
          <td>{row.comparison_error_rate === null ? "—" : `${row.rate_gap >= 0 ? "+" : ""}${(row.rate_gap * 100).toFixed(1)} pp`}</td>
          <td><span className={row.review_candidate ? "compute-review-flag" : ""}>{row.review_candidate ? "Review candidate" : row.comparison_samples === 0 ? "No comparison" : "No supported gap"}</span></td>
        </tr>)}</tbody>
      </table></div>
      <p className="muted small">pp means percentage points. A review flag requires sufficient samples, the configured minimum gap, and separated intervals.</p>
      <p className="muted small">{summary.method}</p><p className="compute-notice">{summary.note}</p>
    </section>;
  }
  if (Object.values(summary).every(value => value === null || ["string", "number", "boolean"].includes(typeof value))) {
    return <dl className="compute-summary-values">{Object.entries(summary).map(([key, value]) => <div key={key}>
      <dt>{label(key)}</dt><dd>{value === null ? "Unavailable" : typeof value === "number" ? formatNumber(value) : typeof value === "boolean" ? value ? "Yes" : "No" : String(value)}</dd>
    </div>)}</dl>;
  }
  return <pre>{JSON.stringify(summary, null, 2)}</pre>;
}
