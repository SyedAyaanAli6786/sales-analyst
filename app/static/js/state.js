// The one piece of shared UI state.
export const state = {
  user: null, // the persona being viewed
  me: null, // /api/me for that persona: scope, suggestions, which tabs they get
  personas: [],
  tab: "ask",
  lang: "en", // brief language
  brief: null, // distributor open in the brief tab
  pack: null, // sub-region open in the pack tab
};
