import { newYorkToday, previousSession, sessionsBetween } from "./calendar.ts";
import type { Dataset, Forecast } from "./dataset.ts";
import { cents, count, dollars, percent, short, whole } from "./format.ts";
import { errorLosesToNaive, errorTooHigh, resultOf, type Check } from "./monitoring.ts";
import { COMMODITY, DRIFT_LIMIT, ERROR_LIMIT, MINIMUM_FOR_INTERVAL, RETRAIN_WAIT, ROLLING_WINDOW } from "./settings.ts";
import type { Advantage, Direction, Misses } from "./statistics.ts";

/* Forecasts */

const describeMiss = (miss: number) => (miss === 0 ? "exactly right" : `${dollars(miss)} ${miss > 0 ? "too high" : "too low"}`);

export function openStatus(forecast: Pick<Forecast, "due">, today = newYorkToday()) {
  if (forecast.due < previousSession(today)) return "Result overdue";
  if (forecast.due < today) return "Result due soon";
  if (forecast.due === today) return "Due today";
  return `Due in ${count(sessionsBetween(today, forecast.due), "session")}`;
}

export function verdict(forecast: Forecast, averageMiss: number | null, name: string = COMMODITY.name) {
  const { lgbm, naive } = forecast.misses;
  if (forecast.actual !== null && lgbm !== null && naive !== null) {
    const result = `${name} closed at ${dollars(forecast.actual)}. LightGBM was ${describeMiss(lgbm)}.`;
    if (forecast.closer === "tie") return `${result} Assuming no change was off by the same amount.`;
    return `${result} Assuming no change was ${forecast.closer === "naive" ? "closer" : "further away"}, at ${describeMiss(naive)}.`;
  }
  const move = cents(forecast.lgbm - forecast.naive);
  const share = Math.abs((move / forecast.naive) * 100).toFixed(1);
  const expects = move === 0
    ? "LightGBM expects no change."
    : `LightGBM expects ${name.toLowerCase()} to ${move > 0 ? "rise" : "fall"} by ${dollars(move)}, or ${share}%.`;
  if (averageMiss === null) return expects;
  return `${expects} Its average miss is ${dollars(averageMiss)}, so this move is ${Math.abs(move) < averageMiss ? "smaller" : "larger"} than its usual error.`;
}

export function origin(forecast: Forecast, shortDate: (iso: string) => string, today = newYorkToday()) {
  return `${forecast.isLive ? "Made live" : "Backtest, filled in later as if made"} on ${shortDate(forecast.madeOn)}, from a close of ${dollars(forecast.naive)}. ${forecast.settled ? "Settled" : openStatus(forecast, today)}.`;
}

export function ledgerSummary(data: Dataset) {
  if (!data.settled.length) return "No forecast has a result yet.";
  const wins = data.settled.filter(forecast => forecast.closer === "lgbm").length;
  return `LightGBM was closer than no change in ${wins} of ${data.settled.length} settled forecasts. ${data.backtests} of those are backtests.`;
}

/* Track record */

export function trackHeading(lead: Advantage | null) {
  if (!lead) return "No forecast has a result yet";
  if (!lead.interval) return `Too early to tell, with only ${count(lead.count, "result")}`;
  if (cents(lead.average) === 0) return "LightGBM and no change are level";
  const side = lead.average > 0 ? "ahead" : "behind";
  if (lead.interval.low <= 0 && lead.interval.high >= 0) return `LightGBM is ${side}, but it could be luck`;
  return lead.average > 0 ? "LightGBM is ahead of no change" : "LightGBM is behind no change";
}

export function trackVerdict(misses: Misses, lead: Advantage) {
  const result = `LightGBM missed by ${dollars(misses.lgbm)} on average and no change by ${dollars(misses.naive)}, over ${count(misses.count, "settled forecast")}.`;
  if (!lead.interval) return `${result} That is too few to judge: it takes at least ${MINIMUM_FOR_INTERVAL} results to say more.`;
  const includesZero = lead.interval.low <= 0 && lead.interval.high >= 0;
  return `${result} ${includesZero ? "The true advantage could still be zero." : "A gap this steady is unlikely to be luck."}`;
}

export function directionSentence({ count: moved, right, constant }: Direction) {
  if (!constant) return "No settled forecast with a price move yet.";
  const gap = right - constant.right;
  const comparison = gap === 0 ? "exactly as many as" : `${Math.abs(gap)} ${gap > 0 ? "more" : "fewer"} than`;
  return `LightGBM called up or down correctly in ${right} of ${moved} forecasts, ${comparison} always saying "${constant.call}" would have.`;
}

/* Monitoring */

export function monitoringHeading(check: Check) {
  if (check.errorAlarm === null && check.lgbm === null && check.drift === null) return "Nothing was measured on this day";
  const result = resultOf(check);
  const noError = check.lgbm === null;
  if (result === "both") return "Error and drift both raised an alarm";
  if (result === "error") return check.drift === null ? "Error raised an alarm" : "Drift is fine, error is not";
  if (result === "drift") return noError ? "Drift raised an alarm" : "Error is fine, drift is not";
  if (noError) return "Drift is fine, no error to check yet";
  return check.drift === null ? "Error is fine, drift was not checked" : "Error and drift are both fine";
}

export function errorSentence(check: Check) {
  if (check.lgbm === null) return "Nothing scored yet, so there is no error to check.";
  const error = `LightGBM was off by ${percent(check.lgbm)} on average over the last ${ROLLING_WINDOW} results`;
  const high = errorTooHigh(check), loses = errorLosesToNaive(check);
  if (high && loses) return `${error}. That is above the ${ERROR_LIMIT}% limit and worse than no change.`;
  if (high) return `${error}. That is above the ${ERROR_LIMIT}% limit.`;
  if (loses) return `${error}. That is under the ${ERROR_LIMIT}% limit but worse than no change, which also counts as an alarm.`;
  return `${error}. That is within the ${ERROR_LIMIT}% limit${check.naive === null ? "" : " and no worse than no change"}.`;
}

export function driftSentence(check: Check) {
  if (check.drift === null) return "The drift check has no result for this day.";
  const share = `${whole(check.drift)}% of the checked inputs look different from the year before`;
  return check.driftAlarm ? `${share}. An alarm starts at ${DRIFT_LIMIT}%.` : `${share}, below the ${DRIFT_LIMIT}% limit.`;
}

export function retrainSentence(lastRetrain: string | null, sessionsSince: number, fullDate: (iso: string) => string, earlier: string | null = null) {
  if (lastRetrain === null && earlier !== null) return `The last retrain used data up to ${fullDate(earlier)}. The next alarm can start another straight away.`;
  if (lastRetrain === null) return "No retrain has been recorded yet, so the next alarm can start one straight away.";
  const since = `The last retrain used data up to ${fullDate(lastRetrain)}.`;
  if (sessionsSince >= RETRAIN_WAIT) return `${since} The ${RETRAIN_WAIT}-day wait is over, so the next alarm can start another.`;
  return `${since} ${sessionsSince} of the ${RETRAIN_WAIT} waiting days have passed, so an alarm cannot start another yet.`;
}

export function rangeSentence({ scored, inside }: { scored: number; inside: number }, level: number) {
  if (!scored) return "No price range has a result yet. The first one arrives five sessions after it was made.";
  return `The real price landed inside the range in ${inside} of ${scored} cases, or ${short((inside / scored) * 100)}%. The aim is ${level}%.`;
}
