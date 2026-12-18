(function () {
  "use strict";

  function updateSeason() {
    var now = new Date();
    var year = now.getFullYear();
    // Gregorian computus for Western Easter Sunday.
    var a = year % 19, b = Math.floor(year / 100), c = year % 100;
    var d = Math.floor(b / 4), e = b % 4, f = Math.floor((b + 8) / 25);
    var g = Math.floor((b - f + 1) / 3);
    var h = (19 * a + b - d - g + 15) % 30;
    var i = Math.floor(c / 4), k = c % 4;
    var l = (32 + 2 * e + 2 * i - h - k) % 7;
    var m = Math.floor((a + 11 * h + 22 * l) / 451);
    var n = h + l - 7 * m + 114;
    var easter = Date.UTC(year, Math.floor(n / 31) - 1, n % 31 + 1);
    var today = Date.UTC(year, now.getMonth(), now.getDate());
    var offset = (today - easter) / 86400000;
    var season = now.getMonth() === 11 && now.getDate() <= 26
      ? "christmas" : offset >= -2 && offset <= 1 ? "easter" : "";
    if (season) document.documentElement.dataset.season = season;
    else delete document.documentElement.dataset.season;
    if (now.getMonth() === 11 && now.getDate() >= 24 && now.getDate() <= 26)
      document.documentElement.dataset.santa = "true";
    else delete document.documentElement.dataset.santa;
  }
  updateSeason();
  document.addEventListener("visibilitychange", function () {
    if (!document.hidden) updateSeason();
  });

  var root = document.documentElement;
  var button = document.querySelector("[data-theme-toggle]");
  if (!button) return;
  var label = button.querySelector("[data-theme-label]");
  function availableThemes() {
    return root.dataset.season === "christmas"
      ? ["light", "dark", "christmas"] : ["light", "dark", "seasonal"];
  }

  function normalized(value) {
    if (value === "seasonal" && root.dataset.season === "christmas") return "christmas";
    return availableThemes().indexOf(value) === -1 ? "auto" : value;
  }

  function seasonalName() {
    var month = new Date().getMonth();
    return month === 11 || month < 2 ? "winter" : month < 5 ? "spring" : month < 8 ? "summer" : "fall";
  }

  function currentTheme() {
    return normalized(root.dataset.pytexmdSeason ? "seasonal" : root.dataset.theme);
  }

  function apply(theme, persist) {
    theme = normalized(theme);
    if (theme === "seasonal") root.dataset.pytexmdSeason = seasonalName();
    else delete root.dataset.pytexmdSeason;
    root.dataset.theme = theme === "seasonal" ? "light" : theme;
    var name = theme === "seasonal" ? seasonalName() : theme;
    var text = name.charAt(0).toUpperCase() + name.slice(1);
    if (label) label.textContent = text;
    button.setAttribute("aria-label", "Color theme: " + text + ". Activate to change.");
    if (persist) {
      try { localStorage.setItem("theme", theme); } catch (error) { /* Storage may be disabled. */ }
    }
  }

  apply(currentTheme(), false);
  button.addEventListener("click", function () {
    updateSeason();
    var themes = availableThemes();
    var current = currentTheme();
    var theme = current === "auto"
      ? (window.matchMedia("(prefers-color-scheme: dark)").matches ? "light" : "dark")
      : themes[(themes.indexOf(current) + 1) % themes.length];
    apply(theme, true);
  });
  window.addEventListener("storage", function (event) {
    updateSeason();
    if (event.key === "theme" || event.key === null) apply(event.newValue, false);
  });
  document.addEventListener("visibilitychange", function () {
    if (!document.hidden) apply(currentTheme(), false);
  });
})();
