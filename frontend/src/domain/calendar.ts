// Days are ISO text such as "2026-12-30", so they compare and sort as text. All arithmetic is in UTC.

const EARLIEST = "2000-01-01";   // older dates are mistakes, and counting from them would take very long

const parse = (iso: string) => new Date(`${iso}T00:00:00Z`);
const toIso = (date: Date) => date.toISOString().slice(0, 10);
const calendarDate = (year: number, month: number, day: number) => toIso(new Date(Date.UTC(year, month - 1, day)));
const weekdayOf = (iso: string) => parse(iso).getUTCDay();

export function addDays(iso: string, days: number) {
  const date = parse(iso);
  date.setUTCDate(date.getUTCDate() + days);
  return toIso(date);
}

/** True only for a day that exists, is not in the future and is not absurdly old. */
export function isPastDay(value: unknown, today = newYorkToday()): value is string {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const date = parse(value);
  // 2026-02-31 either fails to parse or becomes 3 March, depending on the browser
  return !Number.isNaN(date.getTime()) && toIso(date) === value && value >= EARLIEST && value <= today;
}

const nthWeekday = (year: number, month: number, weekday: number, nth: number) =>
  calendarDate(year, month, 1 + ((weekday - weekdayOf(calendarDate(year, month, 1)) + 7) % 7) + (nth - 1) * 7);
const observed = (iso: string) => (weekdayOf(iso) === 6 ? addDays(iso, -1) : weekdayOf(iso) === 0 ? addDays(iso, 1) : iso);
function lastMonday(year: number, month: number) {
  const last = calendarDate(year, month + 1, 0);
  return addDays(last, -((weekdayOf(last) + 6) % 7));
}

// Anonymous Gregorian algorithm
function easterSunday(year: number) {
  const a = year % 19, b = Math.floor(year / 100), c = year % 100;
  const d = Math.floor(b / 4), e = b % 4, f = Math.floor((b + 8) / 25), g = Math.floor((b - f + 1) / 3);
  const h = (19 * a + b - d - g + 15) % 30, i = Math.floor(c / 4), k = c % 4;
  const l = (32 + 2 * e + 2 * i - h - k) % 7, m = Math.floor((a + 11 * h + 22 * l) / 451);
  const monthAndDay = h + l - 7 * m + 114;
  return calendarDate(year, Math.floor(monthAndDay / 31), (monthAndDay % 31) + 1);
}

const holidayCache = new Map<number, Set<string>>();
function holidays(year: number) {
  let days = holidayCache.get(year);
  if (!days) {
    const newYear = calendarDate(year, 1, 1);
    days = new Set([
      weekdayOf(newYear) === 6 ? newYear : observed(newYear),   // a Saturday New Year's Day is not moved to the Friday
      nthWeekday(year, 1, 1, 3), nthWeekday(year, 2, 1, 3), addDays(easterSunday(year), -2), lastMonday(year, 5),
      observed(calendarDate(year, 6, 19)), observed(calendarDate(year, 7, 4)), nthWeekday(year, 9, 1, 1),
      nthWeekday(year, 11, 4, 4), observed(calendarDate(year, 12, 25))
    ]);
    holidayCache.set(year, days);
  }
  return days;
}

export const isSession = (iso: string) => weekdayOf(iso) % 6 !== 0 && !holidays(Number(iso.slice(0, 4))).has(iso);

/** Today in New York, where gold futures trade. */
export const newYorkToday = () => new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York" }).format(new Date());

export function previousSession(iso: string) {
  let day = addDays(iso, -1);
  while (!isSession(day)) day = addDays(day, -1);
  return day;
}

/** Trading sessions after `from`, up to and including `to`. */
export function sessionsBetween(from: string, to: string) {
  let count = 0;
  for (let day = addDays(from, 1); day <= to; day = addDays(day, 1)) if (isSession(day)) count += 1;
  return count;
}

export function addSessions(iso: string, sessions: number) {
  let day = iso;
  for (let left = sessions; left > 0; ) {
    day = addDays(day, 1);
    if (isSession(day)) left -= 1;
  }
  return day;
}
