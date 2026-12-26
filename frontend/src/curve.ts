/** Where on the yield curve a position's rate risk comes from. */
export const PARTS = ["Up to 1 year", "1 to 3 years", "3 to 7 years", "7 to 15 years", "Over 15 years"] as const;
const ENDS = [1, 3, 7, 15, Infinity];

export interface RateHolding {
  /** Years until it is repaid, or those of the yield a future follows. */
  years: number;
  /** In dollars, gained when its yield falls by 0.01 points. */
  dv01: number;
  label: string;
}

export interface CurvePart {
  part: (typeof PARTS)[number];
  dv01: number;
  labels: string[];
}

/** Every part of the curve, including those without a position. */
export function byCurvePart(held: RateHolding[]): CurvePart[] {
  return PARTS.map((part, n) => {
    const own = held.filter((h) => h.dv01 && h.years <= ENDS[n]! && (n === 0 || h.years > ENDS[n - 1]!));
    return { part, dv01: own.reduce((sum, h) => sum + h.dv01, 0), labels: own.map((h) => h.label) };
  });
}
