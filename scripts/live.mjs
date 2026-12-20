// End-to-end release check. This really submits a public repository to Plumb.
// The expected symbols were read directly from MarkupSafe 3.0.2 before analysis.
import { chromium } from "../.plumb/node_modules/playwright-core/index.mjs";
import { readFile, writeFile } from "node:fs/promises";
import assert from "node:assert/strict";

const hosted = process.argv.includes("--hosted");
const site = hosted ? "https://shivemn.github.io/Plumb/" : "http://127.0.0.1:8080/";
const api = hosted ? "https://plumb-api-8pu2.onrender.com" : "http://127.0.0.1:8000";
const commit = "28ace20b140d15c083e1cbc163ee6b7778ba098c";
const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  const page = await browser.newPage({ reducedMotion: "reduce" });
  page.setDefaultTimeout(30000);
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const health = await (await page.request.get(api + "/api/health", { timeout: 100000 })).json();
  assert(health.ready && health.worker_running, JSON.stringify(health));
  console.log("Worker ready", api);
  await page.goto(site, { waitUntil: "domcontentloaded" });
  await page.fill("#repo", "https://github.com/pallets/markupsafe/commit/" + commit);
  const submitted = page.waitForResponse(r => r.url() === api + "/api/jobs" && r.request().method() === "POST");
  await page.locator("#repo").press("Enter");
  const response = await submitted;
  assert.equal(response.status(), 202);
  await page.waitForURL(url => url.searchParams.has("job"));
  const id = new URL(page.url()).searchParams.get("job");
  assert(id);
  console.log("Job accepted", id);
  if (!hosted) {
    const cache = ".plumb/integration-job.txt";
    if (process.argv.includes("--restore")) assert.equal(id, await readFile(cache, "utf8"));
    else await writeFile(cache, id);
  }
  try {
    await page.locator(".explorer, .job .notice").first().waitFor({ timeout: 340000 });
    assert.equal(await page.locator(".job .notice").count(), 0);
  } catch (e) {
    console.error((await page.locator("body").innerText()).slice(-650), errors);
    throw e;
  }
  const jobUrl = api + "/api/jobs/" + id;
  assert.equal(new URL(page.url()).searchParams.get("commit"), commit);
  async function download(label) {
    const pending = page.waitForEvent("download");
    await page.getByRole("button", { name: label, exact: true }).click();
    return readFile(await (await pending).path(), "utf8");
  }
  const report = JSON.parse(await download("JSON"));
  assert.equal(report.repo.commit, commit);
  assert.equal(report.mode, "analysis");
  assert.equal(report.kind, "library");
  assert.equal(report.views.routes.filter(r => r.kind === "HTTP route").length, 0);
  const visible = report.views.api.map(a => a.name);
  console.log("API names", visible.slice(0, 15));
  for (const name of ["Markup", "escape", "escape_silent", "soft_str"])
    assert(report.views.api.some(a => a.name === name && a.place.path === "src/markupsafe/__init__.py"), name);
  const md = await download("Markdown");
  assert(md.includes(commit + "/src/markupsafe/") && md.includes("## Sources"));
  const tasks = await (await page.request.get(jobUrl + "/tasks")).json();
  const checked = await page.request.post(jobUrl + "/verify", {
    data: { nonce: tasks.nonce, model: "openrouter:integration", answers: [
      { section: tasks.tasks[0].section, text: JSON.stringify({claims:[{text:"There are 999 databases.",fact_ids:["f999999"]}]}) }
    ] },
  });
  assert.equal(checked.status(), 200);
  assert((await checked.json()).removed.length > 0);
  await page.reload({ waitUntil: "domcontentloaded" });
  await page.locator(".explorer").waitFor();
  const job = await (await page.request.get(jobUrl)).json();
  console.log("Pinned source, JSON, Markdown, verification and reload passed.", job.status, job.note);
  await page.locator('.enhance[data-ready="true"]').waitFor({ timeout: 115000 });
  const final = await (await page.request.get(jobUrl)).json();
  const written = JSON.parse(await download("JSON"));
  const summary = written.sections.find(s => s.id === "explanation");
  assert(summary?.claims.length && summary.claims.every(c => c.fact_ids.length &&
    c.fact_ids.every(id => written.facts.some(f => f.id === id))));
  assert.equal(await page.locator("#key").count(), 0);
  assert((await page.locator(".auto-summary").innerText()).includes(summary.title));
  assert((await download("Markdown")).includes(summary.title));
  if (final.report_url) assert(summary.title.startsWith("AI explanation"));
  console.log("Automatic summary", summary.title, summary.claims.map(c=>c.text), final.note);
  assert.deepEqual(errors, []);
} finally {
  await browser.close();
}
