const state = {
  pages: [],
  page: null,
  elements: [],
  selection: null,
  pageLoadSequence: 0,
  previewPath: null,
  inspectorTab: "general",
  draggedPage: null,
  pageClipboard: null,
  contextPage: null,
  pendingEdits: new Map(),
  inspectorChanged: false,
  buildDirty: false,
  saveInProgress: false,
  drafts: new Map(),
  originals: new Map(),
  draftQueue: Promise.resolve(),
  undoStack: [],
  redoStack: [],
};

const $ = (id) => document.getElementById(id);
if (window.PYTEXMD_API_BASE) document.body.classList.add("desktop-embedded");
const emptyInspectorDefault = $("emptyInspector").innerHTML;

function toast(message) {
  const node = $("toast");
  node.textContent = message;
  node.classList.add("show");
  setTimeout(() => node.classList.remove("show"), 2200);
}

function setBusy(value) {
  document.querySelectorAll("button").forEach((button) => {
    if (!button.closest("dialog")) button.disabled = value;
  });
  $("inspectorForm").querySelectorAll("input,textarea,select").forEach(field => {
    if (value && !field.disabled) { field.dataset.busyLocked = "true"; field.disabled = true; }
    else if (!value && field.dataset.busyLocked) { field.disabled = false; delete field.dataset.busyLocked; }
  });
  $("preview").style.pointerEvents = value ? "none" : "";
  $("preview").contentWindow?.postMessage({ type: "pytexmd-editing-busy", busy: value }, location.origin);
  if (!value) updatePageActions();
}

function setStatus(text) {
  $("status").textContent = text;
}

function pendingEditCount() {
  return [...state.pendingEdits.values()].reduce(
    (count, edits) => count + edits.size,
    0,
  );
}

function updatePendingStatus() {
  const count = pendingEditCount();
  const needsBuild = state.buildDirty || count > 0 || state.inspectorChanged;
  $("undoButton").disabled = !state.undoStack.length && !state.inspectorChanged;
  $("redoButton").disabled = !state.redoStack.length;
  if (window.PYTEXMD_API_BASE && window.parent !== window) {
    window.parent.postMessage({ type: "pytexmd-desktop-dirty", dirty: count > 0 || state.inspectorChanged }, "*");
  }
  $("saveButton").textContent = count ? `Save (${count})` : "Save";
  $("buildButton").textContent = needsBuild ? "Rebuild *" : "Rebuild";
  $("buildButton").classList.toggle("dirty", needsBuild);
  $("buildButton").title = needsBuild
    ? "Changes have not been rebuilt"
    : "Rebuild the Sphinx project";
  if (count || state.inspectorChanged) {
    setStatus(`${count + (state.inspectorChanged ? 1 : 0)} unsaved change(s)`);
  } else if (state.buildDirty) {
    setStatus("Saved changes pending rebuild");
  }
}

function setInspectorChanged(value) {
  state.inspectorChanged = value;
  updatePendingStatus();
}

