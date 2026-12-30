/** Round tick values between low and high, about `target` of them. */
export function niceTicks(low: number, high: number, target: number) {
  const raw = (high - low) / target;
  if (!(raw > 0) || !Number.isFinite(raw)) return [];
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = ([1, 2, 2.5, 5, 10].find(factor => factor * power >= raw) ?? 10) * power;
  const ticks: number[] = [];
  // counted in whole steps, so that rounding errors do not add up
  for (let index = Math.ceil(low / step); index * step <= high + step / 1000; index += 1) ticks.push(index === 0 ? 0 : index * step);   // never -0, which would be written as −0
  return ticks;
}
