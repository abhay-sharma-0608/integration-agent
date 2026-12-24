"use client";

import { useEffect, useState } from "react";
import { appName, call, describe, type Fix, type Kind, type State } from "./api";
import Map from "./Map";
import Orders from "./Orders";
import ProblemCard from "./ProblemCard";

const BREAKS: { kind: Kind; name: string; detail: string }[] = [
  { kind: "new_code", name: "Shop renames a product code", detail: "The stock app won't know the new code" },
  { kind: "new_field", name: "Accounts app renames a field", detail: "It stops accepting the old name" },
  { kind: "text_prices", name: "Shop writes prices as text", detail: "₹1,299.00 instead of 1299" },
  { kind: "lost_reply", name: "A reply gets lost", detail: "Was the item reserved or not?" },
  { kind: "empty_stock", name: "An item runs out", detail: "No setting can fix this one" },
];

export default function Home() {
  const [state, setState] = useState<State | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [news, setNews] = useState("");

  useEffect(() => {
    let gone = false;
    (async () => {
      let s = await call<State | { started: false }>("/api/state");
      if (gone) return;
      if (!s.started) s = await call<State>("/api/start", {});
      else if (s.orders.some((o) => Object.values(o.jobs).some((j) => j.status === "waiting"))) s = await call<State>("/api/resume", {});
      setState(s as State);
    })().catch((e) => !gone && setError(e.message));
    return () => {
      gone = true;
    };
  }, []);

  async function run(what: string, path: string, body: object, tell?: (next: State) => string) {
    setBusy(what);
    setError("");
    setNews("");
    try {
      const next = await call<State>(path, body);
      setState(next);
      if (tell) setNews(tell(next));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy("");
      setTimeout(() => {
        const result = document.getElementById("news");
        if (what === "ordering" && result && result.getBoundingClientRect().top < 0) result.scrollIntoView();  // on phones it is above the buttons
        // The pressed button may be gone; keep the keyboard near it.
        if (document.activeElement === document.body) document.getElementById("attention")?.focus({ preventScroll: true });
      }, 50);
    }
  }

  const order = (kind: Kind) => run("ordering", "/api/orders", { kind }, (s) => {
    const o = s.orders[0];
    const refused = (["stock", "accounts"] as const).filter((a) => o.jobs[a].status === "failed").map((a) => appName[a].toLowerCase());
    if (refused.length) return `Order ${o.order} was refused by the ${refused.join(" and the ")}.`;
    if (o.jobs.stock.repeated) return `Order ${o.order}: the first reply was lost, so it was sent again. The item was reserved only once.`;
    return `Order ${o.order} reached both apps.`;
  });
  const settled = (s: State) => (s.problems.length ? "" : "Every order has reached both apps.");
  const decide = (fix: Fix, decision: "approve" | "reject" | "undo") => run("deciding", `/api/fixes/${fix.id}`, { decision }, (s) =>
    decision === "approve" ? `Fix approved. ${settled(s)}` : decision === "undo" ? "Fix removed. New orders will be sent the old way." : "");

  if (!state) return <main className="loading"><p role="status">{error || "Setting up your demo…"}</p></main>;
  return (
    <main>
      <header>
        <div>
          <h1>Integration Agent</h1>
          <p>Three made-up apps, kept in sync. Break something, then fix it. {state.ai ? `Causes are found by AI (${state.ai}).` : "Practice mode: fixed rules, no AI."}</p>
        </div>
        <button className="quiet" disabled={!!busy} onClick={() => run("starting", "/api/start", {})}>Start over</button>
      </header>

      <Map state={state} />
      <div className="news" id="news" aria-live="polite">{error ? <p className="bad" role="alert">{error}</p> : <p>{busy === "ordering" ? "Sending the order…" : news}</p>}</div>

      <div className="columns">
        <div>
          <section>
            <h2>Try it</h2>
            <div className="tries">
              {BREAKS.map((b) => (
                <button key={b.kind} disabled={!!busy || state.full} onClick={() => order(b.kind)}>
                  <strong>{b.name}</strong><small>{state.changes.includes(b.kind) ? "Changed. Send another order" : b.detail}</small>
                </button>
              ))}
              <button disabled={!!busy || state.full} onClick={() => order("normal")}><strong>Place a normal order</strong><small>Nothing else changes</small></button>
            </div>
            {state.full && <p className="muted">This demo is full. Start over to place more orders.</p>}
          </section>
          <Orders orders={state.orders} />
        </div>

        <aside>
          <section aria-label="Problems">
            <h2 id="attention" tabIndex={-1}>{state.problems.length ? "Needs attention" : "Nothing needs attention"}</h2>
            {!state.problems.length && <p className="muted">When an app refuses an order, the cause and a suggested fix appear here.</p>}
            {state.problems.map((p) => (
              <ProblemCard
                key={p.app + p.message}
                problem={p}
                busy={busy}
                onAsk={() => run("asking", "/api/diagnose", { app: p.app, number: p.orders[0] })}
                onDecide={decide}
                onRestock={() => run("deciding", "/api/restock", {}, (s) => `Restocked. ${settled(s)}`)}
                onRetry={() => run("deciding", "/api/retry", { app: p.app, number: p.orders[0] }, settled)}
              />
            ))}
          </section>
          {state.rules.length > 0 && (
            <section>
              <h2>Fixes in use</h2>
              <ul className="rules">
                {state.rules.map((f) => (
                  <li key={f.id}>
                    <span>{describe(f)}<small>{appName[f.app]}</small></span>
                    <button className="quiet" aria-label={`Undo: ${describe(f)}`} disabled={!!busy} onClick={() => decide(f, "undo")}>Undo</button>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </aside>
      </div>
    </main>
  );
}
