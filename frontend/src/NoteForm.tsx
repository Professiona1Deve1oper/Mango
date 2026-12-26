import { type KeyboardEvent, useState } from "react";
import { type Order, put } from "./api";

/** The user's own words about an order, such as why they placed it.
 * Not a form, as it also sits inside the ticket, where Enter must not send an order. */
export function NoteForm({ order }: { order: Order }) {
  const [draft, setDraft] = useState<string>();
  const [error, setError] = useState<string>();
  const changed = draft !== undefined && draft.trim() !== order.note;

  async function save() {
    try {
      await put(`/api/orders/${order.id}/note`, { note: draft });
      setDraft(undefined);
      setError(undefined);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  function onKeyDown(event: KeyboardEvent) {
    if (event.key !== "Enter") return;
    event.preventDefault();
    if (changed) save();
  }

  return (
    <div className="note-form">
      <input aria-label={`Note on ${order.id}`} placeholder="Add a note, such as why you made this trade" maxLength={500}
        value={draft ?? order.note} onChange={(e) => setDraft(e.target.value)} onKeyDown={onKeyDown} />
      {changed && <button type="button" className="action" onClick={save}>Save note</button>}
      {error && <span role="alert" className="loss">{error}</span>}
    </div>
  );
}
