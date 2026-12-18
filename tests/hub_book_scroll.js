const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const listeners = {};
const navListeners = {};
const attributes = {};
let frame;
const themeListeners = {};
const themeButton = {
  focusVisible: false,
  matches: (selector) => selector === ":focus-visible" && themeButton.focusVisible,
  querySelector: () => null,
  setAttribute: () => {},
  addEventListener: (name, callback) => { themeListeners[name] = callback; },
};
const navigation = {
  dataset: {},
  setAttribute: (name, value) => { attributes[name] = value; },
  removeAttribute: (name) => { delete attributes[name]; },
  contains: (element) => element === themeButton,
  addEventListener: (name, callback) => { navListeners[name] = callback; },
};
const body = { dataset: {} };
const document = {
  body,
  documentElement: { dataset: {} },
  addEventListener: () => {},
  activeElement: null,
  querySelector: (selector) => selector === ".pytexmd-hub-nav" ? navigation :
    selector === "[data-book-theme-toggle]" ? themeButton : null,
  querySelectorAll: () => [],
};
const window = {
  scrollY: 0,
  pageYOffset: 0,
  addEventListener: (name, callback) => { listeners[name] = callback; },
  requestAnimationFrame: (callback) => { assert.equal(frame, undefined); frame = callback; },
};
const shared = fs.readFileSync(require("node:path").join(require("node:path").dirname(process.argv[2]), "pytexmd-navigation.js"), "utf8");
vm.runInNewContext(shared + "\n" + fs.readFileSync(process.argv[2], "utf8"), {
  document, window, localStorage: { setItem() {} }, MutationObserver: class { observe() {} },
  Date: class extends Date { constructor() { super(2026, 6, 1); } },
});

function scroll(y) {
  window.scrollY = window.pageYOffset = y;
  listeners.scroll();
  const callback = frame;
  frame = undefined;
  callback();
}
function hidden() { return attributes["data-nav-hidden"] === "true"; }

assert.equal(hidden(), false);
scroll(80);
assert.equal(hidden(), false);
scroll(81);
assert.equal(hidden(), true);
scroll(82);
assert.equal(hidden(), true);
scroll(81);
assert.equal(hidden(), false);
scroll(150);
assert.equal(hidden(), true);
scroll(80);
assert.equal(hidden(), false);
window.scrollY = window.pageYOffset = 100;
listeners.scroll();
window.scrollY = window.pageYOffset = 110;
listeners.scroll();
const callback = frame;
frame = undefined;
callback();
assert.equal(hidden(), true);
// Pointer activation leaves focus on the theme button but must not pin the bar.
document.activeElement = themeButton;
navListeners.focusin();
themeListeners.click();
assert.equal(body.dataset.theme, "dark");
assert.equal(hidden(), false);
scroll(120);
assert.equal(hidden(), true);
scroll(119);
assert.equal(hidden(), false);
themeListeners.click();
assert.equal(body.dataset.theme, "light");
scroll(121);
assert.equal(hidden(), true);
scroll(80);
assert.equal(hidden(), false);

// Keyboard focus reveals the bar and keeps it visible while scrolling.
scroll(100);
assert.equal(hidden(), true);
themeButton.focusVisible = true;
navListeners.focusin();
assert.equal(hidden(), false);
themeListeners.click();
scroll(120);
assert.equal(hidden(), false);
document.activeElement = null;
scroll(121);
assert.equal(hidden(), true);
