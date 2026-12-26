import { useEffect, useRef } from "react";

/** What each key does, for the help panel. None of them sends an order. */
export const SHORTCUTS: [keys: string[], does: string][] = [
  [["/"], "Find an instrument"],
  [["1", "8"], "Open Watchlist, Stocks, Options and so on, in order"],
  [["j", "k"], "Next or previous instrument in the list, except options"],
  [["b", "s"], "Set the ticket to buy or sell"],
  [["q"], "Go to the quantity. Enter then sends the order"],
  [["p", "o"], "Open Positions or Orders"],
  [["Esc"], "Leave a field, to use these keys again"],
  [["?"], "Show this list"],
];

export const isTyping = (target: EventTarget | null) =>
  target instanceof HTMLElement && target.closest("input, select, textarea") !== null;

/** Runs an action when its key is pressed, unless someone is typing or a dialog is open. */
export function useKeys(actions: Record<string, () => void>) {
  const latest = useRef(actions);
  useEffect(() => {
    latest.current = actions;
  });
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      if (isTyping(event.target)) {
        if (event.key === "Escape") (event.target as HTMLElement).blur();
        return;
      }
      if (document.querySelector("dialog[open]") || !Object.hasOwn(latest.current, event.key)) return;
      event.preventDefault(); // or the key would be typed into the field it moves to
      latest.current[event.key]!();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
}