function showLog(log) {
  if (window.PYTEXMD_API_BASE) {
    $("buildLog").classList.remove("visible");
    if (log) window.parent.postMessage({ type:"pytexmd-build-log", log }, "*");
    return;
  }
  if (!log) return;
  $("buildLog").textContent = log.replace(/\x1b\[[0-?]*[ -/]*[@-~]/g, "");
  $("buildLog").classList.add("visible");
  setStatus("Ready");
}

async function request(url, options) {
  const response = await fetch((window.PYTEXMD_API_BASE || "") + url, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "Request failed");
  return data;
}

function post(url, body = {}) {
  return request(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

function currentSourceElement(kind, index) {
  return state.elements.find((item) => item.kind === kind && item.index === index);
}

function comparableText(value) {
  return String(value || "")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/\{[^}]+\}`([^`]+)`/g, "$1")
    .replace(/[^\p{L}\p{N}]+/gu, " ")
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();
}

function textSimilarity(first, second) {
  const firstWords = comparableText(first).split(" ").filter(Boolean);
  const secondWords = comparableText(second).split(" ").filter(Boolean);
  if (!firstWords.length || !secondWords.length) return 0;
  const remaining = new Map();
  firstWords.forEach((word) => remaining.set(word, (remaining.get(word) || 0) + 1));
  let matches = 0;
  secondWords.forEach((word) => {
    const count = remaining.get(word) || 0;
    if (!count) return;
    remaining.set(word, count - 1);
    matches += 1;
  });
  return (2 * matches) / (firstWords.length + secondWords.length);
}

function sourceDisplayText(source) {
  if (source.kind === "list" && source.metadata?.items) {
    return source.metadata.items
      .map((item) => `${item.label || ""} ${item.content || ""}`)
      .join(" ");
  }
  return source.value;
}

function resolveSourceElement(message) {
  if (message.value === undefined) return currentSourceElement(message.kind, message.index);
  const candidates = state.elements.filter((item) => item.kind === message.kind);
  const nestedSibling = candidates.find(
    (item) =>
      message.parentAdmonitionIndex !== null &&
      item.metadata?.nesting?.parent === message.parentAdmonitionIndex &&
      item.metadata?.nesting?.sibling === message.siblingIndex,
  );
  const rendered = comparableText(message.value);
  const matchesByText = [
    "heading",
    "paragraph",
    "directive_title",
    "rubric",
    "equation",
    "list",
  ].includes(message.kind);
  if (matchesByText) {
    const textMatches = candidates.filter(
      (item) => {
        const sourceText = comparableText(sourceDisplayText(item));
        return (
          sourceText === rendered ||
          (message.kind === "list" && sourceText.includes(rendered))
        );
      },
    );
    if (textMatches.length === 1) return textMatches[0];
    const nestedMatches = textMatches.filter(
      (item) => item.metadata?.nesting?.parent === message.parentAdmonitionIndex,
    );
    if (nestedMatches.length === 1) return nestedMatches[0];
    if (message.kind === "paragraph") {
      const sameParent = candidates.filter(
        (item) => item.metadata?.nesting?.parent === message.parentAdmonitionIndex,
      );
      const ranked = (sameParent.length ? sameParent : candidates)
        .map((item) => ({
          item,
          score: textSimilarity(sourceDisplayText(item), message.value),
        }))
        .sort((first, second) => second.score - first.score);
      if (
        ranked[0]?.score >= 0.72 &&
        ranked[0].score - (ranked[1]?.score || 0) >= 0.08
      ) return ranked[0].item;
    }
  }
  if (message.kind === "admonition" && message.admonitionTitle) {
    const titleMatches = candidates.filter(
      (item) => comparableText(item.metadata?.title) === comparableText(message.admonitionTitle),
    );
    if (titleMatches.length === 1) return titleMatches[0];
    const nestedTitleMatches = titleMatches.filter(
      (item) => item.metadata?.nesting?.parent === message.parentAdmonitionIndex,
    );
    if (nestedTitleMatches.length === 1) return nestedTitleMatches[0];
  }
  if (nestedSibling) return nestedSibling;
  const nestedCandidates = candidates.filter(
    (item) => item.metadata?.nesting?.parent === message.parentAdmonitionIndex,
  );
  if (matchesByText) {
    return nestedCandidates.length === 1 ? nestedCandidates[0] : undefined;
  }
  const indexed = currentSourceElement(message.kind, message.index);
  if (indexed && (!nestedCandidates.length || nestedCandidates.includes(indexed))) {
    return indexed;
  }
  return nestedCandidates[0] || indexed;
}

function updatePageActions() {
  return;
}

function hidePageContextMenu() {
  $("pageContextMenu").classList.add("hidden");
  state.contextPage = null;
}

function showPageContextMenu(page, x, y) {
  state.contextPage = page;
  const menu = $("pageContextMenu");
  const clipboardReady = Boolean(state.pageClipboard && page.parent);
  menu.querySelector('[data-page-action="copy"]').disabled = !page.parent;
  menu.querySelector('[data-page-action="cut"]').disabled =
    page.protected || !page.parent;
  menu.querySelector('[data-page-action="delete"]').disabled = page.protected;
  for (const action of ["paste-above", "paste-below"]) {
    menu.querySelector(`[data-page-action="${action}"]`).disabled =
      !clipboardReady ||
      (state.pageClipboard?.mode === "cut" && state.pageClipboard.path === page.path);
  }
  menu.classList.remove("hidden");
  const bounds = menu.getBoundingClientRect();
  menu.style.left = `${Math.min(x, window.innerWidth - bounds.width - 8)}px`;
  menu.style.top = `${Math.min(y, window.innerHeight - bounds.height - 8)}px`;
}

async function handlePageContextAction(action) {
  const page = state.contextPage;
  hidePageContextMenu();
  if (!page) return;
  if (action === "copy" || action === "cut") {
    state.pageClipboard = { mode: action, path: page.path, title: page.title };
    toast(`${action === "copy" ? "Copied" : "Cut"} ${page.title}.`);
    return;
  }
  if (action === "delete") {
    if (!await confirmAction(`Delete "${page.title}"? A backup will be retained.`)) return;
    await managePage("/api/pages/delete", { path: page.path }, "index.md");
    return;
  }
  if (action.startsWith("paste-") && state.pageClipboard) {
    const clipboard = state.pageClipboard;
    const result = await managePage("/api/pages/paste", {
      source: clipboard.path,
      target: page.path,
      position: action.slice("paste-".length),
      mode: clipboard.mode,
    });
    if (result && clipboard.mode === "cut") state.pageClipboard = null;
  }
}

function renderPages(filter = "") {
  const list = $("pageList");
  list.innerHTML = "";
  const query = filter.toLowerCase();
  state.pages
    .filter((page) => `${page.title} ${page.path}`.toLowerCase().includes(query))
    .forEach((page) => {
      const button = document.createElement("button");
      button.className =
        "page-item" +
        (page.parent ? " child" : "") +
        (state.page?.path === page.path ? " active" : "");
      button.innerHTML = "<strong></strong><small></small>";
      button.querySelector("strong").textContent = page.title;
      button.querySelector("small").textContent = page.path;
      button.onclick = () => openPage(page);
      button.oncontextmenu = (event) => {
        event.preventDefault();
        showPageContextMenu(page, event.clientX, event.clientY);
      };
      button.draggable = Boolean(page.parent && !page.protected);
      button.ondragstart = (event) => {
        state.draggedPage = page;
        button.classList.add("dragging");
        event.dataTransfer.effectAllowed = "move";
      };
      button.ondragend = () => {
        state.draggedPage = null;
        button.classList.remove("dragging");
        document.querySelectorAll(".drop-target").forEach((item) =>
          item.classList.remove("drop-target"),
        );
      };
      button.ondragover = (event) => {
        if (!state.draggedPage || state.draggedPage.parent !== page.parent) return;
        event.preventDefault();
        button.classList.add("drop-target");
      };
      button.ondragleave = () => button.classList.remove("drop-target");
      button.ondrop = (event) => {
        event.preventDefault();
        button.classList.remove("drop-target");
        const dragged = state.draggedPage;
        if (!dragged || dragged.path === page.path || dragged.parent !== page.parent) return;
        managePage(
          "/api/pages/reorder",
          { path: dragged.path, target: page.path },
          dragged.path,
        );
      };
      list.append(button);
    });
  $("pageCount").textContent = state.pages.length;
  updatePageActions();
}

async function loadProject(selectedPath = null) {
  const project = await request("/api/project");
  state.pages = project.pages;
  $("projectPath").textContent = project.root;
  renderPages($("pageSearch").value);
  const selected =
    state.pages.find((page) => page.path === selectedPath) || state.pages[0];
  if (selected) await openPage(selected);
}

async function openPage(page, navigatePreview = true) {
  if (state.inspectorChanged && !await stageInspectorChange()) return;
  await state.draftQueue;
  const loadSequence = ++state.pageLoadSequence;
  state.previewPath = null;
  state.selection = null;
  state.elements = [];
  let data = await request(`/api/page?path=${encodeURIComponent(page.path)}`);
  if (state.drafts.has(page.path)) data = state.drafts.get(page.path);
  if (loadSequence !== state.pageLoadSequence) return;
  state.page = page;
  state.elements = data.elements;
  $("pageTitle").textContent = page.title;
  state.previewPath = page.preview;
  if (navigatePreview) $("preview").src = `${page.preview}?v=${Date.now()}`;
  selectElement({ kind: "page", index: 0, value: data.markdown });
  renderPages($("pageSearch").value);
}

function escapeHtml(value) {
  return value.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function highlightMyst(value) {
  return value.split("\n").map((line) => {
    let escaped = escapeHtml(line);
    if (/^\s*<!--/.test(line)) return `<span class="syn-comment">${escaped}</span>`;
    if (/^\s*#{1,6}\s/.test(line)) return `<span class="syn-heading">${escaped}</span>`;
    if (/^\s*[:`]{3,}\{/.test(line)) return `<span class="syn-directive">${escaped}</span>`;
    if (/^\s*:[\w-]+:/.test(line)) return `<span class="syn-option">${escaped}</span>`;
    escaped = escaped.replace(/(\{[\w:-]+\}`[^`]+`)/g, '<span class="syn-role">$1</span>');
    escaped = escaped.replace(/(\$[^$]+\$)/g, '<span class="syn-math">$1</span>');
    return escaped;
  }).join("\n");
}

function updateRawHighlight() {
  $("rawHighlight").innerHTML = highlightMyst($("elementValue").value) + "\n";
}

function syncRawSource() {
  return $("elementValue").value;
}

function setInspectorTab(tab) {
  state.inspectorTab = tab;
  $("generalTab").classList.toggle("hidden", tab !== "general");
  $("rawTab").classList.toggle("hidden", tab !== "raw");
  $("generalTabButton").classList.toggle("active", tab === "general");
  $("rawTabButton").classList.toggle("active", tab === "raw");
  if (tab === "raw") updateRawHighlight();
}

function parseEquation(value) {
  const match = value.match(/\\tag\{([^}]*)\}/);
  return {
    content: value.replace(/\s*\\tag\{[^}]*\}\s*/, "\n").trim(),
    number: match?.[1] || "",
  };
}

function selectElement(message) {
  const activeSource =
    message.dirty && state.selection?.kind === message.kind
      ? currentSourceElement(state.selection.kind, state.selection.index)
      : null;
  const source = activeSource || resolveSourceElement(message);
  if (!source) {
    state.selection = null;
    setInspectorChanged(false);
    $("elementType").value = "";
    $("elementValue").value = "";
    updateRawHighlight();
    $("inspectorForm").classList.add("hidden");
    $("emptyInspector").classList.remove("hidden");
    $("emptyInspector").innerHTML =
      "<strong>Generated Sphinx element</strong><span>This rendered element has no independent Markdown source block. Select its containing admonition or the page background.</span>";
    return;
  }
  state.selection = { kind: source.kind, index: source.index };
  $("emptyInspector").classList.add("hidden");
  $("emptyInspector").innerHTML = emptyInspectorDefault;
  $("inspectorForm").classList.remove("hidden");
  $("elementType").value = source.kind.replace("_", " ");
  const displayedValue = message.dirty ? message.value : source.value;
  $("elementValue").value =
    source.kind === "heading"
      ? `${source.metadata?.prefix || ""}${displayedValue}`
      : displayedValue;
  updateRawHighlight();

  const kind = source.kind;
  const structuredList = kind === "list" && source.metadata?.style !== "raw";
  const media = ["image", "figure"].includes(kind) && source.metadata?.format !== "container";
  const table = kind === "table" && source.metadata?.structured;
  $("imageEditor").classList.toggle("hidden", !media);
  if (media) {
    for (const key of ["path", "alt", "width", "height", "align", "caption"]) {
      $("image" + key[0].toUpperCase() + key.slice(1)).value = source.metadata?.[key] || "";
    }
    $("imageCaptionLabel").classList.toggle("hidden", kind === "image");
    $("imageUpload").value = "";
  }
  $("codeEditor").classList.toggle("hidden", kind !== "code");
  if (kind === "code") {
    $("codeLanguage").value = source.metadata?.language || "";
    $("codeContent").value = source.metadata?.content || "";
  }
  $("tableEditor").classList.toggle("hidden", !table);
  if (table) {
    $("tableCaption").value = source.metadata.caption || "";
    $("tableHeaders").value = source.metadata.header_rows || 0;
    renderTableGrid(source.metadata.rows);
  }
  $("footnoteEditor").classList.toggle("hidden", kind !== "footnote");
  if (kind === "footnote") {
    $("footnoteIdentifier").value = source.metadata.identifier;
    $("footnoteContent").value = source.metadata.content;
  }
  const generalText = [
    "heading",
    "paragraph",
    "directive_title",
    "rubric",
  ].includes(kind);
  $("generalValueLabel").classList.toggle("hidden", !generalText);
  if (generalText) {
    $("generalValue").value = displayedValue;
    $("generalValueLabel").firstChild.textContent =
      kind === "paragraph"
          ? "Content "
          : "Title ";
  }
  $("admonitionEditor").classList.toggle("hidden", kind !== "admonition");
  if (kind === "admonition") {
    $("admonitionTitle").value =
      message.admonitionTitle ?? source.metadata?.title ?? "";
    $("admonitionColor").value = source.metadata?.color || "";
  }
  $("equationEditor").classList.toggle("hidden", kind !== "equation");
  if (kind === "equation") {
    const equation = parseEquation(source.value);
    $("equationValue").value = equation.content;
    $("equationNumber").value = equation.number;
  }
  $("tikzEditor").classList.toggle("hidden", kind !== "tikz");
  if (kind === "tikz") {
    $("tikzContent").value = source.metadata?.content || "";
    $("tikzScale").value = source.metadata?.scale || "1";
  }
  $("listEditor").classList.toggle("hidden", !structuredList);
  if (structuredList) renderListEditor(source.metadata);
  $("childTools").classList.toggle("hidden", kind !== "admonition");
  const hasGeneral =
    generalText ||
    kind === "admonition" ||
    kind === "equation" ||
    kind === "tikz" ||
    structuredList || media || table || kind === "code" || kind === "footnote";
  $("generalUnavailable").classList.toggle("hidden", hasGeneral);

  const nesting = source.metadata?.nesting;
  const hasParent = kind !== "page";
  $("nestingContext").classList.toggle("hidden", !hasParent);
  if (hasParent) {
    const parentIndex = nesting?.parent;
    $("selectParentButton").dataset.parentKind =
      parentIndex === null || parentIndex === undefined ? "page" : "admonition";
    $("selectParentButton").dataset.parentIndex = parentIndex ?? 0;
    $("nestingLabel").textContent =
      parentIndex === null || parentIndex === undefined
        ? "Parent: whole page"
        : `Nested level ${nesting.depth}`;
  }
  const defaultTab = hasGeneral ? "general" : "raw";
  setInspectorTab(defaultTab);
  const help = {
    page: "Edit the complete page as MyST, then use Save, Rebuild, or Ctrl+S.",
    paragraph: "Edit paragraph content in General, or use Raw MyST for exact markup.",
    directive_title: "Edit here or type directly in the preview, then save from the toolbar.",
    rubric: "Edit the rubric title here or directly in the preview.",
    equation: "Set an optional displayed number using MathJax \\tag{...} functionality.",
    tikz: "Edit the TikZ source and rendered image scale, then save or rebuild.",
    admonition: "Edit the custom title and theme color, or use Raw for the complete block.",
    list: "Edit structured list items here or use Raw for exact MyST.",
  };
  $("fieldHelp").textContent = help[kind] || "Raw contains the exact selected MyST source.";
  setInspectorChanged(false);
}

function renderTableGrid(rows) {
  $("tableGrid").replaceChildren();
  rows.forEach((cells, rowIndex) => {
    const row = document.createElement("div"); row.className = "table-row";
    cells.forEach((value, colIndex) => {
      const cell = document.createElement("input"); cell.value = value;
      cell.setAttribute("aria-label", `Row ${rowIndex + 1}, column ${colIndex + 1}`); row.append(cell);
    });
    const remove = document.createElement("button"); remove.type = "button"; remove.textContent = "×";
    remove.className = "mini-button danger"; remove.setAttribute("aria-label", `Remove row ${rowIndex + 1}`);
    remove.onclick = () => {
      if ($("tableGrid").children.length <= 1) return toast("Keep at least one row.");
      row.remove(); setInspectorChanged(true);
    };
    row.append(remove); $("tableGrid").append(row);
  });
}
function tableRows() {
  return [...$("tableGrid").children].map(row => [...row.querySelectorAll("input")].map(cell => cell.value));
}

function renderListEditor(metadata) {
  state.currentListStyle = metadata.style;
  const names = {
    bullet: "Bullet points",
    ordered: "Numbered enumeration",
    enumeration: "LaTeX enumeration",
    custom_enumeration: "Custom-label enumeration",
  };
  $("listStyleLabel").textContent = names[metadata.style] || "List items";
  $("listItems").innerHTML = "";
  metadata.items.forEach((item) => addListItemRow(item));
}

function addListItemRow(item = { label: "", content: "" }) {
  const custom = state.currentListStyle === "custom_enumeration";
  const row = document.createElement("div");
  row.className = `list-item-row${custom ? "" : " no-label"}`;
  row.dataset.target = item.target || "";
  if (custom) {
    const label = document.createElement("input");
    label.className = "item-label";
    label.placeholder = "Item label";
    label.value = item.label;
    row.append(label);
  }
  const content = document.createElement(custom ? "textarea" : "input");
  content.className = "item-content";
  content.placeholder = "Item content";
  content.value = item.content;
  if (custom) content.rows = 2;
  row.append(content);
  const remove = document.createElement("button");
  remove.className = "remove-item";
  remove.type = "button";
  remove.title = "Remove item";
  remove.textContent = "x";
  remove.onclick = () => {
    row.remove();
    setInspectorChanged(true);
    stageInspectorChange();
  };
  row.append(remove);
  $("listItems").append(row);
}

function serializeListEditor() {
  const rows = [...$("listItems").querySelectorAll(".list-item-row")];
  if (!rows.length) throw new Error("A list must contain at least one item.");
  return rows
    .map((row, index) => {
      const content = row.querySelector(".item-content").value.trim();
      if (!content) throw new Error(`List item ${index + 1} cannot be empty.`);
      if (state.currentListStyle === "bullet") return `- ${content}`;
      if (state.currentListStyle === "ordered") return `${index + 1}. ${content}`;
      const target = row.dataset.target ? `${row.dataset.target}\n` : "";
      const definition = content.replace(/\n/g, "\n   ");
      if (state.currentListStyle === "enumeration") {
        return `${target}${index + 1}.\n: ${definition}`;
      }
      const label = row.querySelector(".item-label").value.trim();
      if (!label) throw new Error(`Custom item ${index + 1} needs a label.`);
      return `${target}${label}\n: ${definition}`;
    })
    .join("\n");
}

function sourceAncestors(source) {
  const ancestors = [];
  let parent = source?.metadata?.nesting?.parent;
  while (parent !== null && parent !== undefined && !ancestors.includes(parent)) {
    ancestors.push(parent);
    parent = currentSourceElement("admonition", parent)?.metadata?.nesting?.parent;
  }
  return ancestors;
}

function editsOverlap(first, second) {
  if (first.change.kind === "page" || second.change.kind === "page") return true;
  if (
    first.change.kind === second.change.kind &&
    first.change.index === second.change.index
  ) return true;
  const firstContainsSecond =
    first.change.kind === "admonition" &&
    second.ancestors.includes(first.change.index);
  const secondContainsFirst =
    second.change.kind === "admonition" &&
    first.ancestors.includes(second.change.index);
  const firstIsStructured =
    "admonition_title" in first.change || "admonition_color" in first.change;
  const secondIsStructured =
    "admonition_title" in second.change || "admonition_color" in second.change;
  return (
    (firstContainsSecond && !firstIsStructured) ||
    (secondContainsFirst && !secondIsStructured)
  );
}

async function stageVisualChange(change, expectedMarkdown) {
  const pagePath = state.page?.path;
  if (!pagePath) return false;
  const apply = async () => {
    const before = state.drafts.get(pagePath) || await request(`/api/page?path=${encodeURIComponent(pagePath)}`);
    if (expectedMarkdown !== undefined && before.markdown !== expectedMarkdown) throw new Error("The page changed while applying the proposal. Request a fresh proposal.");
    if (!state.originals.has(pagePath)) state.originals.set(pagePath, before);
    const after = await post("/api/source-preview", { path: pagePath, markdown: before.markdown, changes: [change] });
    if (after.markdown === before.markdown) return true;
    const key = `${pagePath}:${change.kind}:${change.index}`;
    const previous = state.undoStack.at(-1);
    if (previous?.key === key && Date.now() - previous.time < 800) {
      previous.after = after; previous.time = Date.now();
    } else {
      state.undoStack.push({ path: pagePath, before, after, key, time: Date.now(), selection: { ...state.selection } });
      if (state.undoStack.length > 100) state.undoStack.shift();
    }
    state.redoStack = [];
    setDraft(pagePath, after);
    return true;
  };
  const result = state.draftQueue.then(apply);
  state.draftQueue = result.catch(() => {});
  return result;
}

function setDraft(path, data) {
  if (state.originals.get(path)?.markdown === data.markdown) {
    state.drafts.delete(path); state.pendingEdits.delete(path);
  } else {
    state.drafts.set(path, data);
    state.pendingEdits.set(path, new Map([["page:0", { change: { kind: "page", index: 0, value: data.markdown }, ancestors: [] }]]));
  }
  if (state.page?.path === path) state.elements = data.elements;
  updatePendingStatus();
}

async function travelHistory(redo = false) {
  if (state.inspectorChanged && !await stageInspectorChange()) return;
  await state.draftQueue;
  const from = redo ? state.redoStack : state.undoStack;
  const to = redo ? state.undoStack : state.redoStack;
  const entry = from.pop();
  if (!entry) return;
  to.push(entry); entry.time = 0;
  setDraft(entry.path, redo ? entry.after : entry.before);
  const page = state.pages.find(item => item.path === entry.path);
  if (state.page?.path !== entry.path && page) await openPage(page, false);
  const source = currentSourceElement(entry.selection.kind, entry.selection.index) || currentSourceElement("page", 0);
  if (source) selectElement({ kind: source.kind, index: source.index });
  const snapshot = redo ? entry.after : entry.before;
  $("preview").contentWindow?.postMessage({ type: "pytexmd-history", elements: snapshot.elements, markdown:snapshot.markdown }, location.origin);
  setStatus(`${redo ? "Redo" : "Undo"} applied to draft. Rebuild refreshes the rendered preview.`);
  updatePendingStatus();
}

async function refreshDraftElements() {
  await state.draftQueue;
  const draft = state.drafts.get(state.page?.path);
  if (draft) { state.elements = draft.elements; return; }
  const pagePath = state.page?.path;
  const pending = pagePath ? state.pendingEdits.get(pagePath) : null;
  if (!pagePath || !pending?.size) return;
  const data = await post("/api/visual-preview", {
    path: pagePath,
    changes: [...pending.values()].map((entry) => entry.change),
  });
  if (state.page?.path !== pagePath) return;
  state.elements = data.elements;
}

async function refreshCurrentSource() {
  const pagePath = state.page?.path;
  if (!pagePath) return;
  const selection = state.selection ? { ...state.selection } : null;
  const data = await request(`/api/page?path=${encodeURIComponent(pagePath)}`);
  if (state.page?.path !== pagePath) return;
  state.elements = data.elements;
  if (!selection) return;
  const source = currentSourceElement(selection.kind, selection.index);
  if (source) {
    selectElement({
      kind: source.kind,
      index: source.index,
      value: source.value,
      parentAdmonitionIndex: source.metadata?.nesting?.parent ?? null,
      siblingIndex: source.metadata?.nesting?.sibling ?? 0,
      admonitionTitle: source.metadata?.title || null,
    });
  }
}

async function persistPending(rebuildAfter = false) {
  if (state.saveInProgress) return false;
  if (state.inspectorChanged && !await stageInspectorChange()) return false;
  await state.draftQueue;
  const pages = [...state.pendingEdits].map(([path, edits]) => ({
    path,
    base_revision: state.originals.get(path)?.revision,
    changes: [...edits.values()].map((entry) => entry.change),
  }));
  if (!pages.length && !rebuildAfter) {
    toast("No unsaved changes.");
    return true;
  }
  state.saveInProgress = true;
  setBusy(true);
  setStatus(rebuildAfter ? "Saving changes and rebuilding..." : "Saving changes...");
  try {
    const result = pages.length
      ? await post("/api/visual-save-batch", { pages, rebuild: rebuildAfter })
      : await post("/api/build");
    state.pendingEdits.clear();
    state.drafts.clear(); state.originals.clear(); state.undoStack = []; state.redoStack = [];
    state.buildDirty = rebuildAfter ? false : state.buildDirty || pages.length > 0;
    setInspectorChanged(false);
    $("preview").contentWindow?.postMessage(
      { type: "pytexmd-mark-saved" },
      location.origin,
    );
    showLog(result.log);
    if (rebuildAfter) {
      if (state.page) await loadProject(state.page.path);
      toast("Changes saved and build complete.");
    } else {
      await refreshCurrentSource();
      toast(pages.length ? "All changes saved." : "No unsaved changes.");
    }
    return true;
  } catch (error) {
    toast(error.message);
    setStatus(rebuildAfter ? "Build failed" : "Save failed");
    return false;
  } finally {
    state.saveInProgress = false;
    setBusy(false);
    updatePendingStatus();
  }
}

async function deleteBuild() {
  if (!await confirmAction("Delete the generated Sphinx build folder? Source files are not affected.")) {
    return;
  }
  setBusy(true);
  setStatus("Deleting Sphinx build...");
  try {
    const result = await post("/api/build/delete");
    state.pages = result.pages;
    state.buildDirty = true;
    renderPages($("pageSearch").value);
    showLog(result.log);
    updatePendingStatus();
    setStatus("Sphinx build deleted; rebuild required");
    toast(result.log);
  } catch (error) {
    toast(error.message);
    setStatus("Could not delete Sphinx build");
  } finally {
    setBusy(false);
  }
}

async function rebuild() {
  await persistPending(true);
}

async function managePage(url, body, selectedPath) {
  if (
    (state.inspectorChanged || pendingEditCount()) &&
    !(await persistPending(false))
  ) return null;
  setBusy(true);
  setStatus("Updating navigation and rebuilding...");
  try {
    const result = await post(url, body);
    showLog(result.log);
    await loadProject(selectedPath || result.page);
    state.buildDirty = false;
    updatePendingStatus();
    toast("Page navigation updated.");
    return result;
  } catch (error) {
    toast(error.message);
    setStatus("Page update failed");
    return null;
  } finally {
    setBusy(false);
  }
}

const insertConfiguration = {
  section: {
    title: "Section title",
    target: "Optional section label",
    content: "Optional introductory content",
    help: "Creates a level-two section and an optional MyST label.",
  },
  subsection: {
    title: "Subsection title",
    target: "Optional subsection label",
    content: "Optional introductory content",
    help: "Creates a level-three subsection and an optional MyST label.",
  },
  paragraph: {
    title: "Paragraph title",
    target: "Optional paragraph label",
    content: "Paragraph content",
    help: "Creates an editable MyST paragraph admonition.",
  },
  proof: {
    title: "Optional proof title",
    target: "Optional proof label",
    content: "Proof content",
    help: "Creates a semantic MyST proof admonition.",
  },
  theorem: {
    title: "Theorem title or manual number",
    target: "Optional theorem label",
    content: "Theorem statement",
    help: "Creates an unnumbered semantic theorem with a manual title.",
  },
  admonition: {
    title: "Admonition title",
    target: "Optional CSS class",
    content: "Admonition content",
    help: "Creates a generic custom MyST admonition.",
  },
  bullet_list: {
    title: null,
    target: null,
    content: "One item per line",
    help: "Each non-empty line becomes a bullet item.",
  },
  numbered_list: {
    title: null,
    target: null,
    content: "One item per line",
    help: "Each non-empty line becomes a numbered Markdown item.",
  },
  custom_enumeration: {
    title: null,
    target: null,
    content: "One 'custom label | item text' pair per line",
    help: "Creates a MyST definition list for custom enumeration labels.",
  },
  equation: {
    title: null,
    target: "Optional equation label",
    content: "LaTeX equation",
    help: "Creates a MyST math directive with an optional label.",
  },
  link: {
    title: "Link text",
    target: "URL",
    content: null,
    help: "Creates a Markdown link that renders as an HTML anchor.",
  },
  citation: {
    title: "Optional display text",
    target: "Citation key or comma-separated keys",
    content: null,
    help: "Creates a sphinxcontrib-bibtex citation role.",
  },
  reference: {
    title: "Optional display text",
    target: "Section, equation, or generic label",
    content: null,
    help: "Creates a Sphinx {ref} role.",
  },
  proof_reference: {
    title: null,
    target: "Theorem, proof, or paragraph label",
    content: null,
    help: "Creates a standard MyST {ref} role.",
  },
  label: {
    title: null,
    target: "New label name",
    content: null,
    help: "Creates a standalone MyST target for sections or nearby content.",
  },
};

function configureInsertDialog() {
  const kind = $("insertKind").value;
  const config = insertConfiguration[kind];
  $("insertDialogTitle").textContent =
    `Insert ${$("insertKind").selectedOptions[0].textContent}`;
  for (const [field, label] of [
    ["Title", config.title],
    ["Target", config.target],
    ["Content", config.content],
  ]) {
    const labelNode = $(`insert${field}Label`);
    const input = $(`insert${field}`);
    labelNode.classList.toggle("hidden", label === null);
    if (label !== null) labelNode.firstChild.textContent = `${label} `;
    input.value = "";
  }
  $("insertHelp").textContent = config.help;
  $("insertDialog").showModal();
}

function requiredFenceLength(content) {
  const innerFences = [...content.matchAll(/^(:{3,})(?:\{|\s*$)/gm)]
    .map((match) => match[1].length);
  return Math.max(3, ...innerFences.map((length) => length + 1));
}

function directive(name, title, target, content, options = []) {
  const optionLines = [...options];
  if (target) optionLines.push(`:label: ${target}`);
  const optionBlock = optionLines.length ? `${optionLines.join("\n")}\n\n` : "";
  const fence = ":".repeat(requiredFenceLength(content));
  return `${fence}{${name}}${title ? ` ${title}` : ""}\n${optionBlock}${content}\n${fence}`;
}

function customAdmonition(title, cssClass, target, content) {
  const options = [`:class: pytexmd-admonition ${cssClass}`];
  if (target) options.push(`:name: ${target}`);
  return directive("admonition", title, "", content, options);
}

function buildInsertion(kind, title, target, content) {
  const items = content.split(/\r?\n/).map((item) => item.trim()).filter(Boolean);
  if (["section", "subsection", "paragraph", "theorem", "admonition", "link"].includes(kind) && !title) {
    throw new Error("A title or display text is required.");
  }
  if (["link", "citation", "reference", "proof_reference", "label"].includes(kind) && !target) {
    throw new Error("A target, URL, citation key, or label is required.");
  }
  if (target && !["link", "citation", "admonition", "image", "figure"].includes(kind) && !/^[A-Za-z0-9_.:-]+$/.test(target)) {
    throw new Error("Labels may contain letters, numbers, underscores, dots, colons, and hyphens.");
  }
  switch (kind) {
    case "text": return content || title || "New paragraph.";
    case "image":
    case "figure":
      if (!target) throw new Error("An image path or URL is required.");
      return directive(kind, target, "", kind === "figure" ? content : "", title ? [`:alt: ${title}`] : []);
    case "code": return directive("code-block", title || "text", "", content);
    case "table": {
      const rows = content.split("\n").filter(line => line.trim()).map(line => line.split("\t"));
      if (!rows.length || new Set(rows.map(row => row.length)).size !== 1) throw new Error("Enter equally sized rows with tabs between columns.");
      return directive("list-table", title, "", rows.map(row => "* " + row.map(cell => "- " + cell).join("\n  ")).join("\n"), [":header-rows: 1"]);
    }
    case "footnote":
      if (!/^[\w-]+$/.test(title)) throw new Error("Use a footnote identifier containing letters, numbers, or hyphens.");
      return `[^${title}]: ${content.split("\n").join("\n    ")}`;
    case "tikz": return `${target ? `(${target})=\n` : ""}${directive("tikz", "", "", content)}`;
    case "section":
      return `${target ? `(${target})=\n` : ""}## ${title}${content ? `\n\n${content}` : ""}`;
    case "subsection":
      return `${target ? `(${target})=\n` : ""}### ${title}${content ? `\n\n${content}` : ""}`;
    case "paragraph":
      return customAdmonition(`Paragraph ${title}`, "paragraph", target, content);
    case "proof":
      return customAdmonition(`Proof${title ? ` ${title}` : ""}`, "proof", target, content);
    case "theorem":
      return customAdmonition(`Theorem ${title}`, "theorem", target, content);
    case "admonition":
      return directive("admonition", title, "", content, target ? [`:class: ${target}`] : []);
    case "bullet_list":
      return items.map((item) => `- ${item}`).join("\n");
    case "numbered_list":
      return items.map((item, index) => `${index + 1}. ${item}`).join("\n");
    case "custom_enumeration":
      return items
        .map((item, index) => {
          const [label, ...body] = item.split("|");
          return `${body.length ? label.trim() : `Item ${index + 1}`}\n: ${body.length ? body.join("|").trim() : label.trim()}`;
        })
        .join("\n");
    case "equation":
      return directive("math", "", target, content);
    case "link":
      return `[${title}](${target})`;
    case "citation":
      return title ? `{cite}\`${title} <${target}>\`` : `{cite}\`${target}\``;
    case "reference":
      return title ? `{ref}\`${title} <${target}>\`` : `{ref}\`${target}\``;
    case "proof_reference":
      return `{ref}\`${target}\``;
    case "label":
      return `(${target})=`;
    default:
      throw new Error("Unsupported insertion type.");
  }
}

