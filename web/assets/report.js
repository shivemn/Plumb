// The report page: reads reports/<owner>__<name>.json and draws it, or, with
// ?job=<id>, follows a job on Plumb's server (see job.js).
// Short text first; diagrams, traces and tables carry the detail, and every
// sentence has a small count that opens the files behind it.
import {
  append,
  bobShape,
  getJSON,
  githubCommit,
  githubFile,
  githubFolder,
  githubIssue,
  h,
  lines,
  modelName,
  niceDate,
  pathText,
  plural,
  shell,
  rich,
  whenSeen,
} from "./common.js";

import {architecturePath, design, moduleMap} from "./architecture.js";
import {examples} from "./examples.js";
import {review} from "./review.js";
import {icon} from "./art.js";
import {localSummary} from "./summary.js";
import {stored} from "./library.js";
import {explorer, exportsFor} from "./explore.js";

const ORDER = ["structure", "system", "flow", "entry_points", "api", "hot_spots", "contribute", "gaps"];
const TITLES = {
  system: "System architecture",
  flow: "Request flow",
  api: "Public API",
  entry_points: "Entry points",
  structure: "Code map",
  hot_spots: "Hot spots",
  contribute: "How to contribute",
  gaps: "Analysis limits",
};

const root = document.getElementById("app");

start().catch((error) => {
  console.error(error);
  root.replaceChildren(shell(h("div", { class: "wrap" }, h("p", { class: "status" }, "This report could not be loaded. ", h("a", { href: "./", text: "Explain another repo" })))));
});

async function start() {
  const params = new URLSearchParams(location.search);
  if (params.has("saved")) {
    const copy = await stored(params.get("saved"));
    if (!copy) {
      root.replaceChildren(shell(h("p", { class: "wrap" }, "This report is saved in another browser or has been removed. ", h("a", { href: "./", text: "Return home" }))));
      return;
    }
    return show(root, render(copy.report, { saved: copy.url }));
  }
  if (params.get("job")) {
    const { showJob } = await import("./job.js");
    return showJob(params.get("job"));
  }
  const slug = (params.get("r") || params.get("repo") || "").replace("/", "__");
  if (!/^[\w.-]+__[\w.-]+$/.test(slug)) {
    location.replace("./");
    return;
  }
  const report = await getJSON(`reports/${slug}.json`);
  document.title = `${report.repo.owner}/${report.repo.name} · Plumb`;
  show(root, render(report, {snapshot:true}));
}

