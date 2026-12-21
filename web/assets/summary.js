// Extractive TextRank. Keep a small, topic-balanced graph even for very large
// reports. Ranking selects the original statements, never inventing citations.
const topics = ["public_api", "flow", "entry_points", "system", "structure", "build", "history"];
const stop = new Set("the and for with from this that uses code files public function class src def return".split(" "));

function rank(facts) {
  const terms = facts.map(f => new Set((f.statement.toLowerCase().match(/[a-z][a-z0-9_]{2,}/g) || [])
    .filter(t => !stop.has(t))));
  const edges = terms.map((a, i) => {
    const row = terms.map((b, j) => {
      if (i === j || !a.size || !b.size) return 0;
      let overlap = 0;
      for (const t of a) if (b.has(t)) overlap++;
      return overlap / Math.sqrt(a.size * b.size);
    });
    const total = row.reduce((sum, v) => sum + v, 0);
    return row.map(v => total ? v / total : 1 / row.length);
  });
  let scores = facts.map(() => 1);
  for (let step = 0; step < 16; step++) {
    scores = facts.map((_, i) => 0.15 + 0.85 * edges.reduce((s, row, j) => s + scores[j] * row[i], 0));
  }
  return facts.map((fact, i) => ({fact, score: scores[i]}))
    .sort((a, b) => b.score - a.score).map(item => item.fact);
}

function sentence(fact) {
  const text = fact.statement.trim()
    .replace(/^Public (function|class) (\w+)(?:\(.*?\))? in (\S+?): (.+)$/i,
      (_, kind, name, file, description) => "For the " + kind + " " + name +
        ", see " + file + ". Its documentation says “" + description + "”")
    .replace(/^Code in (.+) uses code in (.+) \(\d+ references?\)$/, "Code in $1 uses code in $2")
    .replace(/^HTTP route (.+) \(([^)]+)\) in (.+)$/, "The $2 route $1 is defined in $3")
    .replace(/^GitHub Actions workflow (.+)$/, "You can inspect the GitHub Actions workflow in $1")
    .replace(/^Build or deploy file (.+)$/, "For build or deployment details, see $1")
    .replace(/^(.+?) is used by (\d+) other files$/, "$2 other files use $1");
  const readable = text.replace(/^The (fastapi|spring|express|flask) route /i,
    (_, framework) => "The " + ({fastapi:"FastAPI", spring:"Spring", express:"Express", flask:"Flask"})[framework.toLowerCase()] + " route ");
  return {text: readable + (/[.!?”]$/.test(text) ? "" : "."), fact_ids: [fact.id]};
}

// Keep demos, CI helpers and test runners out of the opening explanation.
function introductory(fact) {
  if (/^(Package script |GitHub Actions workflow |Public name  |Command -)/.test(fact.statement)) return false;
  return !fact.evidence?.some(e => e.path && /(^|\/)(?:\.github|test[s]?|scripts|integration-testing|playground|benchmarks|tools|contrib|examples?|support|website)\//i.test(e.path));
}

function projectPurpose(facts) {
  for (const prefix of ["The package description says", "The README says"]) {
    const fact = facts.find(f => f.topic === "general" && f.statement.startsWith(prefix));
    if (fact) return {text:fact.statement, fact_ids:[fact.id]};
  }
}

export function localSummary(report) {
  const facts = report.facts;
  const candidates = topics.flatMap(topic => facts.filter(f => f.topic === topic && introductory(f) &&
    f.statement.length <= 240 && f.statement.trim() && !/^(\d+ .*found|.*makes \d+ names public)/.test(f.statement)).slice(0,12));
  const ranked = rank(candidates);
  const purpose = projectPurpose(facts);
  const claims = purpose ? [purpose] : [];
  const kind = facts.find(f => f.topic === "kind");
  const language = facts.find(f => f.topic === "languages");
  const label = {library:"library", service:"service", cli:"command-line tool", website:"website", docs:"documentation project"}[report.kind];
  const lang = report.views?.stats?.find(s => s.label === "Language")?.value;
  if (kind && label) {
    const uses = language && lang && language.statement.toLowerCase().includes(lang.toLowerCase());
    claims.push({text: report.repo.name + " looks like a " + label + (uses ? " with " + lang + " code" : "") + ".",
      fact_ids: uses ? [kind.id, language.id] : [kind.id]});
  }
  for (const group of [["public_api", "flow", "entry_points"], ["structure", "system"], ["build", "history"]]) {
    const best = ranked.find(f => group.includes(f.topic) && f.topic === "public_api" &&
      /^Public (function|class) .* in \S+?: .+/.test(f.statement)) ||
      ranked.find(f => group.includes(f.topic) && /^Public (function|class|interface) /.test(f.statement)) ||
      ranked.find(f => group.includes(f.topic));
    if (best) claims.push(sentence(best));
    if (claims.length === 3) break;
  }
  if (claims.length < 2) {
    for (const f of facts.filter(f=>f.topic === "general" && !f.statement.startsWith("The README says") && !f.statement.startsWith("The package description says")).slice(0, 2)) {
      const path = f.evidence.find(e=>e.path)?.path;
      if (!path) continue;
      claims.push({text:f.statement.replace(/\.$/,"") + " (" + path + ").",fact_ids:[f.id]});
    }
  }
  if (!claims.length && facts.length) claims.push(sentence(kind || language || facts[0]));
  return {id:"explanation", title:"Code summary · TextRank", claims};
}

// Reject incomplete, stale or uncited results before changing the visible report.
export function hostedSummary(analysis, report) {
  if (report?.mode !== "model" || !report.model ||
      !["owner", "name", "commit"].every(k => report.repo?.[k] === analysis.repo[k])) return null;
  const ids = new Set(analysis.facts.map(f => f.id));
  const claims = report.sections.find(s => s.id === "overview")?.claims.filter(c =>
    c.text.trim() && c.fact_ids.length && c.fact_ids.every(id => ids.has(id)));
  const purpose = projectPurpose(analysis.facts);
  if (claims?.length && purpose && !claims.some(c => c.fact_ids.includes(purpose.fact_ids[0]))) {
    claims.unshift(purpose);
  }
  return claims?.length ? {id:"explanation", title:"AI explanation · " + (report.model === "openrouter:openrouter/free" ? "OpenRouter Free" : report.model), claims} : null;
}
