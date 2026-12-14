import { useId } from "react";
import Calculation from "./Calculation";
import MetricCard from "./MetricCard";

const number = new Intl.NumberFormat("en-LK", { maximumFractionDigits: 2 });
const round = new Intl.NumberFormat("en-LK", { maximumFractionDigits: 0 });
const pieces = (value) => round.format(value) + " pcs";
const format = (value) => number.format(value);
const rateDescriptions = {
  p10: "The planner checks this lower estimate first to see how many lines can meet the daily goal.",
  p50: "The daily production schedule uses this estimate.",
  p90: "This shows the output a line could reach at a faster production speed.",
};
const inputNames = {
  order_quantity: "Order quantity",
  handover_days: "Days until handover",
  required_smv_total: "Minutes needed per piece",
  style_enc: "Garment style",
  shift_hours: "Shift length",
};

export function LinesPerShift({ plan }) {
  const shifts = plan.recommended.shift_summary;
  const counts = Array.from({ length: plan.factory_shifts_per_day }, (_, index) => (
    `Shift ${index + 1}: ${shifts[index]?.line_count ?? 0}`
  ));
  return <MetricCard label="Lines to run per shift" value={counts.join(" · ")}>
    <Calculation label="How the lines are chosen">
      <p>The daily goal is {pieces(plan.daily_target)}. The planner first checks how many lines can reach it at the slower output rate, then checks the expected rate if needed.</p>
      <p>{pieces(plan.daily_target)} ÷ {format(plan.recommended.basis_daily_output / plan.recommended.line_shifts)} pieces from one line in one shift, rounded up, gives {format(plan.recommended.line_shifts_required)} lines needed across the shifts.</p>
      <p>The planner can run up to {plan.available_lines} lines in each shift. It fills the first shift first, then uses the second for any remaining lines the factory can run. The same line can run in both shifts.</p>
    </Calculation>
  </MetricCard>;
}

export default function ProductionCapacity({ result }) {
  const plan = result.production_plan;
  const chosen = plan.recommended;
  const trace = result.xai?.recommended_lines?.rate_explanation;
  const quantity = result.order_quantity;
  const shifts = chosen.shift_summary;
  const distinctLines = [...new Set(shifts.flatMap((shift) => shift.lines))];
  const counts = shifts.map((shift) => shift.line_count).join(" + ");
  const forecastRows = [
    { speed: "Slower", rate: plan.rate_low, daily: chosen.daily_output_low, days: chosen.conservative_days, key: "p10", index: 0 },
    { speed: "Expected", rate: plan.rate_median, daily: chosen.daily_output, days: chosen.estimated_days, key: "p50", index: 1 },
    { speed: "Faster", rate: plan.rate_high, daily: chosen.daily_output_high, days: Math.ceil(quantity / chosen.daily_output_high), key: "p90", index: 2 },
  ];
  const finishRows = [forecastRows[1], forecastRows[0], forecastRows[2]];

  return <>
    <h3 className="table-heading">Sewing lines and workers</h3>
    <div className="metric-grid capacity-metrics capacity-staffing">
      <MetricCard label="Sewing lines used" value={`${format(distinctLines.length)} of ${format(plan.available_lines)} available`}>
        <Calculation label="How sewing lines are counted">
          {shifts.map((shift) => <p key={shift.shift}>{shift.shift} runs lines {shift.lines.join(", ")}.</p>)}
          <p>Each physical sewing line counts once, even if it runs in multiple shifts. The plan uses {format(distinctLines.length)} of the {format(plan.available_lines)} lines entered for this order.</p>
        </Calculation>
      </MetricCard>
      <LinesPerShift plan={plan} />
      <MetricCard label="Worker assignments per day" value={format(chosen.required_operators)}>
        <Calculation label="How worker assignments are calculated"><p>({counts}) lines across the shifts × {chosen.operators_per_line_shift} workers for each line in one shift = {format(chosen.required_operators)} assignments per day. Each assignment covers one worker for one shift.</p></Calculation>
      </MetricCard>
    </div>
    <h3 className="table-heading">Production goal and output range</h3>
    <div className="metric-grid capacity-metrics">
      <MetricCard label="Daily production goal" value={pieces(plan.daily_target)}>
        <Calculation label="How the daily goal is calculated"><p>{format(quantity)} pieces ÷ {result.handover_days} days, rounded up = {pieces(plan.daily_target)} per day.</p></Calculation>
      </MetricCard>
      <OutputRange rows={forecastRows} trace={trace} smv={result.estimated_smv} hours={plan.shift_hours} />
    </div>
    <h3 className="table-heading">Daily output and days to finish</h3>
    <div className="metric-grid capacity-metrics">
      {finishRows.map((row) => <ForecastCards key={row.key} row={row} counts={counts} quantity={quantity} />)}
    </div>
  </>;
}