// Put a rendered report on the page and wire up its moving parts.
export function show(into, node) {
  into.replaceChildren(node);
  wireSpine();
  if (!sourcesWired) {
    wireSources();
    sourcesWired = true;
  }
  if (location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView();
}

// New analyses include a source-linked tour. Older snapshots can still use
// their manifest, API and workflow evidence without requesting another job.
function readingPath(ctx, claims, description, id = "tour", title = "file guide") {
  function evidenceLabel(index) {
    if (id === "calls") return (index % 2 ? "Target " : "Call ") + (1 + Math.floor(index / 2));
    if (id === "rules") return index ? "Logic" : "Function";
    return "";
  }
  const roles = {
    "Dockerfile":"Inspect the container image and launch instructions.",
    "compose.yaml":"Check the services that run together.",
    "docker-compose.yml":"Check the services that run together.",
    "package.json":"Review package metadata, scripts and dependencies.",
    "pyproject.toml":"Review Python packaging and tool configuration.",
    "pom.xml":"Inspect Maven modules and dependencies.",
    "render.yaml":"Review hosting and service settings.",
    "go.mod":"Check Go module requirements.",
    "Cargo.toml":"Inspect Rust package and workspace settings.",
  };
  const rows = claims?.length ? claims : [...ctx.facts.values()]
    .filter(f => f.topic === "build" && f.evidence.some(e => e.path))
    .sort((a,b) => Number(a.statement.startsWith("GitHub Actions")) - Number(b.statement.startsWith("GitHub Actions"))).slice(0, 8)
    .map(f => {
      const name = f.evidence.find(e=>e.path).path.split("/").pop();
      const workflow = "Inspect the " + name.split(".")[0] + " workflow and its triggers.";
      const text = f.statement.startsWith("GitHub Actions") ? workflow
        : Object.hasOwn(roles,name) ? roles[name] : "Inspect the build or deployment settings.";
      return {text, fact_ids:[f.id]};
    });
  const entries = [];
  for (const claim of rows) {
    const files = claim.fact_ids.flatMap(id => ctx.facts.get(id)?.evidence || []).filter(e => e.path);
    if (!files.length) continue;
    entries.push(h("li", {}, h("span", {text:claim.text}), h("div", {}, files.map((e,index) =>
      h("a", {href:githubFile(ctx.repo,e.path,e.start_line,e.end_line)},
        evidenceLabel(index) ? h("small",{text:evidenceLabel(index)}) : null, pathText(e.path),
        e.start_line ? h("small",{text:"L"+e.start_line}) : null)))));
  }
  if (!entries.length) return null;
  const list = h("ol", {class:"tour-list"}, entries);
  const status = h("span",{class:"note",role:"status"});
  const filter = h("input",{class:"filter",type:"search","aria-label":description ? "Filter " + title : "Filter the file guide",
    placeholder:"Filter by path or topic",oninput:()=>{
      const q = filter.value.trim().toLowerCase();
      for (const row of entries) row.hidden = !row.textContent.toLowerCase().includes(q);
      const count = entries.filter(row=>!row.hidden).length;
      status.textContent = !q ? "" : count ? plural(count,"match","matches") : "No matches. Try another path.";
      if (!q) collapse();
      more.hidden = Boolean(q) || entries.length <= 4;
    }});
  function collapse() {
    for (const [i,row] of entries.entries()) row.hidden = i >= 4;
    more.textContent = "Show all " + entries.length;
    more.setAttribute("aria-expanded","false");
  }
  const more = h("button",{type:"button",class:"more-text", onclick:()=>{
    if (more.getAttribute("aria-expanded")==="true") return collapse();
    for (const row of entries) row.hidden=false;
    more.textContent="Show fewer";
    more.setAttribute("aria-expanded","true");
  }});
  collapse();
  return h("div",{},description ? h("p",{class:"note",text:description}) : null,
    entries.length > 4 ? h("div",{class:"tour-search"},filter,status) : null,list,entries.length > 4 ? more : null);
}

function summaryNode(ctx, summary) {
  // Older snapshots lack a README purpose and start with a generic type guess.
  const intro = ctx.snapshot && examples[ctx.repo.owner+"/"+ctx.repo.name]?.[1];
  if (intro && summary.claims[0]?.text.includes(" looks like a ")) {
    return h("div",{class:"auto-summary"},
      h("p",{class:"in-short",text:intro}),
      h("details",{class:"summary-details"},h("summary",{text:"Source summary"}),
        h("div",{},prose(ctx,summary.claims))));
  }
  return h("div", {class:"auto-summary", "aria-live":"polite"},
    h("strong", {class:"note", text:summary.title}),
    h("p", {class:"in-short"}, prose(ctx, summary.claims, 1)));
}

export function render(report, options = {}) {
  document.title = report.repo.owner + "/" + report.repo.name + (options.saved ? " · Saved" : "") + " · Plumb";
  const ctx = { snapshot:options.snapshot, repo: report.repo, facts: new Map(report.facts.map((f) => [f.id, f])), views: report.views || { stats: [] }, kind: report.kind };
  let summary = report.sections.find(s => s.id === "explanation");
  if (!summary && report.mode === "analysis") {
    summary = localSummary(report);
    if (summary.claims.length) report.sections.unshift(summary);
  }
  const summaryBox = summary?.claims.length ? summaryNode(ctx, summary) : null;
  // Keep focus, the current explorer tab and unsaved questions during enrichment.
  if (options.onSummary && summaryBox) options.onSummary(next => {
    const index = report.sections.findIndex(s => s.id === "explanation");
    report.sections[index] = next;
    summaryBox.replaceWith(summaryNode(ctx, next));
  });
  const claimsBy = new Map(report.sections.map((s) => [s.id, s.claims]));
  const sections = [];
  const primary = [];
  const showSection = s => h("section", {class:"section",id:s.id,"aria-labelledby":s.id+"-h"},
    h("h2",{id:s.id+"-h"},s.glyph ? icon(s.glyph) : null,s.title),s.node);
  const reports = review(ctx,!options.snapshot && !options.saved);
  ctx.workspace = Boolean(claimsBy.get("workspace")?.length);
  for (const [id, title, note] of [
    ["workspace", "Workspace packages", "Tracked package manifests matched by workspace configuration. A dependency declaration alone does not establish a runtime call."],
    ["calls", "Cross-file calls", "Each arrow follows a direct call to a definition in another file. The links show each call site and its target. These are selected static paths."],
    ["rules", "Decisions and calculations", "Selected conditions, early exits and calculations. Each pair of links shows the function and the relevant lines. Other branches may give different results."],
  ]) {
    const rows = claimsBy.get(id);
    if (!rows?.length) continue;
    const node = readingPath(ctx, rows, note, id, title);
    if (node) sections.push({id,title,node});
  }
  const tour = readingPath(ctx, claimsBy.get("tour"));
  for (const id of ORDER) {
    const node = SECTION[id](ctx, claimsBy.get(id) || [], report);
    if (!node) continue;
    if (id==="structure" || id==="system") primary.push({id,title:TITLES[id],node,glyph:id==="structure"?"stack":"network"});
    else sections.push({id,title:TITLES[id],node});
  }
  if (reports) primary.push({id:"review",title:"Issues & security",node:reports,glyph:"bolt"});
  if (tour) sections.push({id:"tour", title:"File guide", node:tour});
  const stats = ctx.views.stats.filter(s=>["Language","Source files","Lines of code"].includes(s.label));
  const overview = claimsBy.get("overview") || [];
  const purpose = !summaryBox && claimsBy.get("tour")?.find(c=>c.text.startsWith("The README says"));

  return shell(h(
    "div",
    { class: "wrap" },
    h(
      "section",
      { class: "report-top" },
      h("h1", {class:"repo-title"}, icon("repo"), h("span",{},h("span",{class:"owner",text:report.repo.owner+" / "}),report.repo.name)),
      h(
        "p",
        { class: "commit" },
        stats.map(s => [s.value, s.label==="Language" ? " · " : s.label==="Source files" ? " files · " : " lines · "]),
        h("a", { href: githubCommit(report.repo, report.repo.commit), class: "mono", text: report.repo.commit.slice(0, 7) }),
        options.saved ? " · Saved on this device" : options.snapshot ? " · Example snapshot" : "",
        report.written_at ? " · "+niceDate(report.written_at) : "",
        report.mode === "analysis" ? "" : " · AI interpretation by "+modelName(report.model),
        options.snapshot ? h("a",{class:"refresh",href:"./?repo="+encodeURIComponent(report.repo.owner+"/"+report.repo.name),text:"Analyze latest →"}) : null,
      ),
      h("button",{type:"button",class:"export-toggle pill","aria-expanded":"false",text:"Save & export",
        onclick:event=>{
          const btn=event.currentTarget;
          btn.setAttribute("aria-expanded",String(btn.getAttribute("aria-expanded")!=="true"));
        }}),
      exportsFor(report, options.saved),
    ),
    h(
      "div",
      { class: "layout" },
      h(
        "nav",
        { class: "spine", "aria-label": "Contents" },
        h("span", { class: "bob", "aria-hidden": "true" }, bobShape()),
        h("a", { href: "#top-summary", text: "Overview" }),
        primary.map(s => h("a",{href:"#"+s.id,text:s.title})),
        h("a",{href:"#explore",text:"Explore"}),
        sections.map((s) => h("a", { href: `#${s.id}`, text: s.title })),
        h(
          "div",
          { class: "tools" },
          options.download ? h("a", { class: "pill", href: options.download.href, download: options.download.name, text: options.download.text }) : null,
          h("a", { class: "pill", href: `https://github.com/${report.repo.owner}/${report.repo.name}`, text: "Open on GitHub" }),
        ),
      ),
      h(
        "main",
        { class: "report", id: "main" },
        h(
          "section",
          { id: "top-summary", "aria-label": "Overview" },
          summaryBox || h("p",{class:"in-short"},prose(ctx,purpose ? [purpose] : overview,1)),
        ),
        h("div",{class:"blueprint"},primary.map(showSection)),
        explorer(report, ids=>sources(ctx,ids)),
        options.lead || null,
        sections.map(showSection),
      ),
    ),
  ));
}


let spineController;
let sourcesWired = false;

// The bob slides along the contents to the section in view.
function wireSpine() {
  const spine = document.querySelector(".spine");
  const bob = spine?.querySelector(".bob");
  const links = [...(spine?.querySelectorAll("a[href^='#']") || [])];
  const targets = links.map((a) => document.getElementById(a.getAttribute("href").slice(1))).filter(Boolean);
  spineController?.abort();
  spineController = new AbortController();
  const { signal } = spineController;
  const select = h("select", { "aria-label": "Jump to section" },
    links.map(a => h("option", { value: a.hash.slice(1), text: a.textContent })));
  select.addEventListener("change", () => {
    const section = document.getElementById(select.value);
    if (!section) return;
    history.replaceState(null, "", "#" + section.id);
    section.tabIndex = -1;
    section.focus({ preventScroll: true });
    section.scrollIntoView({block: "start"});
  });
  const github = spine.querySelector(".tools a:last-child");
  spine.append(h("div", { class: "section-picker" },
    h("label", {}, "Jump to", select),
    h("a", { href: github.href, text: "GitHub ↗", "aria-label": "Open repository on GitHub" })));
  const mark = (id) => {
    if (select !== document.activeElement) select.value = id;
    for (const a of links) {
      const on = a.getAttribute("href") === `#${id}`;
      a.setAttribute("aria-current", on ? "true" : "false");
      if (on && bob) bob.style.transform = `translateY(${a.offsetTop + a.offsetHeight / 2 - 8}px)`;

    }
  };
  // The current section is the last one whose top has passed a third of the
  // way down the window. Short sections at the end may never get there, so
  // at the bottom of the page the last section is current.
  let current = "";
  let queued = false;
  const update = () => {
    queued = false;
    if (!targets.length) return;
    const line = innerHeight / 3;
    let id = targets[0].id;
    let lastTop = -Infinity;
    for (const t of targets) {
      const top = t.getBoundingClientRect().top;
      if (top <= line && (top !== lastTop || location.hash === "#"+t.id)) id = t.id;
      lastTop = top;
    }
    const root = document.documentElement;
    if (root.scrollTop > 0 && root.scrollTop + innerHeight >= root.scrollHeight - 4) id = targets.at(-1).id;
    if (id !== current) {
      current = id;
      mark(id);
    }
  };
  const later = () => {
    if (!queued) {
      queued = true;
      requestAnimationFrame(update);
    }
  };
  addEventListener("scroll", later, { passive: true, signal });
  addEventListener("resize", later, { signal });
  addEventListener("hashchange", later, { signal });
  select.addEventListener("blur", () => { if (current) select.value = current; });
  update();
}

// One source list open at a time; Escape or a click elsewhere closes it.
function wireSources() {
  document.addEventListener("toggle", (event) => {
    const opened = event.target;
    if (!(opened instanceof HTMLDetailsElement) || !opened.classList.contains("src") || !opened.open) return;
    for (const other of document.querySelectorAll("details.src[open]")) if (other !== opened) other.open = false;
    // Keep the list on screen: near the end of a line it would run off the right edge.
    const pop = opened.querySelector(".pop");
    if (!pop || getComputedStyle(pop).position === "fixed") return;
    pop.style.left = "";
    const over = pop.getBoundingClientRect().right - (document.documentElement.clientWidth - 16);
    if (over > 0) pop.style.left = `${-8 - over}px`;
  }, true);
  document.addEventListener("click", (event) => {
    if (!event.target.closest("details.src")) for (const d of document.querySelectorAll("details.src[open]")) d.open = false;
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") for (const d of document.querySelectorAll("details.src[open]")) {
      d.open = false;d.querySelector("summary").focus();
    }
  });
}

