import { h, githubFile, githubCommit, githubIssue, pathText, plural } from "./common.js";
import { saveButton } from "./library.js";
import { startJob, getJob, getJobPart } from "./api.js";

function action(label, onclick) {
  return h("button", { type: "button", class: "pill", text: label, onclick });
}
function link(repo, place, name) {
  return h("a", { href: githubFile(repo, place.path, place.line) }, pathText(name || place.path));
}
function evidence(repo, e) {
  if (e.kind === "commit") return githubCommit(repo, e.sha);
  if (e.kind === "issue") return githubIssue(repo, e.number);
  return githubFile(repo, e.path, e.start_line, e.end_line);
}
function download(report, format) {
  const content = format === "json" ? JSON.stringify(report, null, 2) : markdown(report);
  const url = URL.createObjectURL(
    new Blob([content], { type: format === "json" ? "application/json" : "text/markdown" }),
  );
  const a = h("a", {
    href: url,
    download: report.repo.name + "-" + report.repo.commit.slice(0, 7) + "." + format,
  });
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}
function plain(value) {
  return String(value)
    .replace(/[\r\n]+/g, " ")
    .replace(/([\\`*_{}\[\]<>#|])/g, "\\$1");
}
export function markdown(report) {
  const { repo } = report;
  const rows = [
    "# " + repo.owner + "/" + repo.name,
    "",
    "[Commit " + repo.commit + "](" + githubCommit(repo, repo.commit) + ") · " + plain(report.model),
    "",
  ];
  for (const section of report.sections) {
    rows.push("## " + plain(section.title), "");
    for (const c of section.claims)
      rows.push("- " + plain(c.text) + " " + c.fact_ids.map((id) => "[" + id + "](#" + id + ")").join(" "));
    rows.push("");
  }
  rows.push("## Sources", "");
  for (const f of report.facts) {
    const refs = f.evidence.map(
      (e) => "[" + plain(e.path || e.sha || "Issue " + e.number) + "](" + evidence(repo, e) + ")",
    );
    rows.push('<a id="' + f.id + '"></a> **' + f.id + "** " + plain(f.statement) + " " + refs.join(", "), "");
  }
  return rows.join("\n");
}

export function exportsFor(report, saved) {
  const share = action("Copy link", async () => {
    try {
      await navigator.clipboard.writeText(location.href);
      share.textContent = "Link copied";
    } catch {
      share.replaceWith(
        h("input", {
          "aria-label": "Report URL",
          value: location.href,
          readonly: true,
          onfocus: (e) => e.target.select(),
        }),
      );
    }
  });
  return h(
    "div",
    { class: "export-row" },
    action("Markdown", () => download(report, "md")),
    action("JSON", () => download(report, "json")),
    action("Print / PDF", () => window.print()),
    saved ? h("a", { class: "pill", href: saved, text: "Open original" }) : share,
    saved ? h("a", { class: "pill", href: "./#saved", text: "Saved reports" }) : saveButton(report),
  );
}

function guide(report, mode) {
  const v = report.views || {};
  const intro = report.sections.find((s) => s.id === "overview")?.claims[0]?.text || "";
  const route = v.routes?.find((r) => intro.includes(r.name + " in ")) || v.routes?.[0];
  const flow = v.flows?.find((f) => f.route === route?.name) || v.flows?.[0];
  const api = v.api?.[0];
  const places = [];
  const add = (label, place, title) => {
    if (place) places.push(h("li", {}, h("span", { text: label }), link(report.repo, place, title)));
  };
  const landmarks = report.sections.find(s=>s.id === "tour")?.claims || [];
  const addLandmarks = (pattern, limit) => {
    const map = new Map(report.facts.map(f=>[f.id,f]));
    for (const claim of landmarks.filter(c=>pattern.test(c.text)).slice(0,limit)) {
      const file = map.get(claim.fact_ids[0])?.evidence.find(e=>e.path);
      if (file) add(claim.text, {path:file.path,line:file.start_line});
    }
  };
  if (mode === "Beginner") addLandmarks(/README|project documentation|tracked documentation/,2);
  if (mode === "Architect") {
    for (const part of v.system?.parts || []) add(part.role, part.places[0], part.name);
    if (!places.length) addLandmarks(/^Inspect |^Explore /,5);
    if (!places.length) for (const row of v.code_map?.rows || []) add("Module", row[0]?.blocks[0]);
  } else {
    if (api) add("Start with a public definition", api.place, api.name);
    if (flow) {
      const separate = route?.kind === "HTTP route" && route.name !== flow.route;
      if (separate) add("Open the route from the overview", route.place, route.name);
      add(separate ? "Trace another request" : "Open the request handler", flow.place, flow.route);
      for (const step of flow.steps.slice(1, mode === "Beginner" ? 3 : 6))
        add(step.before ? "Before the handler" : "Follow the call", step.place, step.name);
      if (flow.reaches[0]) add("See the data access", flow.reaches[0].place, flow.reaches[0].call);
    } else if (route) add("Open the entry point", route.place, route.name);
    if (!api && !flow && !route) addLandmarks(/starting file|notebook|source file|data files/,3);
    if (mode === "Developer") addLandmarks(/^Inspect |^Review automation/,3);
    const test = v.imports?.find(
      (e) => v.tests?.includes(e.source) && e.target === (api?.place || flow?.place || route?.place)?.path,
    );
    if (test) add("Related test", { path: test.source, line: test.line });
    else if (v.tests?.length) add("Browse an example test", { path: v.tests[0] });
    if (mode === "Developer")
      for (const hot of (v.hot_spots || []).slice(0, 3)) add(hot.commits + " commits", hot);
  }
  if (!places.length) {
    const file = report.facts.flatMap((f) => f.evidence).find((e) => e.path);
    if (file) add("Open a source file", { path: file.path, line: file.start_line });
  }
  return h(
    "div",
    {},
    h("h2", {
      text:
        mode === "Architect" ? "System components" : mode === "Developer" ? "Implementation guide" : "Start here",
    }),
    h("p", {
      class: "note",
      text:
        mode === "Architect"
          ? "Inspect each component at its declaration. Dotted links are inferred."
          : mode === "Beginner"
            ? "Follow the numbered links to see the code behind this report. Each opens at the analyzed commit."
            : "Follow the implementation and inspect frequently edited files.",
    }),
    places.length
      ? h("ol", { class: "guide-list" }, places)
      : h("p", { text: "No starting file was identified." }),
  );
}

const synonyms = {
  database: "store sqlite mysql postgresql redis mongo",
  data: "store database",
  start: "entry route command main",
  setup: "install sync make ci getting started readme dependencies",
  guide: "readme documentation overview example starting file",
  test: "pytest tests ci",
  tests: "pytest test ci",
  change: "commits changed",
  contribute: "issue ci guide",
  architecture: "service database uses",
  api: "http route public",
};
export function search(facts, question) {
  const terms = [
    ...new Set(
      question
        .toLowerCase()
        .split(/[^a-z0-9_./-]+/)
        .filter(
          (t) =>
            t.length > 1 &&
            !"what is this the can does where how do are to it and which for my in of".split(" ").includes(t),
        ),
    ),
  ];
  return facts
    .map((f) => {
      const body = (f.statement + " " + f.evidence.map((e) => e.path || "").join(" ")).toLowerCase();
      const score = terms.reduce(
        (n, t) => n + (body.includes(t) ? 4 : synonyms[t]?.split(" ").some((x) => body.includes(x)) ? 1 : 0),
        0,
      );
      return { f, score };
    })
    .filter((x) => x.score)
    .sort((a, b) => b.score - a.score)
    .map((x) => x.f);
}
function ask(report, sources) {
  const results = h("div", { "aria-live": "polite" });
  const input = h("input", {
    type: "search",
    "aria-label": "Ask about the code",
    placeholder: "Where are the tests?",
  });
  function answer(q) {
    input.value = q;
    const matches = search(report.facts, q);
    results.replaceChildren(
      h("p", {
        class: "note",
        text: matches.length
          ? "Top matching observations · " + matches.length + " found"
          : "No matching evidence. Try a file name, route or dependency.",
      }),
      ...matches.slice(0, 6).map((f) => h("p", { class: "answer" }, f.statement, " ", sources([f.id]))),
    );
  }
  return h(
    "div",
    {},
    h("h2", { text: "Ask Plumb" }),
    h("p", { class: "note", text: "Search extracted facts locally. Answers quote the evidence directly." }),
    h(
      "form",
      {
        class: "question",
        onsubmit: (e) => {
          e.preventDefault();
          answer(input.value);
        },
      },
      input,
      h("button", { class: "pill primary", type: "submit", text: "Find evidence" }),
    ),
    h(
      "div",
      { class: "export-row" },
      ["How do I test?", "What database?", "Where to start?"].map((q) => action(q, () => answer(q))),
    ),
    results,
  );
}

export function affected(edges, file) {
  const reverse = new Map();
  for (const e of edges) {
    if (!reverse.has(e.target)) reverse.set(e.target, []);
    reverse.get(e.target).push(e);
  }
  const queue = [file],
    seen = new Set(queue),
    found = [];
  for (const target of queue)
    for (const e of reverse.get(target) || []) {
      if (seen.has(e.source)) continue;
      seen.add(e.source);
      queue.push(e.source);
      found.push(e);
    }
  return found;
}
function impact(report) {
  const v = report.views || {},
    edges = v.imports || [],
    output = h("div", { "aria-live": "polite" });
  const options = [...new Set(edges.flatMap((e) => [e.target, e.source]))].sort();
  if (!options.length) return h("p", { text: "No resolved file imports are available for this report." });
  const input = h(
    "select",
    { "aria-label": "Select a file", onchange: draw },
    options.map((path) => h("option", { text: path, value: path })),
  );
  input.value = edges[0].target;
  function draw() {
    const changes = affected(edges, input.value);
    const tests = new Set(v.tests || []);
    const list = h("ol", { class: "impact-list" });
    let cursor = 0;
    const more = action("Show more", page);
    function page() {
      for (const e of changes.slice(cursor, cursor + 25))
        list.append(
          h(
            "li",
            {},
            link(report.repo, { path: e.source, line: e.line }),
            h("small", {
              text:
                (tests.has(e.source) ? "Test · " : "") +
                (e.target === input.value ? "Direct import" : "Via " + e.target),
            }),
          ),
        );
      cursor += 25;
      more.hidden = cursor >= changes.length;
    }
    page();
    output.replaceChildren(
      h(
        "p",
        {},
        plural(changes.length, "potential dependent") +
          " · " +
          plural(changes.filter((e) => tests.has(e.source)).length, "test"),
      ),
      list,
      more,
    );
  }
  draw();
  return h(
    "div",
    {},
    h("h2", { text: "Change impact" }),
    h("p", {
      class: "note",
      text: "Files that import the selected file directly or indirectly. Dynamic imports may be missing.",
    }),
    input,
    output,
  );
}

function identities(v) {
  return new Map([
    ...(v.routes || []).map((r) => [r.kind + " · " + r.name, r.place]),
    ...(v.api || []).map((a) => ["Public " + a.kind + " · " + a.name + " " + a.signature, a.place]),
    ...(v.imports || []).map((e) => [e.source + " → " + e.target, { path: e.source, line: e.line }]),
    ...(v.system?.parts || []).map((p) => [p.role + " · " + p.name, p.places[0]]),
  ]);
}
export function changes(before, after) {
  const a = identities(before),
    b = identities(after);
  return { added: [...b].filter(([key]) => !a.has(key)), removed: [...a].filter(([key]) => !b.has(key)) };
}
function compare(report) {
  const box = h("div", { "aria-live": "polite" });
  const rev = h("input", {
    "aria-label": "Earlier commit SHA",
    placeholder: "Earlier commit SHA",
    pattern: "[0-9a-fA-F]{7,40}",
    required: true,
  });
  const button = h("button", { type: "submit", class: "pill primary", text: "Compare" });
  async function run(event) {
    event.preventDefault();
    button.disabled = true;
    try {
      const id = report.repo.owner + "/" + report.repo.name;
      let job = await startJob(id, rev.value.trim());
      const end = Date.now() + 900000;
      while (!job.facts_url) {
        if (job.status === "failed") throw Error(job.error);
        if (Date.now() > end) throw Error("The comparison timed out. Retry this commit.");
        box.textContent = job.stage || "Waiting for the earlier commit…";
        await new Promise((r) => setTimeout(r, 1800));
        job = await getJob(job.id);
      }
      const old = await getJobPart(job.id, "analysis");
      const diff = changes(old.views, report.views);
      box.replaceChildren(h("p", { text: old.repo.commit.slice(0, 7) + " → " + report.repo.commit.slice(0, 7) }));
      if (!old.analyzer_revision || old.analyzer_revision !== report.analyzer_revision)
        box.append(h("p", { class: "note", text: "Analyzer revisions differ or are unknown. Some differences may come from detection changes. Reanalyze both commits to confirm." }));
      for (const [title, rows, repo] of [
        ["Added", diff.added, report.repo],
        ["Removed", diff.removed, old.repo],
      ]) {
        const list = h("ul", { class: "impact-list" });
        for (const [key, place] of rows) list.append(h("li", {}, place ? link(repo, place, key) : key));
        box.append(h("details", {}, h("summary", { text: title + " · " + rows.length }), list));
      }
    } catch (e) {
      box.textContent = e.message;
    } finally {
      button.disabled = false;
    }
  }
  return h(
    "div",
    {},
    h("h2", { text: "Compare commits" }),
    h("p", {
      class: "note",
      text: "Compare routes, public signatures, components and imports against this report. This queues another public analysis. Detector changes can affect results.",
    }),
    h("form", { class: "question", onsubmit: run }, rev, button),
    box,
  );
}
export function explorer(report, sources) {
  const content = h("div", { class: "explore-content" });
  const tabs = h("div", { class: "explore-tabs", role: "group", "aria-label": "Explore this report" });
  const panes = new Map();
  function select(name) {
    for (const button of tabs.children) button.setAttribute("aria-pressed", String(button.textContent === name));
    if (!panes.has(name))
      panes.set(
        name,
        name === "Ask Plumb"
          ? ask(report, sources)
          : name === "Impact"
            ? impact(report)
            : name === "Compare"
              ? compare(report)
              : guide(report, name),
      );
    content.replaceChildren(panes.get(name));
  }
  for (const name of ["Beginner", "Developer", "Architect", "Ask Plumb", "Impact", "Compare"])
    tabs.append(action(name, () => select(name)));
  select("Beginner");
  return h("section", { class: "explorer", id: "explore" }, tabs, content);
}
