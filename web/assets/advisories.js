// Match exact package releases against public records, without sending repository context.
import {usageFor,sourceEvidence,remediation} from "./usage.js";
import {githubFile, h, plural} from "./common.js";

const BASE = "https://api.osv.dev/v1/";
const BATCH = 200;
const DETAILS = 40;

async function request(path, signal, queries) {
  const response = await fetch(BASE + path, {
    signal, credentials:"omit", referrerPolicy:"no-referrer", redirect:"error",
    ...(queries ? {method:"POST", headers:{"Content-Type":"application/json"},
      body:JSON.stringify({queries})} : {}),
  });
  if (!response.ok) throw Error("OSV unavailable");
  return response.json();
}

function key(pin) {
  return JSON.stringify([pin.ecosystem, pin.name, pin.version]);
}

export function releases(pins) {
  const groups = new Map();
  for (const pin of pins) {
    if (!groups.has(key(pin))) groups.set(key(pin), {...pin, sources:[]});
    groups.get(key(pin)).sources.push(pin);
  }
  return [...groups.values()];
}

async function lookup(pins, signal, read) {
  const results = new Map();
  for (let i=0; i<pins.length; i+=BATCH) {
    const batch = pins.slice(i,i+BATCH);
    const queries = batch.map(({ecosystem,name,version})=>({package:{ecosystem,name},version}));
    try {
      const data = await read("querybatch", signal, queries);
      if (!Array.isArray(data.results) || data.results.length !== batch.length) break;
      for (const [j,row] of data.results.entries()) {
        if (!row || typeof row!=="object" || Array.isArray(row) || row.error) continue;
        const vulns = row.vulns === undefined ? [] : row.vulns;
        if (!Array.isArray(vulns) || !vulns.every(v=>typeof v?.id==="string" &&
          /^[a-z0-9][\w.-]{1,120}$/i.test(v.id))) continue;
        results.set(key(batch[j]), {ids:[...new Set(vulns.map(v=>v.id))], partial:!!row.next_page_token});
      }
    } catch {
      // Do not retry a failing provider for every chunk. Preserve completed batches.
      break;
    }
  }
  return results;
}

// Let OSV decide affectedness. Only order plain numeric upgrade candidates locally.
function newer(a,b) {
  const simple = /^\d{1,9}(?:\.\d{1,9}){0,3}$/;
  if (!simple.test(a) || !simple.test(b)) return 0;
  const left = a.split(".").map(Number), right=b.split(".").map(Number);
  for (let i=0;i<4;i++) {
    const delta = (left[i]||0)-(right[i]||0);
    if (delta) return delta;
  }
  return 0;
}

function normal(eco, name) {
  if (eco==="PyPI") return name.toLowerCase().replace(/[-_.]+/g,"-");
  if (eco==="NuGet") return name.toLowerCase();
  return name;
}

function fixes(pin, docs) {
  const candidates = new Set();
  for (const doc of docs) {
    for (const item of doc.affected || []) {
      const pkg = item?.package;
      if (pkg?.ecosystem !== pin.ecosystem || typeof pkg.name!=="string" ||
        normal(pin.ecosystem,pkg.name)!==normal(pin.ecosystem,pin.name)) continue;
      for (const range of item.ranges || []) {
        if (!["SEMVER","ECOSYSTEM"].includes(range.type)) continue;
        for (const event of range.events || []) {
          const version = event.fixed;
          if (typeof version==="string" && newer(version,pin.version)>0) candidates.add(version);
        }
      }
    }
  }
  return [...candidates].sort(newer).slice(0,8);
}

async function match(pins, signal, read) {
  const results = await lookup(pins,signal,read);
  const ids = [...new Set([...results.values()].flatMap(r=>r.ids))].slice(0,DETAILS);
  const docs = new Map();
  async function load() {
    while (ids.length && !signal.aborted) {
      const id = ids.shift();
      try {
        const doc = await read("vulns/"+encodeURIComponent(id),signal);
        if (doc?.id===id && Array.isArray(doc.affected)) docs.set(id,doc);
      } catch { break; }
    }
  }
  await Promise.all([load(),load(),load(),load()]);
  const matches = [];
  const upgrades = new Map();
  let incomplete = 0;
  for (const pin of pins) {
    const row = results.get(key(pin));
    if (!row || row.partial) incomplete++;
    if (!row?.ids.length) continue;
    const active = row.ids.map(id=>docs.get(id) || {id, missing:true}).filter(d=>!d.withdrawn);
    if (!active.length) continue;
    const candidates = fixes(pin,active).map(version=>({...pin,version}));
    for (const candidate of candidates) {
      if (upgrades.size<200) upgrades.set(key(candidate),candidate);
    }
    matches.push({pin,active,candidates,partial:row.partial});
  }
  const verified = await lookup([...upgrades.values()],signal,read);
  for (const m of matches) {
    m.upgrade = m.candidates.find(c=>{
      const row=verified.get(key(c));
      return row && !row.partial && row.ids.length===0;
    })?.version;
  }
  return {matches,incomplete,checked:results.size,results};
}

