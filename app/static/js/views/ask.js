// The Ask tab: question box, suggestions, and one card per answer.
import { post } from "../api.js";
import { chartHtml } from "../charts.js";
import { banner, cell, stackedTable, stat } from "../html.js";
import { navigate } from "../router.js";
import { state } from "../state.js";
import { $, esc } from "../util.js";

const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
const MAX_NUMBERS_SHOWN = 4;
const MAX_TABLE_ROWS = 25;

export function renderAsk() {
  $("#tab-ask").innerHTML =
    `<h1>Ask</h1><p class="lead">Answers come from certified metrics, limited to your scope. Every number opens its definition and query.</p>
  <form class="composer" id="askform"><label class="sr" for="q" hidden>Question</label><input id="q" type="text" autocomplete="off" placeholder="Ask about sales, returns, overdue, credits, targets" aria-label="Question">
  <button class="btn" type="submit">Ask</button>${SpeechRecognition ? '<button class="btn ghost" type="button" id="mic" aria-label="Speak a question">Speak</button>' : ""}</form>
  <div class="sugg" id="sugg">${state.me.suggestions.map((s) => `<button type="button">${esc(s)}</button>`).join("")}</div><div id="answers"></div>`;
  $("#askform").addEventListener("submit", (e) => {
    e.preventDefault();
    const question = $("#q").value.trim();
    if (question) ask(question);
  });
  $("#sugg").addEventListener("click", (e) => {
    if (e.target.tagName === "BUTTON") ask(e.target.textContent);
  });
  $("#mic")?.addEventListener("click", () => {
    const recognizer = new SpeechRecognition();
    recognizer.lang = "en-IN";
    recognizer.onresult = (event) => {
      $("#q").value = event.results[0][0].transcript;
      $("#askform").requestSubmit();
    };
    recognizer.start();
  });
}

export async function ask(question) {
  if (state.tab !== "ask") navigate("ask");
  const holder = document.createElement("div");
  holder.className = "card";
  holder.innerHTML = `<div class="q">${esc(question)}</div><div class="skel"></div><div class="skel" style="width:70%"></div>`;
  $("#answers").prepend(holder);
  try {
    holder.replaceWith(answerCard(await post("/api/ask", { user_id: state.user, question })));
  } catch {
    holder.innerHTML = `<div class="q">${esc(question)}</div><p class="headline">The request failed. Nothing was computed.</p><button class="btn ghost small">Try again</button>`;
    holder.querySelector("button").addEventListener("click", () => {
      holder.remove();
      ask(question);
    });
  }
  const box = $("#q");
  if (box) box.value = "";
}

// ---- pieces of an answer card (each returns an HTML string, or "" when it does not apply)

const questionButtons = (questions, labels = questions) =>
  `<div class="follow">${questions.map((q, i) => `<button type="button" data-q="${esc(q)}">${esc(labels[i])}</button>`).join("")}</div>`;

function refusalDetails(p) {
  const r = p.refusal || {};
  const nearest = r.nearest && !p.headline.includes(r.nearest) ? `<p>${esc(r.nearest)}</p>` : "";
  return `<p class="rule">${esc(r.rule || "")}</p>` + nearest;
}

const numbersGrid = (numbers) =>
  `<div class="nums">${numbers.slice(0, MAX_NUMBERS_SHOWN).map((n) => stat(esc(n.display), esc(n.label))).join("")}</div>`;

/** The reconciliation bridge lists every step instead of the first few numbers. */
const bridgeSteps = (numbers) =>
  stackedTable(null, numbers.map((n) => `<tr>${cell("Step", esc(n.label))}${cell("Value", esc(n.display), true)}</tr>`).join(""));

function dataTable(table) {
  const looksNumeric = (v) => /^[-$\d]|^n\/a$/.test(String(v));
  const rows = table.rows
    .slice(0, MAX_TABLE_ROWS)
    .map((r) => `<tr>${r.map((v, i) => cell(table.columns[i], esc(v), i > 0 && looksNumeric(v))).join("")}</tr>`)
    .join("");
  return stackedTable(table.columns, rows);
}

const freshnessChip = (freshness) => {
  const stale = (freshness.items || []).some((i) => i.stale);
  return `<a class="chip ${stale ? "chip-warn" : "chip-ok"}" href="#" data-health>${stale ? "Stale data" : "Fresh"}</a>`;
};

function metaChips(p) {
  const chips = [];
  if (p.definition_used) {
    chips.push(`<span class="chip">${esc(p.definition_used.name)}: ${esc(p.definition_used.owner)}</span><span class="chip">Basis: ${esc(p.definition_used.date_basis)}</span>`);
  }
  if (p.freshness && p.status !== "refusal") chips.push(freshnessChip(p.freshness));
  if (p.as_of) chips.push(`<span class="chip">As of ${esc(p.as_of)}</span>`);
  return chips.length ? `<div class="meta">${chips.join("")}</div>` : "";
}

