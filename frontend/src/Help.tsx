import { useRef } from "react";
import { createPortal } from "react-dom";
import { SHORTCUTS, useKeys } from "./keys";

/** A button, and "?", that list the keyboard shortcuts. */
export function Help() {
  const dialog = useRef<HTMLDialogElement>(null);
  const open = () => dialog.current?.showModal();
  useKeys({ "?": open });
  return (
    <>
      <button className="action help" onClick={open} title="Keyboard shortcuts" aria-label="Keyboard shortcuts">?</button>
      {createPortal(<dialog ref={dialog} aria-labelledby="shortcuts">
        <h2 id="shortcuts">Keyboard shortcuts</h2>
        <dl>
          {SHORTCUTS.map(([keys, does]) => (
            <div key={does}>
              <dt>{keys.map((k, n) => <span key={k}>{n > 0 && (k === "8" ? " to " : " ")}<kbd>{k}</kbd></span>)}</dt>
              <dd>{does}</dd>
            </div>
          ))}
        </dl>
        <form method="dialog"><button className="action">Close</button></form>
      </dialog>, document.body)}
    </>
  );
}
