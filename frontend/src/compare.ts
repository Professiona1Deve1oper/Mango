type Point = [at: number, value: number];

export interface Pair {
  at: number;
  /** Percent moved since the first shared point. */
  a: number;
  b: number;
}

/** Both prices at the times they share, give or take `within`, as moves since the first. */
export function pair(a: Point[], b: Point[], within: number): Pair[] {
  const shared: [at: number, a: number, b: number][] = [];
  let n = 0;
  for (const [at, value] of a) {
    while (n + 1 < b.length && Math.abs(b[n + 1]![0] - at) <= Math.abs(b[n]![0] - at)) n++;
    if (b[n] && Math.abs(b[n]![0] - at) <= within) shared.push([at, value, b[n]![1]]);
  }
  const first = shared[0];
  return shared.map(([at, x, y]) => ({ at, a: (x / first![1] - 1) * 100, b: (y / first![2] - 1) * 100 }));
}

const STEPS = 60;
const FEWEST = 20;

/** How alike the moves were, from -1 to 1, or undefined if there are too few to tell.
 * Moves are taken over about a sixtieth of the time, as the smallest ones are mostly noise. */
export function correlation(pairs: Pair[]): number | undefined {
  const every = Math.max(Math.floor(pairs.length / STEPS), 1);
  const picked = pairs.filter((_, n) => n % every === 0);
  const moves = picked.slice(1).map((p, n) => [p.a - picked[n]!.a, p.b - picked[n]!.b] as const);
  if (moves.length < FEWEST) return undefined;
  const mean = (of: 0 | 1) => moves.reduce((sum, m) => sum + m[of], 0) / moves.length;
  const [ma, mb] = [mean(0), mean(1)];
  let [ab, aa, bb] = [0, 0, 0];
  for (const [x, y] of moves) {
    ab += (x - ma) * (y - mb);
    aa += (x - ma) ** 2;
    bb += (y - mb) ** 2;
  }
  return aa > 0 && bb > 0 ? ab / Math.sqrt(aa * bb) : undefined;
}
