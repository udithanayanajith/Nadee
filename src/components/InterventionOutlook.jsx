import DataTable from "./DataTable";

const number = new Intl.NumberFormat("en-LK", { maximumFractionDigits: 2 });
const money = (value) => "LKR " + number.format(value);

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
      The scenario sizes and cost model come from generated sample data. Costs are indicative and depend on actual factory rates and supplier quotes.
    </p>}
  </section>;
}

function CostExplanation({ row }) {
  const evidence = row.xai;
  return <details>
    <summary>Why this estimate?</summary>
    {row.scenario_type === "Current" ? <p>The baseline adds no resources, so its incremental cost is LKR 0.</p> : <>
      <p>The model uses the order details and the resource quantities shown in this row to estimate the extra cost.</p>
      {row.cost_available === false && <p>The model did not return a usable cost for this option.</p>}
      {row.outsourced_qty > 0 && evidence && <p>
        The sample scenario outsources about {number.format(evidence.outsourced_share_percent)}% of the order, rounded up to full pieces.
      </p>}
      {evidence?.comparison_cost != null && <p>
        At {number.format(evidence.comparison_quantity)} pieces instead of {number.format(evidence.order_quantity)},
        the same model projects {money(evidence.comparison_cost)} with the same order value and deadline.
      </p>}
    </>}
  </details>;
}