function fragment(children) {
  return append(document.createDocumentFragment(), [children]);
}

// Sentences run together as prose, each followed by its source count.
// Past `limit`, the rest wait behind "Read more".
function prose(ctx, claims, limit = 3) {
  const sentence = (c, i) => [i ? " " : "", rich(c.text), sources(ctx, c.fact_ids)];
  const shown = claims.slice(0, limit).map(sentence);
  const rest = claims.slice(limit);
  if (!rest.length) return shown;
  const more = h("button", {
    type: "button",
    class: "more-text",
    text: `Read ${plural(rest.length, "more sentence")}`,
    onclick: () => more.replaceWith(h("span", { class: "extra" }, rest.map((c, i) => sentence(c, i + 1)))),
  });
  return [shown, " ", more];
}

function sources(ctx, factIds) {
  const seen = new Set();
  const links = [];
  const said = [];
  for (const id of factIds) {
    const fact = ctx.facts.get(id);
    if (!fact) continue;
    said.push(fact.statement);
    for (const ev of fact.evidence) {
      const key = JSON.stringify(ev);
      if (seen.has(key)) continue;
      seen.add(key);
      links.push(evidenceLink(ctx, ev));
    }
  }
  if (!links.length) return null;
  return h(
    "details",
    { class: "src" },
    h("summary", { "aria-label": `${plural(links.length, "source")}`, text: String(links.length) }),
    h("div", { class: "pop", role: "group", "aria-label": "Sources" }, links, h("span", { class: "said", text: `From: ${said.join(" · ")}` })),
  );
}

