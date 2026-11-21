export type DailyActivity = {
  from_date: string;
  to_date: string;
  last_projected_at: string | null;
  items: { day: string; orders_shipped: number; invoices_posted: number }[];
};

export function DailyReportTable({ report }: { report: DailyActivity }) {
  return (
    <>
      <p>
        {report.last_projected_at
          ? `Latest included projection at ${new Date(report.last_projected_at).toLocaleString()}`
          : "No events have been projected for this range."}
      </p>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th scope="col">Date (UTC)</th>
              <th scope="col">Orders shipped</th>
              <th scope="col">Invoices posted</th>
            </tr>
          </thead>
          <tbody>
            {report.items.map((row) => (
              <tr key={row.day}>
                <td>{row.day}</td>
                <td>{row.orders_shipped}</td>
                <td>{row.invoices_posted}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
