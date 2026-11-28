// Browser-only entry point for As-Built: reads a locally picked folder inside the tab, skips
// dependency/test/hidden trees before reading bytes, sends only in-memory bytes to the local
// Web Worker, and mounts overview.js's interactive component and teaching view.

import { createApp, esc } from "./overview.js";

export const MAX_FILE_BYTES = 2 * 1024 * 1024;

export const SKIPPED_DIRS = new Set([
  "node_modules",
  "venv",
  "env",
  ".venv",
  "__pycache__",
  "build",
  "dist",
  "site-packages",
  "tests",
  "test",
  "__tests__",
  "vendor",
  "coverage",
]);

export const CHARTED_EXTENSIONS = new Set([
  ".py",
  ".js",
  ".jsx",
  ".ts",
  ".tsx",
  ".mjs",
  ".cjs",
  ".mts",
  ".cts",
]);

export const CHARTED_FILENAMES = new Set([
  "pyproject.toml",
  "requirements.txt",
  "package.json",
  "tsconfig.json",
  "jsconfig.json",
  "DECISIONS.md",
  "decisions.md",
]);

function extOf(name) {
  const dot = name.lastIndexOf(".");
  return dot >= 0 ? name.slice(dot).toLowerCase() : "";
}

function isChartedFile(baseName) {
  return CHARTED_FILENAMES.has(baseName) || CHARTED_EXTENSIONS.has(extOf(baseName));
}

function safeFolderName(raw) {
  const cleaned = String(raw || "")
    .trim()
    .replace(/[^A-Za-z0-9._-]/g, "-")
    .replace(/^[.-]+/, "");
  if (!cleaned || SKIPPED_DIRS.has(cleaned.toLowerCase())) {
    return "project";
  }
  return cleaned;
}

/**
 * Filter a browser FileList/Array of File objects into `{ folderName, files, skippedDirs, unreadFiles }`.
 * Dependency, test, and hidden directories are skipped BEFORE calling `file.arrayBuffer()`, so large
 * `node_modules` or `.git` folders are never read into memory.
 */
export async function collectProjectFiles(fileList) {
  const rawItems = Array.from(fileList || []);
  const normalized = [];
  for (const file of rawItems) {
    const rawPath = String(file?.webkitRelativePath || file?.name || "").replace(/\\/g, "/").replace(/^\/+/, "");
    if (!rawPath) continue;
    const parts = rawPath.split("/").filter(Boolean);
    if (!parts.length || parts.includes(".") || parts.includes("..")) continue;
    normalized.push({ file, parts });
  }

  // Strip a single shared root folder name when webkitdirectory prefixes every file with it.
  let folderName = "project";
  if (normalized.length > 0 && normalized.every((item) => item.parts.length >= 2)) {
    const first = normalized[0].parts[0];
    if (normalized.every((item) => item.parts[0] === first)) {
      folderName = safeFolderName(first);
      for (const item of normalized) {
        item.parts = item.parts.slice(1);
      }
    }
  }

  const skippedDirs = new Set();
  const unreadFiles = [];
  const files = [];

  for (const { file, parts } of normalized) {
    const dirParts = parts.slice(0, -1);
    const baseName = parts[parts.length - 1];
    let skipped = false;
    for (let i = 0; i < dirParts.length; i++) {
      const seg = dirParts[i];
      if (seg.startsWith(".")) {
        skipped = true;
        break;
      }
      if (SKIPPED_DIRS.has(seg)) {
        skippedDirs.add(dirParts.slice(0, i + 1).join("/"));
        skipped = true;
        break;
      }
    }
    if (skipped || baseName.startsWith(".")) continue;
    if (!isChartedFile(baseName)) continue;

    const relPath = parts.join("/");
    const size = typeof file.size === "number" ? file.size : 0;
    if (size > MAX_FILE_BYTES) {
      unreadFiles.push(`${relPath}: larger than 2 MB, so not read in the browser`);
      continue;
    }
    try {
      const buf = await file.arrayBuffer();
      if (buf.byteLength > MAX_FILE_BYTES) {
        unreadFiles.push(`${relPath}: larger than 2 MB, so not read in the browser`);
        continue;
      }
      files.push({ path: relPath, bytes: new Uint8Array(buf) });
    } catch (err) {
      unreadFiles.push(`${relPath}: could not read file (${String(err?.message || err)})`);
    }
  }

  return {
    folderName,
    files,
    skippedDirs: [...skippedDirs].sort(),
    unreadFiles,
  };
}

