// Entry point: choose a persona, load what they may see, and route between tabs.
import { api } from "./api.js";
import { register, navigate } from "./router.js";
import { state } from "./state.js";
import { $, esc, store } from "./util.js";
import { renderAsk } from "./views/ask.js";
import { renderBridge } from "./views/bridge.js";
import { renderBrief } from "./views/brief.js";
import { renderHealth } from "./views/health.js";
import { renderPack } from "./views/pack.js";

const DEFAULT_USER = "U042";
const tabButtons = () => document.querySelectorAll(".tabs button");

register("ask", renderAsk);
register("brief", renderBrief);
register("pack", renderPack);
register("bridge", renderBridge);
register("health", renderHealth);

/** Dark/light: follow the system until the viewer picks one, then remember it. */
function setUpTheme() {
  const root = document.documentElement;
  $("#theme").addEventListener("click", () => {
    const current = root.getAttribute("data-theme");
    const dark = current ? current === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
    const next = dark ? "light" : "dark";
    root.setAttribute("data-theme", next);
    store.set("theme", next);
  });
  const saved = store.get("theme");
  if (saved) root.setAttribute("data-theme", saved);
}

/** Load the persona's scope and suggestions, hide tabs they do not get, and show a tab they may open. */
async function loadMe(tab) {
  state.me = await api("/api/me?user_id=" + state.user);
  $("#scope").textContent = "Scope: " + state.me.scope;
  tabButtons().forEach((b) => {
    if (b.dataset.tab === "pack") b.hidden = !state.me.can_pack;
    if (b.dataset.tab === "brief") b.hidden = !state.me.can_brief;
  });
  let target = tab || state.tab;
  if ((target === "pack" && !state.me.can_pack) || (target === "brief" && !state.me.can_brief)) target = "ask";
  navigate(target, true);
}

async function init() {
  state.personas = await api("/api/personas");
  const select = $("#persona");
  select.innerHTML = state.personas.map((p) => `<option value="${p.user_id}">${esc(p.label)}</option>`).join("");
  const params = new URLSearchParams(location.search);
  state.user = params.get("as") || store.get("user") || DEFAULT_USER;
  if (!state.personas.some((p) => p.user_id === state.user)) state.user = DEFAULT_USER;
  select.value = state.user;
  select.addEventListener("change", () => {
    state.user = select.value;
    store.set("user", state.user);
    loadMe();
  });
  tabButtons().forEach((b) => b.addEventListener("click", () => navigate(b.dataset.tab)));
  setUpTheme();
  await loadMe(params.get("tab") || "ask");
}

init().catch((e) => {
  document.body.insertAdjacentHTML("afterbegin", `<div class="banner">The app could not start: ${esc(e.message)}</div>`);
});
