import { useState } from "react";
import EmployeesPanel from "./components/EmployeesPanel";
import PredictionForm from "./components/PredictionForm";
import ResultsPanel from "./components/ResultsPanel";
import WorkforceRecords from "./components/WorkforceRecords";
import { predictOrder } from "./services/api";

export default function App() {
  const [assessment, setAssessment] = useState(null);
  const [view, setView] = useState("assessment");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function submit(values) {
    setLoading(true);
    setError("");
    try {
      setAssessment({ order: values, result: await predictOrder(values) });
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="app-shell">
      <AppHeader />
      <nav className="workspace-nav" aria-label="Planning workspace">
        {[["assessment", "Order assessment"], ["employees", "Employees"], ["records", "Order records"]].map(([id, label]) => (
          <button key={id} type="button" aria-pressed={view === id} onClick={() => setView(id)}>{label}</button>
        ))}
      </nav>
      <div hidden={view !== "assessment"}>
        {assessment ? (
          <ResultsPanel {...assessment} onNewEstimate={() => setAssessment(null)} onOpenEmployees={() => setView("employees")} />
        ) : <main className="shell">
        <section className="hero intro-card">
          <div className="hero-copy">
            <p className="eyebrow">Component 04 · Decision intelligence</p>
            <h1>Check an order before you accept it</h1>
            <p className="intro">Turn order details into a clear capacity and delivery decision before production is committed.</p>
          </div>
          <div className="hero-mark" aria-hidden="true"><span>SA</span><i /></div>
        </section>
        <section className="card form-card">
          <div className="section-heading"><div><p className="section-kicker">New assessment</p><h2>Order and capacity inputs</h2></div><span className="required-note"><b>*</b> Required fields</span></div>
          <p className="section-description">Enter the order and available capacity to estimate order acceptance, production output and staffing. Compare production alternatives after the assessment.</p>
          {error && <div className="alert error" role="alert"><span className="alert-icon">!</span><div><strong>We could not complete the assessment</strong><br />{error}</div></div>}
          <PredictionForm onSubmit={submit} loading={loading} />
        </section>
        <div className="trust-row"><span><span className="trust-dot" />Model-backed estimates</span><span>Historical capacity benchmarks</span><span>Two-shift factory plan</span></div>
        <p className="footer">Smart Apparel LK · Intelligent Order Acceptance and Workforce Allocation</p>
        </main>}
      </div>
      {view === "employees" && <main className="results"><EmployeesPanel /></main>}
      {view === "records" && <main className="results"><WorkforceRecords /></main>}
    </div>
  );
}

function AppHeader() {
  return <header className="app-header"><a className="brand" href="/" aria-label="Smart Apparel LK home"><span className="brand-symbol">SA</span><span><strong>Smart Apparel</strong><small>LK / Operations intelligence</small></span></a><div className="header-status"><span className="status-pulse" />Planning workspace <span className="header-divider" /> Component 04</div></header>;
}
