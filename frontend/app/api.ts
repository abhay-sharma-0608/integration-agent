const API = process.env.NEXT_PUBLIC_API_URL ?? (process.env.NODE_ENV === "production" ? "" : "http://localhost:8020");

export type AppName = "stock" | "accounts";
export type Kind = "normal" | "new_code" | "new_field" | "text_prices" | "lost_reply" | "empty_stock";
type Body = Record<string, string | number>;
export type Job = {
  status: "waiting" | "done" | "failed";
  attempts: number;
  sent: Body | null;
  reply: { ok?: boolean; error?: string; message: string } | null;
  repeated: boolean;
};
export type Order = {
  order: number; placed_on: string; customer: string; code: string; item: string; quantity: number; total: number | string;
  jobs: Record<AppName, Job>;
};
export type Fix = {
  id: number; app: AppName; kind: "map_code" | "rename_field" | "read_prices" | "person"; old: string | null; new: string | null;
  explanation: string; source: "ai" | "rules"; notice: string;
  test: { fixed?: number; warning?: string; next?: string; before?: Body; after?: Body };
};
export type Problem = { app: AppName; error: string; message: string; orders: number[]; fix: Fix | null };
export type State = {
  started: true; ai: string | null; changes: Kind[]; orders: Order[]; problems: Problem[]; rules: Fix[];
  stock: { code: string; name: string; quantity: number }[]; invoices: number; invoiced: number; full: boolean;
};

export const appName = { stock: "Stock app", accounts: "Accounts app" };
export const rupees = (n: number | string) => (typeof n === "number" ? `₹${n.toLocaleString("en-IN")}` : `"${n}"`);
export const describe = (f: Fix) =>
  f.kind === "map_code" ? `Send code ${f.old} as ${f.new}`
    : f.kind === "rename_field" ? `Send ${f.old} as ${f.new}`
      : "Read prices written as text";

export async function call<T>(path: string, body?: object): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API}${path}`, body === undefined ? { credentials: "include" } : {
      method: "POST", credentials: "include", headers: { "content-type": "application/json" }, body: JSON.stringify(body),
    });
  } catch {
    throw new Error("The demo's server isn't answering. Please try again.");
  }
  const data = await res.json().catch(() => null);
  if (!res.ok || !data) throw new Error(typeof data?.detail === "string" ? data.detail : "Something went wrong. Please try again.");
  return data;
}
