(function () {
  "use strict";

  var root = document.documentElement;
  var button = document.querySelector("[data-theme-toggle]");
  if (!button) return;
  var label = button.querySelector("[data-theme-label]");
  var themes = ["auto", "light", "dark"];

  function normalized(value) {
    return themes.indexOf(value) === -1 ? "auto" : value;
  }

  function apply(theme, persist) {
    theme = normalized(theme);
    root.dataset.theme = theme;
    var text = theme.charAt(0).toUpperCase() + theme.slice(1);
    if (label) label.textContent = text;
    button.setAttribute("aria-label", "Color theme: " + text + ". Activate to change.");
    if (persist) {
      try { localStorage.setItem("theme", theme); } catch (error) { /* Storage may be disabled. */ }
    }
  }

  apply(root.dataset.theme, false);
  button.addEventListener("click", function () {
    var current = normalized(root.dataset.theme);
    apply(themes[(themes.indexOf(current) + 1) % themes.length], true);
  });
})();
