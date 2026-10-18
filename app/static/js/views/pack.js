// The Monday pack tab: one page per sub-region, sorted by what needs attention.
import { api, post } from "../api.js";
import { banner, cell, loadingCard, queriesHtml, refusalCard, stackedTable, stat } from "../html.js";
import { navigate, wireHealthLinks } from "../router.js";
import { state } from "../state.js";
import { $, esc, percent, toast, usd } from "../util.js";

function summaryCard(P) {
  const e = P.returns_exposure;
  if (!e) return "";
  const rate = stat(`${(e.rate * 100).toFixed(1)}%`, `return rate ${esc(P.period)} (Finance): ${usd(e.returns_usd)} of ${usd(e.gross_usd)}`);
  const attention = stat(P.attention.length, "distributors need attention");
  const snapshot = P.snapshot ? stat(esc(P.snapshot), "receivables snapshot") : "";
  return `<div class="card"><div class="nums">${rate}${attention}${snapshot}</div></div>`;
}

function attentionCard(P) {
  const items = P.attention.map((x) => {
    const pills = x.flags.map((f) => `<span class="pill">${esc(f)}</span>`).join("");
    const reasons = x.reasons.map((r) => `<div class="why">${esc(r)}</div>`).join("");
    return `<li><span class="n"><a href="#" data-brief="${esc(x.distributor_id)}">${esc(x.name)}</a></span> <span class="rule">${esc(x.distributor_id)} · ${esc(x.territory)}</span><div>${pills}</div>${reasons}</li>`;
  });
  const body = P.attention.length ? `<ul class="list">${items.join("")}</ul>` : `<p class="empty">Nothing flagged.</p>`;
  return `<div class="card"><h2>Needs attention</h2>${body}</div>`;
}

function behindTargetCard(P) {
  const rows = P.behind_target
    .map((b) => `<tr>${cell("Territory", esc(b.territory))}${cell(P.period, percent(b.attainment), true)}${cell("Current quarter", percent(b.attainment_q), true)}</tr>`)
    .join("");
  return (
    `<div class="card"><h2>Behind target</h2>${stackedTable(["Territory", P.period, "Current quarter"], rows)}` +
    `<p class="rule">Sales Ops basis, local currency. The incentive pays on this ratio.</p></div>`
  );
}

function packHtml(P) {
  if (P.status === "refusal") return refusalCard(P.headline, "", P.refusal.nearest);
  const warnings = P.freshness.warnings || [];
  return (
    (warnings.length ? banner(warnings, ' role="note"') : "") +
    summaryCard(P) +
    attentionCard(P) +
    behindTargetCard(P) +
    `<details><summary>How this was computed</summary>${queriesHtml(P.queries)}</details>`
  );
}

/** The review control: the regional manager of this sub-region can mark it reviewed; everyone else sees the status. */
function reviewControl(P, reload) {
  const target = $("#rev");
  const mayReview = state.me.role === "Regional Sales Manager" && state.me.scope === state.pack;
  if (!mayReview) {
    target.innerHTML = P.reviewed_by ? `<span class="chip">${esc(P.reviewed_by)}</span>` : `<span class="chip">Not yet reviewed by the regional manager</span>`;
    return;
  }
  target.innerHTML = `<button class="btn small" id="rbtn" type="button">${P.reviewed_by ? "Reviewed" : "Mark as reviewed"}</button>`;
  $("#rbtn").addEventListener("click", async () => {
    await post("/api/pack/review", { user_id: state.user, sub_region: state.pack, reviewed: true });
    toast("Marked as reviewed");
    reload();
  });
}

export async function renderPack() {
  const el = $("#tab-pack");
  const subRegions = await api("/api/subregions?user_id=" + state.user);
  const initial = state.pack || (subRegions[0] && subRegions[0].sub_region);
  el.innerHTML = `<h1>Monday pack</h1><p class="lead">Sorted by what needs attention, one reason per row. Yours to review before you share it.</p>
  <div class="row"><label for="ssel" class="rule">Sub-region</label><select id="ssel">${subRegions.map((s) => `<option>${esc(s.sub_region)}</option>`).join("")}</select><a class="btn ghost small" id="csv" href="#">Export CSV</a><span id="rev"></span></div><div id="pk"></div>`;
  if (initial) $("#ssel").value = initial;

  const load = async () => {
    state.pack = $("#ssel").value;
    const query = `user_id=${state.user}&sub_region=${encodeURIComponent(state.pack)}`;
    $("#csv").href = `/api/pack.csv?${query}`;
    $("#pk").innerHTML = loadingCard("60%");
    const P = await api(`/api/pack?${query}`);
    $("#pk").innerHTML = packHtml(P);
    wireHealthLinks($("#pk"));
    $("#pk").querySelectorAll("[data-brief]").forEach((a) =>
      a.addEventListener("click", (e) => {
        e.preventDefault();
        state.brief = a.dataset.brief;
        navigate("brief");
      }),
    );
    reviewControl(P, load);
  };
  $("#ssel").addEventListener("change", load);
  if (initial) load();
  else $("#pk").innerHTML = `<p class="empty">No sub-region in your scope.</p>`;
}
