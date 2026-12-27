import { useEffect, useRef, useState } from "react";
import { MEASURES } from "./Alerts";
import type { Instrument, Order, Snapshot } from "./api";
import { showOnDesktop } from "./desktop";
import { money, price, quantity, sideLabel } from "./format";
import { now } from "./now";

const SHOWN_FOR = 8000;
const MOST = 4;
const SEEN = "mango.seen";
const OPEN: Order["status"][] = ["PENDING_NEW", "WORKING", "PARTIALLY_FILLED", "PENDING_CANCEL"];

interface Notice {
  id: number;
  text: string;
}

/** What happened on its own between two snapshots. Results of a click are shown by the click. */
function news(before: Snapshot, after: Snapshot, instruments: Map<string, Instrument>): string[] {
  const found: string[] = [];

  const orders = new Map(before.orders.map((o) => [o.id, o]));
  for (const o of after.orders) {
    const was = orders.get(o.id);
    const i = instruments.get(o.symbol);
    if (o.algo_id || !i || !was || !OPEN.includes(was.status)) continue;
    if (o.status === "FILLED") {
      found.push(
        `${sideLabel(o.side, i)} ${quantity(o.quantity)} ${o.symbol} filled at ${price(o.average_price!, i)}`,
      );
    } else if (o.status === "REJECTED") {
      found.push(`${o.id} ${o.symbol} was rejected: ${o.reason}`);
    } else if (o.status === "CANCELED" && was.status !== "PENDING_CANCEL" && ["GTC", "DAY"].includes(o.time_in_force)) {
      found.push(`${o.id} ${o.symbol} was cancelled: ${o.reason}`);
    }
  }

  const algos = new Map(before.algos.map((a) => [a.algo.id, a.algo.status]));
  for (const { algo } of after.algos) {
    if (algos.get(algo.id) !== "RUNNING" || algo.status === "RUNNING" || algo.status === "CANCELED") continue;
    const what = ["EXIT", "CLOSE"].includes(algo.request.strategy) ? `Exit on ${algo.request.symbol}` : `${algo.id} ${algo.request.symbol}`;
    found.push(algo.reason ? `${what}: ${algo.reason}` : `${what} has completed`);
  }

  const waiting = new Set(before.alerts.filter((a) => !a.reached_at).map((a) => a.id));
  for (const a of after.alerts) {
    const i = instruments.get(a.symbol);
    if (!a.reached_at || !waiting.has(a.id)) continue;
    const verb = a.rising ? "rose" : "fell";
    if (a.measure) found.push(`${MEASURES[a.measure]} ${verb} to ${money(a.price, 2)}`);
    else if (i) found.push(`${a.symbol} ${verb} to ${price(a.price, i)}`);
  }

  const latest = before.settlements[0]?.ts ?? "";
  for (const s of after.settlements) {
    // The fee comes every day, and is no news.
    if (s.ts > latest && s.kind !== "SHORT_FEE") found.push(`${s.symbol}: ${s.text}`);
  }
  return found;
}

const asOf = (snapshot: Snapshot, seen: string): Snapshot => ({
  ...snapshot,
  alerts: snapshot.alerts.map((a) =>
    a.reached_at && Date.parse(a.reached_at) > Date.parse(seen) ? { ...a, reached_at: null } : a,
  ),
  settlements: snapshot.settlements.filter((s) => Date.parse(s.ts) <= Date.parse(seen)),
});

export function Notices({ snapshot, instruments }: { snapshot: Snapshot; instruments: Map<string, Instrument> }) {
  const [notices, setNotices] = useState<Notice[]>([]);
  // Start from when this browser was last open, to catch up on alerts and events.
  const previous = useRef<Snapshot>(undefined);
  previous.current ??= asOf(snapshot, localStorage.getItem(SEEN) ?? new Date(now()).toISOString());
  const nextId = useRef(1);

  useEffect(() => {
    const before = previous.current!;
    localStorage.setItem(SEEN, new Date(now()).toISOString());
    previous.current = snapshot;
    if (before === snapshot) return;
    const added = news(before, snapshot, instruments).map((text) => ({ id: nextId.current++, text }));
    if (!added.length) return;
    showOnDesktop(added.map((n) => n.text));
    setNotices((old) => [...old, ...added].slice(-MOST));
    const ids = new Set(added.map((n) => n.id));
    setTimeout(() => setNotices((old) => old.filter((n) => !ids.has(n.id))), SHOWN_FOR);
  }, [snapshot, instruments]);

  return (
    <div className="notices" role="status">
      {notices.map((n) => (
        <div key={n.id}>
          {n.text}
          <button aria-label="Dismiss" onClick={() => setNotices((old) => old.filter((o) => o.id !== n.id))}>✕</button>
        </div>
      ))}
    </div>
  );
}
