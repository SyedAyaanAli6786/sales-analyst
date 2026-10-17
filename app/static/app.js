"use strict";
const $ = (s, r = document) => r.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const state = { user: null, me: null, personas: [], tab: "ask", lang: "en" };
const store = { get: (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch (e) {} } };

async function api(path, opts) {
  const r = await fetch(path, opts);
  if (!r.ok && r.status !== 403) throw new Error("Request failed (" + r.status + ")");
  return r.json();
}
const post = (p, b) => api(p, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) });
function toast(t) { const d = document.createElement("div"); d.className = "toast"; d.setAttribute("role", "status"); d.textContent = t; document.body.appendChild(d); setTimeout(() => d.remove(), 2200); }

const money = (v, unit) => {
  if (v == null) return "n/a";
  const a = Math.abs(v), s = v < 0 ? "-" : "";
  if (unit === "%") return (v * 100).toFixed(1) + "%";
  if (unit === "x") return v.toFixed(1) + "x";
  if (unit === "packs") return Math.round(v).toLocaleString();
  const p = unit === "USD" ? "$" : "";
  if (a >= 1e9) return s + p + (a / 1e9).toFixed(2) + "B";
  if (a >= 1e6) return s + p + (a / 1e6).toFixed(1) + "M";
  if (a >= 1e3) return s + p + Math.round(a / 1e3) + "K";
  return s + p + Math.round(a);
};

/* ---------- shell ---------- */
async function init() {
  state.personas = await api("/api/personas");
  const sel = $("#persona");
  sel.innerHTML = state.personas.map((p) => `<option value="${p.user_id}">${esc(p.label)}</option>`).join("");
  const q = new URLSearchParams(location.search).get("as");
  state.user = q || store.get("user") || "U042";
  if (!state.personas.find((p) => p.user_id === state.user)) state.user = "U042";
  sel.value = state.user;
  sel.addEventListener("change", () => { state.user = sel.value; store.set("user", state.user); loadMe(); });
  document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => show(b.dataset.tab)));
  $("#theme").addEventListener("click", () => {
    const cur = document.documentElement.getAttribute("data-theme");
    const dark = cur ? cur === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
    const n = dark ? "light" : "dark"; document.documentElement.setAttribute("data-theme", n); store.set("theme", n);
  });
  const th = store.get("theme"); if (th) document.documentElement.setAttribute("data-theme", th);
  const t = new URLSearchParams(location.search).get("tab");
  await loadMe(t || "ask");
}

async function loadMe(tab) {
  state.me = await api("/api/me?user_id=" + state.user);
  $("#scope").textContent = "Scope: " + state.me.scope;
  const nav = document.querySelectorAll(".tabs button");
  nav.forEach((b) => { if (b.dataset.tab === "pack") b.hidden = !state.me.can_pack; if (b.dataset.tab === "brief") b.hidden = !state.me.can_brief; });
  let t = tab || state.tab;
  if ((t === "pack" && !state.me.can_pack) || (t === "brief" && !state.me.can_brief)) t = "ask";
  show(t, true);
}

function show(tab, force) {
  state.tab = tab;
  document.querySelectorAll(".tabs button").forEach((b) => b.setAttribute("aria-current", b.dataset.tab === tab ? "page" : "false"));
  document.querySelectorAll(".screen").forEach((s) => (s.hidden = s.id !== "tab-" + tab));
  ({ ask: renderAsk, brief: renderBrief, pack: renderPack, bridge: renderBridge, health: renderHealth })[tab](force);
}

