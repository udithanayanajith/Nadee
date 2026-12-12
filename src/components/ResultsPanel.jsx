import { useState } from "react";
import DataTable from "./DataTable";
import InterventionOutlook from "./InterventionOutlook";
import MetricCard from "./MetricCard";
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
                <div className="summary-line"><span>Expected shortfall at handover</span><strong>{pieces(projection.expected_shortfall_by_handover)}</strong></div>
              </div>
            </section>

            {(n1.extrapolation_note || plan.outside_capacity_range.length > 0 || result.data_provenance) && <section className="card assessment-evidence" aria-label="Estimate notes">
              {n1.extrapolation_note && <Note>{n1.extrapolation_note}</Note>}
              {plan.outside_capacity_range.length > 0 && <Note>{plan.capacity_input_note}</Note>}
              {result.data_provenance && <Note>{result.data_provenance}</Note>}
            </section>}

            <Section eyebrow="Recommended plan" title={recommended.name || "Production plan"}>
              <div className="metric-grid overview-metrics">
                <MetricCard label="Expected output / day" value={number(recommended.daily_output) + " pcs"} />
                <MetricCard label="Estimated completion" value={recommended.estimated_days + " days"} />
                <MetricCard label="Recommended line-shifts / day" value={recommended.line_shifts} />
                <MetricCard label="Required operators / day" value={recommended.required_operators} />
              </div>
              <ResultExplanation text={explanations.capacity} />
            </Section>

            <details className="report-disclosure card">
              <summary><span><strong>Order and capacity details</strong><small>Values used to create this assessment</small></span><i aria-hidden="true" /></summary>
              <div className="disclosure-content"><div className="metric-grid">
                <MetricCard label="Handover lead time" value={result.handover_days + " days"} />
                <MetricCard label="SMV" value={number(result.estimated_smv, 2) + " min / piece"} />
                <MetricCard label="Order value" value={money(result.estimated_order_value)} />
                <MetricCard label="Style" value={result.style} />
                <MetricCard label="Priority" value={result.priority} />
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
              <ExplanationItem title="Recommended capacity" text={explanations.capacity} />
              <ExplanationItem title="Operator grade mix" text={explanations.grade_mix} />
              <ExplanationItem title="Shift assignments" text={explanations.shifts} />
              <ExplanationItem title="Daily production schedule" text={explanations.schedule} />
              {result.data_provenance && <Note>{result.data_provenance}</Note>}
            </Section>
          </>}

          {visible(2) && <>
            <InterventionOutlook analysis={result.n2_analysis} />
            <Section eyebrow="Production planning" title="Recommended line-shift capacity plan">
              <div className="metric-grid capacity-metrics">
                <MetricCard label="Lines available" value={plan.available_lines} />
                <MetricCard label="Recommended active lines" value={recommended.lines} />
                <MetricCard label="Recommended line-shifts / day" value={recommended.line_shifts} />
                <MetricCard label="Expected output / day" value={number(recommended.daily_output) + " pcs"} />
                <MetricCard label="Conservative output / day" value={number(recommended.daily_output_low) + " pcs"} />
                <MetricCard label="Expected completion" value={recommended.estimated_days + " days"} />
                <MetricCard label="Conservative completion" value={recommended.conservative_days + " days"} />
                <MetricCard label="Required operators / day" value={recommended.required_operators} />
                <MetricCard label="Output range / line-shift" value={number(plan.rate_low) + " · " + number(plan.rate_median) + " · " + number(plan.rate_high) + " pcs"} />
              </div>
              <Note><strong>{recommended.name}</strong> ({recommended.basis}). {plan.staffing_basis} {plan.machine_note}</Note>
            </Section>
            <Section title="Required grade mix and daily schedule">
              <ResultExplanation text={explanations.grade_mix} />
              <DataTable rows={Object.entries(recommended.grade_totals).map(([grade, total]) => ({ id: grade, grade, perShift: recommended.grade_mix_per_line_shift[grade], total }))} columns={[
                { key: "grade", label: "Grade" }, { key: "perShift", label: "Operators / line-shift" }, { key: "total", label: "Operators / day" },
              ]} />
              <h3 className="table-heading">Shift staffing summary</h3>
              <ResultExplanation text={explanations.shifts} />
              <DataTable rows={recommended.shift_summary} columns={[
                { key: "shift", label: "Shift" }, { key: "lines", label: "Lines", render: (row) => row.lines.join(", ") },
                { key: "line_count", label: "Line-shifts" }, { key: "required_operators", label: "Operators" },
                { key: "target_pieces_per_day", label: "Target", render: (row) => number(row.target_pieces_per_day) + " pcs/day" },
              ]} />
              <h3 className="table-heading">Day-by-day production schedule</h3>
              <ResultExplanation text={explanations.schedule} />
              <ScheduleTable rows={recommended.daily_schedule} quantity={result.order_quantity} />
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
function ScheduleTable({ rows, quantity }) {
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
      { key: "target_pieces", label: "Deadline target / shift", render: (row) => pieces(row.target_pieces) },
      { key: "expected_pieces", label: "Forecast / shift", render: (row) => pieces(row.expected_pieces) },
      { key: "cumulative_expected", label: "Forecast total", render: (row) => pieces(row.cumulative_expected) },
      { key: "remaining", label: "Pieces still needed", render: (row) => row === completion
        ? <strong className="badge fit">0 pcs · Forecast complete</strong> : pieces(forecastRemaining(row)) },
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
