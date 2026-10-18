// HTML fragments reused by several views. Every function returns a string and escapes what it interpolates.
import { esc } from "./util.js";

export const skeleton = (width) => `<div class="skel"${width ? ` style="width:${width}"` : ""}></div>`;
export const loadingCard = (width) => `<div class="card">${skeleton()}${width ? skeleton(width) : ""}</div>`;

export const banner = (warnings, role = "") =>
  `<div class="banner"${role}>${warnings.map(esc).join("<br>")} <a href="#" data-health>Data health</a></div>`;

export const stat = (value, label) => `<div class="num"><b>${value}</b><span>${label}</span></div>`;

/** A table that stacks into labelled rows on a phone. `columns` null means no header row; `rowsHtml` is pre-built (and pre-escaped). */
export function stackedTable(columns, rowsHtml) {
  const head = columns ? `<thead><tr>${columns.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead>` : "";
  return `<div class="tablewrap"><table class="stack">${head}<tbody>${rowsHtml}</tbody></table></div>`;
}

/** A cell that shows its column label on a phone. `value` must already be escaped. */
export const cell = (label, value, alignRight = false) => `<td${alignRight ? ' class="r"' : ""} data-l="${esc(label)}">${value}</td>`;

/** The queries behind a page, shown under "How this was computed". */
export const queriesHtml = (queries) =>
  queries.map((q) => `<div><b>${esc(q.query_id)}</b> ${esc(q.metric)}, ${q.rows} rows<pre>${esc(q.sql)}</pre></div>`).join("");

export const refusalCard = (headline, rule, nearest) =>
  `<div class="card refuse"><p class="headline">${esc(headline)}</p>${rule ? `<p class="rule">${esc(rule)}</p>` : ""}<p>${esc(nearest)}</p></div>`;
