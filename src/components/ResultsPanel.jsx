import { useState } from "react";
import Calculation from "./Calculation";
import DataTable from "./DataTable";
import InterventionOutlook from "./InterventionOutlook";
import MetricCard from "./MetricCard";
import ProductionCapacity, { LinesPerShift } from "./ProductionCapacity";
import ResultExplanation from "./ResultExplanation";
import StageOnePanel from "./StageOnePanel";

const number = (value, digits = 0) => Number(value ?? 0).toLocaleString(undefined, { maximumFractionDigits: digits, minimumFractionDigits: digits });
const money = (value) => "LKR " + number(value);
const pieces = (value) => number(value) + " pcs";
const views = [
  { id: "overview", label: "Overview", hint: "Decision and order details" },
  { id: "explain", label: "Understand the result", hint: "What influenced the prediction" },
  { id: "production", label: "Production plan", hint: "Interventions, costs and daily schedule" },
  { id: "workforce", label: "Workforce allocation", hint: "Automatic roster matching" },
];

export default function ResultsPanel({ result, order, onNewEstimate, onOpenEmployees }) {
  const [step, setStep] = useState(0);
  const [completed, setCompleted] = useState(false);
  const plan = result.production_plan;
  const recommended = plan.recommended;
  const projection = recommended.projection;
  const n1 = result.n1_analysis;
  const explanations = result.display_explanations ?? {};
  const status = result.decision.startsWith("CAPACITY FIT") ? "fit" : result.decision.startsWith("TIGHT") ? "warning" : "danger";
  const visible = (index) => completed || step === index;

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

        {!completed && <div className="plan-stepper" aria-live="polite">
          <div className="plan-stepper-heading"><span>Step {step + 1} of 4</span><strong>{views[step].label}</strong></div>
          <div className="plan-stepper-track" aria-hidden="true">{views.map((view, index) => <i key={view.id} className={index <= step ? "done" : ""} />)}</div>
          <p>{views[step].hint}</p>
        </div>}
        {completed && <section className="card plan-complete-banner" role="status">
          <strong>Your full production report is ready</strong>
          <span>The steps are complete. Review all four sections below or start a new estimate.</span>
        </section>}

        <section id="results-view" className="results-view">
          {visible(0) && <>
            <section className={"card summary-card " + status}>
              <div className="summary-main">
                <span className="summary-label">Predicted on-time likelihood</span>
                {n1.available ? <strong className="probability">{number(n1.percent, 2)}<small>%</small></strong> : <p className="empty-state">{n1.message}</p>}
                {n1.available && <p className="summary-model-decision">{n1.decision} · based on {n1.capacity_assumption.lines} lines and {n1.capacity_assumption.shifts_per_day} shifts per day.</p>}
              </div>
              <div className="summary-context">
                <span className="summary-context-label">Capacity decision</span>
                <span className={"badge " + status}><i aria-hidden="true" />{result.decision}</span>
                <p>{plan.capacity_source}</p>
                <div className="summary-line"><span>Expected output by handover</span><strong>{pieces(projection.expected_pieces_by_handover)}</strong></div>
                <div className="summary-line"><span>Pieces still needed at handover</span><strong>{pieces(projection.expected_shortfall_by_handover)}</strong></div>
                <Calculation label="How the handover numbers are calculated">
                  <p>Expected daily output × {result.handover_days} days, rounded down and limited to the order quantity, gives {pieces(projection.expected_pieces_by_handover)}.</p>
                  <p>{pieces(result.order_quantity)} ordered − {pieces(projection.expected_pieces_by_handover)} expected = {pieces(projection.expected_shortfall_by_handover)} still needed at handover.</p>
                </Calculation>
              </div>
            </section>

            {(n1.extrapolation_note || plan.outside_capacity_range.length > 0 || result.data_provenance) && <section className="card assessment-evidence" aria-label="Estimate notes">
              {n1.extrapolation_note && <Note>{n1.extrapolation_note}</Note>}
              {plan.outside_capacity_range.length > 0 && <Note>{plan.capacity_input_note}</Note>}
              {result.data_provenance && <Note>{result.data_provenance}</Note>}
            </section>}

            <Section title="Recommended production at a glance">
              <div className="metric-grid overview-metrics">
                <MetricCard label="Expected pieces per day" value={pieces(recommended.daily_output)}>
                  <Calculation label="How daily output is calculated"><p>Add the lines from each shift, then multiply by {number(plan.rate_median, 2)} expected pieces from one line in one shift. This gives about {pieces(recommended.daily_output)} per day.</p></Calculation>
                </MetricCard>
                <MetricCard label="Expected days to finish" value={recommended.estimated_days + " days"}>
                  <Calculation label="How days to finish are calculated"><p>{pieces(result.order_quantity)} ÷ {pieces(recommended.daily_output)} per day, rounded up, gives {recommended.estimated_days} days. The system uses the daily rate before display rounding.</p></Calculation>
                </MetricCard>
                <LinesPerShift plan={plan} />
                <MetricCard label="Worker assignments per day" value={recommended.required_operators}>
                  <Calculation label="How worker assignments are calculated"><p>{recommended.shift_summary.map((shift) => shift.line_count).join(" + ")} lines across the shifts × {recommended.operators_per_line_shift} workers per line = {recommended.required_operators} assignments per day.</p></Calculation>
                </MetricCard>
              </div>
            </Section>

            <details className="report-disclosure card">
              <summary><span><strong>Order and capacity details</strong><small>Values used to create this assessment</small></span><i aria-hidden="true" /></summary>
              <div className="disclosure-content"><div className="metric-grid">
                <MetricCard label="Handover lead time" value={result.handover_days + " days"} />
                <MetricCard label="SMV" value={number(result.estimated_smv, 2) + " min / piece"} />
                <MetricCard label="Order value" value={money(result.estimated_order_value)} />
                <MetricCard label="Style" value={result.style} />
                <MetricCard label="Daily output target" value={number(plan.daily_target) + " pcs / day"} />
                <MetricCard label="Required workload" value={number(result.estimated_workload) + " minutes"} />
                <MetricCard label="Capacity coverage" value={number(result.capacity_ratio, 2) + "x"} />
              </div><Note>The production estimate shows aggregate capacity. Employee availability is checked in the automatic roster allocation.</Note></div>
            </details>
          </>}

          {visible(1) && <>
            <Section eyebrow="Step 2 · Understand the result" title="What influenced the prediction?">
              <p className="section-description">This step explains the result from Step 1 in everyday terms: how order details relate to delivery likelihood and how the system selected the staffing plan.</p>
              <ExplanationItem title="On-time likelihood" text={explanations.acceptance} />
              <LinesPerShift plan={plan} />
              <Note>Step 3 shows how the system calculates pieces per shift, days to finish and workers needed.</Note>
              {result.data_provenance && <Note>{result.data_provenance}</Note>}
            </Section>
          </>}

          {visible(2) && <>
            <InterventionOutlook analysis={result.n2_analysis} />
            <Section title="Recommended sewing lines and output">
              <ProductionCapacity result={result} />
            </Section>
            <Section title="Workers needed and daily schedule">
              <h3 className="table-heading">Workers by grade</h3>
              <DataTable rows={Object.entries(recommended.grade_totals).map(([grade, total]) => ({ id: grade, grade, perLine: recommended.grade_mix_per_line_shift[grade], total }))} columns={[
                { key: "grade", label: "Grade" }, { key: "perLine", label: "For one line in one shift" },
                ...recommended.shift_summary.map((shift) => ({
                  key: shift.shift, label: shift.shift, render: (row) => number(row.perLine * shift.line_count),
                })),
                { key: "total", label: "Daily assignments" },
                { key: "calculation", label: "Calculation", render: (row) =>
                  <Calculation label={`How grade ${row.grade} staffing is calculated`}>
                    <p>The standard staffing plan calls for {row.perLine} workers of grade {row.grade} for one line in one shift.</p>
                    {recommended.shift_summary.map((shift) => <p key={shift.shift}>{shift.shift} uses {shift.line_count} lines × {row.perLine} workers = {shift.line_count * row.perLine} workers.</p>)}
                    <p>Adding the shifts gives {row.total} assignments per day.</p>
                  </Calculation> },
              ]} />
              <h3 className="table-heading">Lines to run in each shift</h3>
              <DataTable rows={recommended.shift_summary} columns={[
                { key: "shift", label: "Shift" }, { key: "lines", label: "Line numbers", render: (row) => row.lines.join(", ") },
                { key: "line_count", label: "Lines to run" }, { key: "required_operators", label: "Workers needed" },
                { key: "target_pieces_per_day", label: "Production goal for this shift", render: (row) => pieces(row.target_pieces_per_day) },
                { key: "calculation", label: "Calculation", render: (row) =>
                  <Calculation label={`How ${row.shift} staffing and goal are calculated`}>
                    <p>{row.line_count} lines × {recommended.operators_per_line_shift} workers per line = {row.required_operators} workers.</p>
                    <p>{pieces(plan.daily_target)} daily goal × {row.line_count} lines in this shift ÷ {recommended.line_shifts} total lines across the shifts ≈ {pieces(row.target_pieces_per_day)} in this shift.</p>
                  </Calculation> },
              ]} />
              <h3 className="table-heading">Day-by-day production schedule</h3>
              <ScheduleTable rows={recommended.daily_schedule} quantity={result.order_quantity} rate={plan.rate_median} />
            </Section>
          </>}

          {visible(3) && <StageOnePanel order={order} assessment={result} onOpenEmployees={onOpenEmployees} auto onDecisionComplete={() => setCompleted(true)} />}
        </section>
        {!completed && <div className="plan-step-actions">
          {step > 0 && <button type="button" className="secondary-button" onClick={() => setStep(step - 1)}>Back</button>}
          {step < 3 && <button type="button" className="primary-button" onClick={() => { setStep(step + 1); window.scrollTo({ top: 0, behavior: "smooth" }); }}>Next: {views[step + 1].label}</button>}
        </div>}
      </div>
    </main>
  );
}

