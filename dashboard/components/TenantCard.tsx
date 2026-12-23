export type Tenant = { slug: string; name: string; industry: string };
type Stats = {
  accepted: number;
  review: number;
  duplicates: number;
  attempts: number;
  last_success: string | null;
};
export type Report = Omit<Stats, "last_success"> & {
  data_quality_score: number | null;
  alerts: Record<string, number>;
  sources: Record<string, Stats>;
};
export const num = (n: number) => n.toLocaleString("en-US");
const labels: Record<string, string> = {
  low_stock: "Low stock",
  mismatch: "Stock mismatch",
  delayed: "Delayed",
};
export function TenantCard({
  tenant,
  report,
}: {
  tenant: Tenant;
  report: Report;
}) {
  const score = report.data_quality_score;
  return (
    <article>
      <div className="row">
        <h3>{tenant.name}</h3>
        <span className="tag">{tenant.industry}</span>
      </div>
      <div className="row small">
        <span>Data quality</span>
        <b>{score === null ? "No data" : score.toFixed(2) + "%"}</b>
      </div>
      <div className="bar">
        <div style={{ width: (score ?? 0) + "%" }} />
      </div>
      <div className="row small">
        <span>{num(report.accepted)} accepted</span>
        <span>{num(report.review)} open reviews</span>
      </div>
      <div className="flags">
        {Object.entries(report.alerts).map(([key, value]) => (
          <span key={key}>
            {labels[key] || key} <b>{num(value)}</b>
          </span>
        ))}
        {!Object.keys(report.alerts).length && (
          <small>No flagged records</small>
        )}
      </div>
    </article>
  );
}
