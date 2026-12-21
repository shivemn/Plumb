// Show what is actually linked. A package layout is not proof of a runtime topology.
import {githubFile, h, plural} from "./common.js";

export function design(kind, views, workspace) {
  const parts = views.system?.parts || [];
  const routes = views.routes || [];
  const http = routes.filter(r => r.kind.startsWith("HTTP")).length;
  const services = parts.filter(p=>p.role==="service").length;
  const words = [];
  if (workspace) words.push("Multi-package workspace");
  if (http) words.push("HTTP service");
  if (routes.some(r=>r.kind==="Command")) words.push("CLI");
  if (routes.some(r=>/consumer/i.test(r.kind))) words.push("Message consumer");
  if (routes.some(r=>/scheduled/i.test(r.kind))) words.push("Scheduled jobs");
  if (kind==="library" || views.api_root) words.push("Library");
  if (services) words.push(plural(services,"service definition"));
  if (!words.length && views.imports?.length) words.push("Module dependencies");
  return words.join(" · ") || ({
    docs:"Documentation", website:"Website", data:"Data project", cli:"CLI",
    service:"Service", small:"Source layout"
  }[kind] || "Project layout");
}

// Pick a real import hub, with incoming and outgoing links kept distinct.
export function hubs(imports) {
  const graph = new Map();
  function module(path) {
    if (!graph.has(path)) graph.set(path,{path,uses:new Map(),users:new Map()});
    return graph.get(path);
  }
  for (const e of imports) {
    if (e.source===e.target) continue;
    module(e.source).uses.set(e.target,e);
    module(e.target).users.set(e.source,e);
  }
  const weight = m => m.uses.size + m.users.size;
  return [...graph.values()].sort((a,b)=>weight(b)-weight(a) || a.path.localeCompare(b.path));
}

export function moduleMap(ctx) {
  const modules = hubs(ctx.views.imports || []);
  if (!modules.length) return null;
  const links = h("div", {class:"module-links", "aria-live":"polite"});
  const select = h("select",{"aria-label":"Inspect module",onchange:draw},
    modules.slice(0,100).map((m,i)=>h("option",{value:i,text:m.path})));
  function draw() {
    const m = modules[select.selectedIndex];
    function side(label, edges, incoming) {
      return h("div",{}, h("strong",{text:label+" · "+edges.size}),
        [...edges].slice(0,4).map(([path,e])=>
          h("div",{class:"module-edge"},h("a",{href:githubFile(ctx.repo,path,incoming ? e.line : null),text:path}),
            !incoming && e.line ? h("a",{class:"source-line",href:githubFile(ctx.repo,m.path,e.line),text:"L"+e.line}) : null)),
        !edges.size ? h("span",{text:"None resolved"}) : null);
    }
    links.replaceChildren(
      h("a",{class:"module-root",href:githubFile(ctx.repo,m.path),text:m.path}),
      side("Imported by",m.users,true), side("Imports",m.uses,false));
  }
  draw();
  return h("div",{class:"module-map"},select, links,
    h("p",{class:"note",text:"Most connected files by static imports. Up to four links per direction."}));
}

// Require a continuous chain of two resolved imports before naming a layered path.
// Match whole folder names or filename suffixes, never a free-text README claim.
function role(path) {
  if (/(?:^|\/)(?:tests?|__tests__|examples?|fixtures?|benchmarks?|demos?)(?:\/|\.)/i.test(path)) return "";
  const name = path.split("/").pop().replace(/\.[^.]+$/, "");
  const folder = path.split("/").slice(0,-1);
  const roles = [
    ["presentation", /^(controllers?|routes?|handlers?|views?|endpoints?|routers?)$/i],
    ["logic", /^(services?|use[_-]?cases?|interactors?|domain)$/i],
    ["data", /^(repositor(?:y|ies)|dao|stores?|persistence|models?|data[_-]?access)$/i],
  ];
  const suffix = name.replace(/([a-z])([A-Z])/g,"$1 $2").split(/[ ._-]/).pop();
  for (const item of [suffix, ...folder.reverse()]) {
    const hit = roles.find(([,pattern])=>pattern.test(item));
    if (hit) return hit[0];
  }
  return "";
}

export function layeredPath(imports) {
  const data = new Map();
  for (const edge of imports) {
    if (role(edge.source)==="logic" && role(edge.target)==="data") data.set(edge.source, edge);
  }
  for (const edge of imports) {
    const next = data.get(edge.target);
    if (next && role(edge.source)==="presentation") return [edge,next];
  }
  return null;
}

export function architecturePath(ctx) {
  const path = layeredPath(ctx.views.imports || []);
  if (path) {
    const [a,b] = path;
    return h("div",{class:"design-path"},
      h("strong",{text:"Layered imports"}),
      [[a.source,a.line],[b.source,b.line],[b.target,null]].map(([file,line],i)=>[
        i ? " → " : null,h("a",{href:githubFile(ctx.repo,file,line),title:file,text:file.split("/").pop()})
      ]));
  }
  const flow = ctx.views.flows?.find(f=>f.steps.some(s=>s.caller===0 && !s.before));
  if (!flow) return null;
  const route = [flow.steps[0]];
  let i=0;
  while (route.length < 3) {
    i=flow.steps.findIndex(s=>s.caller===i && !s.before);
    if (i<0) break;
    route.push(flow.steps[i]);
  }
  return h("div",{class:"design-path"},h("strong",{text:flow.route}),
    route.map((step,n)=>[n ? " → " : null,h("a",{text:step.name,
      href:githubFile(ctx.repo,step.place.path,step.place.line)})]));
}
