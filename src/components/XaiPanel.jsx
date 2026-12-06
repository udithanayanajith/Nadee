const FEATURE_LABELS = {
  order_quantity: "Order quantity",
  handover_days: "Handover days",
  required_smv_total: "SMV",
  order_value: "Order value",
  available_lines: "Available lines",
  assigned_lines: "Assigned lines",
  style: "Style",
  priority: "Priority",
  style_enc: "Style",
  priority_enc: "Priority",
  line_capacity_coverage: "Capacity coverage",
  unit_value: "Order value per piece",
  shifts_per_day: "Shifts per day",
  shift_hours: "Shift length",
};
const STYLE_CODES = ["Hoodie", "Jacket", "Legging", "Polo", "T-Shirt"];
const PRIORITY_CODES = ["Low", "Normal", "High"];

const number = (value, digits = 2) =>
  Number(value ?? 0).toLocaleString(undefined, { maximumFractionDigits: digits });

function labelFor(value) {
  return FEATURE_LABELS[value] || String(value).replaceAll("_", " ");
}

function featureValue(feature, value) {
  const code = Number(value);
  if (feature === "style_enc" && Number.isInteger(code)) return STYLE_CODES[code] || String(value);
  if (feature === "priority_enc" && Number.isInteger(code)) return PRIORITY_CODES[code] || String(value);
  return number(value, 4);
}

function ReferenceInputs({ inputs }) {
  if (!inputs) return null;
  return (
    <details className="reference-details">
      <summary>Reference order used for comparison</summary>
      <dl className="reference-grid">
        {Object.entries(inputs).map(([key, value]) => (
          <div key={key}>
            <dt>{labelFor(key)}</dt>
            <dd>{typeof value === "number" ? number(value, 4) : value}</dd>
          </div>
        ))}
      </dl>
    </details>
  );
}

function MethodNote({ section }) {
  return (
    <div className="method-note">
      <span>{section.algorithm || section.method}</span>
      {section.captum_version && <span>Captum {section.captum_version}</span>}
    </div>
  );
}

function ExplanationText({ sentences = [], className }) {
  const [summary, ...additional] = sentences;
  if (!summary) return null;
  return (
    <div className={className}>
      <p>{summary}</p>
      {additional.length > 0 && (
        <details className="evidence-details xai-more-details">
          <summary>More explanation</summary>
          {additional.map((sentence, index) => <p key={index + "-" + sentence}>{sentence}</p>)}
        </details>
      )}
    </div>
  );
}

