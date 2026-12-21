// Repository-level public data is kept separate from the selected revision.
import { githubFile, githubIssue, h } from "./common.js";

export function reciprocalImports(imports) {
  const targets = new Map();
  const pairs = [];
  for (const link of imports) {
    if (link.source === link.target) continue;
    if (!targets.has(link.source)) targets.set(link.source, new Map());
    const seen = targets.get(link.source);
    if (seen.has(link.target)) continue;
    seen.set(link.target, link);
    const reverse = targets.get(link.target)?.get(link.source);
    if (reverse) pairs.push([reverse, link]);
  }
  return pairs;
}

function importReview(ctx) {
  const pairs = reciprocalImports(ctx.views.imports || []);
  if (!pairs.length) return null;
  return h("details", {class:"coupling"},
    h("summary", {text: pairs.length + " mutual import " + (pairs.length === 1 ? "pair" : "pairs")}),
    h("p", {class:"note", text:"Both files import each other. Check initialization order and whether shared types belong in a third module. Type-only imports can be harmless."}),
    pairs.slice(0, 10).map(pair => h("div", {}, pair.map(({source,line}, i) => [
      i ? " ↔ " : null,
      h("a",{href:githubFile(ctx.repo,source,line), text:source + (line ? " L"+line : "")})
    ]))),
    pairs.length > 10 ? h("small",{text:"First 10 pairs in the report."}) : null);
}

export function publicItems(data, advisories) {
  if (!Array.isArray(data)) throw Error("Unexpected response");
  return data.filter(item => item && (advisories
    ? item.state === "published" && !item.withdrawn_at && /^GHSA-[a-z0-9-]{14}$/i.test(item.ghsa_id)
    : !item.pull_request && item.state === "open" && Number.isSafeInteger(item.number))).slice(0, 4);
}

function feed(repo, base, advisories) {
  const url = base + (advisories ? "/security/advisories" : "/issues");
  const list = h("div", {class:"feed-list", "aria-live":"polite"});
  const panel = h("div", {class:"feed"},
    h("a", {href:url, class:"feed-title", text:advisories ? "Security advisories ↗" : "Open issues ↗"}), list);
  const query = advisories
    ? "security-advisories?state=published&sort=published&direction=desc&per_page=10"
    : "issues?state=open&sort=updated&direction=desc&per_page=50";
  function row(item) {
    const href = advisories ? url+"/"+item.ghsa_id : githubIssue(repo,item.number);
    const badge = advisories ? item.severity || "Advisory" : "#"+item.number;
    const fixed = advisories && [...new Set((item.vulnerabilities || []).flatMap(v =>
      v?.patched_versions && v.package?.name ? [v.package.name+" "+v.patched_versions] : []))];
    return h("a", {href, class:"feed-item"},
      h("span",{class:"feed-label",text:badge}),
      h("span",{},h("span",{text:advisories ? item.summary : item.title}),
        advisories ? h("small",{text:[item.cve_id || item.ghsa_id, fixed.length ? "Patched in "+fixed.slice(0,2).join(", ") : ""].filter(Boolean).join(" · ")}) : null));
  }
  async function load() {
    list.replaceChildren("Checking GitHub…");
    const controller = new AbortController();
    const timer = setTimeout(()=>controller.abort(),10000);
    try {
      const response = await fetch("https://api.github.com/repos/"+repo.owner+"/"+repo.name+"/"+query,
        {signal:controller.signal, credentials:"omit", referrerPolicy:"no-referrer"});
      if (!response.ok) throw Error("Unavailable");
      const items = publicItems(await response.json(), advisories);
      list.replaceChildren(...(items.length ? items.map(row) : [
        advisories ? "No active advisories in the latest results." : "No issues in the latest results."
      ]));
    } catch {
      list.replaceChildren("Unavailable. Open GitHub directly or retry.");
    } finally {
      clearTimeout(timer);
    }
  }
  return {panel,load};
}

export function review(ctx, live) {
  const {repo} = ctx;
  const local = importReview(ctx);
  if (repo.owner === "local" || ![repo.owner,repo.name].every(s=>/^[\w.-]+$/.test(s) && !/^\.+$/.test(s))) return local;
  const base = "https://github.com/"+repo.owner+"/"+repo.name;
  const feeds = [feed(repo,base,false),feed(repo,base,true)];
  const check = h("button",{type:"button",class:"pill",text:"Check GitHub",onclick:refresh});
  async function refresh() {
    check.disabled = true;
    await Promise.all(feeds.map(f=>f.load()));
    check.textContent = "Refresh";
    check.disabled = false;
  }
  if (live) refresh();
  return h("div",{},local,
    h("div",{class:"check-row"},h("span",{class:"note",text:"Latest public reports from GitHub. Advisories may apply to other versions. No vulnerability scan is performed."}),check),
    h("div",{class:"feeds"},feeds.map(f=>f.panel)));
}
