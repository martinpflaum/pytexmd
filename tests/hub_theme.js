const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

for (const [index, path] of process.argv.slice(2).entries()) {
  const book = index === 1;
  const listeners = {}, visibility = [], clicks = {}, label = {}, attrs = {};
  const button = { querySelector: () => label, setAttribute: (k, v) => { attrs[k] = v; },
    addEventListener: (k, v) => { clicks[k] = v; } };
  const root = { dataset: { theme: "auto" } }, body = { dataset: { theme: "auto" } };
  const imageAttrs = { "data-light-src": "light.svg", "data-dark-src": "dark.svg" };
  const image = { getAttribute: k => imageAttrs[k] ?? null, setAttribute: (k, v) => { imageAttrs[k] = v; },
    removeAttribute: k => { delete imageAttrs[k]; } };
  const nav = { dataset: { darkDiagrams: "dark" }, addEventListener() {}, removeAttribute() {} };
  const document = { documentElement: root, body,
    addEventListener: (name, callback) => { if (name === "visibilitychange") visibility.push(callback); },
    querySelector: s => s === ".pytexmd-hub-nav" ? nav : button,
    querySelectorAll: () => [image] };
  const window = { addEventListener: (k, v) => { listeners[k] = v; },
    matchMedia: () => ({ matches: true, addEventListener() {} }) };
  let stored;
  let date = "2024-12-01";
  class LocalDate extends Date {
    constructor() { super(date + "T12:00:00"); }
  }
  vm.runInNewContext(fs.readFileSync(path, "utf8"), { document, window, Date: LocalDate,
    localStorage: { setItem: (k, v) => { stored = v; } }, MutationObserver: class { observe() {} } });
  const target = book ? body : root;
  for (const theme of ["light", "dark", "christmas", "light"]) {
    clicks.click();
    assert.equal(target.dataset.theme, theme);
    assert.equal(stored, theme);
    assert.equal(label.textContent, theme[0].toUpperCase() + theme.slice(1));
    assert.match(attrs["aria-label"], new RegExp(label.textContent));
    if (book) assert.equal(imageAttrs.src, theme === "dark" || theme === "auto" ? "dark.svg" : "light.svg");
  }
  listeners.storage({ key: "theme", newValue: "christmas" });
  assert.equal(target.dataset.theme, "christmas");
  if (book) assert.equal(imageAttrs.src, "light.svg");
  date = "2024-12-26";
  visibility.forEach(callback => callback());
  assert.equal(target.dataset.theme, "christmas");
  date = "2024-12-27";
  visibility.forEach(callback => callback());
  assert.equal(target.dataset.theme, "auto");
  for (const theme of ["light", "dark", "light"]) {
    clicks.click();
    assert.equal(target.dataset.theme, theme);
  }
  date = "2024-11-30";
  listeners.storage({ key: "theme", newValue: "christmas" });
  assert.equal(target.dataset.theme, "auto");
  listeners.storage({ key: "theme", newValue: "invalid" });
  assert.equal(target.dataset.theme, "auto");
}
