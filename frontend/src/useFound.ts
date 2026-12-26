import { useEffect, useState } from "react";
import { get } from "./api";

/** What matches the words in the full history of orders or fills, newest first.
 * Undefined with nothing to look for, or until the first answer. */
export function useFound<T>(what: "orders" | "fills", words: string, latest: string | undefined): T[] | undefined {
  const [found, setFound] = useState<T[]>();
  const wanted = words.trim();
  useEffect(() => {
    if (!wanted) return setFound(undefined);
    let stale = false;
    const later = setTimeout(() => {
      get<T[]>(`/api/find/${what}?words=${encodeURIComponent(wanted)}`)
        .then((rows) => !stale && setFound(rows))
        .catch(() => {});
    }, 150); // not on every key
    return () => {
      stale = true;
      clearTimeout(later);
    };
  }, [what, wanted, latest]);
  return found;
}
