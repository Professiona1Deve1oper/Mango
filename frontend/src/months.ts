/** The weekdays of a month such as "2026-12", one list per week, with undefined for those
 * that belong to the month before or after. */
export function weeksOf(month: string): (string | undefined)[][] {
  const [year, number] = month.split("-").map(Number) as [number, number];
  const weeks: (string | undefined)[][] = [];
  for (const d = new Date(Date.UTC(year, number - 1, 1)); d.getUTCMonth() === number - 1; d.setUTCDate(d.getUTCDate() + 1)) {
    const weekday = d.getUTCDay() - 1; // Monday is 0
    if (weekday < 0 || weekday > 4) continue;
    if (!weeks.length || weekday === 0) weeks.push(Array.from({ length: 5 }, () => undefined));
    weeks.at(-1)![weekday] = d.toISOString().slice(0, 10);
  }
  return weeks;
}

export interface Tally {
  total: number;
  up: number;
  down: number;
}

export function tally(results: number[]): Tally {
  return {
    total: results.reduce((sum, r) => sum + r, 0),
    up: results.filter((r) => r >= 0.005).length,
    down: results.filter((r) => r <= -0.005).length,
  };
}
