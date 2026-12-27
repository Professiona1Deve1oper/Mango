let ahead = 0;

/** Keep to the server's clock, which can differ from this computer's, as in study mode. */
export function setNow(iso: string) {
  ahead = Date.parse(iso) - Date.now();
}

/** What time it is, in milliseconds. */
export const now = () => Date.now() + ahead;