function evidenceLink(ctx, ev) {
  if (ev.kind === "commit") return h("a", { href: githubCommit(ctx.repo, ev.sha), text: `commit ${ev.sha.slice(0, 7)}` });
  if (ev.kind === "issue") return h("a", { href: githubIssue(ctx.repo, ev.number), text: `#${ev.number}` });
  return h("a", { href: githubFile(ctx.repo, ev.path, ev.start_line, ev.end_line) }, pathText(ev.path), ev.start_line ? h("span", { text: `  ${lines(ev.start_line, ev.end_line)}` }) : null);
}

function placeLink(ctx, place, text) {
  return h("a", { href: githubFile(ctx.repo, place.path, place.line) }, text || pathText(place.path));
}

function drawer(label, content) {
  return h("details", { class: "drawer" }, h("summary", { text: label }), h("div", { class: "inner" }, content));
}

function table(head, rows) {
  const body=h("tbody");
  const status=h("p",{class:"note","aria-live":"polite"});
  const more=h("button",{class:"pill",type:"button",text:"Show more",onclick:()=>{limit+=30;draw();}});
  let limit=30;
  const field=h("input",{class:"filter",type:"search",placeholder:"Filter by name or file","aria-label":"Filter by name or file",oninput:()=>{limit=30;draw();}});
  function draw(){
    const q=field.value.trim().toLowerCase();
    const shown=rows.filter(row=>!q||row.textContent.toLowerCase().includes(q));
    body.replaceChildren(...shown.slice(0,limit));
    status.textContent=Math.min(limit,shown.length)+" of "+shown.length+(q?" matches":" entries");
    more.hidden=limit>=shown.length;
  }
  draw();
  return h("div",{},field,status,h("div",{class:"table-wrap"},h("table",{},h("thead",{},h("tr",{},head.map(text=>h("th",{text})))),body)),more);
}

