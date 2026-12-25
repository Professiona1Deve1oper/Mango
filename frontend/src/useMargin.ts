import { useEffect, useState } from "react";
import { post, type Side } from "./api";

interface Trade {
  symbol: string;
  side: Side;
  quantity: string;
}

/** How much more margin these trades would tie up together, once the server has said.
 * Asks again when they change, or when `after` does. */
export function useMargin(trades: Trade[], after: unknown): number | undefined {
  const asked = JSON.stringify(trades);
  const [answer, setAnswer] = useState<{ asked: string; margin: number }>();

  useEffect(() => {
    if (asked === "[]") return;
    let current = true;
    const timer = setTimeout(() => {
      post<string>("/api/margin-change", JSON.parse(asked))
        .then((margin) => current && setAnswer({ asked, margin: Number(margin) }))
        .catch(() => current && setAnswer(undefined));
    }, 150);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [asked, after]);

  return answer?.asked === asked ? answer.margin : undefined;
}
