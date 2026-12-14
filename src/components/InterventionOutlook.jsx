import DataTable from "./DataTable";
import Calculation from "./Calculation";

const number = new Intl.NumberFormat("en-LK", { maximumFractionDigits: 2 });
const share = new Intl.NumberFormat("en-LK", { maximumFractionDigits: 6 });
const money = (value) => "LKR " + value.toLocaleString("en-LK", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const rateUnits = { labour: "worker per day", hiring: "new worker", overtime: "overtime hour", machines: "machine" };

const columns = [
  { key: "label", label: "Option" },
  { key: "added_workers", label: "Extra workers" },
  { key: "overtime_hours", label: "Overtime hours" },
  { key: "added_machines", label: "Extra machines" },
  { key: "outsourced_qty", label: "Outsourced pcs", render: (row) => number.format(row.outsourced_qty) },
  { key: "estimated_cost", label: "Estimated extra cost", render: (row) => row.cost_available === false ? "Unavailable" : money(row.estimated_cost) },
  { key: "xai", label: "Cost explanation", render: (row) => <CostExplanation row={row} /> },
];

export default function InterventionOutlook({ analysis }) {
  const options = analysis?.options ?? [];
  const rows = [
    ...options.filter((row) => row.scenario_type === "Current"),
    ...options.filter((row) => row.scenario_type !== "Current"),
  ].map((row) => ({ ...row, id: row.scenario_type }));

  return <section className="card intervention-outlook">
    <div className="section-heading">
      <div>
        <p className="section-kicker">Decision support</p>
        <h2>Intervention options and cost outlook</h2>
      </div>
    </div>
    <DataTable rows={rows} columns={columns} empty="Intervention estimates are unavailable for this order." />
    {rows.length > 0 && <p className="note">
      Estimates use average rates from the generated sample dataset. Worker pay covers the days until handover. Actual costs depend on factory rates and supplier quotes.
    </p>}
  </section>;
}

function CostExplanation({ row }) {
  const evidence = row.xai;
  return <Calculation label={`How ${row.label.toLowerCase()} is calculated`}>
    {row.scenario_type === "Current" ? <p>The baseline adds no resources, so its incremental cost is LKR 0.</p> : <>
      {evidence?.cost_components ? <>
        <p>Workers, overtime and machines use the typical quantities for this option in the sample records.</p>
        {row.outsourced_qty > 0 && <p>
          {number.format(evidence.order_quantity)} order pieces × about {share.format(evidence.outsourced_share_percent)}% ≈ {share.format(evidence.order_quantity * evidence.outsourced_share_percent / 100)} pieces. Round up to {number.format(row.outsourced_qty)} whole pieces.
        </p>}
        <ul>{evidence.cost_components.map((item) => <li key={item.key}>
          <b>{item.label}</b>
          {item.key === "labour" && <p>{row.added_workers} workers × {evidence.handover_days} days = {number.format(item.quantity)} worker-days.</p>}
          {item.key === "outsourcing" ? <p>
            In {number.format(item.sample.sample_rows)} sample records, outsourcing cost averaged {number.format(item.sample.rate)}% of the value of the outsourced pieces.
            {" "}({money(evidence.order_value)} ÷ {number.format(evidence.order_quantity)} order pieces) × {number.format(item.sample.rate)}% = {money(item.unit_rate)} per outsourced piece, rounded to cents.
          </p> : <p>
            Average from {number.format(item.sample.sample_rows)} sample records = {money(item.sample.sample_cost)} ÷ {number.format(item.sample.sample_units)} {item.unit} = {money(item.unit_rate)} per {rateUnits[item.key]}, rounded to cents.
          </p>}
          <p>{number.format(item.quantity)} {item.unit} × {money(item.unit_rate)} = <b>{money(item.amount)}</b></p>
        </li>)}</ul>
        <p><b>Total extra cost</b> {evidence.cost_components.map((item) => money(item.amount)).join(" + ")} = <b>{money(row.estimated_cost)}</b></p>
      </> : <p>This earlier estimate has no saved cost breakdown. Run a new estimate to see its calculation.</p>}
    </>}
  </Calculation>;
}