function buildInspectorChange() {
  const kind = state.selection.kind;
  if (state.inspectorTab === "raw") syncRawSource();
  let value = $("elementValue").value;
  if (state.inspectorTab === "general") {
    if (["heading", "paragraph", "directive_title", "rubric"].includes(kind)) {
      value = $("generalValue").value;
    } else if (kind === "list" && !$("listEditor").classList.contains("hidden")) {
      value = serializeListEditor();
    } else if (kind === "equation") {
      const number = $("equationNumber").value.trim();
      value = $("equationValue").value.trim();
      if (number) value += `\n\\tag{${number}}`;
    }
  }
  const change = { ...state.selection, value };
  if (kind === "heading" && state.inspectorTab === "raw") {
    change.raw_source = true;
  }
  if (kind === "admonition" && state.inspectorTab === "general") {
    change.admonition_title = $("admonitionTitle").value;
    change.admonition_color = $("admonitionColor").value;
  }
  if (kind === "tikz" && state.inspectorTab === "general") {
    change.tikz_content = $("tikzContent").value;
    change.tikz_scale = $("tikzScale").value;
  }
  if (state.inspectorTab === "general") {
    if (["image", "figure"].includes(kind) && !$("imageEditor").classList.contains("hidden")) {
      change.fields = Object.fromEntries(["path", "alt", "width", "height", "align", "caption"].map(key => [key, $("image" + key[0].toUpperCase() + key.slice(1)).value]));
    } else if (kind === "code") {
      change.fields = { language: $("codeLanguage").value, content: $("codeContent").value };
    } else if (kind === "table" && !$("tableEditor").classList.contains("hidden")) {
      change.fields = { rows: tableRows(), caption: $("tableCaption").value, header_rows: Number($("tableHeaders").value) };
    } else if (kind === "footnote") {
      change.fields = { identifier: $("footnoteIdentifier").value, content: $("footnoteContent").value };
    }
  }
  return change;
}

