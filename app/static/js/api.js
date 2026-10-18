// Thin wrapper over fetch for the JSON API.

export async function api(path, options) {
  const response = await fetch(path, options);
  // 403 carries a readable refusal body that the views render; other failures are errors.
  if (!response.ok && response.status !== 403) throw new Error("Request failed (" + response.status + ")");
  return response.json();
}

export const post = (path, body) =>
  api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
