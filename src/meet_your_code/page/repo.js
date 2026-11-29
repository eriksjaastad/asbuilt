// Chart a PUBLIC GitHub repository in this browser tab. The visitor's browser fetches the files
// straight from GitHub (api.github.com for the file list, raw.githubusercontent.com for the files),
// and the same in-tab reader as the folder page charts them. No server of ours sees the repository.
// `repo.html?repo=owner/name` is the shareable link: opening it charts that repository again.

import { createApp, esc } from "./overview.js";
import { MAX_FILE_BYTES, READY_LOST, createWorkerClient, pathVerdict, safeFolderName, tooBig } from "./browser.js";

export const REPO_READY = "Ready.";

export const API = "https://api.github.com";
export const RAW = "https://raw.githubusercontent.com";
// GitHub serves 60 unauthenticated API lookups an hour per network; one chart uses two. Files come
// from raw.githubusercontent.com, which is not counted, but a cap keeps a huge repo from stalling the tab.
export const MAX_FILES = 400;
const PARALLEL = 8;
const NAME = /^[A-Za-z0-9_.-]+$/;

/** `owner/name` from "owner/name" or a github.com URL, or null when it is not a repository name. */
export function parseRepo(text) {
  let s = String(text || "").trim();
  s = s.replace(/^https?:\/\/(www\.)?github\.com\//i, "").replace(/^github\.com\//i, "");
  const [owner = "", rawName = ""] = s.split(/[/?#]/);
  const name = rawName.replace(/\.git$/i, "");
  if (!owner || !name || !NAME.test(owner) || !NAME.test(name) || owner.startsWith(".") || name.startsWith(".")) return null;
  return `${owner}/${name}`;
}

class RepoError extends Error {}

async function getJson(fetchFn, url) {
  const res = await fetchFn(url, { headers: { Accept: "application/vnd.github+json" } });
  if (res.status === 404) throw new RepoError("Meet Your Code can only read public repositories, and GitHub says this one is private or does not exist.");
  // Only a spent quota is "used up": GitHub also answers 403 for other refusals.
  if ((res.status === 403 || res.status === 429) && res.headers.get("X-RateLimit-Remaining") === "0") {
    const reset = Number(res.headers.get("X-RateLimit-Reset"));
    const when = reset ? ` after ${new Date(reset * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}` : " in a while";
    throw new RepoError(`GitHub allows 60 lookups an hour from your network, and they are used up. Try again${when}.`);
  }
  if (!res.ok) throw new RepoError(`GitHub refused this request (HTTP ${res.status}).`);
  return res.json();
}

// Each segment is escaped on its own: a branch like feature/x stays a path, as GitHub expects.
const segments = (text) => text.split("/").map(encodeURIComponent).join("/");
const rawUrl = (raw, repo, ref, path) => `${raw}/${repo}/${segments(ref)}/${segments(path)}`;

/**
 * Fetch a public repository's charted files into the shape `collectProjectFiles` returns, applying
 * the same folder, file-type and size rules. Throws an Error with a plain message on failure.
 */
export async function fetchRepo(repo, { fetchFn = fetch, api = API, raw = RAW } = {}) {
  const meta = await getJson(fetchFn, `${api}/repos/${repo}`);
  const ref = String(meta.default_branch || "");
  if (!ref) throw new RepoError("GitHub did not say which branch this repository uses.");
  const tree = await getJson(fetchFn, `${api}/repos/${repo}/git/trees/${encodeURIComponent(ref)}?recursive=1`);

  const skippedDirs = new Set();
  const unreadFiles = [];
  const wanted = [];
  for (const entry of tree.tree || []) {
    if (entry.type !== "blob" || typeof entry.path !== "string") continue;
    const parts = entry.path.split("/").filter(Boolean);
    if (!parts.length || parts.includes("..")) continue;
    const verdict = pathVerdict(parts);
    if (verdict.skippedDir) skippedDirs.add(verdict.skippedDir);
    if (!verdict.read) continue;
    if ((entry.size || 0) > MAX_FILE_BYTES) unreadFiles.push(tooBig(entry.path));
    else wanted.push(entry.path);
  }
  if (tree.truncated) {
    unreadFiles.push("GitHub listed only part of this repository (it is very large), so some files were not read");
  }
  if (wanted.length > MAX_FILES) {
    for (const path of wanted.splice(MAX_FILES)) {
      unreadFiles.push(`${path}: past the first ${MAX_FILES} files, so not read in the browser`);
    }
  }

  const files = [];
  let next = 0;
  const worker = async () => {
    while (next < wanted.length) {
      const path = wanted[next++];
      try {
        const res = await fetchFn(rawUrl(raw, repo, ref, path));
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const bytes = new Uint8Array(await res.arrayBuffer());
        if (bytes.byteLength > MAX_FILE_BYTES) unreadFiles.push(tooBig(path));
        else files.push({ path, bytes });
      } catch (err) {
        unreadFiles.push(`${path}: could not download from GitHub (${String(err?.message || err)})`);
      }
    }
  };
  await Promise.all(Array.from({ length: PARALLEL }, worker));
  files.sort((a, b) => (a.path < b.path ? -1 : 1));

  // A GitHub repository always has history, but Meet Your Code can't read it here: say so, never "none".
  return { folderName: safeFolderName(repo.split("/")[1]), files, skippedDirs: [...skippedDirs].sort(), unreadFiles: unreadFiles.sort(), hasGit: true };
}

/** Wire the repository form and `?repo=` link to the worker and `overview.js`. */
export function mountRepoApp(doc = document, client = null, fetchFn = fetch, loc = globalThis.location, hist = globalThis.history) {
  const form = doc.getElementById("repo-form");
  const input = doc.getElementById("repo-input");
  const statusEl = doc.getElementById("runtime-status");
  const shareEl = doc.getElementById("repo-share");
  const root = doc.getElementById("overview-root");
  if (!form || !input || !root) return;
  client ??= createWorkerClient(undefined, () => {
    if (statusEl) statusEl.textContent = READY_LOST;
  });
  client.warmup?.().then(
    () => statusEl && (statusEl.textContent = REPO_READY),
    (err) => statusEl && (statusEl.textContent = `The reader failed to load: ${String(err?.message || err)}`),
  );

  let activeRun = 0;
  const run = async (text) => {
    const repo = parseRepo(text);
    if (!repo) {
      root.innerHTML = `<div class="ov-error" role="alert">That is not a GitHub repository name. Use owner/name, for example psf/requests.</div>`;
      return;
    }
    const runId = ++activeRun;
    input.value = repo;
    if (shareEl) shareEl.innerHTML = "";
    root.innerHTML = `<p class="ov-empty" role="status">Downloading ${esc(repo)} from GitHub into this tab. A big repository can take a minute.</p>`;
    try {
      const collected = await fetchRepo(repo, { fetchFn });
      if (runId !== activeRun) return;
      if (!collected.files.length) {
        root.innerHTML = `<div class="ov-error" role="alert">${esc(repo)} has no Python, JavaScript or TypeScript files Meet Your Code could read.</div>`;
        return;
      }
      const { overview, teach } = await client.chart(collected);
      if (runId !== activeRun) return;
      createApp(root, overview, teach, (body) => client.askTeacher(body));
      const link = new URL(loc.href);
      link.search = `?repo=${repo}`;
      link.hash = "";
      hist?.replaceState?.(null, "", link.href);
      if (shareEl) shareEl.innerHTML = `Share this chart: <a href="${esc(link.href)}">${esc(link.href)}</a>`;
    } catch (err) {
      if (runId !== activeRun) return;
      const why = err instanceof RepoError ? err.message : `Could not chart ${repo}: ${String(err?.message || err)}`;
      root.innerHTML = `<div class="ov-error" role="alert">${esc(why)}</div>`;
    }
  };

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    run(input.value);
  });
  const fromLink = new URLSearchParams(loc?.search || "").get("repo");
  if (fromLink) run(fromLink);
}

if (typeof document !== "undefined" && document.getElementById("repo-form")) {
  mountRepoApp(document);
}