/* ---------- Ask ---------- */
function renderAsk() {
  const el = $("#tab-ask");
  el.innerHTML = `<h1>Ask</h1><p class="lead">Answers come from certified metrics, limited to your scope. Every number opens its definition and query.</p>
  <form class="composer" id="askform"><label class="sr" for="q" hidden>Question</label><input id="q" type="text" autocomplete="off" placeholder="Ask about sales, returns, overdue, credits, targets" aria-label="Question">
  <button class="btn" type="submit">Ask</button>${window.SpeechRecognition || window.webkitSpeechRecognition ? '<button class="btn ghost" type="button" id="mic" aria-label="Speak a question">Speak</button>' : ""}</form>
  <div class="sugg" id="sugg">${state.me.suggestions.map((s) => `<button type="button">${esc(s)}</button>`).join("")}</div><div id="answers"></div>`;
  $("#askform").addEventListener("submit", (e) => { e.preventDefault(); const v = $("#q").value.trim(); if (v) ask(v); });
  $("#sugg").addEventListener("click", (e) => { if (e.target.tagName === "BUTTON") ask(e.target.textContent); });
  const mic = $("#mic");
  if (mic) mic.addEventListener("click", () => {
    const R = window.SpeechRecognition || window.webkitSpeechRecognition; const r = new R(); r.lang = "en-IN"; r.onresult = (ev) => { $("#q").value = ev.results[0][0].transcript; $("#askform").requestSubmit(); }; r.start();
  });
}

async function ask(q) {
  if (state.tab !== "ask") show("ask");
  const box = $("#answers");
  const holder = document.createElement("div");
  holder.className = "card"; holder.innerHTML = `<div class="q">${esc(q)}</div><div class="skel"></div><div class="skel" style="width:70%"></div>`;
  box.prepend(holder);
  try {
    const p = await post("/api/ask", { user_id: state.user, question: q });
    holder.replaceWith(answerCard(p));
  } catch (e) {
    holder.innerHTML = `<div class="q">${esc(q)}</div><p class="headline">The request failed. Nothing was computed.</p><button class="btn ghost small">Try again</button>`;
    holder.querySelector("button").addEventListener("click", () => { holder.remove(); ask(q); });
  }
  $("#q") && ($("#q").value = "");
}

function freshChip(f) {
  const w = (f && f.warnings) || [];
  const stale = (f.items || []).some((i) => i.stale);
  return `<a class="chip ${stale ? "chip-warn" : "chip-ok"}" href="#" data-health>${stale ? "Stale data" : "Fresh"}</a>`;
}

