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
// A request GitHub never answers would otherwise leave the page waiting forever.
export const FETCH_TIMEOUT_MS = 30_000;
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

async function getJson(fetchFn, url, timeoutMs) {
  let res;
  try {
    res = await fetchFn(url, { headers: { Accept: "application/vnd.github+json" }, signal: AbortSignal.timeout(timeoutMs) });
  } catch (err) {
    if (err?.name === "TimeoutError") throw new RepoError(`GitHub did not answer within ${Math.round(timeoutMs / 1000)} seconds. Try again in a moment.`);
    throw err;
  }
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
 * `onProgress(done, total)` is called after each file, so the page can show the download moving.
 * Each request, body included, gets `timeoutMs`; a file that runs out is listed as not downloaded.
 */
export async function fetchRepo(repo, { fetchFn = fetch, api = API, raw = RAW, onProgress = () => {}, timeoutMs = FETCH_TIMEOUT_MS } = {}) {
  const meta = await getJson(fetchFn, `${api}/repos/${repo}`, timeoutMs);
  const ref = String(meta.default_branch || "");
  if (!ref) throw new RepoError("GitHub did not say which branch this repository uses.");
  const tree = await getJson(fetchFn, `${api}/repos/${repo}/git/trees/${encodeURIComponent(ref)}?recursive=1`, timeoutMs);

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
  let done = 0;
  onProgress(0, wanted.length);
  const worker = async () => {
    while (next < wanted.length) {
      const path = wanted[next++];
      try {
        const res = await fetchFn(rawUrl(raw, repo, ref, path), { signal: AbortSignal.timeout(timeoutMs) });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const bytes = new Uint8Array(await res.arrayBuffer());
        if (bytes.byteLength > MAX_FILE_BYTES) unreadFiles.push(tooBig(path));
        else files.push({ path, bytes });
      } catch (err) {
        unreadFiles.push(`${path}: could not download from GitHub (${String(err?.message || err)})`);
      }
      onProgress(++done, wanted.length);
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
    const runId = ++activeRun; // first, so an earlier run's progress never covers this one's message
    if (!repo) {
      root.innerHTML = `<div class="ov-error" role="alert">That is not a GitHub repository name. Use owner/name, for example psf/requests.</div>`;
      return;
    }
    input.value = repo;
    if (shareEl) shareEl.innerHTML = "";
    const say = (text) => {
      if (runId === activeRun) root.innerHTML = `<p class="ov-empty" role="status">${esc(text)}</p>`;
    };
    say(`Downloading ${repo} from GitHub into this tab…`);
    let ticker = null;
    try {
      const collected = await fetchRepo(repo, {
        fetchFn,
        onProgress: (done, total) => say(`Downloading ${repo} from GitHub into this tab: ${done} of ${total} files…`),
      });
      if (runId !== activeRun) return;
      if (!collected.files.length) {
        root.innerHTML = `<div class="ov-error" role="alert">${esc(repo)} has no Python, JavaScript or TypeScript files Meet Your Code could read.</div>`;
        return;
      }
      // Reading the files runs Python in this tab and takes seconds (much longer with the browser's
      // developer tools open), so the page says what it is doing and that it is still going.
      const started = Date.now();
      const charting = () => {
        const secs = Math.round((Date.now() - started) / 1000);
        say(`Downloaded ${collected.files.length} files. Charting them in this tab… ${secs} s (a few seconds for most repositories, longer for big ones or with developer tools open)`);
      };
      charting();
      ticker = setInterval(charting, 1000);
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
    } finally {
      clearInterval(ticker);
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
