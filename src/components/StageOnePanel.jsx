import { useState } from "react";
import DataTable from "./DataTable";
import MetricCard from "./MetricCard";
import { XaiSummary } from "./XaiPanel";
import { downloadStageOnePdf, previewStageOne, saveStageOne } from "../services/api";

const number = new Intl.NumberFormat();
const exceptionPageSize = 12;
const exclusionLabels = {
  required_skill: "legacy skill mismatch",
  preferred_shift: "shift preference",
  minimum_rest: "insufficient rest",
  booking_overlap: "existing booking",
  assigned_to_other_slots: "allocated to other slots",
};

function factoryDate() {
  return new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Asia/Colombo", year: "numeric", month: "2-digit", day: "2-digit",
  }).format(new Date());
}

function createRequestId() {
  if (crypto.randomUUID) return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join("-");
}

export default function StageOnePanel({ order, xai, onOpenEmployees }) {
  const [reference, setReference] = useState("");
  const [startDate, setStartDate] = useState(factoryDate);
  const [report, setReport] = useState(null);
  const [requestId, setRequestId] = useState(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  function resetReport() {
    setReport(null);
    setRequestId(null);
    setError("");
  }

  async function runPreview(event) {
    event.preventDefault();
    resetReport();
    setBusy("preview");
    try {
      const result = await previewStageOne({
        order_reference: reference,
        order,
        production_start_date: startDate,
      });
      setRequestId(createRequestId());
      setReport(result);
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setBusy("");
    }
  }

  async function save() {
    setBusy("save");
    setError("");
    try {
      setReport(await saveStageOne({ assessment: report.input, roster_revision: report.roster_revision, request_id: requestId }));
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setBusy("");
    }
  }

  async function download() {
    setBusy("pdf");
    setError("");
    try {
      await downloadStageOnePdf(report);
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setBusy("");
    }
  }

  return (
    <div className="workflow-stack">
      {!report && <XaiSummary xai={xai} title="Why this workforce plan is being prepared" />}
      <section className="card">
        <div className="section-heading">
          <div><h2>Grade-based workforce plan</h2><p className="section-description">Assign the predicted grade slots for each shift. Only the employees needed for those slots are assigned; other available employees stay free for additional orders.</p></div>
          <button type="button" className="secondary-button" onClick={onOpenEmployees}>Manage employees</button>
        </div>
        <form onSubmit={runPreview} onChange={resetReport}>
          <fieldset className="workflow-fields" disabled={Boolean(busy)}>
            <div className="form-grid">
              <div className="field"><label htmlFor="stage-one-reference">Order reference</label>
                <input id="stage-one-reference" value={reference} onChange={(event) => setReference(event.target.value.toUpperCase())}
                  pattern="[A-Za-z0-9][A-Za-z0-9._\-]{0,47}" maxLength={48} required placeholder="ORD-1001" />
              </div>
              <div className="field"><label htmlFor="stage-one-start-date">Production start date</label>
                <input id="stage-one-start-date" type="date" value={startDate} onChange={(event) => setStartDate(event.target.value)} required />
              </div>
            </div>
            <button type="submit" className="primary-button">{busy === "preview" ? "Checking the roster…" : "Run dry run"}</button>
          </fieldset>
        </form>
        {error && <p className="alert error" role="alert">{error}</p>}
      </section>
      {report && (
        <>
          <WorkforceReport key={requestId} report={report} />
          <section className="card workflow-actions">
            {!report.id && <button type="button" className="primary-button" onClick={save} disabled={Boolean(busy) || !requestId}>
              {busy === "save" ? "Saving and reserving…" : report.stage_one.eligible_for_onboarding ? "Confirm, reserve and save order" : "Save failed assessment"}
            </button>}
            <button type="button" className="secondary-button" onClick={download} disabled={Boolean(busy)}>
              {busy === "pdf" ? "Preparing PDF…" : "Download PDF"}
            </button>
          </section>
        </>
      )}
    </div>
  );
}

export function WorkforceReport({ report }) {
  const [shiftIndex, setShiftIndex] = useState(0);
  const [exceptionPage, setExceptionPage] = useState(0);
  const { stage_one: stage, workforce } = report;
  const disposition = report.cancelled_at
    ? "Order cancelled. Employee reservations have been released."
    : report.id
      ? report.onboarded ? "Order onboarded. Stage 2 is ready." : "Failed assessment saved."
      : "Dry run. Employee bookings are reserved when a passing assessment is confirmed and saved.";
  const shifts = workforce.shift_plans;
  const shift = shifts[shiftIndex];
  const staffingGap = workforce.missing_slots > 0;
  const requiredPerDay = report.prediction.production_plan.recommended.required_operators;
  const exceptions = shifts.flatMap((item) => item.exceptions.map((gap) => ({
    ...gap, id: item.date + item.shift + gap.grade, date: item.date, shift: item.shift,
  })));
  const policy = workforce.policy;
  return (
    <>
      <section className="card">
        <div className="section-heading">
          <div><h2>{report.input.order_reference} · Stage 1 decision</h2><p className="section-description" role="status">{disposition}</p></div>
          <span className={"badge " + (stage.eligible_for_onboarding ? "fit" : "danger")}>{stage.eligible_for_onboarding ? "Passed" : "Failed"}</span>
        </div>
        <DataTable rows={stage.checks} columns={[
          { key: "label", label: "Check" },
          { key: "passed", label: "Result", render: (item) => <span className={item.passed ? "workflow-pass" : "workflow-missing"}>{item.passed ? "Pass" : "Fail"}</span> },
          { key: "evidence", label: "Evidence" },
        ]} />
        <div className="metric-grid overview-metrics workforce-metrics">
          <MetricCard label="Filled staffing slots" value={number.format(workforce.filled_slots) + " / " + number.format(workforce.required_slots)} />
          <MetricCard label="Unfilled slots" value={number.format(workforce.missing_slots)} />
          <MetricCard label="Jumper substitutions" value={number.format(workforce.jumper_substitutions)} />
          <MetricCard label="Employees in this plan" value={number.format(workforce.unique_employees) + " / " + number.format(workforce.active_roster)} />
          <MetricCard label="Not selected for this order" value={number.format(workforce.active_roster - workforce.unique_employees)} />
        </div>
        <p className="note">Day {policy.shifts.Day.start}–{policy.shifts.Day.end} · Night {policy.shifts.Night.start}–{policy.shifts.Night.end} · Minimum rest {policy.minimum_rest_hours} hours ({policy.time_zone}).</p>
        <p className="note">{report.prediction.data_provenance}</p>
      </section>
      {staffingGap && <p className="alert error" role="status">
        <strong>Staffing is the blocking check.</strong> {number.format(workforce.active_roster)} active employees are listed, the plan requires {number.format(requiredPerDay)} grade slots per day, and {number.format(workforce.missing_slots)} slots remain unfilled across this schedule.
      </p>}
      <p className="note">Only employees listed in the predicted grade slots are proposed for this order. Other roster members are not included in these bookings.</p>
      <XaiSummary xai={report.prediction.xai} title="Why this workforce plan was generated" />
      {exceptions.length > 0 && (
        <section className="card workforce-exceptions">
          <div className="section-heading"><h2>Unfilled staffing requirements</h2></div>
          <DataTable rows={exceptions.slice(exceptionPage * exceptionPageSize, (exceptionPage + 1) * exceptionPageSize)} columns={[
            { key: "date", label: "Date" }, { key: "shift", label: "Shift" },
            { key: "grade", label: "Grade" },
            { key: "required", label: "Required" }, { key: "filled", label: "Filled" },
            { key: "missing", label: "Missing", render: (item) => <strong className="workflow-missing">{item.missing}</strong> },
            { key: "excluded_candidates", label: "Candidate checks", render: (item) => {
              const reasons = Object.entries(item.excluded_candidates)
                .map(([reason, count]) => count + " " + (exclusionLabels[reason] || reason));
              return reasons.join(", ") || item.explanation;
            } },
          ]} />
          {exceptions.length > exceptionPageSize && (
            <Pager page={exceptionPage} pages={Math.ceil(exceptions.length / exceptionPageSize)} setPage={setExceptionPage} />
          )}
        </section>
      )}
      {shift && <section className="card">
        <div className="section-heading"><h2>Named workforce allocation</h2></div>
        <div className="workflow-actions">
          <p className="section-description"><strong>{shift.date} · {shift.shift}</strong> · Lines {shift.lines.join(", ")} · {number.format(shift.target_pieces)} target pieces</p>
          <Pager page={shiftIndex} pages={shifts.length} setPage={setShiftIndex} />
        </div>
        <DataTable rows={shift.assignments} empty="No assignments meet this shift's requirements." columns={[
          { key: "full_name", label: "Employee" }, { key: "line", label: "Line" },
          { key: "employee_grade", label: "Employee grade" }, { key: "required_grade", label: "Required grade" },
          { key: "match", label: "Match", render: (employee) => employee.match === "exact_grade" ? "Exact grade" : "Jumper substitution" },
          { key: "previous_shift", label: "Previous shift / rest", render: (employee) => employee.previous_shift
            ? employee.previous_shift + " · " + employee.rest_hours + "h"
            : "Unrecorded" },
          { key: "explanation", label: "Allocation evidence" },
        ]} />
        <p className="note">{workforce.method}</p>
      </section>}
    </>
  );
}

export function Pager({ page, pages, setPage }) {
  if (pages <= 1) return null;
  return <div className="schedule-pagination">
    <button className="secondary-button" type="button" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</button>
    <span aria-live="polite">{page + 1} of {pages}</span>
    <button className="secondary-button" type="button" disabled={page + 1 >= pages} onClick={() => setPage(page + 1)}>Next</button>
  </div>;
}
