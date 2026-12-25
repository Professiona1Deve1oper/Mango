import { useEffect, useRef, useState } from "react";
import type { Instrument } from "./api";

const MOST = 8;

/** Finds an instrument by symbol or name. "/" moves here from anywhere on the page. */
export function Search({ listed, onPick }: { listed: Instrument[]; onPick: (i: Instrument) => void }) {
  const [text, setText] = useState("");
  const [at, setAt] = useState(0);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey || isTyping(event.target)) return;
      event.preventDefault();
      input.current?.focus();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const words = text.toLowerCase().split(/\s+/).filter(Boolean);
  const starts = (i: Instrument) => (i.symbol.toLowerCase().startsWith(words[0]!) ? 0 : 1);
  const found = words.length
    ? listed
        .filter((i) => words.every((w) => `${i.symbol} ${i.name}`.toLowerCase().includes(w)))
        .sort((a, b) => starts(a) - starts(b))
        .slice(0, MOST)
    : [];
  const current = Math.min(at, found.length - 1);

  function pick(i: Instrument) {
    setText("");
    input.current?.blur();
    onPick(i);
  }

  return (
    <div className="search">
      <input ref={input} type="search" role="combobox" aria-label="Find an instrument" placeholder="Find instrument  /"
        aria-expanded={found.length > 0} aria-controls="found" autoComplete="off"
        aria-activedescendant={found.length ? `found-${current}` : undefined}
        value={text}
        onChange={(e) => { setText(e.target.value); setAt(0); }}
        onBlur={() => setText("")}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown" || e.key === "ArrowUp") {
            e.preventDefault();
            const step = e.key === "ArrowDown" ? 1 : -1;
            if (found.length) setAt((current + step + found.length) % found.length);
          } else if (e.key === "Enter" && found[current]) {
            e.preventDefault();
            pick(found[current]);
          } else if (e.key === "Escape") {
            e.currentTarget.blur();
          }
        }} />
      {words.length > 0 && (
        <ul id="found" role="listbox" aria-label="Instruments">
          {found.map((i, n) => (
            // Pressing the mouse would otherwise move focus and close the list first.
            <li key={i.symbol} id={`found-${n}`} role="option" aria-selected={n === current}
              onMouseDown={(e) => e.preventDefault()} onClick={() => pick(i)}>
              <strong>{i.symbol}</strong> <span className="muted">{i.name}</span>
            </li>
          ))}
          {!found.length && <li className="muted">Nothing listed matches</li>}
        </ul>
      )}
    </div>
  );
}

export const isTyping = (target: EventTarget | null) =>
  target instanceof HTMLElement && target.closest("input, select, textarea") !== null;
