// Web Worker that boots local Pyodide + web-tree-sitter WASM from `./runtime/`, mounts Meet Your Code's
// Python modules from `./meet_your_code_src.json`, and charts user-picked files entirely in memory.

const BOOT_PYTHON = `
import json
import os
import shutil
import sys
import types
from pathlib import Path
import js
import tree_sitter as _native_ts

sys.path.insert(0, "/meet_your_code_pkg")

class _WtsNode:
    __slots__ = (
        "id",
        "type",
        "is_named",
        "has_error",
        "start_byte",
        "end_byte",
        "start_point",
        "end_point",
        "_fields",
        "_child_fields",
        "children",
        "named_children",
        "parent",
        "_source",
    )

    def __init__(self, raw, source):
        nid, ntype, is_named, has_err, sb, eb, sr, sc, er, ec, _pidx, _fname = raw
        self.id = nid
        self.type = ntype
        self.is_named = bool(is_named)
        self.has_error = bool(has_err)
        self.start_byte = sb
        self.end_byte = eb
        self.start_point = (sr, sc)
        self.end_point = (er, ec)
        self._fields = {}
        self._child_fields = []
        self.children = []
        self.named_children = []
        self.parent = None
        self._source = source

    @property
    def text(self):
        return self._source[self.start_byte : self.end_byte]

    def child_by_field_name(self, name):
        idx = self._fields.get(name)
        return self.children[idx] if idx is not None else None

    def field_name_for_child(self, index):
        if 0 <= index < len(self._child_fields):
            return self._child_fields[index]
        return None


def _build_flat_tree(flat_nodes, source_bytes):
    objs = [_WtsNode(raw, source_bytes) for raw in flat_nodes]
    for idx in range(1, len(flat_nodes)):
        parent_idx = flat_nodes[idx][10]
        field_name = flat_nodes[idx][11]
        parent = objs[parent_idx]
        child = objs[idx]
        child.parent = parent
        child_pos = len(parent.children)
        parent.children.append(child)
        parent._child_fields.append(field_name)
        if child.is_named:
            parent.named_children.append(child)
        if field_name and field_name not in parent._fields:
            parent._fields[field_name] = child_pos
    return objs[0]


class _WtsTree:
    def __init__(self, root_node):
        self.root_node = root_node


class _HybridLanguage:
    def __init__(self, ptr_or_name):
        if isinstance(ptr_or_name, str):
            self.wasm_name = ptr_or_name
            self.native_lang = None
        else:
            self.wasm_name = None
            self.native_lang = _native_ts.Language(ptr_or_name)


class _HybridParser:
    def __init__(self, lang):
        self.wasm_name = lang.wasm_name
        self.native_parser = _native_ts.Parser(lang.native_lang) if lang.native_lang is not None else None

    def parse(self, source_bytes):
        if self.native_parser is not None:
            return self.native_parser.parse(source_bytes)
        packed = js.wtsParseFlat(self.wasm_name, source_bytes)
        return _WtsTree(_build_flat_tree(json.loads(packed), bytes(source_bytes)))


ts_shim = types.ModuleType("tree_sitter")
ts_shim.Language = _HybridLanguage
ts_shim.Parser = _HybridParser
sys.modules["tree_sitter"] = ts_shim

for _mod_name, _funcs in (
    ("tree_sitter_javascript", {"language": lambda: "javascript"}),
    ("tree_sitter_typescript", {"language_typescript": lambda: "typescript", "language_tsx": lambda: "tsx"}),
):
    _m = types.ModuleType(_mod_name)
    for _fn_name, _fn in _funcs.items():
        setattr(_m, _fn_name, _fn)
    sys.modules[_mod_name] = _m

from meet_your_code import built as _built_mod
from meet_your_code import overview as _ov_mod
from meet_your_code import teach as _teach_mod
from meet_your_code import teacher as _teacher_mod
from meet_your_code import why as _why_mod

_ORIG_NOTE = _built_mod._note
_WASM_MAX_BRACKET_DEPTH = 300


def _wasm_safe_note(source):
    depth = 0
    for byte in source:
        if byte in (40, 91, 123):
            depth += 1
            if depth > _WASM_MAX_BRACKET_DEPTH:
                return "does not parse (Python: MemoryError: too many nested brackets for browser stack)"
        elif byte in (41, 93, 125) and depth > 0:
            depth -= 1
    return _ORIG_NOTE(source)


_built_mod._note = _wasm_safe_note

from meet_your_code import javascript as _js_mod
from meet_your_code.state import PlanError as _PlanError

_ORIG_JS_FILE = _js_mod._file
_TOO_BIG = set()


def _browser_js_file(name, data):
    # A browser tab has far less memory than the command line. One huge file must not sink the
    # whole chart: it is left out and named, like any file Meet Your Code could not read.
    try:
        return _ORIG_JS_FILE(name, data)
    except (MemoryError, RecursionError):
        _TOO_BIG.add(name)
        raise _PlanError(f"{name}: too large to read in the browser")


_js_mod._file = _browser_js_file
_LATEST_TEACH = None


def _run_chart(root_path_str, unread_json):
    global _LATEST_TEACH
    root = Path(root_path_str)
    try:
        unread = json.loads(unread_json)
        _TOO_BIG.clear()
        payload = _ov_mod.build(root)
        if _TOO_BIG:
            def _relabel(line):
                name = line.split(":", 1)[0]
                return f"{name}: too large to read in the browser" if name in _TOO_BIG else line
            payload["not_read"] = [_relabel(x) for x in payload.get("not_read") or []]
        if unread:
            payload["not_read"] = list(payload.get("not_read") or []) + list(unread)
        file_ids = [f["id"] for f in payload.get("files") or []]
        why_payload = _why_mod.build(root, file_ids=file_ids)
        teach_packet = _teach_mod.from_overview(payload, why_payload=why_payload)
        _LATEST_TEACH = teach_packet
        return json.dumps({"overview": payload, "teach": teach_packet}, ensure_ascii=False)
    finally:
        shutil.rmtree(root.parent, ignore_errors=True)


def _run_teacher(body_json):
    if _LATEST_TEACH is None:
        return json.dumps({"error": "choose a project folder first"})
    data = json.loads(body_json)
    action = data.get("action", "explain")
    qid = data.get("question_id", "secrets")
    try:
        if action == "teach_back":
            res = _teacher_mod.check_teach_back(_LATEST_TEACH, qid, data.get("student_text", ""))
        elif action == "explain":
            res = _teacher_mod.explain(
                _LATEST_TEACH,
                qid,
                style=data.get("style", "analogy"),
                follow_up=data.get("follow_up"),
                avoid=data.get("avoid"),
            )
        elif action == "pair":
            res = _teach_mod.pair_lesson(_LATEST_TEACH, str(qid))
        else:
            res = {"error": f"unknown action {action!r}"}
    except Exception as exc:
        res = {"error": str(exc)}
    return json.dumps(res, ensure_ascii=False)
`;

