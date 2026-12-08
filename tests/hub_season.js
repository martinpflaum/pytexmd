const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

for (const path of process.argv.slice(2)) {
  const source = fs.readFileSync(path, "utf8");
  const calendar = source.slice(source.indexOf("  function updateSeason()"), source.indexOf("  var ", source.indexOf("  updateSeason();")));
  let date;
  const listeners = {};
  const document = { documentElement: { dataset: { theme: "dark" } }, hidden: false,
    addEventListener: (name, callback) => { listeners[name] = callback; } };
  class LocalDate extends Date {
    constructor() { super(date + "T12:00:00"); }
  }
  date = "2024-12-14";
  vm.runInNewContext(calendar, { document, Date: LocalDate });
  for (const [day, expected] of [
    ["2024-11-30", undefined], ["2024-12-01", "christmas"],
    ["2024-12-14", "christmas"], ["2024-12-15", "christmas"],
    ["2024-12-23", "christmas"], ["2024-12-24", "christmas"],
    ["2024-12-25", "christmas"], ["2024-12-26", "christmas"], ["2024-12-27", undefined],
    ["2024-03-28", undefined], ["2024-03-29", "easter"],
    ["2024-03-31", "easter"], ["2024-04-01", "easter"], ["2024-04-02", undefined],
    ["2025-04-18", "easter"], ["2025-04-21", "easter"],
    ["2008-03-21", "easter"], ["2038-04-26", "easter"], ["2024-02-29", undefined],
  ]) {
    date = day;
    listeners.visibilitychange();
    assert.equal(document.documentElement.dataset.season, expected, `${path}: ${day}`);
    assert.equal(document.documentElement.dataset.santa, day >= "2024-12-24" && day <= "2024-12-26" ? "true" : undefined, `${path}: santa ${day}`);
    assert.equal(document.documentElement.dataset.theme, "dark");
  }
  document.hidden = true;
  date = "2024-12-25";
  listeners.visibilitychange();
  assert.equal(document.documentElement.dataset.season, undefined);
}