const SECTION = {
  system(ctx, claims) {
    const view = ctx.views.system;
    const drawable = view?.parts.length;
    const modules = moduleMap(ctx);
    const routes = ctx.views.routes || [];
    const fallback = routes[0]?.place || ctx.views.api?.[0]?.place;
    const description = design(ctx.kind,ctx.views,ctx.workspace);
    return fragment([
      h("div",{class:"design-label",text:description}),
      architecturePath(ctx),
      drawable ? systemFigure(ctx,view) : modules,
      drawable && modules ? drawer("Module dependencies", modules) : null,
      !drawable && !modules && fallback ? h("p",{}, "Entry point ", placeLink(ctx,fallback)) : null,
      !drawable && !modules && !claims.length ? h("p",{class:"note",text:"The source does not establish connections between components."}) : null,
      claims.length ? drawer("Architecture evidence",h("p",{class:"prose"},prose(ctx,claims))) : null,
    ]);
  },

  flow(ctx, claims) {
    const flows = ctx.views.flows || [];
    if (!flows.length && !claims.length) return null;
    const [first, ...rest] = flows;
    return fragment([
      claims.length ? h("p", { class: "prose" }, prose(ctx, claims)) : null,
      first ? trace(ctx, first) : null,
      rest.length ? drawer(`Show ${plural(rest.length, "more trace")}`, rest.map((f) => trace(ctx, f))) : null,
      ctx.views.flows_traced ? h("p", { class: "note", text: `${plural(ctx.views.flows_traced, "route")} traced. Calls are followed only where imports or declared types say where they go.` }) : null,
    ]);
  },

  api(ctx, claims) {
    const names = ctx.views.api || [];
    if (!names.length && !claims.length) return null;
    const rows = names.map((n) =>
      h("tr", {}, h("td", {}, h("code", { text: n.kind === "function" ? `${n.name}(${n.signature})` : n.name })), h("td", { class: "tag", text: n.kind }), h("td", {}, rich(n.summary || "")), h("td", {}, placeLink(ctx, n.place))),
    );
    return fragment([
      claims.length ? h("p", { class: "prose" }, prose(ctx, claims)) : null,
      names.length ? drawer(`${plural(names.length, "public name")}${ctx.views.api_root ? `, from ${ctx.views.api_root}` : ""}`, table(["Name", "Kind", "What it does", "Defined in"], rows)) : null,
    ]);
  },

  entry_points(ctx, claims) {
    const routes = ctx.views.routes || [];
    if (!routes.length && !claims.length) return null;
    const counts = new Map();
    for (const r of routes) counts.set(r.kind, (counts.get(r.kind) || 0) + 1);
    const label = [...counts].map(([k, n]) => plural(n, k.startsWith("HTTP") ? k : k.toLowerCase())).join(", ");
    const rows = routes.map((r) => h("tr", {}, h("td", {}, h("code", { text: r.name }), r.framework ? h("span", { class: "tag", text: `  ${r.framework}` }) : null), h("td", { class: "tag", text: r.kind }), h("td", {}, placeLink(ctx, r.place))));
    return fragment([
      claims.length ? h("p", { class: "prose" }, prose(ctx, claims)) : null,
      routes.length ? drawer(`${label}`, table(["Name", "Kind", "Where"], rows)) : null,
    ]);
  },

  structure(ctx, claims) {
    const map = ctx.views.code_map;
    if (!map && !claims.length) return null;
    return fragment([
      map ? codeMap(ctx, map) : null,
      claims.length ? (map ? drawer("Structure notes",h("p",{},prose(ctx,claims))) : h("p",{},prose(ctx,claims))) : null,
    ]);
  },

  hot_spots(ctx, claims) {
    const spots = (ctx.views.hot_spots || []).slice(0, 5);
    if (!spots.length && !claims.length) return null;
    const most = Math.max(1, ...spots.map((s) => s.commits));
    const list = h(
      "ul",
      { class: "hot-list" },
      spots.map((s) =>
        h(
          "li",
          {},
          h("a", { href: githubFile(ctx.repo, s.path), title: s.changes_with.length ? `Often changes with ${s.changes_with.join(", ")}` : "" }, pathText(s.path)),
          h("span", { class: "bar", style: `width:${Math.max(6, (s.commits / most) * 100)}%` }),
          h("span", { class: "n", text: String(s.commits) }),
        ),
      ),
    );
    return fragment([
      claims.length ? h("p", { class: "prose" }, prose(ctx, claims)) : null,
      spots.length ? list : null,
      spots.length && ctx.views.window ? h("p", { class: "note", text: `Commits per file between ${ctx.views.window}.` }) : null,
    ]);
  },

  contribute(ctx, claims) {
    if (!claims.length) return null;
    return h("ol", { class: "steps-list" }, claims.slice(0, 5).map((c) => h("li", {}, rich(c.text), sources(ctx, c.fact_ids))));
  },

  gaps(ctx, _claims, report) {
    const gaps = ctx.views.gaps || [];
    const removed = report.removed.filter((r) => r.text);
    if (!gaps.length && !removed.length) return null;
    return fragment([
      gaps.length ? h("ul", { class: "gaps" }, gaps.map((g) => h("li", {}, h("strong", { text: `${g.title}. ` }), g.detail))) : null,
      removed.length
        ? drawer(
            `${plural(removed.length, "sentence")} removed because the facts did not support ${removed.length === 1 ? "it" : "them"}`,
            h("ul", { class: "gaps removed" }, removed.map((r) => h("li", {}, rich(r.text), h("span", { class: "why", text: r.reason })))),
          )
        : null,
    ]);
  },
};