async function stageInspectorChange(refreshRaw = true) {
  if (!state.selection) return false;
  try {
    const change = buildInspectorChange();
    await stageVisualChange(change);
    const source = currentSourceElement(change.kind, change.index);
    $("elementValue").value = source?.metadata?.raw || source?.value || change.value;
    if (refreshRaw) updateRawHighlight();
    setInspectorChanged(false);
    return true;
  } catch (error) {
    toast(error.message);
    return false;
  }
}

$("inspectorForm").onsubmit = (event) => {
  event.preventDefault();
};
$("inspectorForm").addEventListener("input", () => setInspectorChanged(true));
$("inspectorForm").addEventListener("change", () => setInspectorChanged(true));

$("addListItemButton").onclick = () => {
  addListItemRow();
  setInspectorChanged(true);
};
$("generalTabButton").onclick = async () => {
  if (!state.inspectorChanged || await stageInspectorChange()) {
    if (state.selection) selectElement({ ...state.selection });
    setInspectorTab("general");
  }
};
$("rawTabButton").onclick = async () => {
  if (!state.inspectorChanged || await stageInspectorChange()) setInspectorTab("raw");
};
$("elementValue").oninput = (event) => {
  event.stopPropagation();
  updateRawHighlight();
  setInspectorChanged(true);
};
$("selectParentButton").onclick = () => {
  const kind = $("selectParentButton").dataset.parentKind;
  const index = Number($("selectParentButton").dataset.parentIndex);
  $("preview").contentWindow?.postMessage(
    { type: "pytexmd-select-element", kind, index },
    location.origin,
  );
};