function answerCard(p) {
  const c = document.createElement("article");
  c.className = "card" + (p.status === "refusal" ? " refuse" : "");
  c.setAttribute("aria-label", "Answer");
  let h = `<div class="q">${esc(p.question || "")}</div><p class="headline">${esc(p.headline)}</p>`;
  if (p.status === "refusal") {
    const r = p.refusal || {};
    h += `<p class="rule">${esc(r.rule || "")}</p>` + (r.nearest && !p.headline.includes(r.nearest) ? `<p>${esc(r.nearest)}</p>` : "");
  }
  if (p.status === "clarify" && p.clarify) h += `<div class="follow">${p.clarify.choices.map((x) => `<button type="button" data-q="${esc(x.question)}">${esc(x.label)}</button>`).join("")}</div>`;
  if (p.numbers && p.numbers.length && p.intent !== "reconcile") h += `<div class="nums">${p.numbers.slice(0, 4).map((n) => `<div class="num"><b>${esc(n.display)}</b><span>${esc(n.label)}</span></div>`).join("")}</div>`;
  if (p.chart) h += chartHtml(p.chart);
  if (p.table && p.table.rows.length) h += tableHtml(p.table);
  if (p.intent === "reconcile") h += `<div class="tablewrap"><table class="stack"><tbody>${p.numbers.map((n) => `<tr><td data-l="Step">${esc(n.label)}</td><td class="r" data-l="Value">${esc(n.display)}</td></tr>`).join("")}</tbody></table></div>`;
  if (p.brief) h += `<p><button class="btn small" type="button" data-open-brief="${esc(p.brief.distributor_id)}">Open the full brief</button></p>`;
  if (p.pack) h += `<p><button class="btn small" type="button" data-open-pack="${esc(p.pack.scope_name)}">Open the Monday pack</button></p>`;
  const warns = (p.freshness && p.freshness.warnings) || [];
  if (warns.length) h += `<div class="banner" role="note">${warns.map((w) => esc(w)).join("<br>")} <a href="#" data-health>Data health</a></div>`;
  if (p.route && p.route.ticket) h += `<details><summary>Ticket draft for the data team (not sent)</summary><pre>${esc(p.route.ticket.subject + "\n\n" + p.route.ticket.body)}</pre></details>`;
  const meta = [];
  if (p.definition_used) meta.push(`<span class="chip">${esc(p.definition_used.name)}: ${esc(p.definition_used.owner)}</span><span class="chip">Basis: ${esc(p.definition_used.date_basis)}</span>`);
  if (p.freshness && p.status !== "refusal") meta.push(freshChip(p.freshness));
  if (p.as_of) meta.push(`<span class="chip">As of ${esc(p.as_of)}</span>`);
  if (meta.length) h += `<div class="meta">${meta.join("")}</div>`;
  if (p.alternative_definition) h += `<label class="toggle"><input type="checkbox" data-both> Show both numbers</label><div class="alt" hidden><b>${esc(p.alternative_definition.definition ? p.alternative_definition.definition.owner + " definition" : "Other definition")}</b>: ${esc(p.alternative_definition.headline)}${p.alternative_definition.definition ? `<br><span class="rule">${esc(p.alternative_definition.definition.definition)} Basis: ${esc(p.alternative_definition.definition.date_basis)}. Currency: ${esc(p.alternative_definition.definition.currency_rule)}</span>` : ""}</div>`;
  if (p.caveats && p.caveats.length) h += `<details><summary>Caveats (${p.caveats.length})</summary><ul>${p.caveats.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></details>`;
  h += `<details><summary>How this was computed</summary>${computed(p)}</details>`;
  if (p.follow_ups && p.follow_ups.length) h += `<div class="follow">${p.follow_ups.map((f) => `<button type="button" data-q="${esc(f)}">${esc(f)}</button>`).join("")}</div>`;
  c.innerHTML = h;
  c.addEventListener("click", (e) => {
    const t = e.target.closest("[data-q]"); if (t) return ask(t.dataset.q);
    if (e.target.closest("[data-health]")) { e.preventDefault(); return show("health"); }
    const b = e.target.closest("[data-open-brief]"); if (b) { state.brief = b.dataset.openBrief; return show("brief"); }
    if (e.target.closest("[data-open-pack]")) return show("pack");
  });
  const both = c.querySelector("[data-both]");
  if (both) both.addEventListener("change", () => (c.querySelector(".alt").hidden = !both.checked));
  return c;
}

function computed(p) {
  let h = "";
  const d = p.definition_used;
  if (d) h += `<dl class="kv"><dt>Metric</dt><dd>${esc(d.name)} (${esc(d.id)}${d.source ? ", registry " + esc(d.source) : ""})</dd><dt>Owner</dt><dd>${esc(d.owner)}</dd><dt>Definition</dt><dd>${esc(d.definition)}</dd><dt>Date basis</dt><dd>${esc(d.date_basis)}</dd><dt>Currency rule</dt><dd>${esc(d.currency_rule)}</dd></dl>`;
  h += `<dl class="kv"><dt>Scope</dt><dd>${esc(p.scope_note || "")}</dd><dt>As of</dt><dd>${esc(p.as_of || "")}</dd><dt>Engine</dt><dd>${esc(p.engine || "")}, ${p.latency_s}s, ${(p.tool_calls || []).length} tool calls</dd></dl>`;
  (p.provenance || []).forEach((q) => { h += `<div><b>${esc(q.query_id)}</b> ${esc(q.metric)}, ${q.rows} rows, scope ${esc(q.scope)}<pre>${esc(q.sql)}</pre></div>`; });
  if (!(p.provenance || []).length) h += `<p class="rule">No query ran for this answer.</p>`;
  return h;
}