export async function checkVersions(pins, read=request) {
  const controller = new AbortController();
  const timer = setTimeout(()=>controller.abort(),35000);
  try {
    return await match(pins,controller.signal,read);
  } finally {
    clearTimeout(timer);
  }
}

// Give maintainers a dependency-specific next step without executing an updater.
function guidance(m,use) {
  const {pin,upgrade,candidates} = m;
  const target = upgrade
    ? "Review an upgrade to " + upgrade + ". OSV returned no matches for this candidate. Check compatibility before upgrading."
    : candidates.length
      ? "No candidate cleared the follow-up check. Review the latest maintained releases and their advisories."
      : "No upgrade verified. Check the advisory for a supported patch, or consider replacing this dependency.";
  return target + " " + remediation(pin,upgrade,use) + " Run tests and recheck the new commit.";
}

// Compare advisory symbols locally, after the package version check.
// A textual reference is only a review hint. It could even describe the workaround.
function normalize(value) {
  if (typeof value!=="string" || value.length>300) return "";
  const symbol=value.trim().replace(/\(\)$/,"").replace(/^\\/,"")
    .replace(/::|->|\\|#/g,".");
  return /^[\w@$/-]+(?:\.[\w$/-]+)*$/.test(symbol) ? symbol : "";
}

const list=value=>Array.isArray(value)?value.slice(0,200):[];

function names(item,eco) {
  const symbols=new Set();
  const data=item.ecosystem_specific;
  const add=value=>{
    const symbol=normalize(value);
    if(symbol && symbols.size<300) symbols.add(symbol);
  };
  if(eco==="Go") {
    for(const entry of list(data?.imports)) {
      if(typeof entry?.path!=="string" || entry.path.length>200) continue;
      for(const name of list(entry.symbols)) {
        if(typeof name==="string" && name.length<100) add(entry.path+"."+name);
      }
    }
  }
  if(eco==="crates.io") {
    for(const name of list(data?.affects?.functions)) add(name);
  }
  for(const field of [data?.affected_functions,item.database_specific?.affected_functions]) {
    for(const name of list(field)) add(name);
  }
  return symbols;
}

export function affectedFunctions(doc,pin,use) {
  const affected=(Array.isArray(doc.affected)?doc.affected:[]).filter(a=>a?.package?.ecosystem===pin.ecosystem &&
    typeof a.package.name==="string" && normal(pin.ecosystem,a.package.name)===normal(pin.ecosystem,pin.name));
  const unknown={label:"No function information",hits:[]};
  if(doc.missing) return {...unknown,label:"Advisory details unavailable"};
  if(!affected.length) return unknown;
  // A package-level query doesn't tell us which of several affected entries matched.
  if(affected.length!==1 || use.ambiguous) return {...unknown,label:"Function attribution uncertain"};
  const item=affected[0];
  if(Array.isArray(item.versions) && item.versions.length && !item.versions.includes(pin.version) &&
      !item.ranges?.length) return {...unknown,label:"Function attribution uncertain"};
  const symbols=names(item,pin.ecosystem);
  const known=use.calls.filter(s=>s.symbol);
  if(symbols.size) {
    const hits=known.filter(s=>symbols.has(s.symbol));
    const label=hits.length ? hits.every(s=>s.inferred) ? "Possible listed call" : "Listed function called" :
      known.length ? "No listed call observed" : "No resolved call to compare";
    return {label,hits,listed:[...symbols].slice(0,5)};
  }
  if(doc.affected.length!==1 || !known.length) return unknown;
  // Only consider explicitly qualified identifiers, never bare verbs or code blocks.
  const description=[doc.summary,doc.details].filter(s=>typeof s==="string")
    .map(s=>s.slice(0,16000)).join("\n").replace(/```[\s\S]*?```/g,"");
  const mentions=new Set();
  for(const match of description.matchAll(/`([^`\n]{1,300})`/g)) {
    const name=normalize(match[1]);
    if(name.includes(".")) mentions.add(name);
  }
  const hits=known.filter(s=>mentions.has(s.symbol) ||
    (s.symbol.split(".").length>2 && mentions.has(s.symbol.split(".").slice(-2).join("."))));
  return hits.length ? {label:"Call mentioned in text",hits,hint:true} : unknown;
}

function functionEvidence(ctx,check) {
  return h("div",{class:"function-evidence"},
    h("strong",{text:check.label}),
    check.hint ? h("span",{text:" · Review the context. A mention may describe a workaround."}) : null,
    check.hits.some(s=>s.inferred) ? h("span",{text:" · Confirm inferred namespaces."}) : null,
    !check.hits.length && check.listed ? h("span",{text:" · "+check.listed.join(", ")}) : null,
    check.hits.slice(0,6).map(site=>{
      const last=site.steps.at(-1);
      return h("a",{href:githubFile(ctx.repo,last.path,last.line),
        text:site.symbol+" · "+last.path+" L"+last.line});
    }));
}

function result(ctx,m) {
  const {pin,active} = m;
  const use=usageFor(ctx.views.packages,pin);
  const docs = h("div",{class:"advisory-links"});
  const matchedCalls=new Set();
  for (const doc of active) {
    const check=affectedFunctions(doc,pin,use);
    if (check.listed) for (const site of check.hits) matchedCalls.add(site);
    const cve = doc.aliases?.find?.(s=>typeof s==="string" && s.startsWith("CVE-"));
    const title = doc.summary || cve;
    docs.append(h("a",{href:"https://osv.dev/vulnerability/"+encodeURIComponent(doc.id),
      text:doc.id+(title ? " · "+String(title).slice(0,160) : "")+" ↗"}));
    docs.append(functionEvidence(ctx,check));
  }
  const listed=[...matchedCalls].some(s=>!s.inferred);
  // Point the verification step at the relevant call even if other methods appeared first.
  if (matchedCalls.size) {
    const rank=s=>matchedCalls.has(s)?(s.inferred?1:0):2;
    use.calls.sort((a,b)=>rank(a)-rank(b));
    use.sites.sort((a,b)=>rank(a)-rank(b));
  }
  const links = pin.sources.map(source=>h("a",{href:githubFile(ctx.repo,source.path),
    text:(source.locked?"Locked · ":"Declared · ")+source.path}));
  return h("details",{class:"package-match"},
    h("summary",{},h("strong",{text:pin.name+" "+pin.version}),
      h("span",{text:pin.ecosystem+" · "+active.length+(m.partial?"+":"")+" records"}),
      h("span",{class:"usage-label",text:listed?"Listed function called":matchedCalls.size?"Possible listed call":use.label}),
      h("span",{class:"upgrade",text:m.upgrade?"Review "+m.upgrade:"Review manually"})),
    h("div",{class:"package-sources"},links), h("p",{text:guidance(m,use)}),sourceEvidence(ctx,pin,use),docs);
}

function display(ctx, audit, output) {
  const {checked,matches,incomplete} = audit;
  if (!checked) {
    output.replaceChildren("OSV unavailable. No versions were verified. Retry later.");
    return;
  }
  const count = matches.length;
  const message = plural(checked,"version")+" checked · "+count+" with published matches";
  const missing = matches.some(m=>m.active.some(d=>d.missing));
  output.replaceChildren(h("strong",{text:message}));
  if (incomplete || missing) output.append(h("p",{class:"note",
    text:(incomplete ? incomplete+" incomplete or failed queries. " : "")+
      (missing ? "Some advisory details are missing. Up to 40 records are opened per check." : "")}));
  if (!count) {
    output.append(h("p",{class:"note",text:"OSV coverage varies. Unresolved dependencies were not checked."}));
    return;
  }
  output.append(h("p",{class:"note",text:"Select a package to review source use and upgrade steps. A version match alone does not establish runtime exposure."}));
  const list=h("div");
  const more=h("button",{type:"button",class:"more-text",text:"Show more packages",onclick:append});
  let shown=0;
  function append() {
    const rows=matches.slice(shown,shown+8);
    list.append(...rows.map(m=>result(ctx,m)));
    shown+=rows.length;
    more.hidden=shown>=count;
  }
  append();
  output.append(list,more);
}

export function advisoryIndex(audit) {
  const index = new Map();
  for (const {active,pin} of audit.matches) {
    for (const doc of active) {
      for (const id of [doc.id,...(doc.aliases || [])]) {
        if (!index.has(id)) index.set(id,new Set());
        index.get(id).add(pin.name+" "+pin.version);
      }
    }
  }
  return index;
}

// Show every distinct release, including negative and incomplete answers.
function usageDetails(ctx,pin) {
  const use=usageFor(ctx.views.packages,pin);
  const panel=h("details",{class:"usage-details"},h("summary",{text:use.label+" · View evidence"}));
  panel.addEventListener("toggle",()=>{
    if (panel.open && panel.childElementCount===1) panel.append(sourceEvidence(ctx,pin,use));
  });
  return panel;
}

function inventoryList(ctx, pins) {
  const rows=h("div",{class:"release-list"});
  const filter=h("input",{class:"filter",type:"search","aria-label":"Filter dependencies",placeholder:"Find a package or version",oninput:draw});
  const count=h("span",{class:"note",role:"status"});
  const more=h("button",{type:"button",class:"more-text",text:"Show more versions",onclick:()=>{limit+=25;draw();}});
  const panel=h("details",{class:"inventory"},h("summary",{text:"Inspect versions and sources"}),filter,count,rows,more);
  let current=null;
  let limit=25;
  function draw() {
    const query=filter.value.trim().toLowerCase();
    const visible=pins.filter(p=>[p.ecosystem,p.name,p.version,...p.sources.map(s=>s.path)]
      .some(s=>s.toLowerCase().includes(query)));
    count.textContent=visible.length+" versions";
    more.hidden=visible.length<=limit;
    rows.replaceChildren(...visible.slice(0,limit).map(p=>{
      const result=current?.results.get(key(p));
      const matched=current?.byPackage.has(key(p));
      const state=!current ? "Unchecked" : matched ? "Advisory match" :
        !result || result.partial ? "Incomplete" : "No match returned";
      return h("div",{},h("strong",{text:p.name+" "+p.version}),
        h("span",{text:p.ecosystem+" · "+state}),
        h("div",{},p.sources.map(s=>h("a",{href:githubFile(ctx.repo,s.path),text:s.path}))),
        usageDetails(ctx,p));
    }));
  }
  panel.addEventListener("toggle",()=>{if(panel.open)draw();});
  function update(audit) {
    current=audit ? {results:audit.results, byPackage:new Set(audit.matches.map(m=>key(m.pin)))} : null;
    if(panel.open) draw();
  }
  return {panel,update};
}

export function dependencyCheck(ctx,notify) {
  const inventory=ctx.views.packages;
  if (!inventory) return h("p",{class:"note",text:"This snapshot predates dependency checks. Analyze the latest commit to check versions."});
  const pins=releases(inventory.pins);
  const output=h("div",{class:"check-results",role:"status"});
  const inventoryView=inventoryList(ctx,pins);
  const locked=pins.filter(p=>p.sources.some(s=>s.locked)).length;
  const details = [
    locked+" locked",
    (pins.length-locked)+" exact declarations",
    inventory.unresolved ? inventory.unresolved+" non-exact or unsupported entries" : "",
    inventory.skipped ? inventory.skipped+" skipped files" : "",
    inventory.truncated ? "inventory limit reached" : "",
    inventory.scanned!=null ? inventory.scanned+" source files traced"+(inventory.limited?" (partial)":"") : "",
  ].filter(Boolean).join(" · ");
  const label = pins.length ? "Check "+plural(pins.length,"version") : "";
  const run=h("button",{type:"button",class:"pill primary",text:label,onclick:async()=>{
    run.disabled=true;
    inventoryView.update(null);
    notify(null);
    output.replaceChildren("Checking published advisories and candidate fixes…");
    try {
      const audit=await checkVersions(pins);
      display(ctx,audit,output);
      inventoryView.update(audit);
      if(audit.checked) notify(advisoryIndex(audit));
    } catch {
      output.replaceChildren("The version check did not complete. Retry later.");
    } finally {
      run.disabled=false;
    }
  }});
  return h("div",{class:"dependency-check"},
    h("div",{class:"check-row"},h("strong",{text:"Dependency versions"}),pins.length?run:null),
    h("p",{class:"note",text:details}),
    h("p",{class:"note"},pins.length
      ? ["Sends package names, ecosystems and exact versions to ",h("a",{href:"https://osv.dev/",text:"OSV"}),". Includes development and transitive packages when recorded."]
      : "No supported pins found. Commit a supported lockfile and analyze again."),
    pins.length ? inventoryView.panel : null,output);
}
