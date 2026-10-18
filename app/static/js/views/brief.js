// The Visit brief tab: pick a distributor and language, read the one-page brief, copy the message.
import { api } from "../api.js";
import { banner, cell, loadingCard, queriesHtml, refusalCard, stackedTable, stat } from "../html.js";
import { wireHealthLinks } from "../router.js";
import { state } from "../state.js";
import { $, esc, toast, usd } from "../util.js";

const CREDIT_POLICY_DAYS = 30;
const DEMO_DISTRIBUTOR = "D1100";
const NATIVE_LANGUAGES = ["mr", "hi", "pt"]; // personas whose own language the brief offers by default

const section = (title, body) => `<h3>${esc(title)}</h3>${body}`;
const unavailable = (reason) => `<p class="rule">${esc(reason)}</p>`;
const grouped = (n) => Math.round(n).toLocaleString();

function boughtSection(B) {
  const b = B.bought;
  if (b.unavailable) return unavailable(b.unavailable);
  const change = b.change != null ? stat(`${(b.change * 100).toFixed(0)}%`, "change, self vs self") : "";
  const numbers =
    `<div class="nums">` +
    stat(grouped(b.packs_now), `packs this season to date (${esc(B.season.current[0])} to ${esc(B.season.current[1])})`) +
    stat(grouped(b.packs_prev), "packs same days last year") +
    `${change}</div>`;
  const stopped = B.stopped ? ` <b>No order for ${B.stopped.days_since_order} days; it bought in the same window last year.</b>` : "";
  const lastOrder = B.last_order ? `<p class="rule">Last order ${esc(B.last_order)}.${stopped}</p>` : "";
  return numbers + lastOrder;
}

function overdueSection(o) {
  if (o.unavailable) return unavailable(o.unavailable);
  const buckets = Object.entries(o.buckets)
    .map(([days, v]) => {
      const width = o.total_usd ? (v / o.total_usd) * 100 : 0;
      return `<div class="bar"><span class="l">${days} days</span><span class="t"><span class="f" style="display:block;width:${width}%"></span></span><span class="v">${usd(v)}</span></div>`;
    })
    .join("");
  return (
    `<div class="nums">${stat(usd(o.total_usd), `overdue of ${usd(o.outstanding_usd)} outstanding`)}${stat(usd(o.disputed_usd), "flagged as disputed")}</div>` +
    `<div class="bars">${buckets}</div>`
  );
}

function creditsSection(c) {
  if (c.unavailable) return unavailable(c.unavailable);
  if (!c.n) return `<p class="rule">No pending credits.</p>`;
  const rows = c.items
    .map((i) => {
      const age = `${i.age_days}${i.age_days > CREDIT_POLICY_DAYS ? " (late)" : ""}`;
      return `<tr>${cell("Credit", esc(i.credit_id))}${cell("Scheme", esc(i.scheme))}${cell("Amount", `${esc(i.currency)} ${grouped(i.amount_local)}`, true)}${cell("Age", age, true)}</tr>`;
    })
    .join("");
  return (
    `<p><b>${c.n}</b> pending, <b>${c.over_30}</b> older than ${CREDIT_POLICY_DAYS} days, oldest ${c.oldest_days} days, ${usd(c.value_usd)}.</p>` +
    stackedTable(["Credit", "Scheme", "Amount", "Age (days)"], rows)
  );
}

function dealersSection(B) {
  if (B.dealers_stopped == null) return unavailable(B.dealers_stopped_unavailable || "Not available");
  if (!B.dealers_stopped.length) return `<p class="rule">None.</p>`;
  const items = B.dealers_stopped.map((d) => `<li><span class="n">${esc(d.name)}</span><div class="why">Last scan ${esc(d.last_scan)}</div></li>`);
  return `<ul class="list">${items.join("")}</ul>`;
}

