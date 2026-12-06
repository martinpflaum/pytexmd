(function () {
  "use strict";

  var body = document.body;
  var button = document.querySelector("[data-book-theme-toggle]");
  if (!button) return;
  var label = button.querySelector("[data-theme-label]");
  var themes = ["auto", "light", "dark"];

  function currentTheme() {
    var theme = body.dataset.theme;
    return themes.indexOf(theme) === -1 ? "auto" : theme;
  }

  function updateLabel() {
    var theme = currentTheme();
    var text = theme.charAt(0).toUpperCase() + theme.slice(1);
    if (label) label.textContent = text;
    button.setAttribute("aria-label", "Color theme: " + text + ". Activate to change.");
  }

  updateLabel();
  button.addEventListener("click", function () {
    var theme = themes[(themes.indexOf(currentTheme()) + 1) % themes.length];
    body.dataset.theme = theme;
    try { localStorage.setItem("theme", theme); } catch (error) { /* Storage may be disabled. */ }
    updateLabel();
  });

  // Keep the text pill synchronized if another Furo theme control is used.
  new MutationObserver(updateLabel).observe(body, {
    attributes: true,
    attributeFilter: ["data-theme"]
  });
})();
