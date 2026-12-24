import { rupees, type AppName, type State } from "./api";

/** The three apps and the lines between them. A line turns red and breaks when an app refuses orders. */
export default function Map({ state }: { state: State }) {
  const refused = (app: AppName) => state.problems.filter((p) => p.app === app).reduce((n, p) => n + p.orders.length, 0);
  const line = (app: AppName) => (refused(app) ? "broken" : "working");
  const status = (app: AppName) => (refused(app)
    ? <p className="bad">{refused(app)} order{refused(app) > 1 ? "s" : ""} refused</p>
    : <p className="good">Up to date</p>);
  return (
    <section className="map" aria-label="Connected apps">
      <div className="box shop">
        <h2>Shop</h2>
        <p>{state.orders.length} orders</p>
        <small>{state.rules.length ? `${state.rules.length} fix${state.rules.length > 1 ? "es" : ""} in use` : "No fixes in use"}</small>
      </div>
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
        <path className={line("stock")} d="M0 50 C55 50 45 25 100 25" />
        <path className={line("accounts")} d="M0 50 C55 50 45 75 100 75" />
      </svg>
      <div className="box">
        <h2>Stock app</h2>
        {status("stock")}
        <ul>{state.stock.map((i) => <li key={i.code}><span>{i.name}</span> <b>{i.quantity}</b></li>)}</ul>
      </div>
      <div className="box">
        <h2>Accounts app</h2>
        {status("accounts")}
        <ul>
          <li><span>Invoices</span> <b>{state.invoices}</b></li>
          <li><span>Total</span> <b>{rupees(state.invoiced)}</b></li>
        </ul>
      </div>
    </section>
  );
}