$("newPageForm").onsubmit = async (event) => {
  event.preventDefault();
  $("newPageDialog").close();
  await managePage("/api/pages/create", {
    title: $("newPageTitle").value,
    slug: $("newPageSlug").value,
  });
  event.target.reset();
};

$("addChildButton").onclick = () => {
  if (!state.selection || state.selection.kind !== "admonition") return;
  state.insertionMode = "child";
  $("insertPositionLabel").classList.add("hidden");
  $("insertKind").value = $("childKind").value;
  configureInsertDialog();
};
$("insertForm").onsubmit = async (event) => {
  event.preventDefault();
  try {
    const kind = $("insertKind").value;
    const insertion = buildInsertion(
      kind,
      $("insertTitle").value.trim(),
      $("insertTarget").value.trim(),
      $("insertContent").value.trim(),
    );
    if (state.insertionMode === "child") {
      let parent = $("elementValue").value.trim();
      const opener = parent.match(/^(:{3,})(\{[^\n]+\})/);
      const closer = parent.match(/\n(:{3,})\s*$/);
      if (!opener || !closer) {
        throw new Error("Nested insertion requires a colon-fenced admonition.");
      }
      const requiredLength = requiredFenceLength(insertion);
      if (opener[1].length < requiredLength) {
        const expanded = ":".repeat(requiredLength);
        parent = expanded + parent.slice(opener[1].length);
        parent = parent.replace(/\n:{3,}\s*$/, `\n${expanded}`);
      }
      const closing = parent.match(/\n(:{3,})\s*$/);
      const value = parent.slice(0, closing.index) + `\n\n${insertion}\n` + closing[0];
      $("insertDialog").close();
      const change = { ...state.selection, value };
      selectElement({ ...change, dirty: true });
      await stageVisualChange(change);
      toast("Child element staged. Use Save or Rebuild to write it.");
      return;
    }
    const draft = state.drafts.get(state.page.path) || await request(`/api/page?path=${encodeURIComponent(state.page.path)}`);
    const source = draft.elements.find(item => item.kind === state.selection?.kind && item.index === state.selection?.index);
    const lines = draft.markdown.split("\n");
    const position = $("insertPosition").value;
    const offset = position === "end" || !source || source.kind === "page"
      ? lines.length : source.metadata.span[position === "before" ? 0 : 1];
    lines.splice(offset, 0, "", insertion, "");
    await stageVisualChange({ kind: "page", index: 0, value: lines.join("\n") });
    selectElement({ kind: "page", index: 0 });
    $("insertDialog").close();
    toast("Content added to draft. Save or rebuild when ready.");
  } catch (error) {
    toast(error.message);
  }
};