// System diagram: callers, what runs from the repo, then what it uses.
function systemFigure(ctx, view) {
  // Compose containers can be callers or dependencies. Keep their declared links.
  const links = view.links;
  const endpoints = new Set(links.flatMap(l=>[l.source,l.target]));
  const parts = view.parts.filter(p=>p.role!=="container" || endpoints.has(p.name) || !links.length);
  const sources = new Set(links.map(l=>l.source));
  const targets = new Set(links.map(l=>l.target));
  const callers = [...sources].filter(n=>n==="Clients" ||
    (!targets.has(n) && parts.some(p=>p.name===n && p.role==="container")));
  const services = parts.filter(p=>p.role==="service").map(p=>p.name);
  for (const source of sources) if (!callers.includes(source) && !services.includes(source)) services.push(source);
  const others = parts.filter(p=>!callers.includes(p.name) && !services.includes(p.name)).map(p=>p.name);
  const columns = [callers,services,others];
  const partBy = new Map(parts.map(p=>[p.name,p]));
  const W = [85,137,122];
  let width=10;
  const X=columns.map((names,i)=>{
    const start=width;
    if (names.length) width+=W[i]+34;
    return start;
  });
  width-=24;
  const boxH = 66;
  const gap = 22;
  const top = 50;
  const tallest = Math.max(1, ...columns.map((c) => c.length));
  const height = top + tallest * (boxH + gap) + 4;

  const pos = new Map();
  columns.forEach((names, col) => {
    const offset = top + ((tallest - names.length) * (boxH + gap)) / 2;
    names.forEach((name, i) => pos.set(name, { x: X[col], y: offset + i * (boxH + gap), w: W[col], h: boxH }));
  });

  const canvas = h("div", { class: "canvas", style: `width:${width}px;height:${height}px` });
  ["Callers", "Application", "Dependencies"].forEach((text, col) => {
    if (columns[col].length) canvas.append(h("div", { class: "col-label", style: `left:${X[col]}px`, text }));
  });
  const ns = "http://www.w3.org/2000/svg";
  const layer = document.createElementNS(ns, "svg");
  layer.setAttribute("class", "links");
  layer.setAttribute("width", String(width));
  layer.setAttribute("height", String(height));
  layer.setAttribute("aria-hidden", "true");
  layer.innerHTML = '<defs><marker id="tip" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="tip" d="M0 0L10 5L0 10z"/></marker></defs>';
  canvas.append(layer);

  const drawn = new Set();
  let index = 0;
  for (const link of links) {
    const a = pos.get(link.source);
    const b = pos.get(link.target);
    const key = `${link.source}>${link.target}`;
    if (!a || !b || drawn.has(key)) continue;
    drawn.add(key);
    if (a.x === b.x) {
      // Same-column dependencies loop through the gutter, outside the boxes.
      const x=a.x+a.w;
      const path=document.createElementNS(ns,"path");
      path.setAttribute("d",`M${x} ${a.y+30} C${x+19} ${a.y+30} ${x+19} ${b.y+36} ${x} ${b.y+36}`);
      path.setAttribute("marker-end","url(#tip)");
      if(link.label==="inferred") path.classList.add("inferred");
      layer.append(path);
      continue;
    }
    const x1 = a.x + a.w;
    const y1 = a.y + a.h / 2;
    const x2 = b.x - 4;
    const y2 = b.y + b.h / 2;
    const mid = (x1 + x2) / 2;
    const path = document.createElementNS(ns, "path");
    path.setAttribute("d", `M${x1} ${y1} C${mid} ${y1}, ${mid} ${y2}, ${x2} ${y2}`);
    path.setAttribute("marker-end", "url(#tip)");
    path.style.setProperty("--i", String(index++));
    if(link.label==="inferred") path.classList.add("inferred");
    layer.append(path);
  }

  const detail = h("div", { "aria-live": "polite" });
  const describe = { container:"Container", service: "Service", store: "Storage", outside: "External", monitoring: "Monitoring", callers: "HTTP" };
  let i = 0;
  for (const [name, p] of pos) {
    const part = partBy.get(name);
    const role = name === "Clients" ? "callers" : part?.role || "service";
    const box = h(
      "button",
      {
        type: "button",
        class: `part ${role}`,
        style: `left:${p.x}px;top:${p.y}px;width:${p.w}px;height:${p.h}px;--i:${i++}`,
        "aria-pressed": "false",
        onclick: (event) => {
          for (const b of canvas.querySelectorAll(".part")) b.setAttribute("aria-pressed", "false");
          event.currentTarget.setAttribute("aria-pressed", "true");
          detail.replaceChildren(partDetail(ctx, name, part, links));
        },
      },
      h("span", {}, h("b", { text: name }), h("small", { text: describe[role] || "" })),
    );
    canvas.append(box);
  }
  const figure = h("div", { class: "diagram", role: "group", "aria-label": "Diagram of how the parts connect. Select a part to see where it was found." }, canvas);
  // Wider than a phone: fade the cut edge until it has been scrolled to.
  const edges = () => {
    const more = figure.scrollWidth - figure.clientWidth;
    figure.classList.toggle("more-right", more > 2 && figure.scrollLeft < more - 2);
    figure.classList.toggle("more-left", figure.scrollLeft > 2);
  };
  figure.addEventListener("scroll", edges, { passive: true });
  addEventListener("resize", edges);
  queueMicrotask(() => {
    edges();
    for (const path of layer.querySelectorAll("path[d]")) if (path.getTotalLength) path.style.setProperty("--len", String(Math.ceil(path.getTotalLength())));
    whenSeen(figure, () => figure.classList.add("drawn"));
  });
  return h(
    "div",
    { class: "figure" },
    figure,
    h("div", { class: "legend" }, h("span", {}, h("i"), "Service"), h("span", {}, h("i", { class: "store" }), "Stores data"), h("span", {}, h("i", { class: "outside" }), "Outside this repo"), h("span", { class: "legend-hint", text: "Select a part to see where it was found." }), h("span", { class: "swipe-hint", text: "Swipe the diagram sideways to see all of it." })),
    links.length ? null : h("p",{class:"note",text:"Detected components. No connections were resolved."}),
    !links.some(l=>l.label==="inferred") ? null : h("p", { class: "note", text: "Dotted links are inferred and may be optional." }),
    detail,
    links.length ? drawer("Connections · "+links.length,
      links.map(l=>h("div",{class:"connection"},l.source+" → "+l.target+" · "+l.label+" ",
        l.place ? placeLink(ctx,l.place) : null))) : null,
  );
}