function OutputRange({ rows, trace, smv, hours }) {
  const headingId = useId();
  return <section className="metric capacity-range" aria-labelledby={headingId}>
    <div className="capacity-range-header">
      <h3 id={headingId}>Output range for one line in one shift</h3>
      <Calculation label="What the output range means" compact>
        <p>Estimated pieces from one sewing line in a {format(hours)}-hour shift.</p>
        <dl className="capacity-range-explanation">
          {rows.map((row) => <div key={row.key}>
            <dt>{row.speed}<strong>{pieces(row.rate)}</strong></dt>
            <dd>{rateDescriptions[row.key]}</dd>
          </div>)}
        </dl>
        {trace && <>
          <h3>How the estimates are calculated</h3>
          <RateSource trace={trace} />
          {rows.map((row) => <RateCalculation key={row.key} row={row}
            trace={trace} smv={smv} hours={hours} />)}
        </>}
      </Calculation>
    </div>
    <dl className="capacity-range-values">
      {rows.map((row) => <div key={row.key}>
        <dt>{row.speed}</dt>
        <dd><strong>{pieces(row.rate)}</strong></dd>
      </div>)}
    </dl>
  </section>;
}

function ForecastCards({ row, counts, quantity }) {
  const { speed, daily, rate, days } = row;
  return <>
    <MetricCard label={`${speed} output per day`} value={pieces(daily)}>
      <Calculation label={`How ${speed.toLowerCase()} output is calculated`}>
        <p>({counts}) lines across the shifts × about {format(rate)} pieces per line in one shift ≈ {pieces(daily)} per day.</p>
        <p>The planner multiplies using the full rate, then rounds the number shown on the card.</p>
      </Calculation>
    </MetricCard>
    <MetricCard label={`Days to finish · ${speed.toLowerCase()} output`} value={format(days) + " days"}>
      <Calculation label={`How days to finish at ${speed.toLowerCase()} output are calculated`}>
        <p>{format(quantity)} pieces ÷ about {format(daily)} pieces per day, rounded up to a whole day = {format(days)} days.</p>
      </Calculation>
    </MetricCard>
  </>;
}

function RateSource({ trace }) {
  if (trace?.root_baseline_minutes == null) {
    return trace?.orders != null && <p>These estimates use a production benchmark from {format(trace.orders)} sample orders.</p>;
  }
  return <>
    <p>The model starts with {format(trace.root_baseline_minutes)} work minutes. It adjusts for this order to get {format(trace.predicted_standard_minutes)} work minutes.</p>
    <ul>{Object.entries(trace.feature_minutes ?? {}).map(([key, change]) => (
      <li key={key}>{inputNames[key] ?? key} {change < 0 ? "−" : "+"}{format(Math.abs(change))} minutes</li>
    ))}</ul>
  </>;
}

function RateCalculation({ row, trace, smv, hours }) {
  const adjustment = trace?.residual_adjustment?.[row.key];
  const minutes = adjustment?.adjusted_minutes ?? trace?.standard_minutes?.[row.index];
  if (minutes == null) return null;
  return <>
    <h3>{row.speed} output</h3>
    {adjustment && <p>The model {adjustment.residual_minutes < 0 ? "subtracts" : "adds"} {format(Math.abs(adjustment.residual_minutes))} minutes based on differences in the sample orders. Keeping the result within the sample bounds for this style gives {format(minutes)} work minutes.</p>}
    <p>{format(minutes)} work minutes × ({format(hours)} ÷ 8 hours) ÷ {format(smv)} minutes per piece ≈ <b>{pieces(row.rate)}</b>.</p>
  </>;
}
