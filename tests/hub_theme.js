const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const pathModule = require("node:path");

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
  const script = fs.readFileSync(path, "utf8");
  function run(saved = null) {
    const context = { document, window, Date: LocalDate,
      localStorage: { getItem: () => saved, setItem: (key, value) => { stored = value; } },
      MutationObserver: class { observe() {} } };
    visibility.length = 0;
    root.dataset.theme = body.dataset.theme = saved || "auto";
    document.currentScript = { dataset: { hubTheme: book ? "book" : "landing" } };
    vm.runInNewContext(fs.readFileSync(pathModule.join(pathModule.dirname(path), "hub-theme-init.js"), "utf8"), context);
    const early = { theme: (book ? body : root).dataset.theme, season: (book ? body : root).dataset.pytexmdSeason };
    if (book) vm.runInNewContext(fs.readFileSync(pathModule.join(pathModule.dirname(path), "pytexmd-navigation.js"), "utf8"), context);
    vm.runInNewContext(script, context);
    assert.equal((book ? body : root).dataset.theme, early.theme);
    assert.equal((book ? body : root).dataset.pytexmdSeason, early.season);
  }
  const target = book ? body : root;
  for (const [day, saved, expected] of [
    ["2024-12-23", null, "auto"],
    ["2024-12-24", null, "christmas"],
    ["2024-12-25", "dark", "dark"],
    ["2024-12-26", null, "christmas"],
    ["2024-12-27", "christmas", "auto"],
  ]) {
    date = day;
    run(saved);
    assert.equal(target.dataset.theme, expected);
    assert.equal(stored, undefined);
  }
  date = "2024-12-01";
  run();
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
  assert.equal(target.dataset.pytexmdSeason, "winter");
  assert.equal(stored, "seasonal");
  for (const [day, season] of [
    ["2025-03-15", "spring"],
    ["2025-07-15", "summer"],
    ["2025-10-15", "fall"],
  ]) {
    date = day;
    run("seasonal");
    assert.equal(target.dataset.theme, "light");
    assert.equal(target.dataset.pytexmdSeason, season);
    listeners.storage({key: "theme", newValue: "seasonal"});
    assert.equal(target.dataset.theme, "light");
    assert.equal(target.dataset.pytexmdSeason, season);
    assert.equal(label.textContent, season[0].toUpperCase() + season.slice(1));
    if (book) assert.equal(imageAttrs.src, "light.svg");
    listeners.storage({key: "theme", newValue: "dark"});
    assert.equal(target.dataset.theme, "dark");
    assert.equal(target.dataset.pytexmdSeason, undefined);
  }
  date = "2024-11-30";
  listeners.storage({ key: "theme", newValue: "christmas" });
  assert.equal(target.dataset.theme, "auto");
  listeners.storage({ key: "theme", newValue: "invalid" });
  assert.equal(target.dataset.theme, "auto");
}