function chartHtml(c) {
  if (c.type === "waterfall") return waterfall(c);
  if (!c.labels || !c.labels.length) return "";
  const max = Math.max(...c.values.map((v) => Math.abs(v || 0)), c.ref || 0) || 1;
  let h = `<div class="chart-title">${esc(c.title)}</div><div class="bars" role="img" aria-label="${esc(c.title)}">`;
  c.labels.forEach((l, i) => {
    const v = c.values[i];
    h += `<div class="bar"><span class="l" title="${esc(l)}">${esc(l)}</span><span class="t"><span class="f" style="display:block;width:${Math.max(0, ((v || 0) / max) * 100)}%"></span>${c.ref ? `<span class="ref" style="left:${(c.ref / max) * 100}%"></span>` : ""}</span><span class="v">${esc(money(v, c.unit))}</span></div>`;
  });
  return h + "</div>";
}

function waterfall(c) {
  const W = 640, H = 230, pad = 28, n = c.steps.length, bw = (W - pad * 2) / n - 10;
  let run = 0; const pts = c.steps.map((s) => { const start = s.kind === "total" ? 0 : run; const end = s.kind === "total" ? s.value : run + s.value; run = end; return { ...s, start, end }; });
  const top = Math.max(...pts.map((p) => Math.max(p.start, p.end)));
  const bot = Math.min(0, ...pts.map((p) => Math.min(p.start, p.end)));
  const y = (v) => 20 + (1 - (v - bot) / (top - bot || 1)) * (H - 70);
  let s = `<div class="chart-title">${esc(c.title)}</div><svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="${esc(c.title)}" style="max-width:${W}px">`;
  pts.forEach((p, i) => {
    const x = pad + i * ((W - pad * 2) / n) + 5, y1 = y(Math.max(p.start, p.end)), y2 = y(Math.min(p.start, p.end));
    const fill = p.kind === "total" ? "var(--accent)" : p.value < 0 ? "var(--bad)" : "var(--warn)";
    s += `<rect x="${x}" y="${y1}" width="${bw}" height="${Math.max(2, y2 - y1)}" rx="3" fill="${fill}"></rect>`;
    s += `<text x="${x + bw / 2}" y="${y1 - 5}" text-anchor="middle" font-size="11" fill="currentColor">${esc(money(p.value, "USD"))}</text>`;
    const words = p.label.split(" "); const mid = Math.ceil(words.length / 2);
    s += `<text x="${x + bw / 2}" y="${H - 28}" text-anchor="middle" font-size="10" fill="currentColor" opacity=".75">${esc(words.slice(0, mid).join(" "))}</text><text x="${x + bw / 2}" y="${H - 15}" text-anchor="middle" font-size="10" fill="currentColor" opacity=".75">${esc(words.slice(mid).join(" "))}</text>`;
  });
  return s + "</svg>";
}

