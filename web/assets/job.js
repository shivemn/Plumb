// A repo being explained on Plumb's server: report.html?job=<id>.
// The page follows the job down a plumb line, one step at a time. When it is
// done it shows the report, or, if the server did not write one, the
// diagrams and tables with a panel to write the explanation with the
// visitor's own key.
import { FREE_MODELS_ONLY } from "./config.js";
import {jobLink, repository} from "./repo.js";
import { ApiError, checkAnswers, getHealth, getJob, getJobPart, startJob } from "./api.js";
import { bobShape, h, plural, shell } from "./common.js";
import { complete, isFree, ModelError, openRouterModels, PROVIDERS, readable } from "./models.js";
import { render, show } from "./report.js";

const root = document.getElementById("app");

const STAGES = [
  "Waiting in line",
  "Fetching the repo",
  "Reading files and history",
  "Finding services, routes and imports",
  "Tracing requests through the code",
  "Reading issues and pull requests",
];

export async function showJob(id) {
  const params = new URLSearchParams(location.search);
  const ref = repository(params.get("repo") || "");
  const commit = params.get("commit");
  const saved = load("plumb:written:"+id);
  if (saved) return show(root, render(saved));
  const title = h("h1", { text: ref?.repo || "Opening report" });
  const description = h("p", { class: "commit", role: "status", text: "Checking the analysis…" });
  const line = plumbLine(STAGES);
  const message = h("div", { "aria-live": "polite" });
  root.replaceChildren(
    shell(
      h(
        "div",
        { class: "wrap" },
        h("section", { class: "report-top" }, title, description),
        h("main", { class: "job", id: "main", tabindex: "-1" }, line.node, message),
      ),
    ),
  );

  function stop(text, repo, revision) {
    line.stop();
    title.textContent = repo || "Report unavailable";
    document.title = title.textContent + " · Plumb";
    description.remove();
    line.node.remove();
    return failed(message, text, repo, revision);
  }

  const previous = load("plumb:analysis:"+id);
  let job;
  let misses = 0;
  for (;;) {
    try {
      job = await getJob(id);
      misses = 0;
    } catch (error) {
      if (previous && (error.status===404 || misses>=2)) {
        return show(root,render(previous,{lead:notice("Restored the last completed analysis from this tab.")}));
      }
      if (error instanceof ApiError && error.status === 404) return stop("This report has expired. " + (ref ? "Run the analysis again" + (commit ? " at commit " + commit.slice(0,7) : "") + " or look for a saved copy." : "Look for a saved copy or start a new analysis."), ref?.repo, commit);
      if (++misses > 5) return stop(error.message, ref?.repo, commit);
      description.textContent = "Waiting for the server to reconnect…";
      await wait(1500 * misses);
      continue;
    }
    title.textContent = job.repo;
    document.title = `${job.repo} · Plumb`;
    if (job.status === "failed") {
      return stop(job.error || "The analysis stopped.", job.repo, job.commit);
    }
    if (job.status === "done" || job.facts_url) break;
    if (job.status === "queued") {
      description.textContent = job.queue_position ? "Queue position " + job.queue_position : "Waiting for a worker…";
      line.at(0);
    } else {
      description.textContent = job.stage || "Reading the repository…";
      line.at(stageIndex(line, job.stage));
    }
    await wait(1200);
  }
  description.textContent = "Opening your report…";
  line.at(line.size);
  await wait(300);
  history.replaceState(null,"",jobLink(job)+location.hash);
  let analysis;
  try {
    analysis = await getJobPart(id, "analysis");
  } catch (error) {
    if (previous)
      return show(root, render(previous, { lead: notice("Restored the last completed analysis from this tab.") }));
    return stop(error.status === 404
      ? "This analysis is no longer available. Retry the pinned commit."
      : error.message, job.repo, job.commit);
  }
  save("plumb:analysis:"+id,analysis);
  const lead = h("div",{class:"enhance", "aria-live": "polite"});
  show(root,render(analysis,{lead}));
  const offer = () => {
    const button = h("button",{class:"pill",type:"button",text:"Add AI explanation",
      onclick:()=>lead.replaceChildren(writer(id,job.note))});
    const note = job.note
      ? notice("Your report is complete. Plumb couldn’t add an automatic explanation.")
      : null;
    lead.replaceChildren(...(note ? [note] : []), button,
      h("p", {class:"hint", text: FREE_MODELS_ONLY
        ? "Optional. Requires your own OpenRouter key and a free model."
        : "Optional. Requires your own provider key."}));
  };
  if (job.status !== "done") {
    lead.textContent="Your report is ready. An optional explanation is being written…";
    try {
      while(job.status==="running") {await wait(1800);job=await getJob(id);}
    } catch { lead.textContent="The explanation could not be retrieved. Your report is available below.";return; }
  }
  if (!job.report_url) return offer();
  const showAnalysis = () => show(root, render(analysis, { lead }));
  lead.replaceChildren(h("button",{class:"pill",type:"button",text:"Read AI explanation",onclick:async event=>{
    const button = event.currentTarget;
    button.disabled = true;
    try {
      const report=await getJobPart(id,"report");
      const back = h("button", { class: "pill", type: "button", text: "Back to code analysis", onclick: () => {
        showAnalysis();
        button.focus();
      } });
      show(root, render({ ...report, facts: analysis.facts }, { lead: back }));
      back.focus({preventScroll:true});
      document.getElementById("top-summary").scrollIntoView();
    } catch {
      lead.replaceChildren(notice("The explanation could not be loaded. Your analysis is still available."), button);
    } finally {
      button.disabled = false;
    }
  }}));
}

