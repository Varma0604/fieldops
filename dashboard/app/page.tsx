import { TenantCard, Tenant, Report, num } from "../components/TenantCard";
export const dynamic = "force-dynamic";
async function get<T>(path: string): Promise<T> {
  const token = process.env.VIEWER_TOKEN;
  const response = await fetch(
    (process.env.API_URL || "http://127.0.0.1:8000") + path,
    {
      headers: token ? { Authorization: "Bearer " + token } : {},
      cache: "no-store",
      signal: AbortSignal.timeout(12000),
    },
  );
  if (!response.ok) throw Error("API unavailable");
  return response.json();
}
const names: Record<string, string> = {
  csv: "Shipment CSV",
  carrier: "Carrier webhook",
  "purchase-orders": "Purchase orders",
  "inventory-api": "Inventory API",
};
async function Overview() {
  const data = await get<Tenant[]>("/tenants")
    .then((list) =>
      Promise.all(
        list.map(async (tenant) => ({
          tenant,
          report: await get<Report>(
            "/tenants/" + tenant.slug + "/reconciliation",
          ),
        })),
      ),
    )
    .catch(() => null);
  if (!data)
    return (
      <article role="alert">
        <h2>Unable to load source data</h2>Check the API connection and viewer
        credentials, then refresh.
      </article>
    );
  const totals = [
    ["attempts", "Rows received"],
    ["accepted", "Accepted records"],
    ["duplicates", "Duplicates skipped"],
    ["review", "Open reviews"],
  ] as const;
  return (
    <>
      <div className="metrics">
        {totals.map(([key, label]) => (
          <div key={key}>
            {label}
            <strong>{num(data.reduce((n, d) => n + d.report[key], 0))}</strong>
          </div>
        ))}
      </div>
      <h2>Tenant health</h2>
      <div className="cards">
        {data.map((d) => (
          <TenantCard key={d.tenant.slug} {...d} />
        ))}
      </div>
      <h2>Source activity</h2>
      <div className="sheet">
        <table>
          <thead>
            <tr>
              {[
                "Source",
                "Tenant",
                "Received",
                "Accepted",
                "Duplicates",
                "Open reviews",
                "Last success · UTC",
              ].map((k) => (
                <th key={k}>{k}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.flatMap(({ tenant, report }) =>
              Object.entries(report.sources).map(([key, s]) => (
                <tr key={tenant.slug + "/" + key}>
                  <td>{names[key] || key}</td>
                  <td>{tenant.name}</td>
                  <td>{num(s.attempts)}</td>
                  <td>{num(s.accepted)}</td>
                  <td>{num(s.duplicates)}</td>
                  <td>
                    <span className={s.review ? "warn" : ""}>
                      {num(s.review)}
                    </span>
                  </td>
                  <td>
                    {s.last_success
                      ? new Date(s.last_success)
                          .toISOString()
                          .slice(0, 19)
                          .replace("T", " ")
                      : "Awaiting data"}
                  </td>
                </tr>
              )),
            )}
          </tbody>
        </table>
      </div>
      <p>
        Quality measures accepted records as a share of accepted records and
        open reviews. Operational alerts count flagged records.
      </p>
    </>
  );
}
export default function Page() {
  return (
    <>
      <header>
        <div className="row">
          <div className="brand">
            <i />
            FieldOps
          </div>
          <span>Integration monitor</span>
        </div>
      </header>
      <main>
        <div className="row title">
          <h1>Operations overview</h1>
          <a href="/">↻ &nbsp;Refresh</a>
        </div>
        <Overview />
      </main>
    </>
  );
}
