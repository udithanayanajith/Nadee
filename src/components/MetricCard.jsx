export default function MetricCard({ label, value, tone = "", children }) {
  return <div className={`metric ${tone}`}><span>{label}</span><strong>{value}</strong>{children}</div>;
}