function stageIndex(line, stage) {
  if (!stage) return 1;
  const i = line.stages.indexOf(stage);
  return i === -1 ? line.add(stage) : i;
}

function failed(into, text, repo, commit = null) {
  const again = repo
    ? h("button", {
        class: "pill",
        type: "button",
        text: "Try again",
        onclick: async event => {
          const button = event.currentTarget;
          button.disabled = true;
          button.textContent = "Requesting…";
          try {
            const job = await startJob(repo,commit);
            location.replace(jobLink(job));
          } catch (error) {
            failed(into, error.message, repo, commit);
          }
        },
      })
    : null;
  into.replaceChildren(notice(text, again,
    h("a", { class: "pill", href: "./#saved", text: "Saved reports" }),
    h("a", { class: "pill", href: "./", text: "Analyze another repo" })));
}

function notice(text, ...actions) {
  return h("div", { class: "notice reveal-in" }, h("p", { text }), actions.some(Boolean) ? h("div", { class: "actions" }, actions) : null);
}

// A vertical string with one step per line; the bob drops to the step under way.
function plumbLine(stages) {
  const list = h("ol", { class: "line" });
  const bob = h("span", { class: "bob", "aria-hidden": "true" }, bobShape());
  const node = h("div", { class: "line-wrap" }, bob, list);
  const state = {
    node,
    stages: [...stages],
    get size() {
      return this.stages.length;
    },
    add(stage) {
      this.stages.push(stage);
      list.append(item(stage));
      return this.stages.length - 1;
    },
    at(index, detail = "") {
      [...list.children].forEach((li, i) => {
        li.className = i < index ? "done" : i === index ? "now" : "later";
        li.setAttribute("aria-current", i === index ? "step" : "false");
        li.querySelector(".detail").textContent = i === index ? detail : "";
      });
      const target = list.children[Math.min(index, list.children.length - 1)];
      if (target) bob.style.transform = `translateY(${target.offsetTop + 11}px)`;
      node.classList.toggle("finished", index >= this.stages.length);
    },
    stop() {
      node.classList.add("stopped");
    },
  };
  const item = (stage) => h("li", { class: "later" }, h("span", { class: "label", text: stage }), h("span", { class: "detail" }));
  stages.forEach((s) => list.append(item(s)));
  return state;
}

