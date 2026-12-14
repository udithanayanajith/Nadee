import { useEffect, useRef, useState } from "react";
import DataTable from "./DataTable";
import { Pager, WorkforceReport } from "./StageOnePanel";
import { cancelOrder, downloadStageOnePdf, getAssessment, listAssessments, listOrders } from "../services/api";

const pageSize = 15;

export default function WorkforceRecords() {
  const [view, setView] = useState("assessments");
  const [page, setPage] = useState(0);
  const [loadedPage, setLoadedPage] = useState(null);
  const [selected, setSelected] = useState(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [pendingCancel, setPendingCancel] = useState(null);
  const reportSection = useRef(null);
  const confirmationSection = useRef(null);
  const listing = loadedPage?.view === view && loadedPage.page === page ? loadedPage.data : null;

  useEffect(() => {
    let active = true;
    setLoadedPage(null);
    setError("");
    const load = view === "orders" ? listOrders : listAssessments;
    load(pageSize, page * pageSize).then((data) => {
      if (!active) return;
      if (!Array.isArray(data.items)) {
        throw new Error("The planning service returned an invalid records list.");
      }
      setLoadedPage({ view, page, data });
    }).catch((requestError) => {
      if (active) setError(requestError.message);
    });
    return () => { active = false; };
  }, [view, page]);

  useEffect(() => {
    reportSection.current?.focus();
  }, [selected?.id]);

  useEffect(() => {
    confirmationSection.current?.focus();
  }, [pendingCancel]);

  function navigate(next) {
    setSelected(null);
    setPendingCancel(null);
    setError("");
    setNotice("");
    setView(next);
    setPage(0);
  }

  async function viewReport(id) {
    setBusy("report");
    setError("");
    setSelected(null);
    try {
      setSelected(await getAssessment(id));
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setBusy("");
    }
  }

  async function download() {
    setBusy("download");
    setError("");
    try {
      await downloadStageOnePdf(selected);
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setBusy("");
    }
  }

  async function cancel(row) {
    setBusy("cancel");
    setError("");
    setNotice("");
    try {
      const updated = await cancelOrder(row.order_reference);
      setLoadedPage((current) => {
        if (current?.view !== "orders" || current.page !== page) return current;
        return {
          ...current,
          data: {
            ...current.data,
            items: current.data.items.map((item) => item.order_reference === updated.order_reference ? updated : item),
          },
        };
      });
      setSelected((current) => current && current.id === row.assessment_id
        ? { ...current, cancelled_at: updated.cancelled_at }
        : current);
      setNotice(`Order ${updated.order_reference} cancelled. Reserved employees are available again.`);
      setPendingCancel(null);
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setBusy("");
    }
  }

  const action = (id) => <button type="button" className="secondary-button" disabled={Boolean(busy)} onClick={() => viewReport(id)}>View report</button>;
  return (
    <div className="workflow-stack">
      <section className="card">
        <div className="section-heading"><div><h1>Order records</h1><p className="section-description">Review Stage 1 assessments, saved orders, and cancellations.</p></div></div>
        <div className="workflow-actions records-nav" role="group" aria-label="Record type">
          <button type="button" className="secondary-button" disabled={Boolean(busy)} aria-pressed={view === "assessments"} onClick={() => navigate("assessments")}>Stage 1 history</button>
          <button type="button" className="secondary-button" disabled={Boolean(busy)} aria-pressed={view === "orders"} onClick={() => navigate("orders")}>Orders and cancellations</button>
        </div>
        {notice && <p className="note" role="status">{notice}</p>}
        {busy === "report" && <p className="note" role="status">Opening the saved report…</p>}
        {error && <p className="alert error" role="alert">{error}</p>}
        {pendingCancel && <section ref={confirmationSection} tabIndex={-1} className="note" aria-label="Confirm order cancellation">
          <p><strong>Cancel order {pendingCancel.order_reference}?</strong> This releases the employees reserved for this order.</p>
          <div className="workflow-actions">
            <button type="button" className="secondary-button" disabled={Boolean(busy)} onClick={() => cancel(pendingCancel)}>{busy === "cancel" ? "Cancelling…" : "Confirm cancellation"}</button>
            <button type="button" className="secondary-button" disabled={Boolean(busy)} onClick={() => setPendingCancel(null)}>Keep order</button>
          </div>
        </section>}
        {!listing && !error && <p className="note" role="status">Loading records…</p>}
        {listing && <>
          {view === "orders" ? <DataTable rows={listing.items} empty="No orders have passed Stage 1." columns={[
            { key: "order_reference", label: "Order reference" },
            { key: "style", label: "Style", render: (row) => row.order?.style ?? "Unavailable" },
            { key: "current_stage", label: "Current stage" },
            { key: "status", label: "Order status" },
            { key: "production_start_date", label: "Production starts" },
            { key: "production_handover_date", label: "Handover" },
            { key: "report", label: "Stage 1 report", render: (row) => row.assessment_id ? action(row.assessment_id) : "Unavailable" },
            { key: "cancel", label: "Order action", render: (row) => row.status === "cancelled"
              ? "Reservations released"
              : row.status === "onboarded" && <button type="button" className="secondary-button" disabled={Boolean(busy)} onClick={() => {
                setError("");
                setPendingCancel(row);
              }}>Cancel order</button> },
          ]} /> : <DataTable rows={listing.items} empty="No Stage 1 assessments have been saved." columns={[
            { key: "reference", label: "Order reference", render: (row) => row.input.order_reference },
            { key: "style", label: "Style", render: (row) => row.input.order.style },
            { key: "status", label: "Stage 1", render: (row) => row.stage_one.status },
            { key: "missing", label: "Worker assignments still open", render: (row) => row.workforce.missing_slots },
            { key: "saved_at", label: "Saved", render: (row) => new Date(row.saved_at).toLocaleString() },
            { key: "report", label: "Report", render: (row) => action(row.id) },
          ]} />}
          <Pager page={page} pages={page + 1 + Number(listing.has_more)} disabled={Boolean(busy)}
            setPage={(next) => { setSelected(null); setPendingCancel(null); setError(""); setPage(next); }} />
        </>}
      </section>
      {selected && (
        <section ref={reportSection} tabIndex={-1} aria-label="Stage 1 report">
          <WorkforceReport key={selected.id} report={selected} />
          <section className="card"><button type="button" className="secondary-button" onClick={download} disabled={Boolean(busy)}>
            {busy ? "Preparing PDF…" : "Download PDF"}
          </button></section>
        </section>
      )}
    </div>
  );
}
