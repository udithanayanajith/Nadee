import { useState } from "react";
import DataTable from "./DataTable";
import MetricCard from "./MetricCard";
import XaiPanel, { XaiSummary } from "./XaiPanel";
import WhatIfPanel from "./WhatIfPanel";
import StageOnePanel from "./StageOnePanel";

const number = (value, digits = 0) =>
  Number(value ?? 0).toLocaleString(undefined, { maximumFractionDigits: digits, minimumFractionDigits: digits });
const money = (value) => "LKR " + number(value);
const pieces = (value) => number(value) + " pcs";

const views = [
  { id: "overview", label: "Overview", hint: "Decision and XAI explanation" },
  { id: "stage-one", label: "Workforce allocation", hint: "Grade-based shift assignments" },
  { id: "options", label: "Interventions", hint: "Historical scenarios and costs" },
  { id: "what-if", label: "What-if", hint: "Compare feasible allocations" },
  { id: "production", label: "Production plan", hint: "Capacity and staffing" },
];

export default function ResultsPanel({ result, order, onNewEstimate, onOpenEmployees }) {
  const [activeView, setActiveView] = useState("overview");
  const plan = result.production_plan;
  const recommended = plan.recommended;
  const projection = recommended.projection;
  const n1 = result.n1_analysis;
  const n2 = result.n2_analysis;
  const status = result.decision.startsWith("CAPACITY FIT") ? "fit" : result.decision.startsWith("TIGHT") ? "warning" : "danger";
  const activeLabel = views.find((view) => view.id === activeView)?.label || "Overview";

  return (
    <main className="app-shell">
      <div className="results">
        <div className="results-header">
          <div>
            <p className="eyebrow">Assessment result / Capacity decision</p>
            <h1>Order production plan</h1>
            <p className="sub">Order of {number(result.order_quantity)} pieces <span className="sub-separator">/</span> handover in {result.handover_days} days <span className="sub-separator">/</span> {result.style}</p>
          </div>
          <button className="secondary-button" onClick={onNewEstimate}><span aria-hidden="true">+</span> New estimate</button>
        </div>

        <nav className="result-nav" aria-label="Report views">
          {views.map((view) => (
            <button
              key={view.id}
              type="button"
              className={activeView === view.id ? "active" : ""}
              aria-pressed={activeView === view.id}
              aria-controls="results-view"
              onClick={() => setActiveView(view.id)}
            >
              <span>{view.label}</span>
              <small>{view.hint}</small>
            </button>
          ))}
        </nav>

        <section id="results-view" className="results-view" aria-labelledby="results-view-title">
          <h2 id="results-view-title" className="visually-hidden">{activeLabel}</h2>
          {(activeView === "options" || activeView === "what-if") &&
            <XaiSummary xai={result.xai} title="Why this order got these estimates" />}
          {activeView === "overview" && (
            <>
              <section className={"card summary-card " + status}>
                <div className="summary-main">
                  <span className="summary-label">Model-estimated acceptance</span>
                  {n1.available ? <strong className="probability">{number(n1.percent, 2)}<small>%</small></strong> : <p className="empty-state">{n1.message}</p>}
                  {n1.available && <p className="summary-model-decision">
                    Model classification <strong>{n1.decision}</strong> at a {number(n1.threshold * 100)}% threshold.
                    The model evaluates {n1.capacity_assumption.lines} available lines and {n1.capacity_assumption.shifts_per_day} shifts per day.
                  </p>}
                </div>
                <div className="summary-context">
                  <span className="summary-context-label">Production capacity</span>
                  <span className={"badge " + status}><i aria-hidden="true" />{result.decision}</span>
                  <p>{plan.capacity_source}</p>
                  <div className="summary-line"><span>Expected output by handover</span><strong>{pieces(projection.expected_pieces_by_handover)}</strong></div>
                  <div className="summary-line"><span>Expected shortfall at handover</span><strong>{pieces(projection.expected_shortfall_by_handover)}</strong></div>
                </div>
              </section>
              {(n1.extrapolation_note || plan.outside_capacity_range.length > 0 || result.data_provenance) && (
                <section className="card assessment-evidence" aria-label="Estimate evidence">
                  {n1.extrapolation_note && <Note>{n1.extrapolation_note}</Note>}
                  {plan.outside_capacity_range.length > 0 && <Note>{plan.capacity_input_note}</Note>}
                  {result.data_provenance && <Note>{result.data_provenance}</Note>}
                </section>
              )}

              <XaiPanel xai={result.xai} />

              <Section eyebrow="Recommended next step" title={recommended.name || "Recommended production plan"}>
                <p className="recommendation-copy">{recommended.basis}.</p>
                <div className="metric-grid overview-metrics">
                  <MetricCard label="Expected output / day" value={number(recommended.daily_output) + " pcs"} />
                  <MetricCard label="Estimated completion" value={recommended.estimated_days + " days"} />
                  <MetricCard label="Line-shifts / day" value={recommended.line_shifts} />
                  <MetricCard label="Staffing slots / day" value={recommended.required_operators} />
                </div>
                <div className="workflow-actions comparison-link">
                  <button type="button" className="primary-button" onClick={() => setActiveView("stage-one")}>Allocate workforce by grade</button>
                  {status !== "fit" && <button type="button" className="secondary-button" onClick={() => setActiveView("what-if")}>Compare what-if plans</button>}
                </div>
              </Section>

              <details className="report-disclosure card">
                <summary><span><strong>Order and capacity details</strong><small>Values used to create this assessment</small></span><i aria-hidden="true" /></summary>
                <div className="disclosure-content">
                  <div className="metric-grid">
                    <MetricCard label="Handover lead time" value={result.handover_days + " days"} />
                    <MetricCard label="SMV" value={number(result.estimated_smv, 2) + " min / piece"} />
                    <MetricCard label="Order value" value={money(result.estimated_order_value)} />
                    <MetricCard label="Style" value={result.style} />
                    <MetricCard label="Priority" value={result.priority} />
                    <MetricCard label="Daily output target" value={number(plan.daily_target) + " pcs / day"} />
                    <MetricCard label="Required workload" value={number(result.estimated_workload) + " minutes"} />
                    <MetricCard label="Capacity coverage" value={number(result.capacity_ratio, 2) + "x"} />
                  </div>
                  <Note>The production model estimates aggregate output per line-shift. It does not identify workers or confirm current attendance.</Note>
                </div>
              </details>
            </>
          )}

          <div hidden={activeView !== "stage-one"}><StageOnePanel order={order} xai={result.xai} onOpenEmployees={onOpenEmployees} /></div>

          {activeView === "options" && (
            <Section eyebrow="Decision support" title="Historical intervention scenarios">
              {n2.available ? (
                <>
                  <p className="section-description options-intro">Review intervention patterns and estimated costs from the packaged models. The What-if view estimates how line and deadline changes affect production.</p>
                  <div className="metric-grid">
                    <MetricCard label="Lowest estimated cost among interventions" value={n2.lowest_added_cost ? n2.lowest_added_cost.label + " / " + money(n2.lowest_added_cost.estimated_cost) : "Unavailable"} />
                    <MetricCard label="Top historical selection" value={n2.top_selection.label + " / " + number(n2.top_selection.selection_score * 100, 1) + "%"} />
                    <MetricCard label="Cost model" value={n2.cost_model_name} />
                  </div>
                  <DataTable rows={n2.options} columns={[
                    { key: "label", label: "Option" },
                    { key: "added_workers", label: "Workers", render: (row) => number(row.added_workers, 1) },
                    { key: "overtime_hours", label: "Overtime hours", render: (row) => number(row.overtime_hours, 1) },
                    { key: "added_machines", label: "Machines", render: (row) => number(row.added_machines, 1) },
                    { key: "outsourced_qty", label: "Outsourced pcs", render: (row) => number(row.outsourced_qty) },
                    { key: "estimated_cost", label: "Estimated cost", render: (row) => money(row.estimated_cost) },
                    { key: "selection_score", label: "Historical score", render: (row) => number(row.selection_score * 100, 1) + "%" },
                  ]} />
                  <Note>{n2.scope_note}</Note>
                </>
              ) : <p className="empty-state">{n2.message}</p>}
            </Section>
          )}

          <div hidden={activeView !== "what-if"}><WhatIfPanel order={order} /></div>

          {activeView === "production" && (
            <>
              <XaiSummary xai={result.xai} title="Why this production plan was selected" />
              <Section eyebrow="Production planning" title="Recommended line-shift capacity plan">
                <div className="metric-grid">
                  <MetricCard label="Lines available" value={plan.available_lines} />
                  <MetricCard label="Recommended line-shifts" value={recommended.line_shifts} />
                  <MetricCard label="Expected output / day" value={number(recommended.daily_output) + " pcs"} />
                  <MetricCard label="Conservative output / day" value={number(recommended.daily_output_low) + " pcs"} />
                  <MetricCard label="Expected completion" value={recommended.estimated_days + " days"} />
                  <MetricCard label="Conservative completion" value={recommended.conservative_days + " days"} />
                  <MetricCard label="Staffing slots / day" value={recommended.required_operators} />
                  <MetricCard label="Output range / line-shift" value={number(plan.rate_low) + " / " + number(plan.rate_median) + " / " + number(plan.rate_high) + " pcs"} />
                </div>
                <Note><strong>{recommended.name}</strong> ({recommended.basis}). {plan.staffing_basis} {plan.machine_note}</Note>
              </Section>

              <details className="report-disclosure card">
                <summary><span><strong>Compare shift capacity</strong><small>See expected output with one or both shifts</small></span><i aria-hidden="true" /></summary>
                <div className="disclosure-content">
                  <DataTable rows={plan.shift_scenarios} columns={[
                    { key: "name", label: "Scenario" }, { key: "active_shifts", label: "Active shifts" },
                    { key: "lines", label: "Lines / shift" }, { key: "line_shifts", label: "Line-shifts / day" },
                    { key: "required_operators", label: "Operators" },
                    { key: "target_output", label: "Daily target", render: (row) => number(row.target_output) + " pcs" },
                    { key: "expected_output", label: "Expected output", render: (row) => number(row.expected_output) + " pcs" },
                  ]} />
                  <Note>Historical orders do not identify output by shift, so these are pooled capacity scenarios rather than separate measured shift rates.</Note>
                </div>
              </details>

              <details className="report-disclosure card">
                <summary><span><strong>Staffing and daily schedule</strong><small>Grade mix, shift assignments, and daily targets</small></span><i aria-hidden="true" /></summary>
                <div className="disclosure-content">
                  <div className="metric-grid">
                    <MetricCard label="Recommended active lines" value={recommended.lines} />
                    <MetricCard label="Shifts used / day" value={recommended.shifts} />
                    <MetricCard label="Staffing slots / line-shift" value={recommended.operators_per_line_shift} />
                    <MetricCard label="Daily target" value={number(plan.daily_target) + " pcs"} />
                  </div>
                  <h3 className="table-heading">Grade requirements</h3>
                  <DataTable rows={Object.entries(recommended.grade_totals).map(([grade, total]) => ({
                    id: grade, grade, perShift: recommended.grade_mix_per_line_shift[grade], total,
                  }))} columns={[
                    { key: "grade", label: "Grade" }, { key: "perShift", label: "Slots / line-shift" },
                    { key: "total", label: "Slots / day" },
                  ]} />
                  <h3 className="table-heading">Shift staffing summary</h3>
                  <DataTable rows={recommended.shift_summary} columns={[
                    { key: "shift", label: "Shift" },
                    { key: "lines", label: "Lines", render: (row) => row.lines.join(", ") },
                    { key: "line_count", label: "Line-shifts" }, { key: "required_operators", label: "Staffing slots" },
                    { key: "target_pieces_per_day", label: "Target", render: (row) => number(row.target_pieces_per_day) + " pcs/day" },
                  ]} />
                  <h3 className="table-heading">Day-by-day production schedule</h3>
                  <Note>Targets distribute the order across the handover window. Forecasts use median capacity and stop accumulating when the order quantity is reached.</Note>
                  <ScheduleTable rows={recommended.daily_schedule} />
                </div>
              </details>

              <Section title="Named workforce allocation">
                <p className="section-description">Match these staffing requirements to the employee roster in Stage 1.</p>
                <button type="button" className="secondary-button comparison-link" onClick={() => setActiveView("stage-one")}>Open Stage 1</button>
              </Section>
            </>
          )}
        </section>
      </div>
    </main>
  );
}

