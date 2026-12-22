// Pure fixture tests for OSV query ordering, aliases, remediation and failure states.
import {usageFor, remediation} from "../web/assets/usage.js";
import assert from "node:assert/strict";
import {affectedFunctions, checkVersions, releases} from "../web/assets/advisories.js";

const pin={ecosystem:"npm", name:"demo",version:"1.0.0",path:"package-lock.json",locked:true};
const other={...pin,ecosystem:"PyPI",path:"requirements.txt",locked:false};
const pins=releases([pin,other,{...pin,path:"apps/package-lock.json"},{...pin,version:"1.2.3"}]);
assert.equal(pins.length,3);
assert.equal(pins[0].sources.length,2);
const scoped={ecosystem:"npm",name:"demo",manifests:[pin.path],sites:[{steps:[{name:"call"}]}]};
const inventory={scanned:2,traces:[scoped]};
assert.equal(usageFor(inventory,pins[0]).label,"Direct call");
assert.equal(usageFor(inventory,pins[1]).label,"No import observed");
assert.equal(usageFor({},pins[0]).label,"Not traced");
const nested={...pins[0],sources:[{...pin,path:"other/package-lock.json",parents:["wrapper"]}]};
const indirect=usageFor(inventory,nested);
assert.equal(indirect.label,"Lockfile parent found");
assert.match(remediation(nested,"2.0.0",indirect),/wrapper.*demo to 2\.0\.0.*other\/package-lock\.json/);
const uncertain=usageFor({traces:[{...scoped,ambiguous:true}]},pins[0]);
assert.equal(uncertain.label,"Version uncertain");
assert.match(remediation(pins[0],"2.0.0",uncertain),/Resolve the version/);
assert.equal(usageFor({traces:[{...scoped,sites:[{steps:[]}]}]},pins[0]).label,"Import only");
function compare(ecosystem,name,metadata,symbol,extra={}) {
  const pkg={ecosystem,name};
  const doc={affected:[{package:pkg,ecosystem_specific:metadata}],...extra};
  return affectedFunctions(doc,{...pkg,version:"1.0.0"},{calls:[{symbol}]});
}
const goMeta={imports:[{path:"example.org/lib/io",symbols:["Read"]}]};
assert.equal(compare("Go","example.org/lib",goMeta,"example.org/lib/io.Read").hits.length,1);
assert.equal(compare("Go","example.org/lib",goMeta,"example.org/lib/other.Read").hits.length,0);
assert.equal(compare("Go","example.org/lib",goMeta,undefined).label,"No resolved call to compare");
const rustMeta={affects:{functions:["example_lib::io::read"]}};
assert.equal(compare("crates.io","example-lib",rustMeta,"example_lib.io.read").hits.length,1);
assert.equal(compare("crates.io","example-lib",rustMeta,"example_lib.io.Read").hits.length,0);
for (const [eco,symbol] of [["Maven","org.demo.Parser.read"],["NuGet","Demo.Json.Parse"],
    ["Packagist","Vendor.Tools.Reader.load"],["RubyGems","Demo.Client.fetch"]]) {
  const metadata={affected_functions:[symbol]};
  assert.equal(compare(eco,"demo",metadata,symbol).hits.length,1);
  assert.equal(compare(eco,"demo",metadata,symbol+"More").hits.length,0);
  const hint=compare(eco,"demo",{},symbol,{details:"Review "+String.fromCharCode(96)+symbol+"()"+String.fromCharCode(96)});
  assert(hint.hint && !hint.listed);
  assert.equal(compare(eco,"demo",{},symbol,{details:"Review read()"}).hits.length,0);
  assert.equal(compare(eco,"demo",metadata,symbol,{affected:[]}).hits.length,0);
}
const sample={package:{name:"demo",ecosystem:"npm"},ecosystem_specific:{affected_functions:["demo.load"]}};
const matchCall={calls:[{symbol:"demo.load",inferred:true}]};
assert.equal(affectedFunctions({affected:[sample]},pin,matchCall).label,"Possible listed call");
assert.equal(affectedFunctions({affected:[sample,sample]},pin,matchCall).hits.length,0);
assert.equal(affectedFunctions({affected:[sample]},pin,{...matchCall,ambiguous:true}).hits.length,0);
assert.equal(affectedFunctions({affected:[{...sample,versions:["0.1.0"]}]},pin,matchCall).hits.length,0);
assert.equal(affectedFunctions({affected:[sample]},other,matchCall).hits.length,0);
const issue={id:"GHSA-test-test-test"};
const record={...issue, affected:[
  {package:{name:"demo",ecosystem:"PyPI"},ranges:[{type:"ECOSYSTEM",events:[{fixed:"1.0.1"}]}]},
  {package:{name:"other",ecosystem:"npm"},ranges:[{type:"SEMVER",events:[{fixed:"1.0.2"}]}]},
  {package:{name:"demo",ecosystem:"npm"},ranges:[
    {type:"GIT",events:[{fixed:"1.0.3"}]},
    {type:"SEMVER",events:[{fixed:"0.2.0"},{fixed:"1.10.0"},{fixed:"1.9.0"},{fixed:"2.0.0"}]}
  ]}
]};
const result=await checkVersions(pins,async(path,_,queries)=>{
  if(path==="vulns/"+issue.id) return record;
  assert.equal(path,"querybatch");
  assert(!JSON.stringify(queries).includes("path"));
  if(queries[0].version==="1.0.0")return {results:[{vulns:[issue]}, {},{}]};
  assert.deepEqual(queries.map(q=>q.version),["1.9.0","1.10.0","2.0.0"]);
  return {results:[{vulns:[{id:"OTHER-01"}]},{},{}]};
});
assert.equal(result.matches.length,1);
assert.equal(result.matches[0].upgrade,"1.10.0");
assert.equal(result.checked,3);
assert.equal(result.incomplete,0);
const failed=await checkVersions(pins,async()=>{throw Error("offline")});
assert.equal(failed.checked,0);
assert.equal(failed.incomplete,3);
const missing=await checkVersions([pin],async(path)=>{
  if(path==="querybatch")return {results:[{vulns:[issue],next_page_token:"more"}]};
  throw Error("unavailable");
});
assert.equal(missing.incomplete,1);
assert(missing.matches[0].active[0].missing);
assert.equal(missing.matches[0].upgrade,undefined);
const withdrawn=await checkVersions([pin],async path=>path==="querybatch"
 ?{results:[{vulns:[issue]}]}:{...record,withdrawn:"2022"});
assert.equal(withdrawn.matches.length,0);
const blocked=await checkVersions([pin],async(path,_,queries)=>path==="querybatch"
 ?{results:queries.map(()=>({vulns:[issue]}))}:record);
assert.equal(blocked.matches[0].upgrade,undefined);
const groups=[];
const many=await checkVersions(Array.from({length:203},(_,i)=>({...pin,name:"pkg"+i})),
  async(_,s,q)=>{groups.push(q.length);return {results:q.map(()=>({}))}});
assert.deepEqual(groups,[200,3]);
assert.equal(many.checked,203);
console.log("Dependency lookup, grouping, upgrade verification and error tests passed.");