function tableHtml(t) {
  const num = (v) => /^[-$\d]|^n\/a$/.test(String(v));
  return `<div class="tablewrap"><table class="stack"><thead><tr>${t.columns.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead><tbody>${t.rows.slice(0, 25).map((r) => `<tr>${r.map((v, i) => `<td data-l="${esc(t.columns[i])}" class="${i > 0 && num(v) ? "r" : ""}">${esc(v)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}

/* ---------- Brief ---------- */
async function renderBrief() {
  const el = $("#tab-brief");
  const ds = await api("/api/distributors?user_id=" + state.user);
  if (!ds.length) { el.innerHTML = `<h1>Visit brief</h1><p class="empty">Your role has no distributor-level access, so there is no brief to show.</p>`; return; }
  const def = state.brief && ds.find((d) => d.distributor_id === state.brief) ? state.brief : (ds.find((d) => d.distributor_id === "D1100") || ds[0]).distributor_id;
  const langs = state.me.languages;
  el.innerHTML = `<h1>Visit brief</h1><p class="lead">One page before the visit. Self against self: this distributor compared with its own last year.</p>
  <div class="row"><label for="dsel" class="rule">Distributor</label><select id="dsel">${ds.map((d) => `<option value="${d.distributor_id}">${esc(d.distributor_id)} ${esc(d.name)} (${esc(d.territory)})</option>`).join("")}</select>
  <label for="lsel" class="rule">Language</label><select id="lsel">${Object.entries(langs).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join("")}</select></div><div id="brief"></div>`;
  $("#dsel").value = def;
  const pref = { mr: "mr", hi: "hi", pt: "pt" }[state.me.language];
  $("#lsel").value = state.lang || pref || "en";
  const load = async () => {
    state.brief = $("#dsel").value; state.lang = $("#lsel").value;
    $("#brief").innerHTML = `<div class="card"><div class="skel"></div><div class="skel" style="width:60%"></div></div>`;
    const B = await api(`/api/brief?user_id=${state.user}&distributor_id=${state.brief}&lang=${state.lang}`);
    $("#brief").innerHTML = briefHtml(B);
    const cp = $("#copy"); if (cp) cp.addEventListener("click", async () => { try { await navigator.clipboard.writeText(B.message); toast("Copied"); } catch (e) { toast("Copy failed: select the text instead"); } });
    $("#brief").querySelectorAll("[data-health]").forEach((a) => a.addEventListener("click", (e) => { e.preventDefault(); show("health"); }));
  };
  $("#dsel").addEventListener("change", load); $("#lsel").addEventListener("change", load);
  load();
}

function briefHtml(B) {
  if (B.status === "refusal") return `<div class="card refuse"><p class="headline">${esc(B.headline)}</p><p class="rule">${esc(B.refusal.rule)}</p><p>${esc(B.refusal.nearest)}</p></div>`;
  const m = (v) => money(v, "USD");
  const sec = (t, body) => `<h3>${esc(t)}</h3>${body}`;
  let h = `<div class="card"><h2>${esc(B.name)} <span class="rule">${esc(B.distributor_id)} · ${esc(B.territory)} · ${esc(B.tier)}</span></h2>`;
  const b = B.bought;
  h += sec("Bought this season vs last year", b.unavailable ? `<p class="rule">${esc(b.unavailable)}</p>` : `<div class="nums"><div class="num"><b>${Math.round(b.packs_now).toLocaleString()}</b><span>packs this season to date (${esc(B.season.current[0])} to ${esc(B.season.current[1])})</span></div><div class="num"><b>${Math.round(b.packs_prev).toLocaleString()}</b><span>packs same days last year</span></div>${b.change != null ? `<div class="num"><b>${(b.change * 100).toFixed(0)}%</b><span>change, self vs self</span></div>` : ""}</div>` + (B.last_order ? `<p class="rule">Last order ${esc(B.last_order)}.${B.stopped ? ` <b>No order for ${B.stopped.days_since_order} days; it bought in the same window last year.</b>` : ""}</p>` : ""));
  const o = B.overdue;
  h += sec(`Overdue${o.snapshot ? " as of " + o.snapshot : ""}`, o.unavailable ? `<p class="rule">${esc(o.unavailable)}</p>` : `<div class="nums"><div class="num"><b>${m(o.total_usd)}</b><span>overdue of ${m(o.outstanding_usd)} outstanding</span></div><div class="num"><b>${m(o.disputed_usd)}</b><span>flagged as disputed</span></div></div>` + `<div class="bars">${Object.entries(o.buckets).map(([k, v]) => `<div class="bar"><span class="l">${k} days</span><span class="t"><span class="f" style="display:block;width:${o.total_usd ? (v / o.total_usd) * 100 : 0}%"></span></span><span class="v">${m(v)}</span></div>`).join("")}</div>`);
  const c = B.credits;
  h += sec("Pending credits (policy: issue within 30 days)", c.unavailable ? `<p class="rule">${esc(c.unavailable)}</p>` : c.n ? `<p><b>${c.n}</b> pending, <b>${c.over_30}</b> older than 30 days, oldest ${c.oldest_days} days, ${m(c.value_usd)}.</p><div class="tablewrap"><table class="stack"><thead><tr><th>Credit</th><th>Scheme</th><th>Amount</th><th>Age (days)</th></tr></thead><tbody>${c.items.map((i) => `<tr><td data-l="Credit">${esc(i.credit_id)}</td><td data-l="Scheme">${esc(i.scheme)}</td><td class="r" data-l="Amount">${esc(i.currency)} ${Math.round(i.amount_local).toLocaleString()}</td><td class="r" data-l="Age">${i.age_days}${i.age_days > 30 ? " (late)" : ""}</td></tr>`).join("")}</tbody></table></div>` : `<p class="rule">No pending credits.</p>`);
  h += sec("Dealers that stopped scanning", B.dealers_stopped == null ? `<p class="rule">${esc(B.dealers_stopped_unavailable || "Not available")}</p>` : B.dealers_stopped.length ? `<ul class="list">${B.dealers_stopped.map((d) => `<li><span class="n">${esc(d.name)}</span><div class="why">Last scan ${esc(d.last_scan)}</div></li>`).join("")}</ul>` : `<p class="rule">None.</p>`);
  const g = B.gap;
  let gt = g.unavailable ? esc(g.unavailable) : g.index == null ? "Not enough scan data to read a signal (only enrolled dealers scan; India enrolment is about 27%)." : g.flag ? `Index ${g.index.toFixed(1)}: sell-in is ${(g.sellin_ratio * 100 - 100).toFixed(0)}% on last year while dealer scans are ${(g.scans_ratio * 100 - 100).toFixed(0)}%. Stock may be building. This is a screening signal, not a prediction.` : `Index ${g.index.toFixed(1)}: sell-in and dealer scans are moving together. No stock-build signal.`;
  h += sec("Stock signal", `<p>${gt}</p>`);
  h += `</div>`;
  const warns = (B.freshness.warnings || []);
  if (warns.length) h += `<div class="banner">${warns.map(esc).join("<br>")} <a href="#" data-health>Data health</a></div>`;
  h += `<div class="card"><h2>Message for your messaging app</h2><div class="msg">${esc(B.message)}</div><p><button class="btn" id="copy" type="button">Copy as message</button></p>${B.review_note ? `<p class="rule">${esc(B.review_note)}</p>` : ""}</div>`;
  h += `<details><summary>How this was computed</summary>${B.queries.map((q) => `<div><b>${esc(q.query_id)}</b> ${esc(q.metric)}, ${q.rows} rows<pre>${esc(q.sql)}</pre></div>`).join("")}</details>`;
  return h;
}

/* ---------- Pack ---------- */
async function renderPack() {
  const el = $("#tab-pack");
  const subs = await api("/api/subregions?user_id=" + state.user);
  const def = state.pack || (subs[0] && subs[0].sub_region);
  el.innerHTML = `<h1>Monday pack</h1><p class="lead">Sorted by what needs attention, one reason per row. Yours to review before you share it.</p>
  <div class="row"><label for="ssel" class="rule">Sub-region</label><select id="ssel">${subs.map((s) => `<option>${esc(s.sub_region)}</option>`).join("")}</select><a class="btn ghost small" id="csv" href="#">Export CSV</a><span id="rev"></span></div><div id="pk"></div>`;
  if (def) $("#ssel").value = def;
  const load = async () => {
    state.pack = $("#ssel").value;
    $("#csv").href = `/api/pack.csv?user_id=${state.user}&sub_region=${encodeURIComponent(state.pack)}`;
    $("#pk").innerHTML = `<div class="card"><div class="skel"></div><div class="skel" style="width:60%"></div></div>`;
    const P = await api(`/api/pack?user_id=${state.user}&sub_region=${encodeURIComponent(state.pack)}`);
    $("#pk").innerHTML = packHtml(P);
    $("#pk").querySelectorAll("[data-health]").forEach((a) => a.addEventListener("click", (e) => { e.preventDefault(); show("health"); }));
    $("#pk").querySelectorAll("[data-brief]").forEach((a) => a.addEventListener("click", (e) => { e.preventDefault(); state.brief = a.dataset.brief; show("brief"); }));
    const rev = $("#rev");
    if (state.me.role === "Regional Sales Manager" && state.me.scope === state.pack) {
      rev.innerHTML = `<button class="btn small" id="rbtn" type="button">${P.reviewed_by ? "Reviewed" : "Mark as reviewed"}</button>`;
      $("#rbtn").addEventListener("click", async () => { await post("/api/pack/review", { user_id: state.user, sub_region: state.pack, reviewed: true }); toast("Marked as reviewed"); load(); });
    } else rev.innerHTML = P.reviewed_by ? `<span class="chip">${esc(P.reviewed_by)}</span>` : `<span class="chip">Not yet reviewed by the regional manager</span>`;
  };
  $("#ssel").addEventListener("change", load);
  if (def) load(); else $("#pk").innerHTML = `<p class="empty">No sub-region in your scope.</p>`;
}

function packHtml(P) {
  if (P.status === "refusal") return `<div class="card refuse"><p class="headline">${esc(P.headline)}</p><p>${esc(P.refusal.nearest)}</p></div>`;
  const m = (v) => money(v, "USD");
  let h = "";
  const w = (P.freshness.warnings || []);
  if (w.length) h += `<div class="banner" role="note">${w.map(esc).join("<br>")} <a href="#" data-health>Data health</a></div>`;
  if (P.returns_exposure) h += `<div class="card"><div class="nums"><div class="num"><b>${(P.returns_exposure.rate * 100).toFixed(1)}%</b><span>return rate ${esc(P.period)} (Finance): ${m(P.returns_exposure.returns_usd)} of ${m(P.returns_exposure.gross_usd)}</span></div><div class="num"><b>${P.attention.length}</b><span>distributors need attention</span></div>${P.snapshot ? `<div class="num"><b>${esc(P.snapshot)}</b><span>receivables snapshot</span></div>` : ""}</div></div>`;
  h += `<div class="card"><h2>Needs attention</h2>${P.attention.length ? `<ul class="list">${P.attention.map((x) => `<li><span class="n"><a href="#" data-brief="${esc(x.distributor_id)}">${esc(x.name)}</a></span> <span class="rule">${esc(x.distributor_id)} · ${esc(x.territory)}</span><div>${x.flags.map((f) => `<span class="pill">${esc(f)}</span>`).join("")}</div>${x.reasons.map((r) => `<div class="why">${esc(r)}</div>`).join("")}</li>`).join("")}</ul>` : `<p class="empty">Nothing flagged.</p>`}</div>`;
  h += `<div class="card"><h2>Behind target</h2><div class="tablewrap"><table class="stack"><thead><tr><th>Territory</th><th>${esc(P.period)}</th><th>Current quarter</th></tr></thead><tbody>${P.behind_target.map((b) => `<tr><td data-l="Territory">${esc(b.territory)}</td><td class="r" data-l="${esc(P.period)}">${b.attainment == null ? "n/a" : (b.attainment * 100).toFixed(0) + "%"}</td><td class="r" data-l="Current quarter">${b.attainment_q == null ? "n/a" : (b.attainment_q * 100).toFixed(0) + "%"}</td></tr>`).join("")}</tbody></table></div><p class="rule">Sales Ops basis, local currency. The incentive pays on this ratio.</p></div>`;
  h += `<details><summary>How this was computed</summary>${P.queries.map((q) => `<div><b>${esc(q.query_id)}</b> ${esc(q.metric)}, ${q.rows} rows<pre>${esc(q.sql)}</pre></div>`).join("")}</details>`;
  return h;
}

/* ---------- Bridge ---------- */
async function renderBridge() {
  const el = $("#tab-bridge");
  el.innerHTML = `<h1>Why don't these numbers match?</h1><p class="lead">Sales Ops and Finance both report "sales". This walks one into the other, step by step.</p>
  <div class="row"><label for="breg" class="rule">Region</label><select id="breg"><option value="IN">India</option><option value="BR">Brazil</option><option value="EU">Europe</option><option value="NA">North America</option><option value="ALL">All regions</option></select>
  <label for="bper" class="rule">Period</label><select id="bper"><option value="Q2FY2026">Q2 FY2026 (Jan to Mar 2026)</option><option value="Q1FY2026">Q1 FY2026</option><option value="Q3FY2026">Q3 FY2026</option><option value="FY2026">FY2026</option><option value="FY2025">FY2025</option></select></div><div id="bout"></div>`;
  const load = async () => {
    $("#bout").innerHTML = `<div class="card"><div class="skel"></div></div>`;
    const p = await api(`/api/bridge?user_id=${state.user}&period=${$("#bper").value}&region=${$("#breg").value}`);
    $("#bout").appendChild(Object.assign(answerCard(p), {})); $("#bout .card:first-child")?.remove();
  };
  $("#breg").addEventListener("change", load); $("#bper").addEventListener("change", load); load();
}

/* ---------- Health ---------- */
async function renderHealth() {
  const el = $("#tab-health");
  el.innerHTML = `<h1>Data health</h1><div class="card"><div class="skel"></div></div>`;
  const H = await api("/api/health");
  const rows = H.freshness;
  el.innerHTML = `<h1>Data health</h1><p class="lead">Read from the load log before every answer.</p>
  <div class="banner">${esc(H.banner)} ${H.brazil_failed_or_skipped_share_since_11_aug_pct}% of Brazil loads failed or were skipped since 11 Aug; ${H.non_brazil_failed_loads} failed elsewhere.</div>
  <div class="card"><h2>Freshness by table and region</h2><div class="tablewrap"><table class="stack"><thead><tr><th>Table</th><th>Region</th><th>Last good data</th><th>Last status</th><th>Failed or skipped (30d)</th></tr></thead><tbody>${rows.map((r) => `<tr><td data-l="Table">${esc(r.table)}</td><td data-l="Region">${esc(r.region)}</td><td data-l="Last good data">${esc(r.last_ok_date || "none")}</td><td data-l="Last status">${esc(r.last_status)}</td><td class="r" data-l="Failed or skipped (30d)">${r.bad_share == null ? "n/a" : (r.bad_share * 100).toFixed(0) + "%"}${r.stale ? ' <span class="chip chip-warn">stale</span>' : ""}</td></tr>`).join("")}</tbody></table></div>
  <p class="rule">Receivables load monthly: the latest snapshot is 31 Aug 2026 for every region. The load log shows the last successful Brazil receivables load reached 31 Jul 2026, so the Brazil August snapshot has an open provenance question.</p></div>
  <div class="card"><h2>Recent failed or skipped loads</h2><div class="tablewrap"><table class="stack"><thead><tr><th>Started</th><th>Table</th><th>Region</th><th>Status</th></tr></thead><tbody>${H.recent_failures.map((r) => `<tr><td data-l="Started">${esc(r.started)}</td><td data-l="Table">${esc(r.table)}</td><td data-l="Region">${esc(r.region)}</td><td data-l="Status">${esc(r.status)}</td></tr>`).join("")}</tbody></table></div></div>`;
}

init().catch((e) => { document.body.insertAdjacentHTML("afterbegin", `<div class="banner">The app could not start: ${esc(e.message)}</div>`); });