function partDetail(ctx, name, part, links) {
  const uses = links.filter((l) => l.source === name);
  if (!part) {
    return h("div", { class: "part-detail reveal-in" }, h("b", { text: name }), uses.length ? ` calls ${uses.map((l) => l.target).join(", ")}.` : "");
  }
  return h(
    "div",
    { class: "part-detail reveal-in" },
    h("b", { text: name }),
    `: ${part.detail}`,
    uses.map(l=>h("div",{},l.label+" → "+l.target+" ",l.place?placeLink(ctx,l.place):null)),
    h("div", {}, part.places.map((pl, i) => [i ? ", " : "Found in ", placeLink(ctx, pl, `${pl.path}${pl.line ? `:${pl.line}` : ""}`)])),
  );
}

// One traced request as a call tree that unfolds when it comes into view.
function trace(ctx, flow) {
  let n = 0;
  const children = (index) => flow.steps.map((s, i) => ({ s, i })).filter(({ s }) => s.caller === index && !s.before);
  const item = (step, index, depth) =>
    h(
      "li",
      { style: `--i:${n++}` },
      placeLink(ctx, step.place, step.name),
      step.before ? h("span", { class: "tag", text: "  runs before the handler" }) : null,
      flow.reaches.filter((r) => r.by === index).map((r) => h("div", { class: "reach" }, `reaches ${r.what}: `, placeLink(ctx, r.place, r.call))),
      depth < 4 && children(index).length ? h("ul", {}, children(index).map(({ s, i }) => item(s, i, depth + 1))) : null,
    );
  const before = flow.steps.map((s, i) => ({ s, i })).filter(({ s }) => s.before);
  const node = h("article", { class: "trace" }, h("h3", { text: flow.route }), h("ul", {}, before.map(({ s, i }) => item(s, i, 1)), item(flow.steps[0], 0, 0)));
  whenSeen(node, () => node.classList.add("unfold"));
  return node;
}