let readyPromise = null;
let runCounter = 0;

function ensureDir(fs, dirPath) {
  const parts = dirPath.split("/").filter(Boolean);
  let cur = "";
  for (const part of parts) {
    cur += "/" + part;
    if (!fs.analyzePath(cur).exists) {
      fs.mkdir(cur);
    }
  }
}

async function initRuntime() {
  const runtimeBase = new URL("./runtime/", import.meta.url).href;
  const srcJsonUrl = new URL("./meet_your_code_src.json", import.meta.url).href;

  const [pyodideMod, wtsMod, srcResp] = await Promise.all([
    import(new URL("./pyodide.mjs", runtimeBase).href),
    import(new URL("./tree-sitter.js", runtimeBase).href),
    fetch(srcJsonUrl),
  ]);
  if (!srcResp.ok) {
    throw new Error(`Could not load meet_your_code_src.json (HTTP ${srcResp.status})`);
  }
  const pySources = await srcResp.json();

  const Parser = wtsMod.Parser || wtsMod.default;
  const Language = wtsMod.Language || Parser.Language;
  await Parser.init({
    locateFile(scriptName) {
      return new URL(scriptName, runtimeBase).href;
    },
  });
  const [jsLang, tsLang, tsxLang] = await Promise.all([
    Language.load(new URL("./tree-sitter-javascript.wasm", runtimeBase).href),
    Language.load(new URL("./tree-sitter-typescript.wasm", runtimeBase).href),
    Language.load(new URL("./tree-sitter-tsx.wasm", runtimeBase).href),
  ]);
  const langs = { javascript: jsLang, typescript: tsLang, tsx: tsxLang };

  // Flat-array AST serializer (depth = 2) so deeply nested JS/TS expressions never overflow V8 JSON.stringify.
  globalThis.wtsParseFlat = (langName, u8Proxy) => {
    const bytes = u8Proxy.toJs ? u8Proxy.toJs() : new Uint8Array(u8Proxy);
    const text = new TextDecoder("utf-8").decode(bytes);
    const charToByte = new Int32Array(text.length + 1);
    let bOff = 0;
    for (let i = 0; i < text.length; i++) {
      charToByte[i] = bOff;
      const code = text.codePointAt(i);
      if (code <= 0x7f) bOff += 1;
      else if (code <= 0x7ff) bOff += 2;
      else if (code <= 0xffff) bOff += 3;
      else {
        bOff += 4;
        i++;
        charToByte[i] = bOff;
      }
    }
    charToByte[text.length] = bOff;

    // Byte column = the node's byte offset minus its line's starting byte offset: O(1) per node.
    const lineStartByte = [0];
    for (let i = 0; i < text.length; i++) {
      if (text.charCodeAt(i) === 10) lineStartByte.push(charToByte[i + 1]);
    }
    const byteCol = (row, utf16Index) => charToByte[utf16Index] - (lineStartByte[row] ?? 0);

    const parser = new Parser();
    let tree = null;
    try {
      parser.setLanguage(langs[langName]);
      tree = parser.parse(text);

      // One pre-order walk with a tree cursor: O(1) per node. Asking a node for child(i) walks its
      // siblings each time, which made a wide file (a minified bundle) take minutes.
      const flat = [];
      const emit = (node, parentIdx, fieldName) => {
        flat.push([
          node.id,
          node.type,
          node.isNamed ? 1 : 0,
          node.hasError ? 1 : 0,
          charToByte[node.startIndex],
          charToByte[node.endIndex],
          node.startPosition.row,
          byteCol(node.startPosition.row, node.startIndex),
          node.endPosition.row,
          byteCol(node.endPosition.row, node.endIndex),
          parentIdx,
          fieldName,
        ]);
        return flat.length - 1;
      };
      const cursor = tree.walk();
      try {
        const path = [emit(cursor.currentNode, -1, null)];
        for (;;) {
          if (cursor.gotoFirstChild()) {
            path.push(emit(cursor.currentNode, path[path.length - 1], cursor.currentFieldName || null));
            continue;
          }
          let moved = false;
          while (path.length > 1) {
            path.pop();
            if (cursor.gotoNextSibling()) {
              path.push(emit(cursor.currentNode, path[path.length - 1], cursor.currentFieldName || null));
              moved = true;
              break;
            }
            cursor.gotoParent();
          }
          if (!moved) break;
        }
      } finally {
        cursor.delete();
      }
      return JSON.stringify(flat);
    } finally {
      tree?.delete();
      parser.delete();
    }
  };

  const pyodide = await pyodideMod.loadPyodide({ indexURL: runtimeBase });
  await pyodide.loadPackage(["tree-sitter", "tree-sitter-python"]);

  ensureDir(pyodide.FS, "/meet_your_code_pkg/meet_your_code");
  const enc = new TextEncoder();
  for (const [name, source] of Object.entries(pySources)) {
    pyodide.FS.writeFile(`/meet_your_code_pkg/meet_your_code/${name}`, enc.encode(source));
  }
  await pyodide.runPythonAsync(BOOT_PYTHON);
  return pyodide;
}

