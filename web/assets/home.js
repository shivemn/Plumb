// Offer dated examples separately from the live submission form.
import { architectureArt, github, icon } from "./art.js";
import { library } from "./library.js";
import { repository, jobLink } from "./repo.js";
import { getHealth, startJob } from "./api.js";
import { getJSON, githubFile, h, plural, reducedMotion, shell, svg } from "./common.js";
import { API } from "./config.js";

const root = document.getElementById("app");
let reports = [];
let featured = null; // { slug, report }: a full report for the preview window

async function start() {
  const page = h("main", {id:"top"}, hero());
  root.replaceChildren(shell(page));
  const saved = library().then(area => {
    page.append(area);
    if (location.hash === "#saved") area.scrollIntoView();
  });
  window.addEventListener("pageshow", async event => {
    if (event.persisted) document.getElementById("saved")?.replaceWith(await library());
  });
  if (API) getHealth().catch(() => {});
  const want = new URLSearchParams(location.search).get("repo");
  if (want) {
    // Returning from the report must not submit another job.
    history.replaceState(null, "", location.pathname);
    document.getElementById("repo").value = want;
    submit(want);
  }
  try {
    reports = (await getJSON("reports/index.json")).reports || [];
  } catch {
    reports = [];
  }
  const row = document.querySelector(".example-row");
  if (row && reports.length) row.replaceChildren("Try", ...reports.filter((_, i) => [0,3,4].includes(i)).map(example));
  featured = await pickFeatured();
  await saved;
  if (reports.length) page.append(recent());
  else page.append(h("section", { id: "recent", class: "page-wrap notice" },
    "Examples could not be loaded. ", h("a", {href: "./#recent", text: "Reload examples", onclick: e => {
      e.preventDefault();
      location.reload();
    }})));
  if (featured) page.append(preview());
  page.append(how());
  revealOnScroll();
  if (location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView();
}

// The first stored report with a diagram, a traced request and a code map.
async function pickFeatured() {
  let fallback = null;
  for (const entry of [...reports].sort((a,b)=>Number(!!b.featured)-Number(!!a.featured))) {
    try {
      const report = await getJSON(`reports/${entry.slug}.json`);
      const v = report.views || {};
      fallback ||= { slug: entry.slug, report };
      if ((v.system?.parts || []).length >= 2 && Array.isArray(v.flows) && v.flows.length && v.code_map?.rows?.length) return { slug: entry.slug, report };
    } catch {
      /* try the next one */
    }
  }
  return fallback;
}

const arrowIcon = () => svg('<path d="M5 12h13M13 6l6 6-6 6"/>', { viewBox: "0 0 24 24", "aria-hidden": "true" });

// ---------------------------------------------------------------- hero

function hero() {
  const section = h("section", {
    class: "hero page-wrap",
    id: "hero",
  });
  const input = h("input", {
    id: "repo",
    name: "repo",
    type: "text",
    inputmode: "url",
    placeholder: "owner/repo or GitHub URL",
    autocapitalize: "none",
    autocorrect: "off",
    "aria-describedby": "repo-tip message",
    oninput: () => {
      input.removeAttribute("aria-invalid");
      say();
      updateAction(input);
    },
    autocomplete: "off",
    spellcheck: "false",
    onfocus: () => section.classList.add("has-focus"),
    onblur: () => section.classList.remove("has-focus"),
  });
  const form = h(
    "form",
    {
      onsubmit: (event) => {
        event.preventDefault();
        submit(input.value);
      },
    },
    h("label", { for: "repo", text: "GitHub repository" }),
    h("span", { class: "prompt", "aria-hidden": "true" }, github()),
    input,
    h("button", { type: "submit" }, h("span", { text: "Analyze latest" }), arrowIcon()),
  );
  section.append(
    h("div",{class:"hero-main"},
      h("p", {class:"eyebrow"}, icon("network"), "Repository explorer"),
      h("h1", {}, "Make sense of", h("br"), h("span",{text:"a GitHub repo."})),
      h("p", { class:"hero-copy", text:"Find where to start, trace how the pieces connect, and check every explanation against the source." }),
      h("div", {class:"repo-box"}, form,
        h("p", {id:"repo-tip", class:"repo-tip", text:"Enter a public repository or a link to a specific commit."}),
        h("div", {id:"message", role:"status", "aria-live":"polite"}),
        h("div", {class:"example-row"}),
        h("p",{class:"free-note",text:"Free for public repositories. No account or API key needed."}))),
    architectureArt(),
  );
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) {
      setBusy(false);
      say();
    }
    updateAction(input);
  });
  return section;
}

