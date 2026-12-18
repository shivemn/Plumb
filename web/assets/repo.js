// Preserve explicit revisions. Never silently discard a pasted branch or file.
export function repository(input) {
  const value = String(input)
    .trim()
    .replace(/^git@github\.com:/i, "")
    .replace(/^(?:https?:\/\/)?(?:www\.)?github\.com\//i, "");
  const m =
    /^([\w-]{1,39})\/([A-Za-z0-9._-]{1,100}?)(?:\.git)?(?:\/(?:commit|tree)\/([a-f0-9]{7,40}))?\/?(?:[?#].*)?$/i.exec(
      value,
    );
  if (!m || m[1].includes("_") || /^\.{1,2}$/.test(m[2])) return null;
  return { repo: m[1] + "/" + m[2], commit: m[3]?.toLowerCase() || null };
}

export function jobLink(job) {
  const params = new URLSearchParams({ job: job.id, repo: job.repo });
  if (job.commit) params.set("commit", job.commit);
  return "report.html?" + params;
}