function getRuntime() {
  if (!readyPromise) {
    readyPromise = initRuntime().catch((err) => {
      readyPromise = null;
      throw err;
    });
  }
  return readyPromise;
}

globalThis.onmessage = async (event) => {
  const { id, type, project, body } = event.data || {};
  try {
    const pyodide = await getRuntime();
    if (type === "warmup") {
      globalThis.postMessage({ id, ok: true, result: { ready: true } });
      return;
    }
    if (type === "chart") {
      const runDir = `/work/run_${++runCounter}/${project.folderName || "project"}`;
      ensureDir(pyodide.FS, runDir);
      for (const skipped of project.skippedDirs || []) {
        ensureDir(pyodide.FS, `${runDir}/${skipped}`);
      }
      // An empty .git marks the project as a git repo without reading it: git cannot run here, so
      // Meet Your Code says the history could not be read rather than that there is none.
      if (project.hasGit) ensureDir(pyodide.FS, `${runDir}/.git`);
      for (const file of project.files || []) {
        const full = `${runDir}/${file.path}`;
        const slash = full.lastIndexOf("/");
        if (slash > 0) ensureDir(pyodide.FS, full.slice(0, slash));
        const bytes = file.bytes instanceof Uint8Array ? file.bytes : new Uint8Array(file.bytes);
        pyodide.FS.writeFile(full, bytes);
      }
      const runChart = pyodide.globals.get("_run_chart");
      const rawJson = runChart(runDir, JSON.stringify(project.unreadFiles || []));
      runChart.destroy?.();
      globalThis.postMessage({ id, ok: true, result: JSON.parse(rawJson) });
      return;
    }
    if (type === "teacher") {
      const runTeacher = pyodide.globals.get("_run_teacher");
      const rawJson = runTeacher(JSON.stringify(body || {}));
      runTeacher.destroy?.();
      globalThis.postMessage({ id, ok: true, result: JSON.parse(rawJson) });
      return;
    }
    throw new Error(`Unknown worker message type: ${String(type)}`);
  } catch (err) {
    globalThis.postMessage({ id, ok: false, error: String(err?.message || err) });
  }
};