// The panel that writes the explanation with the visitor's own key.
function writer(id, note) {
  const remembered = load("plumb:writer") || {};
  let provider = !FREE_MODELS_ONLY && Object.hasOwn(PROVIDERS, remembered.provider) ? remembered.provider : "openrouter";
  let tasks = null;
  let session = "";
  let answers = new Map();

  const why = h(
    "p",
    { class: "lead-text" },
    FREE_MODELS_ONLY
      ? "Your report works without AI. To add an explanation, use your own OpenRouter key with a free model. Your browser sends the key directly to OpenRouter. Free models have usage limits. "
      : "Your browser sends your key directly to the selected provider. Paid models are billed by the provider. ",
    h("a", { href: "privacy.html", text: "More on privacy" }),
  );
  const modelBox = h("div", { class: "field" });
  const key = h("input", { id: "key", type: "password", autocomplete: "off", spellcheck: "false" });
  const keyLink = h("a", { target: "_blank", rel: "noopener" });
  const remember = h("input", { id: "remember", type: "checkbox" });
  const estimate = h("p", { class: "note" });
  const go = h("button", { class: "pill primary", type: "submit", text: "Write the explanation" });
  go.disabled = true;
  const forget = h("button",{class:"pill",type:"button",text:"Forget key",onclick:()=>{
    const forgotten=removeKey("plumb:key:"+provider);
    key.value=""; remember.checked=false;
    error.replaceChildren(notice(forgotten ? "Key removed from this browser." : "Key cleared from this form. Clear site data to remove any saved copy."));
  }});
  const progress = h("div", { class: "writing" });
  const error = h("div", { "aria-live": "polite" });

  const pick = (name) => {
    provider = name;
    const p = PROVIDERS[name];
    key.placeholder = p.keyShape;
    key.value = loadText(`plumb:key:${name}`) || "";
    remember.checked = Boolean(key.value);
    keyLink.href = p.keyPage;
    keyLink.textContent = "Get a key";
    const input = h("input", {
      id: "model",
      type: "text",
      list: "model-list",
      autocomplete: "off",
      spellcheck: "false",
      value: remembered.provider === name && remembered.model && (!FREE_MODELS_ONLY || isFree(name, remembered.model)) ? remembered.model : p.model,
      oninput: sayEstimate,
    });
    modelBox.replaceChildren(h("label", { for: "model", text: "Model" }), input, h("datalist", { id: "model-list" }), h("p", { class: "hint", text: FREE_MODELS_ONLY ? "Choose a free model ending in :free." : p.hint }));
    if (name === "openrouter") suggestModels(modelBox);
    sayEstimate();
  };
  const sayEstimate = () => {
    if (!tasks) return;
    const tokens = tasks.tasks.reduce((n, t) => n + t.estimated_tokens, 0);
    const model = modelBox.querySelector("#model")?.value.trim() || "";
    if (FREE_MODELS_ONLY && !isFree(provider, model)) {
      estimate.textContent = "Only free OpenRouter models ending in :free can be used here.";
      return;
    }
    const cost = isFree(provider, model) ? "This model is free." : provider === "openrouter" ? "This model is billed to your OpenRouter account at its rates." : PROVIDERS[provider].note;
    estimate.textContent = `${plural(tasks.tasks.length, "request")}, about ${Math.round(tokens / 1000)}k input tokens in all. ${cost}`;
  };

  const choices = h(
    "div",
    { class: "choices", role: "radiogroup", "aria-label": "Model provider" },
    Object.entries(PROVIDERS).map(([name, p]) =>
      h("label", {}, h("input", { type: "radio", name: "provider", value: name, checked: name === provider, onchange: () => pick(name) }), h("span", { text: p.label })),
    ),
  );

  const form = h(
    "form",
    {
      class: "write-form",
      onsubmit: async (event) => {
        event.preventDefault();
        if(!tasks || go.disabled) return;
        const model = modelBox.querySelector("#model").value.trim();
        if (FREE_MODELS_ONLY && !isFree(provider, model)) {
          error.replaceChildren(notice("Select a free OpenRouter model ending in :free. No requests were sent."));
          modelBox.querySelector("#model").focus();
          return;
        }
        if (!key.value.trim() || !model) {
          error.replaceChildren(notice("Add a key and a model first."));
          return;
        }
        save("plumb:writer", { provider, model });
        if (remember.checked) saveText(`plumb:key:${provider}`, key.value.trim());
        else removeKey(`plumb:key:${provider}`);
        const next = JSON.stringify([id,tasks.nonce,provider,model]);
        if(session !== next){answers=new Map();session=next;}
        go.disabled = true;
        error.replaceChildren();
        try {
          await write(id, tasks, answers, { provider, model, key: key.value.trim() }, progress);
        } catch (failure) {
          const text = failure instanceof ModelError || failure instanceof ApiError ? failure.message : "Something went wrong while writing.";
          const done = answers.size;
          error.replaceChildren(notice(done ? `${text} ${plural(done, "section")} already written are kept; the button carries on from there.` : text));
          go.disabled = false;
          go.textContent = "Carry on writing";
        }
      },
    },
    FREE_MODELS_ONLY ? null : choices,
    modelBox,
    h("div", { class: "field" }, h("label", { for: "key", text: FREE_MODELS_ONLY ? "OpenRouter key" : "Key" }), key, keyLink),
    h("label", { class: "check" }, remember, " Remember this key in this browser"),
    forget, estimate,
    go,
  );

  const panel = h("section", { class: "writer reveal-in", "aria-labelledby": "writer-h" }, h("h2", { id: "writer-h", text: "Write the explanation" }), why, form, progress, error);
  if (FREE_MODELS_ONLY && loadText("plumb:key:anthropic")) {
    const clearOld = h("button", {class: "pill", type: "button", text: "Forget saved Anthropic key", onclick: () => {
      if (removeKey("plumb:key:anthropic")) clearOld.replaceWith(h("span", { role: "status", text: "Saved Anthropic key removed." }));
    }});
    panel.append(clearOld);
  }
  pick(provider);

  getJobPart(id, "tasks")
    .then((t) => {
      tasks = t;
      go.disabled = !tasks.tasks.length;
      sayEstimate();
    })
    .catch((failure) => {
      go.disabled = true;
      error.replaceChildren(notice(failure.message));
    });
  if (note) {
    // The server's own model tried and failed; say so, with its reason tucked away.
    why.prepend("Plumb's free model could not write this one just now. ");
    why.after(h("details", { class: "why-not" }, h("summary", { text: "What went wrong" }), h("p", { text: note })));
  } else {
    getHealth()
      .then((health) => {
        if (health.server_model && health.server_reports_left_today === 0) why.prepend("Plumb's free reports for today have been used. ");
      })
      .catch(() => {});
  }
  return panel;
}