$("newPageButton").onclick = () => $("newPageDialog").showModal();
$("saveButton").onclick = () => persistPending(false);
$("buildButton").onclick = rebuild;
$("deleteBuildButton").onclick = deleteBuild;
$("pageSearch").oninput = (event) => renderPages(event.target.value);
$("pageContextMenu").querySelectorAll("[data-page-action]").forEach((button) => {
  button.onclick = () => handlePageContextAction(button.dataset.pageAction);
});
document.addEventListener("pointerdown", (event) => {
  if (!event.target.closest("#pageContextMenu")) hidePageContextMenu();
});
document.addEventListener("keydown", (event) => {
  const command = event.ctrlKey || event.metaKey;
  const key = event.key.toLowerCase();
  if (command && ["z", "y"].includes(key) && !event.altKey) {
    // Keep the browser's character-level history while a text field is dirty.
    // Applied changes and structural operations use the shared draft history.
    if (state.inspectorChanged && event.target.matches("input,textarea,[contenteditable=true]")) return;
    event.preventDefault(); travelHistory(key === "y" || event.shiftKey).catch(error => toast(error.message)); return;
  }
  if (command && key === "f") { event.preventDefault(); openFind(); return; }
  if (command && key === "enter") { event.preventDefault(); persistPending(true); return; }
  if (command && ["b", "i", "k"].includes(key) && activeTextField) {
    event.preventDefault(); formatText({ b: "bold", i: "italic", k: "link" }[key]); return;
  }
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
    event.preventDefault();
    persistPending(false);
    return;
  }
  if (event.key === "Escape") hidePageContextMenu();
});
document.querySelectorAll("[data-close]").forEach((button) => {
  button.onclick = () => $(button.dataset.close).close();
});

