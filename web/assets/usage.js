// All source evidence stays in the report. OSV only receives public package coordinates.
import {githubFile, h, plural} from "./common.js";

const supported = new Set(["npm", "PyPI", "Go", "Maven", "NuGet", "Packagist", "RubyGems", "crates.io"]);

export function usageFor(inventory,pin) {
  const paths=new Set(pin.sources.map(s=>s.path));
  const traces=(inventory.traces || []).filter(t=>t.ecosystem===pin.ecosystem &&
    t.name===pin.name && t.manifests.some(p=>paths.has(p)));
  const parents=[...new Set(pin.sources.flatMap(s=>s.parents || []))];
  const sites=traces.flatMap(t=>t.sites);
  const calls=sites.filter(s=>s.steps.length);
  const ambiguous=traces.some(t=>t.ambiguous);
  const label=ambiguous ? "Version uncertain" : calls.length ?
    calls.every(site=>site.inferred) ? "Possible call" : "Direct call" :
    sites.length ? "Import only" : parents.length ? "Lockfile parent found" :
    !inventory.scanned || !supported.has(pin.ecosystem) ? "Not traced" : "No import observed";
  return {traces,parents,sites,calls,ambiguous,label};
}

function link(ctx,place,label) {
  const source=place.path+(place.line ? " L"+place.line : "");
  return h("a",{href:githubFile(ctx.repo,place.path,place.line),title:source,
    text:label || source,"aria-label":label ? label+" in "+source : source});
}

function traceRow(ctx,site) {
  const last=site.steps.at(-1);
  return h("li",{},
    h("div",{class:"import-site"},site.qualified?"Qualified call ":"Import ",link(ctx,site.imported)),
    site.symbol ? h("div",{class:"note",text:(site.inferred?"Possible target · ":"Target · ")+site.symbol}) : null,
    last ? h("div",{class:"call-steps"},site.steps.map((s,i)=>[
      i ? h("span",{"aria-hidden":"true",text:" → "}) : null,
      link(ctx,s,(s.path!==site.steps[i-1]?.path && s.path!==site.imported.path
        ? s.path+" · " : "")+s.name+" · L"+s.line)
    ])) : h("span",{class:"note",text:"No direct call resolved in this file."}));
}

export function sourceEvidence(ctx,pin,use) {
  const inventory=ctx.views.packages;
  const info=use.ambiguous ?
    "Multiple versions share this project. Confirm which release resolves at each import before attributing a match." :
    use.calls.length ? "Static call sites cannot establish runtime exposure. Verify overloads and inputs." :
    use.sites.length ? "An import can load code even when no direct call is visible." :
    use.label==="Not traced" ? "No supported source trace for this dependency in this report." :
    "No direct import found in the scanned files. Dynamic, generated or indirect use may be missing.";
  const paths=new Set(use.sites.map(site=>site.imported.path));
  const impacted=new Set([...paths,...use.sites.flatMap(site=>site.steps.map(s=>s.path))]);
  const tests=new Set(ctx.views.tests || []);
  const related=[...new Set((ctx.views.imports || []).filter(e=>tests.has(e.source) &&
    impacted.has(e.target)).map(e=>e.source))].slice(0,4);
  const declarations=use.traces.filter(t=>t.declaration).map(t=>t.declaration);
  const targets=use.calls.map(s=>s.steps.at(-1).name);
  const last=use.calls[0]?.steps.at(-1);
  return h("div",{class:"source-evidence"},
    h("p",{class:"note",text:info}),
    use.sites.length && ["Maven","NuGet","RubyGems","Packagist"].includes(pin.ecosystem)
      ? h("p",{class:"note",text:"Package inferred from imports and namespaces. Verify the binding in your build."}) : null,
    use.parents.length ? h("p",{},"Lockfile parents by package name · ",
      use.parents.map((p,i)=>[i?", ":"",h("code",{text:p})]),
      ". Check which parent selects this version before updating it.") : null,
    declarations.length ? h("p",{},"Direct declaration · ",
      declarations.map((d,i)=>[i?", ":"",link(ctx,d)])) : null,
    use.sites.length ? h("details",{class:"trace-files",open:use.sites.length<=3},
      h("summary",{text:plural(paths.size,"source file")+" · "+plural(use.calls.length,"call site")}),
      h("ol",{},use.sites.map(s=>traceRow(ctx,s)))) : null,
    last ? h("p",{},"After updating, verify ",link(ctx,last,last.name+" in "+last.path),
      new Set(targets).size>1 ? " and the other calls shown above." : ".") : null,
    related.length ? h("p",{},"Related tests · ",related.map((p,i)=>[i?", ":"",link(ctx,{path:p})])) : null,
    inventory.limited ? h("p",{class:"note",text:"Partial source coverage. Only selected examples are shown."}) : null);
}

export function remediation(pin,upgrade,use) {
  const locked=pin.sources.find(s=>s.locked);
  const manifest=use.traces.find(t=>t.declaration)?.declaration?.path ||
    pin.sources.find(s=>!s.locked)?.path;
  const target=pin.name+(upgrade ? " to "+upgrade : " to a supported patched release");
  if (use.ambiguous) return "Resolve the version used by each workspace first. Update "+target+
    " where the affected version is selected. Check the remaining resolutions separately.";
  if (manifest) return "Update "+target+" in "+manifest+"."+
    (locked ? " Regenerate "+locked.path+" with the project’s package manager." : "");
  if (locked && use.parents.length) return "Check the "+use.parents.slice(0,3).join(", ")+
    " dependency constraints. Upgrade the parent or adjust its constraint to move "+target+
    ". Regenerate "+locked.path+" and verify the selected version.";
  if (locked) return "Update "+target+" through its owning manifest or parent. Regenerate "+locked.path+
    " with the project’s package manager.";
  return "Review "+pin.name+" and refresh the project’s dependency resolution.";
}