const SCHEDULE_PAGE_SIZE = 40;
function ScheduleTable({ rows, quantity, rate }) {
  const [page, setPage] = useState(0);
  const completionIndex = rows.findIndex((row) => row.cumulative_expected >= quantity);
  const completion = rows[completionIndex];
  const shiftCount = completion ? completionIndex + 1 : rows.length;
  const start = page * SCHEDULE_PAGE_SIZE;
  const end = Math.min(start + SCHEDULE_PAGE_SIZE, shiftCount);
  const forecastRemaining = (row) => Math.max(0, quantity - row.cumulative_expected);
  return <>
    {completion && <Note>
      <strong>Forecast completion on Day {completion.day}, {completion.shift}.</strong>{" "}
      All {pieces(quantity)} are forecast by this shift. Later shifts are omitted because the forecast has no pieces remaining.
    </Note>}
    {shiftCount > 0 && <p className="section-description">The deadline target spreads the order across the available days. The forecast shows production estimated for each shift and the pieces still outstanding.</p>}
    <DataTable rows={rows.slice(start, end)} columns={[
      { key: "day", label: "Day" }, { key: "shift", label: "Shift" }, { key: "lines", label: "Lines", render: (row) => row.lines.join(", ") },
      { key: "required_operators", label: "Operators" },
      { key: "target_pieces", label: "Goal for this shift", render: (row) => pieces(row.target_pieces) },
      { key: "expected_pieces", label: "Expected pieces this shift", render: (row) => pieces(row.expected_pieces) },
      { key: "cumulative_expected", label: "Expected total so far", render: (row) => pieces(row.cumulative_expected) },
      { key: "remaining", label: "Pieces still needed", render: (row) => row === completion
        ? <strong className="badge fit">0 pcs · Forecast complete</strong> : pieces(forecastRemaining(row)) },
      { key: "calculation", label: "Calculation", render: (row) =>
        <Calculation label={`How Day ${row.day}, ${row.shift} is calculated`}>
          <p>Expected pieces use {row.line_count} lines × {number(rate, 2)} pieces per line. The schedule rounds the running total down to whole pieces and stops counting once the order is filled.</p>
          <p>{pieces(row.cumulative_expected - row.expected_pieces)} expected before this shift + {pieces(row.expected_pieces)} this shift = {pieces(row.cumulative_expected)} so far.</p>
          <p>{pieces(quantity)} ordered − {pieces(row.cumulative_expected)} expected so far = {pieces(forecastRemaining(row))} still needed.</p>
        </Calculation> },
    ]} />
    {shiftCount > SCHEDULE_PAGE_SIZE && <div className="schedule-pagination" aria-label="Schedule pages"><button type="button" className="secondary-button" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</button><span aria-live="polite">{start + 1}-{end} of {number(shiftCount)} shifts</span><button type="button" className="secondary-button" disabled={end === shiftCount} onClick={() => setPage(page + 1)}>Next</button></div>}
  </>;
}

function ExplanationItem({ title, text }) {
  if (!text) return null;
  return <div className="explanation-item"><h3>{title}</h3><ResultExplanation text={text} /></div>;
}
function Section({ eyebrow, title, children }) {
  return <section className="card"><div className="section-heading"><div>{eyebrow && <p className="section-kicker">{eyebrow}</p>}<h2>{title}</h2></div></div>{children}</section>;
}
function Note({ children }) { return <p className="note">{children}</p>; }
