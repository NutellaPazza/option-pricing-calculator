/** How numbers are written, the same way on every page. */

export function fixed(value: number, decimals: number): string {
  // Adding zero turns -0 into 0 after rounding.
  const rounded = Number(value.toFixed(decimals)) + 0;
  return rounded.toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
}

export function signed(value: number, decimals: number): string {
  const text = fixed(value, decimals);
  return text.startsWith("-") || Number(value.toFixed(decimals)) === 0 ? text : `+${text}`;
}

/** Two decimals for ordinary prices, more digits for very small ones. */
export function money(value: number): string {
  const size = Math.abs(value);
  if (size > 0 && size < 0.0001) return value > 0 ? "< 0.0001" : "> -0.0001";
  return fixed(value, size > 0 && size < 1 ? 4 : 2);
}

export const precise = (value: number) => fixed(value, 4);
export const percent = (value: number, decimals = 1) => `${fixed(100 * value, decimals)}%`;

export function days(count: number): string {
  const whole = Math.round(count);
  return `${whole.toLocaleString("en-US")} ${whole === 1 ? "day" : "days"}`;
}

const NEW_YORK = "America/New_York";

export function moment(iso: string): string {
  const when = new Date(iso);
  const day = when.toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: NEW_YORK });
  const hour = when.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: NEW_YORK });
  return `${day} at ${hour} New York time`;
}

/** A calendar day such as 2027-01-15, which belongs to no time zone. */
export const calendar = (iso: string) =>
  new Date(`${iso}T00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