function updateAction(input) {
  const ref = repository(input.value);
  const button = input.form.querySelector("button[type=submit]");
  if (button.disabled) return;
  button.querySelector("span").textContent = ref?.commit ? "Analyze commit" : "Analyze latest";
  document.getElementById("repo-tip").textContent = ref?.commit
    ? ref.repo + " · Commit " + ref.commit.slice(0, 12)
    : "Use the default branch or paste a GitHub commit URL.";
}

function example(r) {
  return h("button", {type:"button", text:r.repo.split("/")[1], title:r.repo + " · Open example from " + r.written_at,
    onclick:()=>location.assign("report.html?r="+encodeURIComponent(r.slug))});
}

export const parseRepo = text => repository(text)?.repo || null;

function say(...content) {
  const box = document.getElementById("message");
  box.replaceChildren(content.length ? h("p", { class: "form-message" }, ...content) : "");
}

function setBusy(busy) {
  const hero = document.getElementById("hero");
  const form = hero.querySelector("form");
  const button = form.querySelector("button[type=submit]");
  hero.classList.toggle("is-analyzing", busy);
  form.setAttribute("aria-busy", String(busy));
  button.disabled = busy;
  form.elements.repo.readOnly = busy;
  button.replaceChildren(h("span", { text: busy ? "Connecting…" : "Analyze latest" }),
    busy ? h("i", { class: "spinner", "aria-hidden": "true" }) : arrowIcon());
  if (!busy) updateAction(form.elements.repo);
}

