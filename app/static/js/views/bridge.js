// The "Numbers don't match?" tab: the Sales Ops to Finance bridge, asked through the normal analyst path.
import { api } from "../api.js";
import { loadingCard } from "../html.js";
import { state } from "../state.js";
import { $ } from "../util.js";
import { answerCard } from "./ask.js";

const REGIONS = [["IN", "India"], ["BR", "Brazil"], ["EU", "Europe"], ["NA", "North America"], ["ALL", "All regions"]];
const PERIODS = [
  ["Q2FY2026", "Q2 FY2026 (Jan to Mar 2026)"],
  ["Q1FY2026", "Q1 FY2026"],
  ["Q3FY2026", "Q3 FY2026"],
  ["FY2026", "FY2026"],
  ["FY2025", "FY2025"],
];
const options = (pairs) => pairs.map(([value, label]) => `<option value="${value}">${label}</option>`).join("");

export async function renderBridge() {
  $("#tab-bridge").innerHTML = `<h1>Why don't these numbers match?</h1><p class="lead">Sales Ops and Finance both report "sales". This walks one into the other, step by step.</p>
  <div class="row"><label for="breg" class="rule">Region</label><select id="breg">${options(REGIONS)}</select>
  <label for="bper" class="rule">Period</label><select id="bper">${options(PERIODS)}</select></div><div id="bout"></div>`;
  const load = async () => {
    $("#bout").innerHTML = loadingCard();
    const answer = await api(`/api/bridge?user_id=${state.user}&period=${$("#bper").value}&region=${$("#breg").value}`);
    $("#bout").replaceChildren(answerCard(answer));
  };
  $("#breg").addEventListener("change", load);
  $("#bper").addEventListener("change", load);
  load();
}
