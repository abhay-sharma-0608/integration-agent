import { appName, describe, type Fix, type Problem } from "./api";

type Props = {
  problem: Problem;
  busy: string;
  onAsk: () => void;
  onDecide: (fix: Fix, decision: "approve" | "reject") => void;
  onRestock: () => void;
  onRetry: () => void;
};

export default function ProblemCard({ problem: p, busy, onAsk, onDecide, onRestock, onRetry }: Props) {
  const { fix } = p;
  const orders = p.orders.length === 1 ? `Order ${p.orders[0]}` : `Orders ${p.orders.join(", ")}`;
  const { before = {}, after = {} } = fix?.test ?? {};
  const keys = Object.keys(before);
  const changed = keys.flatMap((k, i) => {
    const to = Object.keys(after)[i];
    return k !== to || before[k] !== after[to] ? [{ k, to, from: before[k], now: after[to] }] : [];
  });
  return (
    <article className="problem">
      <h3>{p.message}</h3>
      <small>{appName[p.app]} refused {orders.toLowerCase()}</small>

      {!fix && <button className="primary" disabled={!!busy} onClick={onAsk}>{busy === "asking" ? "Looking for the cause…" : "Find the cause"}</button>}
      {fix && (
        <>
          <p className="cause">{fix.explanation}</p>
          {changed.length > 0 && (
            <dl className="change">
              {changed.map((c) => (
                <div key={c.k}>
                  <dt>Sent now</dt><dd><code>{c.k}: {JSON.stringify(c.from)}</code></dd>
                  <dt>With the fix</dt><dd><code>{c.to}: {JSON.stringify(c.now)}</code></dd>
                </div>
              ))}
            </dl>
          )}
          {fix.test.fixed !== undefined && (
            <p className="tested">
              Tested without sending: solves this for {fix.test.fixed} order{fix.test.fixed === 1 ? "" : "s"} and breaks none.
              {fix.test.next && ` Another problem shows up next: ${fix.test.next}`}
            </p>
          )}
          {fix.test.warning && <p className="bad" role="alert">{fix.test.warning}</p>}
          <small>{fix.notice || (fix.source === "ai" ? "Suggested by AI." : "Suggested by fixed rules, without AI.")}</small>
          <div className="actions">
            {fix.kind === "person" ? (
              <>
                {p.error === "out_of_stock" && <button className="primary" disabled={!!busy} onClick={onRestock}>Restock and retry</button>}
                {p.error !== "out_of_stock" && <button className="primary" disabled={!!busy} onClick={onRetry}>Retry</button>}
                {p.error !== "out_of_stock" && p.error !== "no_reply" && <button disabled={!!busy} onClick={() => onDecide(fix, "reject")}>Look again</button>}
              </>
            ) : (
              <>
                <button className="primary" aria-label={`Approve and retry: ${describe(fix)}`} disabled={!!busy} onClick={() => onDecide(fix, "approve")}>
                  {busy === "deciding" ? "Working…" : "Approve and retry"}
                </button>
                <button disabled={!!busy} onClick={() => onDecide(fix, "reject")}>Reject</button>
              </>
            )}
          </div>
        </>
      )}
    </article>
  );
}