async function submit(text) {
  const form = document.querySelector("#hero form");
  if (form.getAttribute("aria-busy") === "true") return;
  const parsed = repository(text);
  if (!parsed) {
    const input = form.elements.repo;
    input.setAttribute("aria-invalid", "true");
    const root = repository(text.trim().split(/\/(?:tree|blob|pull|issues|releases)\//i)[0]);
    if (root) {
      say("This link points inside a repository. Paste a commit URL or ",
        h("button", { type: "button", class: "use-root", text: "use " + root.repo + " instead",
          onclick: () => {
            input.value = root.repo;
            input.dispatchEvent(new Event("input"));
            input.focus();
          } }));
    } else say("Enter a public GitHub repository such as pallets/click or paste a full GitHub commit URL.");
    input.focus();
    return;
  }
  const {repo,commit} = parsed;
  say();
  if (!API) {
    return say(
      h("strong", { text: `${repo} has not been analysed yet. ` }),
      "Analysing new repos here is being switched on; until then, run Plumb on your own machine: ",
      h("code", { text: `uv run plumb report ${repo}` }),
    );
  }
  setBusy(true);
  say("Connecting to Plumb…");
  // A sleeping server holds the first request while it starts.
  const slow = setTimeout(() => say("Waking Plumb's server. It sleeps when nobody has used it for a while and takes about a minute to start; your repo goes in as soon as it is up."), 2500);
  const started = Date.now();
  let job = null;
  try {
    while (!job) {
      try {
        job = await startJob(repo,commit);
      } catch (error) {
        if (error.waking && Date.now() - started < 120_000) {
          await later(5000);
          continue;
        }
        throw error;
      }
    }
    clearTimeout(slow);
    say();
    location.assign(jobLink(job));
  } catch (error) {
    clearTimeout(slow);
    setBusy(false);
    say(error.message || "Something went wrong while reading the repo.");
  }
}

const later = (ms) => new Promise((done) => setTimeout(done, ms));

// ---------------------------------------------------------------- preview

function preview() {
  return h(
    "section",
    { class: "preview-section page-wrap reveal", id: "preview" },
    h(
      "div",
      { class: "section-intro reveal-child" },
      h("p", { class: "eyebrow", text: "Interactive preview" }),
      h("h2", { text: "Inside a report" }),
      h("p", { text: "Try the map, follow a request, or open the full report to explore the source." }),
    ),
    featured ? reportWindow(featured.slug, featured.report) : null,
  );
}

function reportWindow(slug, report) {
  const repo = report.repo;
  const name = `${repo.owner}/${repo.name}`;
  const link = (hash) => `report.html?r=${encodeURIComponent(slug)}${hash}`;
  const v = report.views || {};
  const stat = (label) => (v.stats || []).find((s) => s.label === label)?.value;


  const lead = report.sections.find((s) => s.id === "overview")?.claims[0];

  return h(
    "div",
    { class: "report-window reveal-child" },
    h(
      "div",
      { class: "window-bar" },
      h("div", { class: "window-dots", "aria-hidden": "true" }, h("i"), h("i"), h("i")),
      h("span", { text: `${name} · ${repo.commit.slice(0, 7)}` }),
      h("a", { class: "report-status", href: link(""), text: "Open full report →" }),
    ),
    h(
      "div",
      { class: "report-layout" },
      h(
        "aside",
        { class: "report-nav" },
        h("div", { class: "mini-line" }, h("span")),
        h("a", { class: "active", href: link("#top-summary"), text: "Overview" }),
        h("a", { href: link("#system"), text: "How it connects" }),
        h("a", { href: link("#flow"), text: "Request flow" }),
        h("a", { href: link("#structure"), text: "Code map" }),
        h("a", { href: link("#explore"), text: "Start here" }),
      ),
      h(
        "div",
        { class: "report-content" },
        h(
          "div",
          { class: "report-heading" },
          h("div", {}, h("p", { class: "report-kicker", text: "Repository overview" }), h("h3", { class: name.length > 22 ? "long" : "", text: name })),
          h("a", { href: `https://github.com/${name}` }, "Open GitHub ", h("span", { text: "↗" })),
        ),
        lead ? h("div", { class: "report-lead" }, lead.text, sources(report, lead)) : null,
        h(
          "dl",
          { class: "repo-stats" },
          h("div", {}, h("dt", { text: "Primary language" }), h("dd", { text: stat("Language") || "—" })),
          h("div", {}, h("dt", { text: "Files mapped" }), h("dd", { text: stat("Source files") || "—" })),
          h("div", {}, h("dt", { text: "Source facts" }), h("dd", { class: "verified", text: String(report.facts.length) })),
        ),
        systemCard(report, link),
      ),
    ),
  );
}

// The count after a sentence, and the evidence behind it.
function sources(report, claim) {
  const facts = claim.fact_ids.map((id) => report.facts.find((f) => f.id === id)).filter(Boolean);
  const wrap = h("span", { class: "source-wrap" });
  const chip = h("button", { class: "source-chip", type: "button", "aria-expanded": "false", text: plural(facts.length, "source") });
  const pop = h(
    "div",
    { class: "source-popover" },
    h("strong", { text: "Evidence behind this sentence" }),
    facts.slice(0, 4).map((f) => {
      const e = (f.evidence || []).find((x) => x.path) || {};
      const lines = e.start_line ? `:${e.start_line}${e.end_line && e.end_line !== e.start_line ? `–${e.end_line}` : ""}` : "";
      return h(
        "a",
        { href: e.path ? githubFile(report.repo, e.path, e.start_line, e.end_line) : `https://github.com/${report.repo.owner}/${report.repo.name}` },
        h("code", { text: `${e.path || "repository"}${lines}` }),
        h("span", { text: f.statement }),
      );
    }),
  );
  wrap.addEventListener("keydown", event => {
    if (event.key === "Escape" && pop.isConnected) {
      pop.remove();
      chip.setAttribute("aria-expanded", "false");
      chip.focus();
    }
  });
  chip.addEventListener("click", () => {
    const open = chip.getAttribute("aria-expanded") !== "true";
    chip.setAttribute("aria-expanded", String(open));
    if (open) wrap.append(pop);
    else pop.remove();
  });
  wrap.append(chip);
  return wrap;
}

function systemCard(report, link) {
  const v = report.views;
  const titles = { map: "How the parts connect", flow: "How a request moves", code: "Where the important code lives" };
  const body = h("div", { id: "preview-panel", role: "tabpanel", tabindex: "0" });
  const strong = h("strong");
  const keys = ["map", "flow", "code"];
  const tabs = keys.map((key, i) =>
    h("button", {
      type: "button",
      role: "tab",
      id: "preview-" + key,
      "aria-controls": "preview-panel",
      onkeydown: event => {
        const next = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: keys.length - 1 }[event.key];
        if (next === undefined) return;
        event.preventDefault();
        const index = (next + keys.length) % keys.length;
        choose(keys[index]);
        tabs[index].focus();
      },
      text: { map: "Map", flow: "Flow", code: "Code" }[key],
      onclick: () => choose(key),
    }),
  );
  const choose = (key) => {
    strong.textContent = titles[key];
    body.setAttribute("aria-labelledby", "preview-" + key);
    tabs.forEach((tab, i) => {
      const selected = keys[i] === key;
      tab.classList.toggle("active", selected);
      tab.setAttribute("aria-selected", String(selected));
      tab.tabIndex = selected ? 0 : -1;
    });
    body.replaceChildren(key === "map" ? systemMap(v.system) : key === "flow" ? requestTrace(v.flows[0], report) : codeMap(v.code_map));
  };
  choose("map");
  const start = startHere(report, link);
  return h(
    "div",
    { class: "architecture-card", id: "architecture" },
    h(
      "div",
      { class: "card-title" },
      h("div", {}, h("span", { text: "From the code" }), strong),
      h("div", { class: "map-tabs", role: "tablist", "aria-label": "Report preview" }, tabs),
    ),
    body,
    start,
  );
}

const ROLE_TEXT = { service: "runs from this repo", store: "stores data", outside: "outside service", monitoring: "monitoring", container: "supporting container" };

function systemMap(system) {
  const parts = system?.parts || [];
  const service = parts.find((p) => p.role === "service");
  const callers = (system?.links || []).find((l) => l.source === "Clients" && (!service || l.target === service.name));
  const after = parts.find((p) => p.role === "store") || parts.find((p) => p.role === "outside");
  const nodes = [
    callers ? { name: "Clients", note: callers.label ? `calls over ${callers.label}` : "call the routes" } : null,
    service ? { name: service.name, note: ROLE_TEXT.service } : null,
    after ? { name: after.name, note: ROLE_TEXT[after.role] } : null,
  ].filter(Boolean);
  const map = h("div", { class: "system-map animated-map" });
  nodes.forEach((n, i) => {
    if (i) map.append(h("div", { class: "map-arrow" }, h("i")));
    map.append(h("div", { class: `map-node${i === 1 ? " transport" : ""}` }, h("span", { text: `0${i + 1}` }), h("strong", { text: n.name }), h("small", { text: n.note })));
  });
  return map;
}

function requestTrace(flow, report) {
  const rows = [[flow.route, `${flow.place.path}:${flow.place.line}`]];
  for (const step of flow.steps.filter((s) => s.caller === null || s.caller === 0).slice(0, 2)) rows.push([`${step.name}()`, `${step.place.path}:${step.place.line}`]);
  const reach = (flow.reaches || [])[0];
  if (reach) rows.push([reach.call, `reaches ${reach.what}`]);
  return h(
    "div",
    { class: "request-trace" },
    rows.map(([name, note], i) =>
      h(
        "div",
        { style: `--i: ${i}` },
        h("span", { text: `0${i + 1}` }),
        h("code", { text: name }),
        h("small", {}, note.includes(":") ? h("a", { href: githubFile(report.repo, note.split(":")[0], Number(note.split(":")[1])), text: note }) : note),
      ),
    ),
  );
}

function codeMap(map) {
  const folders = (map?.rows || []).flat().sort((a, b) => b.lines - a.lines).slice(0, 4);
  return h(
    "div",
    { class: "code-map" },
    folders.map((f, i) =>
      h(
        "button",
        { type: "button", style: `--i: ${i}` },
        h("span", {}, h("code", { text: `${f.path}/` }), h("small", { text: `${plural(f.files, "file")}, ${f.lines.toLocaleString("en")} lines` })),
        h("i", {}, f.blocks.slice(0, 9).map((b, j) => h("b", { style: `width: ${Math.max(10, Math.min(48, Math.round(Math.sqrt(b.lines) * 2.4)))}px; --i: ${j}` }))),
      ),
    ),
  );
}

function startHere(report, link) {
  const intro = report.sections.find(s => s.id === "overview")?.claims[0]?.text || "";
  const route = report.views.routes?.find(r => intro.includes(r.name + " in "));
  const flow = route ? { route: route.name, place: route.place } : report.views.flows?.[0];
  if (!flow) return null;
  return h(
    "div",
    { class: "file-path" },
    h("span", { text: "Start here" }),
    h("code", { text: flow.place.path }),
    h("p", { text: `Where ${flow.route} is handled.` }),
    h("a", { href: githubFile(report.repo, flow.place.path, flow.place.line), "aria-label": "Open the file on GitHub", text: "↗" }),
  );
}

// ---------------------------------------------------------------- how it works

function how() {
  const steps = [
    ["01", "Read the structure", "Plumb traces routes, imports, calls, dependencies, and the history of important files."],
    ["02", "Build the explanation", "The raw facts become a concise map of what runs, how data moves, and where to begin."],
    ["03", "Check the evidence", "Open source links for each observation. A summary appears automatically. Plumb checks AI explanations against the source facts before displaying them."],
  ];
  return h(
    "section",
    { class: "how-section reveal", id: "how" },
    h(
      "div",
      { class: "page-wrap" },
      h("div", { class: "section-intro compact" }, h("p", { class: "eyebrow", text: "How it works" }), h("h2", { text: "From source code to report" })),
      h(
        "ol",
        { class: "steps-grid reveal-child" },
        steps.map(([n, title, text]) => h("li", {}, h("span", { text: n }), h("div", {}, h("h3", { text: title }), h("p", { text })))),
      ),
    ),
  );
}

// ---------------------------------------------------------------- recent

function recent() {
  if (!reports.length) return null;
  const SHOWN = 3;
  const list = h("div", { class: "recent-list reveal-child" });
  const draw = (all) => list.replaceChildren(...(all ? reports : reports.slice(0, SHOWN)).map(row));
  draw(false);
  const more =
    reports.length > SHOWN
      ? h("button", {
          type: "button",
          text: "View all reports",
          "aria-expanded": "false",
          onclick: (event) => {
            const all = event.currentTarget.dataset.all !== "true";
            event.currentTarget.dataset.all = String(all);
            event.currentTarget.setAttribute("aria-expanded", String(all));
            event.currentTarget.textContent = all ? "Show fewer" : "View all reports";
            draw(all);
          },
        })
      : null;
  return h(
    "section",
    { class: "recent-section page-wrap reveal", id: "recent" },
    h("div", { class: "section-heading-row" }, h("div", {}, h("h2", { text: "Example reports" })), more),
    list,
  );
}

const examples = {
  "shivemn/Plumb": ["stack", "Follow a repository from submission to a verified code report."],
  "fastapi/full-stack-fastapi-template": ["bolt","Explore a React frontend, FastAPI routes and PostgreSQL storage."],
  "spring-projects/spring-petclinic": ["leaf","Trace a visit through a Spring application for a veterinary clinic."],
  "encode/httpx": ["network","See how a Python client exposes synchronous and asynchronous HTTP requests."],
  "pallets/click": ["terminal","Explore how decorators turn Python functions into command-line tools."],
  "shivemn/market-lab": ["chart","Follow a run through the API and into the market analysis code."],
  "gothinkster/node-express-realworld-example-app": ["app","Trace article requests through the Express routes and handlers."],
};

function row(r) {
  const [symbol, description] = examples[r.repo] || ["repo", r.summary];
  const [owner, name] = r.repo.split("/");
  return h("a", {href: "report.html?r=" + encodeURIComponent(r.slug), class:"sample " + symbol},
    h("div", {class:"sample-head"},
      h("span",{class:"sample-icon"}, icon(symbol)),
      h("div", {class:"recent-name"}, h("span",{text:owner}), h("strong", {text:name})),icon("arrow")),
    h("p", {text:description}),
    h("div",{class:"sample-meta"}, h("span",{class:"language",text:r.language || r.kind}),
      h("span",{class:"kind", text:r.kind}),h("time",{datetime:r.written_at || "",text:whenWritten(r.written_at)})));
}

function whenWritten(iso) {
  if (!iso) return "";
  const day = new Date(`${iso}T00:00:00`);
  if (Number.isNaN(day.getTime())) return iso;
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const days = Math.round((today - day) / 86_400_000);
  if (days === 0) return "Today";
  if (days === 1) return "Yesterday";
  return day.toLocaleDateString("en-GB", { day: "numeric", month: "short" });
}

// ---------------------------------------------------------------- motion

// Sections rise in as they are reached.
function revealOnScroll() {
  const sections = document.querySelectorAll(".reveal");
  if (!("IntersectionObserver" in window) || reducedMotion()) {
    sections.forEach((s) => s.classList.add("is-visible"));
    return;
  }
  const observer = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-visible");
          observer.unobserve(entry.target);
        }
      }
    },
    { threshold: 0.14 },
  );
  sections.forEach((s) => observer.observe(s));
}

start();
