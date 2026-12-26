import { useState } from "react";
import type { ExitLevels, Instrument } from "./api";
import { snapToTick, trim } from "./format";

export interface ExitDraft {
  target: string;
  stop: string;
  trailing: boolean;
}

export function useExitDraft(now?: ExitLevels) {
  return useState<ExitDraft>({
    target: trim(now?.take_profit ?? ""), stop: trim(now?.trail_by ?? now?.stop_loss ?? ""), trailing: !!now?.trail_by,
  });
}

/** What to send, or undefined when nothing has been filled in. */
export function exitLevels({ target, stop, trailing }: ExitDraft): ExitLevels | undefined {
  if (!target && !stop) return undefined;
  return {
    ...(target && { take_profit: target }),
    ...(stop && { [trailing ? "trail_by" : "stop_loss"]: stop }),
  };
}

/** A profit target and a stop, either of which may be left empty. */
export function ExitFields({ draft, onChange, instrument: i, autoFocus }: {
  draft: ExitDraft;
  onChange: (next: ExitDraft) => void;
  instrument: Instrument;
  autoFocus?: boolean;
}) {
  const { target, stop, trailing } = draft;
  return (
    <>
      <label>
        <span>Target</span>
        <input type="number" min="0" step="any" value={target} autoFocus={autoFocus}
          onChange={(e) => onChange({ ...draft, target: e.target.value })}
          onBlur={() => onChange({ ...draft, target: snapToTick(target, i.tick) })} />
      </label>
      <label>
        <span>{trailing ? "Stop, this far behind the best price" : "Stop"}</span>
        <input type="number" min="0" step="any" value={stop}
          onChange={(e) => onChange({ ...draft, stop: e.target.value })}
          onBlur={() => onChange({ ...draft, stop: snapToTick(stop, i.tick) })} />
      </label>
      <label className="check">
        <input type="checkbox" checked={trailing}
          onChange={(e) => onChange({ ...draft, stop: "", trailing: e.target.checked })} />
        Trailing stop
      </label>
    </>
  );
}
