import { useEffect, useState } from "react";
import DataTable from "./DataTable";
import { Pager, WorkforceReport } from "./StageOnePanel";
import { cancelOrder, downloadStageOnePdf, getAssessment, listAssessments, listOrders } from "../services/api";

const pageSize = 15;

export default function WorkforceRecords() {
  const [view, setView] = useState("assessments");
  const [page, setPage] = useState(0);
  const [listing, setListing] = useState(null);
  const [selected, setSelected] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let active = true;
    setListing(null);
    setError("");
    const load = view === "orders" ? listOrders : listAssessments;
    load(pageSize, page * pageSize).then((data) => {
      if (active) setListing(data);
    }).catch((requestError) => {
      if (active) setError(requestError.message);
    });
    return () => { active = false; };
  }, [view, page]);

  function navigate(next) {
    setSelected(null);
    setView(next);
    setPage(0);
  }

  async function viewReport(id) {
    setBusy(true);
    setError("");
    try {
      setSelected(await getAssessment(id));
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setBusy(false);
    }
  }

  async function download() {
    setBusy(true);
    setError("");
    try {
      await downloadStageOnePdf(selected);
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setBusy(false);
    }
  }

  async function cancel(row) {
    if (!window.confirm(`Cancel order ${row.order_reference} and release its reserved employees?`)) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const updated = await cancelOrder(row.order_reference);
      setListing((current) => ({
        ...current,
        items: current.items.map((item) => item.order_reference === updated.order_reference ? updated : item),
      }));
      setSelected((current) => current?.id === row.assessment_id
        ? { ...current, cancelled_at: updated.cancelled_at }
        : current);
      setNotice(`Order ${updated.order_reference} cancelled. Reserved employees are available again.`);
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setBusy(false);
    }
  }

  const action = (id) => <button type="button" className="secondary-button" disabled={busy} onClick={() => viewReport(id)}>View report</button>;
  return (
    <div className="workflow-stack">
      <section className="card">
        <div className="section-heading"><div><h1>Order records</h1><p className="section-description">Review Stage 1 assessments, saved orders, and cancellations.</p></div></div>
        <div className="workflow-actions records-nav" role="group" aria-label="Record type">
          <button type="button" className="secondary-button" disabled={busy} aria-pressed={view === "assessments"} onClick={() => navigate("assessments")}>Stage 1 history</button>
          <button type="button" className="secondary-button" disabled={busy} aria-pressed={view === "orders"} onClick={() => navigate("orders")}>Orders and cancellations</button>
        </div>
        {notice && <p className="note" role="status">{notice}</p>}
        {error && <p className="alert error" role="alert">{error}</p>}
        {!listing && !error && <p className="note" role="status">Loading records…</p>}
        {listing && <>
          {view === "orders" ? <DataTable rows={listing.items} empty="No orders have passed Stage 1." columns={[
            { key: "order_reference", label: "Order reference" },
            { key: "style", label: "Style", render: (row) => row.order.style },
            { key: "current_stage", label: "Current stage" },
            { key: "status", label: "Order status" },
            { key: "production_start_date", label: "Production starts" },
            { key: "production_handover_date", label: "Handover" },
            { key: "report", label: "Stage 1 report", render: (row) => action(row.assessment_id) },
            { key: "cancel", label: "Workforce", render: (row) => row.status === "cancelled"
              ? "Reservations released"
              : <button type="button" className="secondary-button" disabled={busy} onClick={() => cancel(row)}>Cancel and release</button> },
          ]} /> : <DataTable rows={listing.items} empty="No Stage 1 assessments have been saved." columns={[
            { key: "reference", label: "Order reference", render: (row) => row.input.order_reference },
            { key: "style", label: "Style", render: (row) => row.input.order.style },
            { key: "status", label: "Stage 1", render: (row) => row.stage_one.status },
            { key: "missing", label: "Missing slots", render: (row) => row.workforce.missing_slots },
            { key: "saved_at", label: "Saved", render: (row) => new Date(row.saved_at).toLocaleString() },
            { key: "report", label: "Report", render: (row) => action(row.id) },
          ]} />}
          <Pager page={page} pages={page + 1 + Number(listing.has_more)} setPage={(next) => { setSelected(null); setPage(next); }} />
        </>}
      </section>
      {selected && (
        <>
          <WorkforceReport key={selected.id} report={selected} />
          <section className="card"><button type="button" className="secondary-button" onClick={download} disabled={busy}>
            {busy ? "Preparing PDF…" : "Download PDF"}
          </button></section>
        </>
      )}
    </div>
  );
}