function gapText(g) {
  if (g.unavailable) return esc(g.unavailable);
  if (g.index == null) return "Not enough scan data to read a signal (only enrolled dealers scan; India enrolment is about 27%).";
  const sellIn = (g.sellin_ratio * 100 - 100).toFixed(0);
  const scans = (g.scans_ratio * 100 - 100).toFixed(0);
  if (g.flag) {
    return `Index ${g.index.toFixed(1)}: sell-in is ${sellIn}% on last year while dealer scans are ${scans}%. Stock may be building. This is a screening signal, not a prediction.`;
  }
  return `Index ${g.index.toFixed(1)}: sell-in and dealer scans are moving together. No stock-build signal.`;
}

function briefHtml(B) {
  if (B.status === "refusal") return refusalCard(B.headline, B.refusal.rule, B.refusal.nearest);
  let html = `<div class="card"><h2>${esc(B.name)} <span class="rule">${esc(B.distributor_id)} · ${esc(B.territory)} · ${esc(B.tier)}</span></h2>`;
  html += section("Bought this season vs last year", boughtSection(B));
  html += section(`Overdue${B.overdue.snapshot ? " as of " + B.overdue.snapshot : ""}`, overdueSection(B.overdue));
  html += section(`Pending credits (policy: issue within ${CREDIT_POLICY_DAYS} days)`, creditsSection(B.credits));
  html += section("Dealers that stopped scanning", dealersSection(B));
  html += section("Stock signal", `<p>${gapText(B.gap)}</p>`);
  html += `</div>`;
  const warnings = B.freshness.warnings || [];
  if (warnings.length) html += banner(warnings);
  html += `<div class="card"><h2>Message for your messaging app</h2><div class="msg">${esc(B.message)}</div><p><button class="btn" id="copy" type="button">Copy as message</button></p>${B.review_note ? `<p class="rule">${esc(B.review_note)}</p>` : ""}</div>`;
  html += `<details><summary>How this was computed</summary>${queriesHtml(B.queries)}</details>`;
  return html;
}

export async function renderBrief() {
  const el = $("#tab-brief");
  const distributors = await api("/api/distributors?user_id=" + state.user);
  if (!distributors.length) {
    el.innerHTML = `<h1>Visit brief</h1><p class="empty">Your role has no distributor-level access, so there is no brief to show.</p>`;
    return;
  }
  const known = (id) => distributors.find((d) => d.distributor_id === id);
  const initial = state.brief && known(state.brief) ? state.brief : (known(DEMO_DISTRIBUTOR) || distributors[0]).distributor_id;
  const options = distributors.map((d) => `<option value="${d.distributor_id}">${esc(d.distributor_id)} ${esc(d.name)} (${esc(d.territory)})</option>`).join("");
  const languages = Object.entries(state.me.languages).map(([code, name]) => `<option value="${code}">${esc(name)}</option>`).join("");
  el.innerHTML = `<h1>Visit brief</h1><p class="lead">One page before the visit. Self against self: this distributor compared with its own last year.</p>
  <div class="row"><label for="dsel" class="rule">Distributor</label><select id="dsel">${options}</select>
  <label for="lsel" class="rule">Language</label><select id="lsel">${languages}</select></div><div id="brief"></div>`;
  $("#dsel").value = initial;
  $("#lsel").value = state.lang || (NATIVE_LANGUAGES.includes(state.me.language) ? state.me.language : "en");

  const load = async () => {
    state.brief = $("#dsel").value;
    state.lang = $("#lsel").value;
    $("#brief").innerHTML = loadingCard("60%");
    const B = await api(`/api/brief?user_id=${state.user}&distributor_id=${state.brief}&lang=${state.lang}`);
    $("#brief").innerHTML = briefHtml(B);
    $("#copy")?.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(B.message);
        toast("Copied");
      } catch {
        toast("Copy failed: select the text instead");
      }
    });
    wireHealthLinks($("#brief"));
  };
  $("#dsel").addEventListener("change", load);
  $("#lsel").addEventListener("change", load);
  load();
}
