export const DASH = "—";

export function num(v: number | null | undefined, digits = 2): string {
  return v === null || v === undefined || Number.isNaN(v) ? DASH : v.toFixed(digits);
}
export function int(v: number | null | undefined): string {
  return v === null || v === undefined ? DASH : v.toLocaleString();
}
export function pct(v: number | null | undefined, digits = 1): string {
  return v === null || v === undefined || Number.isNaN(v) ? DASH : `${(v * 100).toFixed(digits)}%`;
}
export function when(iso: string | null | undefined): string {
  return iso ? new Date(iso).toLocaleString() : DASH;
}

/** Landis & Koch (1977) verbal bands for kappa. A convention, not a test. */
export function kappaBand(k: number | null | undefined): string {
  if (k === null || k === undefined) return DASH;
  if (k < 0) return "poor";
  if (k <= 0.2) return "slight";
  if (k <= 0.4) return "fair";
  if (k <= 0.6) return "moderate";
  if (k <= 0.8) return "substantial";
  return "almost perfect";
}