function ProbabilityExplanation({ section }) {
  const attributions = section.attributions || [];
  const maxMagnitude = Math.max(0.01, ...attributions.map((row) => Math.abs(row.probability_points || 0)));
  const contrasts = section.one_input_contrasts || [];

  return (
    <article className="xai-module probability-module">
      <div className="xai-module-heading">
        <div>
          <span className="xai-index">01 / MODEL</span>
          <h3>Acceptance probability</h3>
          <p>Integrated Gradients split the probability difference across the model features.</p>
        </div>
        <span className="method-chip">Additive model explanation</span>
      </div>

      <div className="probability-facts">
        <div><span>Reference probability</span><strong>{number(section.reference_probability * 100)}%</strong></div>
        <div><span>Submitted probability</span><strong>{number(section.submitted_probability * 100)}%</strong></div>
        <div><span>Change from reference</span><strong>{section.submitted_probability >= section.reference_probability ? "+" : ""}{number((section.submitted_probability - section.reference_probability) * 100, 3)} pp</strong></div>
        <div><span>Decision threshold</span><strong>{number(section.threshold * 100)}%</strong></div>
        <div><span>Reconstruction error</span><strong>{number(section.probability_reconstruction_error_pp, 6)} pp</strong></div>
      </div>

      <div className="attribution-list">
        <div className="subsection-heading"><strong>Feature contributions</strong><span>percentage points from reference</span></div>
        {attributions.map((row) => {
          const contribution = Number(row.probability_points || 0);
          const width = Math.max(1, Math.abs(contribution) / maxMagnitude * 100);
          return (
            <div className="attribution-row" key={row.feature}>
              <div className="attribution-label">
                <strong>{labelFor(row.feature)}</strong>
                <span>{featureValue(row.feature, row.reference)} <i>→</i> {featureValue(row.feature, row.observed)}</span>
              </div>
              <div className="attribution-track" aria-label={labelFor(row.feature) + " contribution " + contribution.toFixed(3) + " percentage points"}>
                <span className={contribution >= 0 ? "positive" : "negative"} style={{ width: width + "%" }} />
              </div>
              <strong className={"attribution-value " + (contribution >= 0 ? "positive-text" : "negative-text")}>
                {contribution > 0 ? "+" : ""}{number(contribution, 3)} pp
              </strong>
            </div>
          );
        })}
        {!attributions.length && <p className="empty-state">No feature attribution details were returned.</p>}
      </div>

      <ExplanationText sentences={section.sentences || []} className="xai-sentences" />

      <details className="evidence-details">
        <summary>View raw-input rescoring and fidelity evidence</summary>
        {contrasts.length > 0 && (
          <div className="table-wrap">
            <table className="evidence-table">
              <thead><tr><th>Input changed to reference</th><th>Submitted → reference</th><th>Rescored probability</th><th>Difference</th></tr></thead>
              <tbody>{contrasts.map((row) => (
                <tr key={row.input}>
                  <td>{labelFor(row.input)}</td>
                  <td>{String(row.submitted_value)} → {String(row.reference_value)}</td>
                  <td>{number(row.comparison_probability * 100)}%</td>
                  <td className={row.effect_pp >= 0 ? "positive-text" : "negative-text"}>{row.effect_pp > 0 ? "+" : ""}{number(row.effect_pp, 3)} pp</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
        <div className="fidelity-row">
          <span>Captum convergence delta (log-odds)</span><strong>{number(section.captum_convergence_delta_log_odds, 8)}</strong>
          <span>Probability reconstruction error</span><strong>{number(section.probability_reconstruction_error_pp, 8)} pp</strong>
        </div>
        <ReferenceInputs inputs={section.reference_inputs} />
      </details>
      <MethodNote section={section} />
    </article>
  );
}

function TargetCard({ target }) {
  const effects = target.effects || [];
  return (
    <article className="target-card">
      <div className="target-heading">
        <div><span className="target-label">{target.label}</span><strong>{number(target.original_value, 2)} <small>{target.unit}</small></strong></div>
        <span className={target.all_replacements_preserve_output ? "result-tag steady" : "result-tag changed"}>
          {target.all_replacements_preserve_output ? "Unchanged" : "Input effects"}
        </span>
      </div>
      <p className="target-explanation">{target.sentences?.[0] || "Reference inputs were compared one at a time."}</p>
      <details className="evidence-details">
        <summary>View all {effects.length} input comparisons</summary>
        <div className="table-wrap">
          <table className="evidence-table">
            <thead><tr><th>Input</th><th>Submitted → reference</th><th>Recalculated</th><th>Signed effect</th></tr></thead>
            <tbody>{effects.map((row) => (
              <tr key={row.input}>
                <td>{row.label || labelFor(row.input)}</td>
                <td>{String(row.submitted_value)} → {String(row.reference_value)}</td>
                <td>{number(row.recalculated_output, 2)} {target.unit}</td>
                <td className={row.signed_effect >= 0 ? "positive-text" : "negative-text"}>{row.signed_effect > 0 ? "+" : ""}{number(row.signed_effect, 2)} {target.unit}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>
        <p className="effect-definition">Signed effect = original output − recalculated output after replacing one input with its reference value.</p>
      </details>
    </article>
  );
}

function PlannerExplanation({ index, title, subtitle, section }) {
  if (!section) return null;
  const targets = section.target_effects || [];
  return (
    <details className="xai-module planner-module planner-disclosure">
      <summary className="xai-module-heading">
        <div>
          <span className="xai-index">{index} / PLANNER</span>
          <h3>{title}</h3>
          <p>{subtitle}</p>
        </div>
        <span className="disclosure-indicator" aria-hidden="true" />
      </summary>
      <div className="planner-disclosure-content">
        <ExplanationText sentences={section.sentences || []} className="context-sentences" />
        {targets.length > 0 && <div className="target-grid">{targets.map((target) => <TargetCard key={target.target} target={target} />)}</div>}
        <ReferenceInputs inputs={section.reference_inputs} />
        <MethodNote section={section} />
      </div>
    </details>
  );
}

export function XaiSummary({ xai, title = "Why this result" }) {
  if (!xai) return null;
  const sections = [
    ["Acceptance estimate", xai.predicted_probability],
    ["Production lines", xai.recommended_lines],
    ["Shift allocation", xai.shift_plan],
    ["Grade staffing", xai.grade_combination],
  ].filter(([, section]) => section);
  return (
    <section className="card xai-summary" aria-label="Explainable AI reasons">
      <div className="section-heading"><div><p className="section-kicker">Explainable planning</p><h2>{title}</h2></div></div>
      <div className="xai-summary-grid">
        {sections.map(([label, section]) => (
          <article key={label}>
            <h3>{label}</h3>
            <ExplanationText sentences={section.sentences || []} />
          </article>
        ))}
      </div>
    </section>
  );
}

export default function XaiPanel({ xai }) {
  if (!xai) return null;
  return (
    <section id="explanations" className="card xai-card">
      <div className="section-heading xai-section-heading">
        <div><p className="section-kicker">Explainable planning</p><h2>Why the model and planner chose this result</h2></div>
        <span className="xai-quality-note">Order-specific comparisons</span>
      </div>
      <p className="section-description">Each input is evaluated against the packaged reference order. These explanations describe this model run; they do not measure real-world prediction accuracy.</p>
      <div className="xai-grid">
        {xai.predicted_probability && <ProbabilityExplanation section={xai.predicted_probability} />}
        <PlannerExplanation index="02" title="Recommended production lines" subtitle="Which inputs change the active lines and staffed line-shifts?" section={xai.recommended_lines} />
        <PlannerExplanation index="03" title="Shift allocation" subtitle="See shift count and each shift’s line assignment, including zero lines on an inactive shift." section={xai.shift_plan} />
        <PlannerExplanation index="04" title="Grade-wise staffing" subtitle="Daily grade totals follow the fixed factory mix multiplied by staffed line-shifts." section={xai.grade_combination} />
      </div>
    </section>
  );
}
