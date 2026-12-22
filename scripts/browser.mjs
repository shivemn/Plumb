// Run with the installed Chrome. All API and provider traffic stays mocked.
import "./advisories.mjs";
import axe from "../.plumb/a11y/node_modules/axe-core/axe.js";
import { chromium } from "../.plumb/node_modules/playwright-core/index.mjs";
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import { repository } from "../web/assets/repo.js";
import { changes, affected, search } from "../web/assets/explore.js";

import {hubs, design, layeredPath} from "../web/assets/architecture.js";
import {reciprocalImports, publicItems} from "../web/assets/review.js";

const edges = [{source:"a",target:"b"},{source:"b",target:"a"},{source:"b",target:"c"}];
assert.equal(hubs(edges)[0].path,"b");
assert.equal(reciprocalImports([...edges,...edges]).length,1);
assert.equal(design("library",{},true),"Multi-package workspace · Library");
assert.equal(publicItems([{state:"draft",ghsa_id:"GHSA-aaaa-bbbb-cccc"}],true).length,0);
const pathEdges = [
  {source:"web/CartController.java", target:"store/CartService.java"},
  {source:"store/CartService.java", target:"db/CartRepository.java"},
];
assert.deepEqual(layeredPath(pathEdges),pathEdges);
assert.equal(layeredPath([{...pathEdges[0],source:"tests/CartController.java"},pathEdges[1]]),null);
const saved = JSON.parse(readFileSync("web/reports/shivemn__Plumb.json"));
assert.equal(repository("https://github.com/org/name/tree/branch"), null);
assert.equal(repository("https://github.com/org/name/commit/abcdef1").commit, "abcdef1");
assert.equal(
  affected(
    [
      { source: "a", target: "b" },
      { source: "b", target: "a" },
    ],
    "a",
  ).length,
  1,
);
assert(search(saved.facts, "database").length);
assert(changes({}, saved.views).added.length);
const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  const page = await browser.newPage({ reducedMotion: "reduce" });
  page.setDefaultTimeout(15000);
  const errors = [],
    requests = [],
    answers = [];
  let first = true;
  const headers = {
    "access-control-allow-origin": "http://localhost:8080",
    "access-control-allow-headers": "content-type, authorization, x-title",
  };
  page.on("pageerror", (e) => {
    console.error(e);
    errors.push(e.message);
  });

  const job = { id: "one", repo: "shivemn/Plumb", commit: saved.repo.commit, status: "done", facts_url: "/facts" };
  let hosted = null;
  await page.route("**/*", async (route) => {
    const req = route.request(),
      u = new URL(req.url());
    if (u.hostname === "api.osv.dev") {
      assert(!req.headers().authorization && !req.headers().cookie && !req.headers().referer);
      if(req.method()==="OPTIONS")return route.fulfill({headers,status:204});
      if (u.pathname.endsWith("/querybatch")) {
        const {queries}=req.postDataJSON();
        assert.equal(queries.length,1);
        assert.deepEqual(queries[0].package,{name:"sample",ecosystem:"npm"});
        assert.deepEqual(Object.keys(queries[0]).sort(),["package","version"]);
        const vulns=queries[0].version==="1.0.0"?[{id:"GHSA-aaaa-bbbb-cccc"}]:[];
        return route.fulfill({headers,json:{results:[{vulns}]}});
      }
      return route.fulfill({headers,json:{id:"GHSA-aaaa-bbbb-cccc", summary:"Mock dependency advisory",
        affected:[{package:{name:"sample",ecosystem:"npm"},
          ecosystem_specific:{affected_functions:["sample.read"]},
          ranges:[{type:"SEMVER",events:[{introduced:"0"},{fixed:"1.0.1"}]}]}]}});
    }
    if (u.hostname === "api.github.com") {
      assert(!req.headers().authorization);
      assert(!req.headers().cookie);
      if (u.pathname.endsWith("/security-advisories")) {
        assert.equal(u.searchParams.get("state"),"published");
        return route.fulfill({headers,json:[
          {state:"published",ghsa_id:"GHSA-aaaa-bbbb-cccc",severity:"medium",
            summary:"Example notice",vulnerabilities:[{package:{name:"sample"},patched_versions:"2.0"}]},
          {state:"published",ghsa_id:"GHSA-aaaa-bbbb-dddd",withdrawn_at:"2026",summary:"Withdrawn"},
        ]});
      }
      return route.fulfill({headers,json:[
        {state:"open",number:1,title:"Open ticket"},
        {state:"open",number:2,title:"Excluded PR",pull_request:{}}
      ]});
    }
    if (u.hostname === "openrouter.ai") {
      if (req.method() === "OPTIONS") return route.fulfill({ headers, status: 204 });
      if (req.method() === "GET") return route.fulfill({ headers, json: { data: [] } });
      const { model, messages } = req.postDataJSON();
      assert(model.endsWith(":free"));
      if (first && messages[1].content === "second") {
        first = false;
        return route.fulfill({ headers, status: 429, json: {} });
      }
      const content = JSON.stringify({ claims: [{ text: model, fact_ids: ["f1"] }] });
      return route.fulfill({ headers, json: { choices: [{ message: { content } }] } });
    }
    if (u.hostname !== "localhost") return route.abort();
    if (u.port === "8000") {
      if (u.pathname === "/api/jobs/gone")
        return route.fulfill({ headers, status: 404, json: { detail: "no such job" } });
      if (req.method() === "POST") requests.push(req.postDataJSON());
      if (u.pathname.endsWith("/report")) return route.fulfill({ headers, json: hosted });
      if (u.pathname.endsWith("/tasks")) {
        const tasks = ["first", "second"].map((section) => ({
          section,
          prompt: section,
          title: section,
          system: "example",
          estimated_tokens: 12,
        }));
        return route.fulfill({ headers, json: { tasks, nonce: "0123456789abcdef" } });
      }
      if (u.pathname.endsWith("/verify")) {
        answers.push(req.postDataJSON());
        return route.fulfill({ headers, json: saved });
      }
      const packages={pins:[{ecosystem:"npm",name:"sample",version:"1.0.0",
        path:"package-lock.json",locked:true}],unresolved:1,skipped:0,truncated:false,
        scanned:2,traces:[{ecosystem:"npm",name:"sample",manifests:["package-lock.json"],
          declaration:{path:"package.json",line:7},ambiguous:false,sites:[
            {imported:{path:"other.js",line:1},symbol:"sample.other",
              steps:[{path:"other.js",line:2,name:"sample.other"}]},
            {imported:{path:"lib.js",line:2},symbol:"sample.read",steps:[{path:"app.js",line:8,name:"main"},
             {path:"lib.js",line:6,name:"run"},{path:"lib.js",line:7,name:"sample.read"}]}
          ]}]};
      const analysis={...saved,views:{...saved.views,packages}};
      return route.fulfill({ headers, json: u.pathname.endsWith("/analysis") ? analysis : job });
    }
    const file = u.pathname === "/" ? "/index.html" : u.pathname;
    const mime = {
      js: "text/javascript",
      css: "text/css",
      html: "text/html",
      json: "application/json",
      svg: "image/svg+xml",
    };
    return route.fulfill({ path: "web" + file, contentType: mime[file.split(".").at(-1)] });
  });
  for (const colorScheme of ["light", "dark"]) {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    for (const [path, selector] of [
      ["", ".example-row button"],
      ["report.html?r=shivemn__Plumb", ".explorer"],
      ["privacy.html", "main"],
    ]) {
      await page.goto("http://localhost:8080/" + path);
      await page.locator(selector).first().waitFor();
      if(process.env.PLUMB_SCREENSHOT && !path.includes("privacy"))
        await page.screenshot({path:".plumb/"+colorScheme+(path?"-report":"-home")+".png"});
      await page.evaluate(axe.source);
      const issues = await page.evaluate(async () => {
        const audit = await window.axe.run({
          runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] },
        });
        return audit.violations.map(v => [v.id, v.nodes.map(n => [n.target, n.failureSummary])]);
      });
      assert.deepEqual(issues, [], colorScheme + " /" + path + " " + JSON.stringify(issues));
    }
  }
  await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
  await page.goto("http://localhost:8080/");
  await page.setViewportSize({ width: 360, height: 740 });
  const repo = page.locator("#repo");
  await repo.fill("https://github.com/pallets/click/tree/main");
  await repo.press("Enter");
  assert.equal(await repo.getAttribute("aria-invalid"), "true");
  await page.locator(".use-root").click();
  assert.equal(await repo.inputValue(), "pallets/click");
  assert.equal(await repo.getAttribute("aria-invalid"), null);
  assert.equal(await page.locator("#message").innerText(), "");
  await repo.fill("https://github.com/pallets/click/commit/abcdef123");
  await page.getByRole("button", {name: "Analyze commit"}).waitFor();
  await repo.fill("");
  await page.getByRole("button", {name: "Analyze latest"}).waitFor();
  await page.getByRole("tab", { name: "Map" }).press("ArrowRight");
  await page.getByRole("tabpanel", {name: "Flow"}).waitFor();
  await page.getByRole("tab", { name: "Flow" }).press("End");
  await page.getByRole("tabpanel", {name: "Code"}).waitFor();
  await page.locator(".source-chip").first().click();
  await page.locator(".source-popover").waitFor();
  await page.keyboard.press("Escape");
  assert.equal(await page.locator(".source-popover").count(), 0);
  await page.getByRole("link", {name:"Saved", exact:true}).click();
  await page.getByText(/No saved reports/).waitFor();
  await page.locator(".nav-links").getByText("Examples").click();
  await page.getByRole("button", { name: "View all reports" }).click();
  assert.equal(await page.locator(".recent-list > a").count(), 7);
  await page.goto("http://localhost:8080/report.html?job=gone&repo=pallets%2Fclick&commit=abcdef123");
  await page.getByRole("button", {name: "Try again"}).waitFor();
  assert.equal(await page.locator(".line-wrap").count(), 0);
  await page.getByRole("link", {name: "Saved reports", exact:true}).click();
  await page.getByText(/No saved reports/).waitFor();
  await page.setViewportSize({ width: 1280, height: 850 });
  await page.locator(".example-row button").first().click();
  await page.locator(".explorer").waitFor();
  assert.equal(requests.length, 0);
  if (process.env.PLUMB_SCREENSHOT) {
    await page.setViewportSize({ width: 1280, height: 1080 });
    await page.screenshot({ path: ".plumb/desktop.png" });
  }
  await page.getByRole("button", { name: "Save on device" }).click();
  await page.getByText("View saved reports").click();
  await page.locator(".saved-row a").click();
  await page.getByText(/Saved on this device/).first().waitFor();
  await page.reload();
  await page.locator(".explorer").waitFor();
  assert.equal(requests.length, 0);
  await page.getByText("Saved reports", {exact:true}).click();
  page.once("dialog", dialog => dialog.accept());
  await page.locator(".saved-row button").click();
  await page.getByText("No saved reports.").waitFor();
  await page.goto("http://localhost:8080/report.html?r=shivemn__Plumb");
  await page.locator(".blueprint #review").waitFor({state:"attached"});
  assert.deepEqual(await page.locator(".blueprint > section").evaluateAll(ns=>ns.map(n=>n.id)),["structure","system","review"]);
  assert(await page.locator("#structure").evaluate(n=>n.getBoundingClientRect().top < innerHeight));
  await page.locator("#structure .folder").first().click();
  assert((await page.locator(".map-files a").first().getAttribute("href")).includes(saved.repo.commit));
  await page.locator("#system .part.container").first().click();
  assert(await page.locator("#system .links path[marker-end]").count());
  assert(await page.locator("#system .design-path a").count());
  await page.locator("#system .part.service").first().click();
  await page.locator("#system .part-detail").waitFor();
  await page.getByRole("button",{name:"Check GitHub"}).click();
  await page.getByText("Open ticket").waitFor();
  await page.getByText(/Patched in sample/).waitFor();
  assert.equal(await page.locator(".feed-item").count(),2);
  await page.locator(".inventory > summary").click();
  await page.getByRole("searchbox",{name:"Filter dependencies"}).fill("pyyaml");
  const evidence=page.locator(".usage-details").filter({hasText:"Direct call"}).first();
  await evidence.locator(":scope > summary").click();
  const samples=evidence.locator(".trace-files");
  if (!await samples.evaluate(el=>el.open)) await samples.locator("summary").click();
  const chain=samples.locator(".call-steps").filter({hasText:"analyse_repo"}).first();
  assert.equal(await chain.locator("a").count(),5);
  assert((await chain.locator("a").first().getAttribute("href")).endsWith("/pipeline.py#L92"));
  assert((await chain.locator("a").last().getAttribute("href")).endsWith("/system.py#L102"));
  assert((await chain.locator("a").last().getAttribute("href")).includes(saved.repo.commit));
  const guide = page.locator("#tour");
  await guide.getByRole("heading", { name: "File guide" }).waitFor();
  const filter = guide.getByRole("searchbox");
  await filter.fill("no-such-file-997");
  assert.equal(await guide.locator("li:visible").count(), 0);
  await filter.fill("Dockerfile");
  assert((await guide.locator("li:visible a").first().getAttribute("href")).includes(saved.repo.commit));
  await filter.fill("");
  await page.getByRole("button", { name: "Ask Plumb" }).click();
  await page.locator(".question input").fill("database");
  await page.locator(".question input").press("Enter");
  await page.locator(".answer").first().waitFor();
  await page.locator(".answer summary").first().click();
  await page.keyboard.press("Escape");
  assert.equal(await page.locator(".answer details[open]").count(), 0);
  await page.getByRole("button", { name: "Impact", exact: true }).click();
  await page.locator(".explorer select").waitFor();
  await page.getByRole("button", { name: "Architect", exact: true }).click();
  await page.locator(".guide-list a").first().waitFor();
  await page.getByRole("button", { name: "Developer", exact: true }).click();
  await page.locator(".guide-list a").first().waitFor();
  await page.getByRole("button", { name: "Compare", exact: true }).click();
  await page.locator(".question input").fill("abcdef1");
  await page.locator(".question input").press("Enter");
  await page.locator(".explorer details").first().waitFor();
  assert.equal(requests[0].commit, "abcdef1");
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Markdown", exact: true }).click();
  assert((await download).suggestedFilename().endsWith(".md"));
  await page.setViewportSize({ width: 375, height: 800 });
  await page.emulateMedia({ colorScheme: "dark", reducedMotion: "reduce" });
  for (const entry of JSON.parse(readFileSync("web/reports/index.json")).reports) {
    await page.goto("http://localhost:8080/report.html?r=" + entry.slug);
    await page.locator(".explorer").waitFor();
    if(entry.slug==="encode__httpx") {
      const modules = page.getByRole("combobox",{name:"Inspect module"});
      await modules.selectOption({index:1});
      assert(await page.locator(".module-links a").count());
    }
    if (process.env.PLUMB_SCREENSHOT && entry.slug === "shivemn__Plumb")
      await page.screenshot({ path: ".plumb/mobile.png" });
    for (const width of [320, 375, 768]) {
      await page.setViewportSize({ width, height: 800 });
      const clipped = await page.locator(".export-row .pill, .explore-tabs .pill").evaluateAll(nodes =>
        nodes.filter(n => n.clientWidth && n.scrollWidth > n.clientWidth + 1).map(n => n.textContent));
      assert.deepEqual(clipped, [], entry.slug + " at " + width + "px: " + clipped.join(", "));
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), entry.slug);
    }
    await page.getByRole("combobox", {name:"Jump to section"}).selectOption("explore");
    assert.equal(new URL(page.url()).hash, "#explore");
    assert(await page.locator("#explore").evaluate(node => node === document.activeElement));
    await page.setViewportSize({width:375, height:800});
  }
  await page.goto("http://localhost:8080/");
  await page.fill("#repo", "shivemn/Plumb");
  await page.locator("#repo").press("Enter");
  await page.locator('.enhance[data-ready="true"]').waitFor();
  await page.getByText("Code summary · TextRank").waitFor();
  assert.equal(await page.locator("#key").count(), 0);
  assert.equal(await page.locator(".package-match").count(),0);
  await page.getByRole("button",{name:"Check 1 version",exact:true}).click();
  await page.locator(".package-match > summary").click();
  await page.getByText(/Review an upgrade to 1.0.1/).waitFor();
  assert((await page.locator(".package-sources a").getAttribute("href")).includes(saved.repo.commit));
  assert.equal(await page.locator(".advisory-links > a").count(),1);
  assert.equal(await page.locator(".package-match .usage-label").innerText(),"Listed function called");
  const affectedCall=page.locator(".function-evidence a");
  assert((await affectedCall.getAttribute("href")).endsWith("/lib.js#L7"));
  assert.match(await affectedCall.innerText(),/sample.read/);
  await page.getByText("Matched · sample 1.0.0").waitFor();
  const trace=page.locator(".package-match .call-steps").first().locator("a");
  const verify=page.locator(".package-match .source-evidence p").filter({hasText:"After updating"}).locator("a");
  assert((await verify.getAttribute("href")).endsWith("/lib.js#L7"));
  assert.equal(await trace.count(),3);
  assert.match(await trace.first().innerText(),/app\.js.*main/);
  assert((await trace.first().getAttribute("href")).endsWith("/app.js#L8"));
  assert((await trace.last().getAttribute("href")).endsWith("/lib.js#L7"));
  await page.getByText(/Update sample to 1.0.1 in package.json/).waitFor();
  await page.locator(".inventory summary").click();
  await page.getByRole("searchbox",{name:"Filter dependencies"}).fill("sample");
  await page.locator(".release-list").getByText(/Advisory match/).waitFor();
  await page.locator(".release-list .usage-details > summary").click();
  // The details toggle event mounts the evidence asynchronously.
  const inventorySteps=page.locator(".release-list .call-steps a");
  await inventorySteps.first().waitFor();
  assert.equal(await inventorySteps.count(),4);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  const liveURL = page.url();
  job.report_url = "/report";
  hosted = { ...saved, mode: "model", model: "openrouter:openrouter/free",
    sections: [{id:"overview", claims:[{text:"A checked explanation.", fact_ids:[saved.facts[0].id]}]}] };
  await page.reload();
  await page.locator(".auto-summary").getByText(/A checked explanation/).waitFor();
  assert.equal(await page.locator("#key").count(), 0);
  const exportMenu = page.getByRole("button",{name:"Save & export"});
  assert.equal(await exportMenu.getAttribute("aria-expanded"),"false");
  await exportMenu.click();
  assert.equal(await exportMenu.getAttribute("aria-expanded"),"true");
  const exported = page.waitForEvent("download");
  await page.getByRole("button", {name:"JSON", exact:true}).click();
  const copy = JSON.parse(readFileSync(await (await exported).path(), "utf8"));
  assert.equal(copy.sections[0].claims[0].text, "A checked explanation.");
  hosted.sections[0].claims[0].fact_ids = ["missing"];
  await page.goto(liveURL);
  await page.locator('.enhance[data-ready="true"]').waitFor();
  await page.getByText("Code summary · TextRank").waitFor();
  delete job.report_url;
  await page.getByText("Advanced writing options").click();
  assert(requests.at(-1).refresh);
  await page.locator(".enhance button").click();
  await page.fill("#key", "mock-provider-token");
  await page.check("#remember");
  await page.fill("#model", "demo/billable");
  await page.locator(".write-form button[type=submit]").click();
  await page.getByText(/No requests were sent/).waitFor();
  assert.equal(answers.length, 0);
  await page.fill("#model", "demo/first-model:free");
  await page.locator(".write-form button[type=submit]").click();
  await page.getByText("Carry on writing", { exact: true }).waitFor();
  assert.equal(await page.evaluate(() => localStorage.getItem("plumb:key:openrouter")), "mock-provider-token");
  await page.getByRole("button", { name: "Forget key", exact: true }).click();
  await page.getByText("Key removed from this browser.", { exact: true }).waitFor();
  assert.equal(await page.locator("#key").inputValue(), "");
  assert.equal(await page.evaluate(() => localStorage.getItem("plumb:key:openrouter")), null);
  await page.fill("#key", "mock-provider-token");
  await page.fill("#model", "demo/second-model:free");
  await page.getByText("Carry on writing", { exact: true }).click();
  await page.locator(".enhance").waitFor({ state: "detached" });
  assert.equal(answers.length, 1);
  assert(answers[0].answers.every((a) => JSON.parse(a.text).claims[0].text === "demo/second-model:free"));
  assert(!JSON.stringify(requests).includes("mock-provider-token"));
  assert.deepEqual(errors, []);
  console.log("All gallery reports, fresh analysis, commit comparison, impact, search and mobile width passed.");
} finally {
  await browser.close();
}
