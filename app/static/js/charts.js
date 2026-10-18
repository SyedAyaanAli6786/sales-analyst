// Charts without a library: CSS bars for rankings, one SVG for the reconciliation waterfall.
import { esc, money } from "./util.js";

function bars(chart) {
  const max = Math.max(...chart.values.map((v) => Math.abs(v || 0)), chart.ref || 0) || 1;
  const rows = chart.labels.map((label, i) => {
    const v = chart.values[i];
    const width = Math.max(0, ((v || 0) / max) * 100);
    const ref = chart.ref ? `<span class="ref" style="left:${(chart.ref / max) * 100}%"></span>` : "";
    return (
      `<div class="bar"><span class="l" title="${esc(label)}">${esc(label)}</span>` +
      `<span class="t"><span class="f" style="display:block;width:${width}%"></span>${ref}</span>` +
      `<span class="v">${esc(money(v, chart.unit))}</span></div>`
    );
  });
  return `<div class="chart-title">${esc(chart.title)}</div><div class="bars" role="img" aria-label="${esc(chart.title)}">${rows.join("")}</div>`;
}

/** Running totals for a waterfall: "total" steps start from zero, "delta" steps float on the running sum. */
function waterfallPoints(steps) {
  let running = 0;
  return steps.map((s) => {
    const start = s.kind === "total" ? 0 : running;
    const end = s.kind === "total" ? s.value : running + s.value;
    running = end;
    return { ...s, start, end };
  });
}

function waterfall(chart) {
  const W = 640, H = 230, pad = 28;
  const n = chart.steps.length;
  const slot = (W - pad * 2) / n;
  const barWidth = slot - 10;
  const points = waterfallPoints(chart.steps);
  const top = Math.max(...points.map((p) => Math.max(p.start, p.end)));
  const bottom = Math.min(0, ...points.map((p) => Math.min(p.start, p.end)));
  const y = (v) => 20 + (1 - (v - bottom) / (top - bottom || 1)) * (H - 70);
  const label = (x, yPos, text, extra = "") =>
    `<text x="${x}" y="${yPos}" text-anchor="middle" font-size="10" fill="currentColor"${extra}>${esc(text)}</text>`;

  let svg =
    `<div class="chart-title">${esc(chart.title)}</div>` +
    `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="${esc(chart.title)}" style="max-width:${W}px">`;
  points.forEach((p, i) => {
    const x = pad + i * slot + 5;
    const yTop = y(Math.max(p.start, p.end));
    const yBottom = y(Math.min(p.start, p.end));
    const fill = p.kind === "total" ? "var(--accent)" : p.value < 0 ? "var(--bad)" : "var(--warn)";
    const words = p.label.split(" ");
    const middle = Math.ceil(words.length / 2);
    svg += `<rect x="${x}" y="${yTop}" width="${barWidth}" height="${Math.max(2, yBottom - yTop)}" rx="3" fill="${fill}"></rect>`;
    svg += `<text x="${x + barWidth / 2}" y="${yTop - 5}" text-anchor="middle" font-size="11" fill="currentColor">${esc(money(p.value, "USD"))}</text>`;
    svg += label(x + barWidth / 2, H - 28, words.slice(0, middle).join(" "), ' opacity=".75"');
    svg += label(x + barWidth / 2, H - 15, words.slice(middle).join(" "), ' opacity=".75"');
  });
  return svg + "</svg>";
}

export function chartHtml(chart) {
  if (chart.type === "waterfall") return waterfall(chart);
  if (!chart.labels || !chart.labels.length) return "";
  return bars(chart);
}