window.addEventListener("message", async (event) => {
  if (event.origin !== location.origin || event.source !== $("preview").contentWindow)
    return;
  if (
    event.data?.type === "pytexmd-ready" &&
    event.data.previewPath !== state.previewPath
  ) {
    const previewPage = state.pages.find(
      (page) => page.preview === event.data.previewPath,
    );
    if (!previewPage) return;
    await openPage(previewPage, false);
  }
  if (event.data?.previewPath !== state.previewPath) return;
  if (event.data?.type === "pytexmd-select") {
    if (state.inspectorChanged && !await stageInspectorChange()) return;
    if (!event.data.dirty) await refreshDraftElements();
    selectElement(event.data);
    if (event.data.dirty && state.selection) {
      await stageVisualChange({
        ...state.selection,
        value: event.data.value,
      });
    }
  }
  if (event.data?.type === "pytexmd-save-request") persistPending(false);
  if (event.data?.type === "pytexmd-history-request") {
    await travelHistory(Boolean(event.data.redo));
  }
  if (event.data?.type === "pytexmd-commit") {
    const source =
      state.selection?.kind === event.data.kind
        ? currentSourceElement(state.selection.kind, state.selection.index)
        : resolveSourceElement(event.data);
    if (!source) {
      toast("This generated element is not independently editable. Select its parent block.");
      return;
    }
    await stageVisualChange({
      kind: source.kind,
      index: source.index,
      value: event.data.value,
    });
  }
  if (event.data?.type === "pytexmd-ready") {
    updatePreviewAppearance();
    setStatus("Edit content, then use Save, Rebuild, or Ctrl+S");
  }
});

function updatePreviewAppearance() {
  $("preview").contentWindow?.postMessage({ type: "pytexmd-appearance", theme: $("previewTheme").value, zoom: Number($("previewZoom").value) }, location.origin);
}
$("previewTheme").onchange = updatePreviewAppearance;
$("previewZoom").onchange = updatePreviewAppearance;
for (const [id, className, label] of [["togglePages", "pages-hidden", "pages"], ["toggleInspector", "inspector-hidden", "inspector"]]) {
  $(id).onclick = () => {
    const hidden = document.body.classList.toggle(className);
    $(id).setAttribute("aria-pressed", String(hidden));
    $(id).textContent = `${hidden ? "Show" : "Hide"} ${label}`;
  };
}

