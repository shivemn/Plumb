// Local, opt-in snapshots. Keep only the report and its public source URL.
// A separate metadata store lets the home page list reports without decoding them.
import { h } from "./common.js";

function transaction(mode, work) {
  return new Promise((resolve, reject) => {
    const open = indexedDB.open("plumb-reports", 1);
    open.onupgradeneeded = () => {
      open.result.createObjectStore("reports");
      open.result.createObjectStore("index");
    };
    open.onerror = () => reject(open.error);
    open.onblocked = () => reject(Error("Storage blocked"));
    open.onsuccess = () => {
      const db = open.result;
      const tx = db.transaction(["reports", "index"], mode);
      tx.onabort = () => reject(tx.error);
      try {
        const request = work(tx.objectStore("reports"), tx.objectStore("index"));
        tx.oncomplete = () => resolve(request.result);
      } catch (error) {
        tx.abort();
        reject(error);
      } finally {
        db.close();
      }
    };
  });
}

export const stored = (id) => transaction("readonly", (reports) => reports.get(id));

export function saveButton(report) {
  const button = h("button", { class: "pill", type: "button", text: "Save on device" });
  const message = h("span", { class: "note", role: "status" });
  button.onclick = async () => {
    button.disabled = true;
    try {
      const { owner, name, commit } = report.repo;
      const id = crypto.randomUUID();
      const entry = { id, repo: owner + "/" + name, commit, model: report.model, time: Date.now() };
      // Strip the fragment so reopening starts at the report heading.
      const url = location.pathname + location.search;
      await transaction("readwrite", (reports, index) => {
        reports.put({ report, url }, id);
        return index.put(entry, id);
      });
      button.textContent = "Saved";
      message.replaceChildren(h("a", { href: "./#saved", text: "View saved reports" }));
    } catch {
      button.disabled = false;
      message.textContent = "Device storage unavailable. Download JSON to keep a copy.";
    }
  };
  return h("span", { class: "save-report" }, button, message);
}

export async function library() {
  const area = h("section", { class: "page-wrap library", id: "saved", hidden: true });
  let list;
  try {
    list = await transaction("readonly", (_, index) => index.getAll());
  } catch {
    return area;
  }
  if (!list.length) return area;
  area.hidden = false;
  area.append(h("h2", { text: "Saved on this device" }),
    h("p", { class: "note", text: "Clearing site data removes these copies. Download a backup for long-term storage." }));
  for (const entry of list.sort((a, b) => b.time - a.time)) {
    const label = entry.repo + " · " + entry.commit.slice(0, 7);
    const remove = h("button", { class: "pill", type: "button", text: "Remove", "aria-label": "Remove " + label });
    const row = h("div", { class: "saved-row" },
      h("a", { href: "report.html?saved=" + encodeURIComponent(entry.id), text: label }),
      h("span", { class: "note", text: entry.model + " · " + new Date(entry.time).toLocaleString() }), remove);
    remove.onclick = async () => {
      if (!confirm("Remove the saved copy of " + label + " from this device?")) return;
      try {
        await transaction("readwrite", (reports, index) => {
          reports.delete(entry.id);
          return index.delete(entry.id);
        });
        row.remove();
        if (!area.querySelector(".saved-row")) area.replaceChildren(h("p", { role: "status", text: "No saved reports." }));
      } catch {
        remove.textContent = "Removal failed. Retry";
      }
    };
    area.append(row);
  }
  return area;
}
