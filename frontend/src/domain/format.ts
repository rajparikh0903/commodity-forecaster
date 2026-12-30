const PRICE = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const WHOLE = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const SHORT = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 });
const ONE_DECIMAL = new Intl.NumberFormat("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 });

export const cents = (value: number) => Math.round(value * 100) / 100;
const sign = (value: number) => (value > 0 ? "+" : value < 0 ? "\u2212" : "");

export const price = (value: number) => PRICE.format(value);
export const whole = (value: number) => WHOLE.format(value).replace("-", "\u2212");
export const short = (value: number) => SHORT.format(value).replace("-", "\u2212");
export const dollars = (value: number) => `$${PRICE.format(Math.abs(value))}`;
export const signed = (value: number) => `${sign(cents(value))}${PRICE.format(Math.abs(value))}`;
export const signedDollars = (value: number) => `${sign(cents(value))}${dollars(value)}`;
export const percent = (value: number) => `${PRICE.format(value)}%`;
export const signedPercent = (value: number) => `${sign(value)}${ONE_DECIMAL.format(Math.abs(value))}%`;
export const count = (value: number, one: string, many = `${one}s`) => `${WHOLE.format(value)} ${value === 1 ? one : many}`;

function dateFormat(options: Intl.DateTimeFormatOptions) {
  const format = new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", ...options });
  return (iso: string) => format.format(new Date(`${iso}T00:00:00Z`)).replace(",", "");
}
export const longDate = dateFormat({ weekday: "long", day: "numeric", month: "long", year: "numeric" });
export const rowDate = dateFormat({ weekday: "short", day: "numeric", month: "short" });
export const shortDate = dateFormat({ day: "numeric", month: "short" });
export const fullDate = dateFormat({ day: "numeric", month: "long", year: "numeric" });
export const monthName = dateFormat({ month: "long", year: "numeric" });