let activeTextField = null;
document.addEventListener("focusin", event => {
  if (event.target.matches("textarea,#generalValue")) activeTextField = event.target;
});
function formatText(kind) {
  const field = activeTextField || (state.inspectorTab === "raw" ? $("elementValue") : $("generalValue"));
  if (!field || field.closest(".hidden")) return toast("Select a text field first.");
  const start = field.selectionStart, end = field.selectionEnd;
  const selected = field.value.slice(start, end) || "text";
  let pair = { bold: ["**", "**"], italic: ["*", "*"], math: ["$", "$"], code: ["`", "`"] }[kind];
  if (kind === "code") {
    const fence = "`".repeat(Math.max(1, ...[...selected.matchAll(/`+/g)].map(match => match[0].length + 1)));
    pair = [fence, fence];
  }
  if (kind === "link") {
    const url = prompt("Link URL", "https://");
    if (!url) return;
    pair = ["[", `](<${url.replace(/>/g, "%3E")}>)`];
  }
  field.setRangeText(pair[0] + selected + pair[1], start, end, "select");
  field.focus(); field.dispatchEvent(new Event("input", { bubbles: true }));
}
async function openFind() {
  if (state.inspectorChanged && !await stageInspectorChange()) return;
  setInspectorTab("raw"); $("findTools").classList.remove("hidden"); $("findText").focus();
}
function findMatch(replace = false, all = false) {
  const field = $("elementValue"), needle = $("findText").value;
  if (!needle) return;
  const normalize = text => $("matchCase").checked ? text : text.toLowerCase();
  const text = normalize(field.value), term = normalize(needle);
  if (all) {
    let result = "", cursor = 0, found, count = 0;
    while ((found = text.indexOf(term, cursor)) !== -1) {
      result += field.value.slice(cursor, found) + $("replaceText").value;
      cursor = found + needle.length; count++;
    }
    field.value = result + field.value.slice(cursor);
    if (count) field.dispatchEvent(new Event("input", { bubbles: true }));
    $("findStatus").textContent = `${count} replacements`; return;
  }
  if (replace && normalize(field.value.slice(field.selectionStart, field.selectionEnd)) === term) {
    field.setRangeText($("replaceText").value, field.selectionStart, field.selectionEnd, "end");
    field.dispatchEvent(new Event("input", { bubbles: true }));
    return findMatch();
  }
  let index = text.indexOf(term, field.selectionEnd);
  if (index === -1) index = text.indexOf(term);
  $("findStatus").textContent = index === -1 ? "No matches" : `Match at character ${index + 1}`;
  if (index !== -1) { field.focus(); field.setSelectionRange(index, index + needle.length); }
}
$("elementValue").onscroll = () => {
  $("rawHighlight").scrollTop = $("elementValue").scrollTop;
  $("rawHighlight").scrollLeft = $("elementValue").scrollLeft;
};
$("elementValue").addEventListener("keydown", event => {
  if (event.key === "Tab") {
    event.preventDefault(); event.target.setRangeText("  ", event.target.selectionStart, event.target.selectionEnd, "end");
    event.target.dispatchEvent(new Event("input", { bubbles: true }));
  }
});
document.querySelectorAll("[data-format]").forEach(button => {
  button.onmousedown = event => event.preventDefault();
  button.onclick = () => formatText(button.dataset.format);
});
$("undoButton").onclick = () => travelHistory(false).catch(error => toast(error.message));
$("redoButton").onclick = () => travelHistory(true).catch(error => toast(error.message));
$("applyElementButton").onclick = async () => {
  if (await stageInspectorChange()) { toast("Changes applied to draft. Save writes them to disk."); }
};
$("findButton").onclick = openFind;
$("findNext").onclick = () => findMatch();
$("replaceOne").onclick = () => findMatch(true);
$("replaceAll").onclick = () => findMatch(true, true);
$("tableAddRow").onclick = () => { const rows = tableRows(); rows.push(Array(rows[0]?.length || 2).fill("")); renderTableGrid(rows); setInspectorChanged(true); };
$("tableAddColumn").onclick = () => { renderTableGrid(tableRows().map(row => [...row, ""])); setInspectorChanged(true); };
$("tableRemoveColumn").onclick = () => {
  const rows = tableRows(); if (rows[0]?.length <= 1) return toast("Keep at least one column.");
  renderTableGrid(rows.map(row => row.slice(0, -1))); setInspectorChanged(true);
};
$("imageUpload").onchange = async event => {
  const file = event.target.files[0];
  if (!file) return;
  try {
    if (file.size > 20_000_000) throw new Error("Images must be smaller than 20 MB.");
    const encoded = await new Promise((resolve, reject) => {
      const reader = new FileReader(); reader.onload = () => resolve(reader.result.split(",")[1]); reader.onerror = reject; reader.readAsDataURL(file);
    });
    const asset = await post("/api/assets/image", { filename: file.name, data: encoded });
    $("imagePath").value = asset.path; setInspectorChanged(true);
    toast("Image imported into this project. Apply the image fields to use it.");
  } catch (error) { toast(error.message); }
};
Object.assign(insertConfiguration, {
  text: { title:null, target:null, content:"Paragraph content", help:"Add ordinary MyST text. Inline formatting and links are supported." },
  image: { title:"Alternative text", target:"Image path or URL", content:null, help:"Add an image. You can import a local image from its inspector after inserting." },
  figure: { title:"Alternative text", target:"Image path or URL", content:"Caption", help:"Add a figure with an editable image and caption." },
  code: { title:"Language", target:null, content:"Code", help:"Add a code block. Its fence safely contains nested syntax." },
  table: { title:"Caption", target:null, content:"Rows: use tabs between cells", help:"The first row is a header. Use the table inspector to add rows or columns later." },
  footnote: { title:"Identifier", target:null, content:"Footnote content", help:"Add the matching [^identifier] reference in your text." },
  tikz: { title:null, target:"Optional diagram label", content:"TikZ source", help:"Add a diagram using the project's existing TikZ libraries and configuration." },
});
for (const key of Object.keys(insertConfiguration)) {
  if (![...$("insertKind").options].some(option => option.value === key)) $("insertKind").add(new Option(key.replaceAll("_", " "), key));
}
$("addContentButton").onclick = async () => {
  if (state.inspectorChanged && !await stageInspectorChange()) return;
  state.insertionMode = "page"; $("insertKind").value = $("addKind").value;
  $("insertPositionLabel").classList.remove("hidden"); configureInsertDialog();
};
async function transformElement(remove) {
  if (!state.selection || state.selection.kind === "page") return toast("Select an individual element first.");
  if (state.inspectorChanged && !await stageInspectorChange()) return;
  await state.draftQueue;
  const draft = state.drafts.get(state.page.path) || await request(`/api/page?path=${encodeURIComponent(state.page.path)}`);
  let source = draft.elements.find(item => item.kind === state.selection.kind && item.index === state.selection.index);
  if (source?.kind === "directive_title") {
    source = draft.elements.find(item => item.kind === "admonition" && item.metadata.span[0] === source.metadata.span[0]);
  }
  if (!source?.metadata?.span) return toast("Select an editable source element first.");
  const [start, end] = source.metadata.block_span || source.metadata.span;
  const lines = draft.markdown.split("\n");
  const copy = lines.slice(start, end).filter(line => !/^\s*:(?:name|label):/.test(line));
  if (!remove && source.kind === "footnote") {
    let identifier = source.metadata.identifier + "-copy";
    while (draft.markdown.includes(`[^${identifier}]:`)) identifier += "-copy";
    copy[0] = copy[0].replace(/^\[\^[^]]+\]/, `[^${identifier}]`);
  }
  if (remove) lines.splice(start, end - start);
  else lines.splice(end, 0, "", ...copy, "");
  // Structural actions each get a separate undo step, even when clicked rapidly.
  if (state.undoStack.length) state.undoStack.at(-1).time = 0;
  await stageVisualChange({ kind:"page", index:0, value:lines.join("\n") });
  if (state.undoStack.length) state.undoStack.at(-1).time = 0;
  $("preview").contentWindow?.postMessage({ type:"pytexmd-structure", before:draft, after:state.drafts.get(state.page.path), source, remove },location.origin);
  selectElement({ kind:"page", index:0 });
  toast(remove ? "Element deleted from draft." : "Element duplicated in draft.");
}
$("duplicateElementButton").onclick = () => transformElement(false).catch(error => toast(error.message));
$("deleteElementButton").onclick = () => transformElement(true).catch(error => toast(error.message));
window.addEventListener("beforeunload", event => {
  if (state.inspectorChanged || state.pendingEdits.size) { event.preventDefault(); event.returnValue = ""; }
});

function confirmAction(message) {
  const dialog = $("confirmDialog");
  $("confirmMessage").textContent = message;
  dialog.returnValue = "cancel";
  return new Promise(resolve => {
    dialog.addEventListener("close", () => resolve(dialog.returnValue === "confirm"), {once:true});
    dialog.showModal();
  });
}

loadProject().catch((error) => toast(error.message));