function alternativeDefinition(alt) {
  const def = alt.definition;
  const title = def ? def.owner + " definition" : "Other definition";
  const detail = def ? `<br><span class="rule">${esc(def.definition)} Basis: ${esc(def.date_basis)}. Currency: ${esc(def.currency_rule)}</span>` : "";
  return `<label class="toggle"><input type="checkbox" data-both> Show both numbers</label><div class="alt" hidden><b>${esc(title)}</b>: ${esc(alt.headline)}${detail}</div>`;
}

function howComputed(p) {
  const d = p.definition_used;
  let html = "";
  if (d) {
    html += `<dl class="kv"><dt>Metric</dt><dd>${esc(d.name)} (${esc(d.id)}${d.source ? ", registry " + esc(d.source) : ""})</dd><dt>Owner</dt><dd>${esc(d.owner)}</dd><dt>Definition</dt><dd>${esc(d.definition)}</dd><dt>Date basis</dt><dd>${esc(d.date_basis)}</dd><dt>Currency rule</dt><dd>${esc(d.currency_rule)}</dd></dl>`;
  }
  html += `<dl class="kv"><dt>Scope</dt><dd>${esc(p.scope_note || "")}</dd><dt>As of</dt><dd>${esc(p.as_of || "")}</dd><dt>Engine</dt><dd>${esc(p.engine || "")}, ${p.latency_s}s, ${(p.tool_calls || []).length} tool calls</dd></dl>`;
  const queries = p.provenance || [];
  html += queries.map((q) => `<div><b>${esc(q.query_id)}</b> ${esc(q.metric)}, ${q.rows} rows, scope ${esc(q.scope)}<pre>${esc(q.sql)}</pre></div>`).join("");
  if (!queries.length) html += `<p class="rule">No query ran for this answer.</p>`;
  return html;
}

function answerCard(p) {
  const card = document.createElement("article");
  card.className = "card" + (p.status === "refusal" ? " refuse" : "");
  card.setAttribute("aria-label", "Answer");
  const warnings = (p.freshness && p.freshness.warnings) || [];
  const parts = [`<div class="q">${esc(p.question || "")}</div><p class="headline">${esc(p.headline)}</p>`];
  if (p.status === "refusal") parts.push(refusalDetails(p));
  if (p.status === "clarify" && p.clarify) parts.push(questionButtons(p.clarify.choices.map((c) => c.question), p.clarify.choices.map((c) => c.label)));
  if (p.numbers && p.numbers.length && p.intent !== "reconcile") parts.push(numbersGrid(p.numbers));
  if (p.chart) parts.push(chartHtml(p.chart));
  if (p.table && p.table.rows.length) parts.push(dataTable(p.table));
  if (p.intent === "reconcile") parts.push(bridgeSteps(p.numbers));
  if (p.brief) parts.push(`<p><button class="btn small" type="button" data-open-brief="${esc(p.brief.distributor_id)}">Open the full brief</button></p>`);
  if (p.pack) parts.push(`<p><button class="btn small" type="button" data-open-pack="${esc(p.pack.scope_name)}">Open the Monday pack</button></p>`);
  if (warnings.length) parts.push(banner(warnings, ' role="note"'));
  if (p.route && p.route.ticket) {
    parts.push(`<details><summary>Ticket draft for the data team (not sent)</summary><pre>${esc(p.route.ticket.subject + "\n\n" + p.route.ticket.body)}</pre></details>`);
  }
  parts.push(metaChips(p));
  if (p.alternative_definition) parts.push(alternativeDefinition(p.alternative_definition));
  if (p.caveats && p.caveats.length) {
    parts.push(`<details><summary>Caveats (${p.caveats.length})</summary><ul>${p.caveats.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></details>`);
  }
  parts.push(`<details><summary>How this was computed</summary>${howComputed(p)}</details>`);
  if (p.follow_ups && p.follow_ups.length) parts.push(questionButtons(p.follow_ups));
  card.innerHTML = parts.join("");

  card.addEventListener("click", (e) => {
    const question = e.target.closest("[data-q]");
    if (question) return ask(question.dataset.q);
    if (e.target.closest("[data-health]")) {
      e.preventDefault();
      return navigate("health");
    }
    const brief = e.target.closest("[data-open-brief]");
    if (brief) {
      state.brief = brief.dataset.openBrief;
      return navigate("brief");
    }
    if (e.target.closest("[data-open-pack]")) return navigate("pack");
  });
  const both = card.querySelector("[data-both]");
  if (both) both.addEventListener("change", () => (card.querySelector(".alt").hidden = !both.checked));
  return card;
}

export { answerCard };
