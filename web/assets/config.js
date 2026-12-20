// Where Plumb's API runs (Render's free plan; see docs/hosting.md). If HOSTED
// is empty, the published site shows only the reports it ships with, and a
// new repo gets the command to run Plumb locally. On localhost the site uses the API from `docker compose up` or
// `uv run plumb serve`.
// When HOSTED is set, add the same address to connect-src in the content
// security policy at the top of index.html and report.html.
const HOSTED = "https://plumb-api-8pu2.onrender.com";

const local = ["localhost", "127.0.0.1"].includes(globalThis.location?.hostname);
export const API = local ? `${location.protocol}//${location.hostname}:8000` : HOSTED;

// Public builds never submit a billable model. Self-hosters can opt in explicitly.
export const FREE_MODELS_ONLY = true;
