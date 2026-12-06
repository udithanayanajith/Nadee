import { useState } from "react";
import { compareCapacity } from "../services/api";
import DataTable from "./DataTable";

const grades = ["Jumper", "A+", "A", "B", "C"];
const count = new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 });
const currency = new Intl.NumberFormat(undefined, {
  style: "currency", currency: "LKR", currencyDisplay: "code",
});
const statusLabel = {
  buffered: "Fits at the lower estimate",
  median_only: "Fits at the median estimate",
  shortfall: "Expected shortfall",
};
const statusStyle = { buffered: "fit", median_only: "warning", shortfall: "danger" };

export default function WhatIfPanel({ order }) {
  const [useGradeSlots, setUseGradeSlots] = useState(false);
  const [comparison, setComparison] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const maxExtension = Math.min(30, 3660 - order.handover_days);

  function clearComparison() {
    setComparison(null);
    setError("");
  }

  async function submit(event) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    function optionalNumber(field) {
      const value = values.get(field);
      return value === "" ? null : Number(value);
    }
    const constraints = {
      max_lines: Number(values.get("max_lines")),
      max_shifts: Number(values.get("max_shifts")),
      extra_handover_days: Number(values.get("extra_handover_days")),
      grade_slots: useGradeSlots
        ? Object.fromEntries(grades.map((grade) => [grade, Number(values.get("grade-" + grade))]))
        : null,
      cost_per_extra_line_shift: optionalNumber("cost_per_extra_line_shift"),
      cost_per_extended_day: optionalNumber("cost_per_extended_day"),
    };
    clearComparison();
    setLoading(true);
    try {
      setComparison(await compareCapacity(order, constraints));
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="what-if-panel">
      <section className="card">
        <div className="section-heading"><h2>What-if planner</h2></div>
        <p className="section-description">Compare ways to cover the same order within the limits you enter.</p>
        <form className="what-if-form" onSubmit={submit} onChange={clearComparison}>
          <fieldset disabled={loading} className="what-if-fields">
            <div className="form-grid">
              <NumberField name="max_lines" label="Maximum available lines" max={30} defaultValue={order.available_lines} hint="Include any extra lines you can make available." />
              <NumberField name="max_shifts" label="Maximum shifts per day" max={2} defaultValue={2} />
              <NumberField name="extra_handover_days" label="Maximum extra handover days" max={maxExtension} defaultValue={0} hint="Enter the maximum extension the buyer can approve." />
            </div>
            <label className="what-if-toggle">
              <input type="checkbox" checked={useGradeSlots} onChange={(event) => setUseGradeSlots(event.target.checked)} />
              Apply daily staffing limits by grade
            </label>
            {useGradeSlots && (
              <div className="form-grid what-if-grades">
                {grades.map((grade) => <NumberField key={grade} name={"grade-" + grade} label={grade + " slots / day"} max={10000} />)}
              </div>
            )}
            <div className="form-grid">
              <NumberField name="cost_per_extra_line_shift" label="Cost per extra line-shift (LKR)" max={10 ** 12} step="0.01" hint="Optional incremental cost." required={false} />
              <NumberField name="cost_per_extended_day" label="Cost per additional day (LKR)" max={10 ** 12} step="0.01" hint="Optional extension cost." required={false} />
            </div>
          </fieldset>
          {error && <p role="alert" className="alert error">{error}</p>}
          <button className="primary-button" type="submit" disabled={loading}>{loading ? "Comparing plans…" : "Compare plans"}</button>
        </form>
      </section>
      {comparison && <Comparison comparison={comparison} />}
    </div>
  );
}

function NumberField({ name, label, hint, max, defaultValue, step = "1", required = true }) {
  const id = "what-if-" + name;
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        name={name}
        type="number"
        min="0"
        max={max}
        step={step}
        defaultValue={defaultValue}
        required={required}
        aria-describedby={hint ? id + "-hint" : undefined}
      />
      {hint && <span className="hint" id={id + "-hint"}>{hint}</span>}
    </div>
  );
}

function Comparison({ comparison }) {
  const options = [comparison.current, ...comparison.alternatives];
  const preferred = options.find((option) => option.id === comparison.preferred_id);
  return (
    <section className="card">
      <div className="section-heading"><h2>Plan comparison</h2></div>
      <p className="section-description">
        The entered limits allow up to <strong>{comparison.max_staffable_line_shifts} staffed line-shifts per day</strong>.
        {comparison.limiting_grades.length > 0 && " Limiting grades: " + comparison.limiting_grades.join(", ") + "."}
        {comparison.constraints.grade_slots === null && " Grade availability needs supervisor confirmation."}
      </p>
      {preferred && <p className="note" role="status"><strong>Best evaluated option</strong> · {preferred.label}. {statusLabel[preferred.status]}.</p>}
      <DataTable rows={options} columns={[
        { key: "label", label: "Plan" },
        { key: "handover_days", label: "Handover days" },
        { key: "lines_by_shift", label: "Lines in shifts 1 / 2", render: (row) => row.lines_by_shift.join(" / ") },
        { key: "line_shifts", label: "Line-shifts / day" },
        { key: "expected_pieces_by_handover", label: "Forecast by handover", render: (row) => count.format(row.expected_pieces_by_handover) },
        { key: "expected_shortfall_by_handover", label: "Expected shortfall", render: (row) => count.format(row.expected_shortfall_by_handover) },
        { key: "incremental_cost", label: "Additional cost", render: (row) => row.incremental_cost === null ? "Rate required" : currency.format(row.incremental_cost) },
      ]} />
      <p className="note">Plans are ranked by capacity status and expected shortfall.
        {comparison.ranking_uses_cost
          ? " Ties favor lower entered costs, shorter extensions and fewer total line-shifts."
          : " Ties favor shorter extensions and fewer total line-shifts. Enter cost rates to include cost in ranking."}
      </p>
      {comparison.alternatives.length === 0 && <p className="note">The entered limits leave no alternative to compare.</p>}
      <div className="what-if-evidence">
        {options.map((option) => (
          <details key={option.id} className="report-disclosure card" open={option.id === comparison.preferred_id}>
            <summary>
              <span><strong>{option.label}</strong><small>{option.capacity_source}</small></span>
              <span className={"badge " + statusStyle[option.status]}>{statusLabel[option.status]}</span>
            </summary>
            <div className="disclosure-content">
              <p>{option.explanation}</p>
              <dl className="reference-grid what-if-grade-totals" aria-label="Grade staffing slots per day">
                {Object.entries(option.grade_totals).map(([grade, slots]) => (
                  <div key={grade}><dt>{grade} slots / day</dt><dd>{count.format(slots)}</dd></div>
                ))}
              </dl>
              <p className="note">
                Lower-estimate shortfall at handover is <strong>{count.format(option.lower_shortfall_by_handover)} pieces</strong>.
                Expected completion is <strong>{option.expected_completion_days === null ? "unavailable" : option.expected_completion_days + " days"}</strong>.
              </p>
            </div>
          </details>
        ))}
      </div>
    </section>
  );
}
