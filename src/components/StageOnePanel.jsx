import { useEffect, useState } from "react";
import Calculation from "./Calculation";
import DataTable from "./DataTable";
import MetricCard from "./MetricCard";
import { downloadStageOnePdf, downloadWorkforceExcel, previewStageOne, saveStageOne } from "../services/api";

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

export default function StageOnePanel({ order, assessment, onOpenEmployees, onDecisionComplete, auto = false }) {
  const [reference] = useState(() => "EST-" + Date.now().toString(36).toUpperCase());
  const [startDate] = useState(factoryDate);
  const [report, setReport] = useState(null);
  const [requestId, setRequestId] = useState(null);
  const [decision, setDecision] = useState("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (auto) runPreview();
  }, []);

  function resetReport() {
    setReport(null);
    setError("");
  }

  async function runPreview(event) {
    event?.preventDefault();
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

  async function proceedAndSave() {
    if (!report || !requestId) return;
    setBusy("save");
    setError("");
    try {
      const saved = await saveStageOne({
        assessment: report.input,
        roster_revision: report.roster_revision,
        request_id: requestId,
      });
      setReport(saved);
      setDecision("saved");
      onDecisionComplete?.();
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setBusy("");
    }
  }

  function keepForManualPlanning() {
    setDecision("manual");
    onDecisionComplete?.();
  }

  async function download() {
    if (!report) return;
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

  async function downloadExcel() {
    if (!report) return;
    setBusy("excel");
    setError("");
    try {
      await downloadWorkforceExcel(report);
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setBusy("");
    }
  }

  return (
    <div className="workflow-stack">
      <section className="card">
        <div className="section-heading">
          <div><h2>Automatic workforce allocation</h2><p className="section-description">The system matches the production plan to the employee roster by grade, shift preference, and required rest time.</p></div>
          <button type="button" className="secondary-button" onClick={onOpenEmployees}>Manage employees</button>
        </div>
        {busy === "preview" && <p className="note" role="status">Checking available employees and preparing the shift-by-shift allocation…</p>}
        {error && !report && <button type="button" className="secondary-button" onClick={() => runPreview()} disabled={Boolean(busy)}>Try roster check again</button>}
        {error && <p className="alert error" role="alert">{error}</p>}
      </section>
      {report && (
        <>
          <WorkforceReport key={reference} report={report} assessment={assessment} />
          <section className="card plan-decision-card">
            {!decision ? <>
              <p className="section-kicker">Step 4 · Decision</p>
              <h2>Would you like to proceed with this plan?</h2>
              <p className="section-description">Choose Yes to save this assessment. If all checks pass, the order and employee reservations will be recorded. Choose No to keep the plan for manual processing; nothing will be saved.</p>
              <div className="plan-decision-actions">
                <button type="button" className="primary-button" onClick={proceedAndSave} disabled={Boolean(busy)}>{busy === "save" ? "Saving plan…" : "Yes, proceed and save"}</button>
                <button type="button" className="secondary-button" onClick={keepForManualPlanning} disabled={Boolean(busy)}>No, keep unsaved for manual planning</button>
              </div>
            </> : <div className={"plan-decision-status " + (decision === "saved" ? "fit" : "manual")} role="status">
              <strong>{decision === "saved" ? (report.onboarded ? "Plan saved and order onboarded." : "Assessment saved. The order did not pass all checks, so it was not onboarded.") : "Plan kept for manual processing. Nothing was saved to the database."}</strong>
              <span>Download the summary PDF for your records.</span>
            </div>}
            <button type="button" className="secondary-button download-report-button" onClick={download} disabled={Boolean(busy)}>
              {busy === "pdf" ? "Preparing summary PDF…" : "Download summary PDF"}
            </button>
            <button type="button" className="secondary-button download-report-button" onClick={downloadExcel} disabled={Boolean(busy)}>
              {busy === "excel" ? "Preparing Excel allocation…" : "Download employee allocation (Excel)"}
            </button>
          </section>
        </>
      )}
    </div>
  );
}

export function WorkforceReport({ report, assessment }) {
  const [shiftIndex, setShiftIndex] = useState(0);
  const [exceptionPage, setExceptionPage] = useState(0);
  const { stage_one: stage, workforce } = report;
  const disposition = report.cancelled_at
    ? "Order cancelled. Employee reservations have been released."
    : report.id
      ? report.onboarded ? "Order onboarded. Stage 2 is ready." : "Failed assessment saved."
      : "Proposed allocation preview. No employees have been booked.";
  const shifts = workforce.shift_plans;
  const shift = shifts[shiftIndex];
  const staffingGap = workforce.missing_slots > 0;
  const requiredPerDay = report.prediction.production_plan.recommended.required_operators;
  const exceptions = shifts.flatMap((item) => item.exceptions.map((gap) => ({
    ...gap, id: item.date + item.shift + gap.grade, date: item.date, shift: item.shift,
  })));
  const policy = workforce.policy;
  const acceptance = report.prediction.n1_analysis;
  const overviewAcceptance = assessment?.n1_analysis;
  const acceptanceShownInOverview = overviewAcceptance?.available && acceptance?.available &&
    acceptance.capacity_assumption?.lines != null && acceptance.capacity_assumption?.shifts_per_day != null &&
    acceptance.percent === overviewAcceptance.percent &&
    acceptance.decision === overviewAcceptance.decision &&
    acceptance.target === overviewAcceptance.target &&
    acceptance.threshold === overviewAcceptance.threshold &&
    acceptance.capacity_assumption?.lines === overviewAcceptance.capacity_assumption?.lines &&
    acceptance.capacity_assumption?.shifts_per_day === overviewAcceptance.capacity_assumption?.shifts_per_day;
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
          { key: "evidence", label: "Evidence", render: (item) => item.id === "acceptance" && acceptanceShownInOverview
            ? acceptance.decision + ". Probability and capacity assumptions are shown in Overview."
            : item.evidence },
        ]} />
        <div className="metric-grid overview-metrics workforce-metrics">
          <MetricCard label="Worker assignments covered" value={number.format(workforce.filled_slots) + " of " + number.format(workforce.required_slots)}>
            <Calculation label="How assignments are counted"><p>Each worker needed on one shift counts as one assignment. A worker assigned on several days counts once for each shift they cover. The planner filled {number.format(workforce.filled_slots)} of the {number.format(workforce.required_slots)} assignments needed for this schedule.</p></Calculation>
          </MetricCard>
          <MetricCard label="Worker assignments still open" value={number.format(workforce.missing_slots)}>
            <Calculation label="How open assignments are counted"><p>{number.format(workforce.required_slots)} needed − {number.format(workforce.filled_slots)} covered = {number.format(workforce.missing_slots)} still open.</p></Calculation>
          </MetricCard>
          <MetricCard label="Assignments covered by a Jumper" value={number.format(workforce.jumper_substitutions)}>
            <Calculation label="When a Jumper covers an assignment"><p>A Jumper is a flexible worker. This counts the times a Jumper was assigned to cover a different grade.</p></Calculation>
          </MetricCard>
          <MetricCard label="People assigned to this order" value={number.format(workforce.unique_employees) + " of " + number.format(workforce.active_roster)}>
            <Calculation label="How people are counted"><p>Each employee is counted once, even when assigned to several shifts. {number.format(workforce.unique_employees)} of the {number.format(workforce.active_roster)} active employees were matched to this plan.</p></Calculation>
          </MetricCard>
          <MetricCard label="Not selected for this order" value={number.format(workforce.active_roster - workforce.unique_employees)} />
        </div>
        <p className="note">Staffing totals cover the planned production schedule up to handover. One person can cover multiple assignments on different shifts.</p>
        <p className="note">Day {policy.shifts.Day.start}–{policy.shifts.Day.end} · Night {policy.shifts.Night.start}–{policy.shifts.Night.end} · Minimum rest {policy.minimum_rest_hours} hours ({policy.time_zone}).</p>
        <p className="note">{report.prediction.data_provenance}</p>
      </section>
      {staffingGap && <p className="alert error" role="status">
        <strong>More staffing is needed.</strong> The plan needs up to {number.format(requiredPerDay)} worker assignments per day. Across the full schedule, {number.format(workforce.missing_slots)} assignments still need a suitable worker.
      </p>}
      {exceptions.length > 0 && (
        <section className="card workforce-exceptions">
          <div className="section-heading"><h2>Shifts that still need workers</h2></div>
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

export function Pager({ page, pages, setPage, disabled = false }) {
  if (pages <= 1) return null;
  return <div className="schedule-pagination">
    <button className="secondary-button" type="button" disabled={disabled || page === 0} onClick={() => setPage(page - 1)}>Previous</button>
    <span aria-live="polite">{page + 1} of {pages}</span>
    <button className="secondary-button" type="button" disabled={disabled || page + 1 >= pages} onClick={() => setPage(page + 1)}>Next</button>
  </div>;
}