/** Wrap a Web Worker instance with promise-based `chart(collected)` and `askTeacher(body)` calls. */
export function createWorkerClient(makeWorker = () => new Worker(new URL("./browser_worker.js", import.meta.url), { type: "module" })) {
  let worker = null;
  let nextId = 1;
  const pending = new Map();

  function failAll(reason) {
    for (const [, slot] of pending) {
      slot.reject(new Error(reason));
    }
    pending.clear();
  }

  function ensureWorker() {
    if (worker) return worker;
    worker = makeWorker();
    worker.onmessage = (event) => {
      const msg = event?.data || {};
      const slot = pending.get(msg.id);
      if (!slot) return;
      pending.delete(msg.id);
      if (msg.ok) slot.resolve(msg.result);
      else slot.reject(new Error(msg.error || "Browser worker failed"));
    };
    worker.onerror = (event) => {
      const dead = worker;
      worker = null;
      dead?.terminate?.();
      failAll(event?.message || "Browser parser worker crashed (for example, stack limit exceeded)");
    };
    return worker;
  }

  function call(type, payload) {
    const w = ensureWorker();
    const id = nextId++;
    return new Promise((resolve, reject) => {
      pending.set(id, { resolve, reject });
      w.postMessage({ id, type, ...payload });
    });
  }

  return {
    warmup() {
      return call("warmup", {});
    },
    chart(collected) {
      return call("chart", { project: collected });
    },
    async askTeacher(body) {
      try {
        return await call("teacher", { body });
      } catch (err) {
        return { error: String(err?.message || err) };
      }
    },
  };
}

/** Wire the folder picker button and `<input webkitdirectory>` to the Worker and `overview.js`. */
export function mountBrowserApp(doc = document, client = createWorkerClient()) {
  const button = doc.getElementById("pick-folder");
  const input = doc.getElementById("folder-input");
  const statusEl = doc.getElementById("runtime-status");
  const overviewRoot = doc.getElementById("overview-root");
  if (!button || !input || !overviewRoot) return;

  let activeRun = 0;

  if (typeof client.warmup === "function") {
    client
      .warmup()
      .then(() => {
        if (statusEl) statusEl.textContent = "Parser ready (safe to turn Wi-Fi off)";
      })
      .catch((err) => {
        if (statusEl) statusEl.textContent = `Local parser failed to load: ${String(err?.message || err)}`;
      });
  }

  button.addEventListener("click", () => {
    input.value = "";
    input.click();
  });

  input.addEventListener("change", async () => {
    if (!input.files || input.files.length === 0) return;
    const runId = ++activeRun;
    button.disabled = true;
    overviewRoot.innerHTML = `<p class="ov-empty" role="status">Reading and charting your project locally in this browser tab…</p>`;
    try {
      const collected = await collectProjectFiles(input.files);
      if (runId !== activeRun) return;
      if (collected.files.length === 0) {
        const why = collected.unreadFiles.length
          ? `Could not chart folder: ${esc(collected.unreadFiles.join("; "))}`
          : "No Python or JavaScript/TypeScript source files were found in the chosen folder.";
        overviewRoot.innerHTML = `<div class="ov-error" role="alert">${why}</div>`;
        return;
      }
      const { overview, teach } = await client.chart(collected);
      if (runId !== activeRun) return;
      createApp(overviewRoot, overview, teach, (body) => client.askTeacher(body));
    } catch (err) {
      if (runId !== activeRun) return;
      overviewRoot.innerHTML = `<div class="ov-error" role="alert">Could not chart folder: ${esc(err?.message || err)}</div>`;
    } finally {
      if (runId === activeRun) {
        button.disabled = false;
      }
    }
  });
}

if (typeof document !== "undefined" && document.getElementById("pick-folder")) {
  mountBrowserApp(document);
}
