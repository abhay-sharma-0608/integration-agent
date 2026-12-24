import { appName, rupees, type Job, type Order } from "./api";

function Status({ job }: { job?: Job }) {
  if (!job || job.status === "waiting") return <span className="muted">Waiting</span>;
  if (job.status === "failed") return <span className="bad">Refused</span>;
  return <span className="good">Sent{job.repeated && <small>Retried safely</small>}</span>;
}

export default function Orders({ orders }: { orders: Order[] }) {
  return (
    <section>
      <h2>Orders</h2>
      <div className="row head" aria-hidden="true"><span>Order</span><span>Stock app</span><span>Accounts app</span></div>
      <ul className="orders">
        {orders.map((o) => (
          <li key={o.order}>
            <details>
              <summary className="row">
                <span><strong>{o.order}</strong> {o.item} × {o.quantity}<small>{o.customer}, {rupees(o.total)}</small></span>
                <span><span className="hidden">Stock app: </span><Status job={o.jobs.stock} /></span>
                <span><span className="hidden">Accounts app: </span><Status job={o.jobs.accounts} /></span>
              </summary>
              <div className="sent">
                {(["stock", "accounts"] as const).map((a) => {
                  const job = o.jobs[a];
                  return job?.sent && (
                    <div key={a}>
                      <h3>Sent to the {appName[a].toLowerCase()}</h3>
                      <pre>{JSON.stringify(job.sent, null, 1)}</pre>
                      <p>{job.reply?.message}</p>
                      {job.repeated && <small>The first reply was lost, so the sync sent it again with the same receipt. The stock app had already done it and changed nothing.</small>}
                    </div>
                  );
                })}
              </div>
            </details>
          </li>
        ))}
      </ul>
    </section>
  );
}
