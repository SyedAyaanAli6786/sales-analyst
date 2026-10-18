// The Data health tab: what the load log says, per table and region, and the recent failures.
import { api } from "../api.js";
import { cell, loadingCard, stackedTable } from "../html.js";
import { $, esc, percent } from "../util.js";

function freshnessRows(rows) {
  return rows
    .map((r) => {
      const stale = r.stale ? ' <span class="chip chip-warn">stale</span>' : "";
      return `<tr>${cell("Table", esc(r.table))}${cell("Region", esc(r.region))}${cell("Last good data", esc(r.last_ok_date || "none"))}${cell("Last status", esc(r.last_status))}${cell("Failed or skipped (30d)", percent(r.bad_share) + stale, true)}</tr>`;
    })
    .join("");
}

const failureRows = (rows) =>
  rows.map((r) => `<tr>${cell("Started", esc(r.started))}${cell("Table", esc(r.table))}${cell("Region", esc(r.region))}${cell("Status", esc(r.status))}</tr>`).join("");

export async function renderHealth() {
  const el = $("#tab-health");
  el.innerHTML = `<h1>Data health</h1>${loadingCard()}`;
  const H = await api("/api/health");
  el.innerHTML = `<h1>Data health</h1><p class="lead">Read from the load log before every answer.</p>
  <div class="banner">${esc(H.banner)} ${H.brazil_failed_or_skipped_share_since_11_aug_pct}% of Brazil loads failed or were skipped since 11 Aug; ${H.non_brazil_failed_loads} failed elsewhere.</div>
  <div class="card"><h2>Freshness by table and region</h2>${stackedTable(["Table", "Region", "Last good data", "Last status", "Failed or skipped (30d)"], freshnessRows(H.freshness))}
  <p class="rule">Receivables load monthly: the latest snapshot is 31 Aug 2026 for every region. The load log shows the last successful Brazil receivables load reached 31 Jul 2026, so the Brazil August snapshot has an open provenance question.</p></div>
  <div class="card"><h2>Recent failed or skipped loads</h2>${stackedTable(["Started", "Table", "Region", "Status"], failureRows(H.recent_failures))}</div>`;
}