const SCHEDULE_PAGE_SIZE = 40;

function ScheduleTable({ rows }) {
  const [page, setPage] = useState(0);
  const start = page * SCHEDULE_PAGE_SIZE;
  const end = Math.min(start + SCHEDULE_PAGE_SIZE, rows.length);
  return (
    <>
      <DataTable rows={rows.slice(start, end)} columns={[
        { key: "day", label: "Day" }, { key: "shift", label: "Shift" },
        { key: "lines", label: "Lines", render: (row) => row.lines.join(", ") },
        { key: "required_operators", label: "Staffing slots" },
        { key: "target_pieces", label: "Shift target", render: (row) => pieces(row.target_pieces) },
        { key: "expected_pieces", label: "Shift forecast", render: (row) => pieces(row.expected_pieces) },
        { key: "cumulative_target", label: "Cumulative target", render: (row) => pieces(row.cumulative_target) },
        { key: "cumulative_expected", label: "Cumulative forecast", render: (row) => pieces(row.cumulative_expected) },
      ]} />
      {rows.length > SCHEDULE_PAGE_SIZE && (
        <div className="schedule-pagination" aria-label="Schedule pages">
          <button type="button" className="secondary-button" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</button>
          <span aria-live="polite">{start + 1}–{end} of {number(rows.length)} shifts</span>
          <button type="button" className="secondary-button" disabled={end === rows.length} onClick={() => setPage(page + 1)}>Next</button>
        </div>
      )}
    </>
  );
}

function Section({ eyebrow, title, children }) {
  return (
    <section className="card">
      <div className="section-heading">
        <div>{eyebrow && <p className="section-kicker">{eyebrow}</p>}<h2>{title}</h2></div>
      </div>
      {children}
    </section>
  );
}

function Note({ children }) {
  return <p className="note">{children}</p>;
}