// Code map: rows of folders, one block per file; select a folder to see what it uses.
function codeMap(ctx, map) {
  const all = map.rows.flat();
  const prefix = commonPrefix(all.map((f) => f.path));
  const label = (path) => (prefix && path.startsWith(prefix) ? path.slice(prefix.length) || path : path);
  const most = Math.max(1, ...all.flatMap((f) => f.blocks.map((b) => b.lines)));
  const status = h("p", { class: "note", "aria-live": "polite", text: "Select a folder to see which folders it uses." });
  const buttons = new Map();
  const box = h("div", { class: "map" });
  let selected = null;
  const select = (folder) => {
    selected = selected === folder.path ? null : folder.path;
    box.classList.toggle("focused", Boolean(selected));
    for (const [path, button] of buttons) {
      button.classList.toggle("selected", path === selected);
      button.classList.toggle("used", Boolean(selected) && folder.uses.includes(path));
      button.setAttribute("aria-pressed", String(path === selected));
    }
    if (!selected) return status.replaceChildren("Select a folder to see which folders it uses.");
    const uses = folder.uses.map(label);
    status.replaceChildren(h("code", { text: label(folder.path) }), uses.length ? ` uses ${uses.join(", ")}. ` : " uses no other folder on the map. ", h("a", { href: githubFolder(ctx.repo, folder.path), text: "Open folder ↗" }),
      h("span",{class:"map-files"},folder.blocks.map(b=>h("a",{href:githubFile(ctx.repo,b.path),text:b.path.split("/").pop(),title:b.path}))));
  };
  const rowNames = map.rows.length === 1 ? [""] : map.rows.map((_, i) => (i === 0 ? "Uses below" : i === map.rows.length - 1 ? "Used above" : ""));
  let i = 0;
  for (const [r, row] of map.rows.entries()) {
    box.append(
      h(
        "div",
        { class: "map-row" },
        h("div", { class: "row-label", text: rowNames[r] }),
        h(
          "div",
          { class: "row-folders" },
          row.map((folder) => {
            const button = h(
              "button",
              { type: "button", class: "folder", style: `flex-grow:${Math.max(1, Math.round(Math.sqrt(folder.lines) / 12))}`, "aria-pressed": "false", onclick: () => select(folder) },
              h("span", { class: "folder-head" }, h("span", { class: "folder-name", text: label(folder.path) }), h("span", { class: "count", text: plural(folder.files, "file") })),
              h(
                "span",
                { class: "blocks", "aria-hidden": "true" },
                folder.blocks.map((b) => h("span", { class: b.commits >= map.hot ? "hot" : b.commits >= map.warm ? "warm" : "", style: `width:${Math.round(8 + 80 * Math.sqrt(b.lines / most))}px;--i:${i++}`, title: `${b.path}: ${plural(b.lines, "line")}, ${plural(b.commits, "commit")} in 90 days` })),
              ),
            );
            buttons.set(folder.path, button);
            return button;
          }),
        ),
      ),
    );
  }
  whenSeen(box, () => box.classList.add("grown"));
  return h(
    "div",
    { class: "figure" },
    prefix ? h("p", { class: "note", style: "margin:0 0 10px" }, "Folders under ", h("code", { text: prefix.replace(/\/$/, "") })) : null,
    box,
    h("div", { class: "legend" }, h("span", {}, h("i", { class: "file" }), "A file, sized by its lines"), h("span", {}, h("i", { class: "warm" }), `${map.warm} to ${map.hot - 1} commits in 90 days`), h("span", {}, h("i", { class: "hot" }), `${map.hot} or more`)),
    status,
  );
}

function commonPrefix(paths) {
  if (paths.length < 2) return "";
  const split = paths.map((p) => p.split("/"));
  let n = 0;
  while (n < split[0].length - 1 && split.every((s) => s.length > n + 1 && s[n] === split[0][n])) n += 1;
  return n ? `${split[0].slice(0, n).join("/")}/` : "";
}
