// Tab navigation. Views call navigate(); main.js registers what each tab renders, which avoids views importing each other.
import { state } from "./state.js";

const renderers = {};

export function register(tab, render) {
  renderers[tab] = render;
}

export function navigate(tab, force) {
  state.tab = tab;
  document.querySelectorAll(".tabs button").forEach((b) => b.setAttribute("aria-current", b.dataset.tab === tab ? "page" : "false"));
  document.querySelectorAll(".screen").forEach((s) => (s.hidden = s.id !== "tab-" + tab));
  renderers[tab](force);
}

/** Make links marked data-health inside `root` open the Data health tab. */
export function wireHealthLinks(root) {
  root.querySelectorAll("[data-health]").forEach((a) =>
    a.addEventListener("click", (e) => {
      e.preventDefault();
      navigate("health");
    }),
  );
}