async function suggestModels(box) {
  const models = await openRouterModels();
  const list = box.querySelector("datalist");
  if (!models.length || !list || !box.isConnected) return;
  list.replaceChildren(...models.map((m) => h("option", { value: m.id, label: m.free ? `${m.name.replace(/\s*\(free\)$/i, "")} · free` : m.name })));
}

async function write(id, tasks, answers, chosen, into) {
  const sections = tasks.tasks;
  const line = plumbLine([...sections.map((t) => t.title), "Checking references"]);
  into.replaceChildren(line.node);
  into.scrollIntoView({ block: "nearest", behavior: "instant" });
  const doneCount = () => sections.filter((t) => answers.has(t.section)).length;
  line.at(doneCount());
  // Sequential requests leave no background work after a failed section.
  const queue = sections.filter((t) => !answers.has(t.section));
  const worker = async () => {
    for (let task = queue.shift(); task; task = queue.shift()) {
      let text = await complete(chosen.provider, chosen.model, chosen.key, task.system, task.prompt);
      if (!readable(text)) text = await complete(chosen.provider, chosen.model, chosen.key, task.system, task.prompt);
      if (!readable(text)) throw new ModelError("The provider returned an unreadable section. Retry or change models.");
      answers.set(task.section, text);
      line.at(doneCount());
    }
  };
  await worker();
  line.at(sections.length);
  const report = await checkAnswers(id, {
    model: `${chosen.provider}:${chosen.model}`,
    nonce: tasks.nonce,
    answers: sections.map((t) => ({ section: t.section, text: answers.get(t.section) || "" })),
  });
  line.at(sections.length + 1);
  const direct = load("plumb:analysis:"+id);
  if(direct) report.facts=direct.facts;
  save(`plumb:written:${id}`, report);
  await wait(300);
  show(root, render(report));
  window.scrollTo({ top: 0 });
}

const wait = (ms) => new Promise((done) => setTimeout(done, ms));

// Browser storage may be missing or full; nothing here depends on it.
function load(name, store) {
  try {
    store ||= name.startsWith("plumb:written:") || name.startsWith("plumb:analysis:") ? sessionStorage : localStorage;
    return JSON.parse(store.getItem(name) || "null");
  } catch {
    return null;
  }
}
function save(name, value, store) {
  try {
    store ||= name.startsWith("plumb:written:") || name.startsWith("plumb:analysis:") ? sessionStorage : localStorage;
    store.setItem(name, JSON.stringify(value));
  } catch {
    /* not kept */
  }
}
function loadText(name) {
  try {
    return localStorage.getItem(name);
  } catch {
    return null;
  }
}
function saveText(name, value) {
  try {
    localStorage.setItem(name, value);
  } catch {
    /* not kept */
  }
}
function removeKey(name) {
  try {
    localStorage.removeItem(name);
    return true;
  } catch {
    return false;
  }
}
