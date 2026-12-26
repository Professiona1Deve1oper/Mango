type Point = [at: number, value: number];

/** The mean of the last `count` points, from the first one that has that many. Points are
 * evenly spaced while Mango runs, and time when it was closed is skipped. */
export function movingAverage(points: Point[], count: number): Point[] {
  const found: Point[] = [];
  let sum = 0;
  points.forEach(([at, value], n) => {
    sum += value;
    if (n >= count) sum -= points[n - count]![1];
    if (n >= count - 1) found.push([at, sum / count]);
  });
  return found;
}
