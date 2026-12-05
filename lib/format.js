// Display formatting. Pure functions; never emit a bare em-dash placeholder.
// esc() normalizes scan-sourced em dashes to plain hyphens, like the
// previous Python builder did — rendered pages must contain zero "—".

export function esc(s) {
  return String(s == null ? "" : s)
    .replace(/—/g, "-")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

export function fmtInt0(v) {
  return Number(v).toLocaleString("en-US", { maximumFractionDigits: 0 });
}

/** $1,958 / $104,666 / $0.24 / $2.09 — 2 decimals only under $10. */
export function fmtUsd(v) {
  if (v === null || v === undefined) throw new Error("fmtUsd got null — missing value must be fixed, not dashed");
  if (Math.abs(v) < 10) return `$${Number(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  return `$${fmtInt0(v)}`;
}

/** Adaptive precision: $1.00 / $0.0375 / $0.0000265 / $0.0000000198. */
export function fmtPrice(v) {
  if (v === null || v === undefined) throw new Error("fmtPrice got null — missing value must be fixed, not dashed");
  if (v >= 1) return `$${Number(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  if (v >= 0.01) return `$${v.toFixed(4)}`;
  let s = Number(v.toPrecision(3)).toString();
  if (s.includes("e")) {
    s = v.toFixed(10).replace(/0+$/, "");
    if (s.endsWith(".")) s = s.slice(0, -1);
  }
  return `$${s}`;
}

/** +0.9% / -1.9% / +0.0%. null => plain words "no trades 24h", never a dash. */
export function fmtPctHtml(v) {
  if (v === null || v === undefined) return '<span class="muted">no trades 24h</span>';
  const sign = v >= 0 ? "+" : "";
  const cls = v > 0 ? "up" : v < 0 ? "down" : "flat";
  return `<span class="${cls}">${sign}${v.toFixed(1)}%</span>`;
}

export function fmtInt(v) {
  return fmtInt0(v);
}

/** Compact large numbers for the stats strip: $191.6K / $2.33M. */
export function fmtCompactUsd(v) {
  if (v === null || v === undefined) return "$0";
  if (Math.abs(v) >= 1_000_000) return `$${(v / 1_000_000).toFixed(2)}M`;
  if (Math.abs(v) >= 1_000) return `$${(v / 1_000).toFixed(1)}K`;
  return fmtUsd(v);
}
