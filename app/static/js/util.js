// Small helpers shared by every view.

export const $ = (selector, root = document) => root.querySelector(selector);

const HTML_ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
/** Escape text for use inside HTML. Every value that comes from the API goes through this. */
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => HTML_ESCAPES[c]);

/** localStorage that never throws (private windows, blocked storage). Only used for per-viewer conveniences. */
export const store = {
  get(key) {
    try {
      return localStorage.getItem(key);
    } catch {
      return null;
    }
  },
  set(key, value) {
    try {
      localStorage.setItem(key, value);
    } catch {
      /* storage unavailable: the page works without it */
    }
  },
};

export function toast(text) {
  const el = document.createElement("div");
  el.className = "toast";
  el.setAttribute("role", "status");
  el.textContent = text;
  document.body.appendChild(el);
  setTimeout(() => el.remove(), 2200);
}

/** Display a value in the unit the server gave it: "%", "x", "packs", or USD by default. */
export function money(v, unit) {
  if (v == null) return "n/a";
  if (unit === "%") return (v * 100).toFixed(1) + "%";
  if (unit === "x") return v.toFixed(1) + "x";
  if (unit === "packs") return Math.round(v).toLocaleString();
  const abs = Math.abs(v);
  const sign = v < 0 ? "-" : "";
  const prefix = unit === "USD" ? "$" : "";
  if (abs >= 1e9) return sign + prefix + (abs / 1e9).toFixed(2) + "B";
  if (abs >= 1e6) return sign + prefix + (abs / 1e6).toFixed(1) + "M";
  if (abs >= 1e3) return sign + prefix + Math.round(abs / 1e3) + "K";
  return sign + prefix + Math.round(abs);
}

export const usd = (v) => money(v, "USD");
export const percent = (v, digits = 0) => (v == null ? "n/a" : (v * 100).toFixed(digits) + "%");
