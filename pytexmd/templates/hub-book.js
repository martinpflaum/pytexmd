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

  var body = document.body;
  if (document.documentElement.dataset.santa === "true" && (!body.dataset.theme || body.dataset.theme === "auto")) {
    var savedTheme;
    try { savedTheme = localStorage.getItem("theme"); } catch (error) { /* Storage is optional. */ }
    if (!savedTheme) body.dataset.theme = "christmas";
  }
  var navigation = document.querySelector(".pytexmd-hub-nav");
  var themeButton = document.querySelector("[data-book-theme-toggle]");
  var themeLabel = themeButton ? themeButton.querySelector("[data-theme-label]") : null;
  var diagramMode = navigation ? navigation.dataset.darkDiagrams : "";
  var diagramImages = document.querySelectorAll("img[data-light-src], img[data-light-srcset]");
  var colorScheme = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;

  function availableThemes() {
    return document.documentElement.dataset.season === "christmas"
      ? ["light", "dark", "christmas"] : ["light", "dark"];
  }

  function normalized(theme) {
    return availableThemes().indexOf(theme) === -1 ? "auto" : theme;
  }

  function currentTheme() {
    return normalized(body.dataset.theme);
  }

  function effectiveTheme() {
    var theme = currentTheme();
    if (theme === "dark") return "dark";
    if (theme === "light") return "light";
    if (theme === "christmas") return "light";
    return colorScheme && colorScheme.matches ? "dark" : "light";
  }

  function updateThemeLabel() {
    if (!themeButton) return;
    var theme = currentTheme();
    var text = theme.charAt(0).toUpperCase() + theme.slice(1);
    if (themeLabel) themeLabel.textContent = text;
    themeButton.setAttribute("aria-label", "Color theme: " + text + ". Activate to change.");
  }

  function updateImage(image, useDark) {
    var lightSrc = image.getAttribute("data-light-src");
    var darkSrc = image.getAttribute("data-dark-src");
    var lightSrcset = image.getAttribute("data-light-srcset");
    var darkSrcset = image.getAttribute("data-dark-srcset");
    var hasDarkSrc = darkSrc !== null && darkSrc !== "";
    var hasDarkSrcset = darkSrcset !== null && darkSrcset.trim() !== "";

    if (lightSrc !== null) {
      image.setAttribute("src", useDark && hasDarkSrc ? darkSrc : lightSrc);
    }
    if (lightSrcset !== null) {
      if (useDark && darkSrcset !== null) {
        if (darkSrcset === "") image.removeAttribute("srcset");
        else image.setAttribute("srcset", darkSrcset);
      } else {
        image.setAttribute("srcset", lightSrcset);
      }
    }
    if (useDark && (hasDarkSrc || hasDarkSrcset)) {
      image.setAttribute("data-dark-diagram-active", "true");
    } else {
      image.removeAttribute("data-dark-diagram-active");
    }
  }

  function updateDiagrams() {
    // Dark variants are automatic in dark mode; light mode always uses originals.
    var useDark = diagramMode === "dark" && effectiveTheme() === "dark";
    diagramImages.forEach(function (image) { updateImage(image, useDark); });
  }

  function updateAll() {
    if (body.dataset.theme === "christmas" && currentTheme() === "auto") {
      body.dataset.theme = "auto";
    }
    updateThemeLabel();
    updateDiagrams();
  }

  if (themeButton) {
    themeButton.addEventListener("click", function () {
      updateSeason();
      var themes = availableThemes();
      var current = currentTheme();
      var theme = current === "auto"
        ? (effectiveTheme() === "dark" ? "light" : "dark")
        : themes[(themes.indexOf(current) + 1) % themes.length];
      body.dataset.theme = theme;
      try { localStorage.setItem("theme", theme); } catch (error) { /* Storage may be disabled. */ }
      updateAll();
    });
  }

  // Furo controls change body[data-theme], while automatic mode also follows
  // operating-system changes. Both paths must restore/swap every URL together.
  new MutationObserver(updateAll).observe(body, {
    attributes: true,
    attributeFilter: ["data-theme"]
  });
  if (colorScheme) {
    if (colorScheme.addEventListener) colorScheme.addEventListener("change", updateDiagrams);
    else if (colorScheme.addListener) colorScheme.addListener(updateDiagrams);
  }
  window.addEventListener("storage", function (event) {
    if (event.key === "theme" || event.key === null) {
      updateSeason();
      body.dataset.theme = normalized(event.newValue);
      updateAll();
    }
  });
  document.addEventListener("visibilitychange", function () {
    if (!document.hidden) updateAll();
  });

  var topThreshold = 80;
  var scrollTicking = false;

  function scrollPosition() {
    return Math.max(0, window.scrollY || window.pageYOffset || 0);
  }

  var lastScrollY = scrollPosition();

  function setNavigationHidden(hidden) {
    if (!navigation) return;
    if (hidden) navigation.setAttribute("data-nav-hidden", "true");
    else navigation.removeAttribute("data-nav-hidden");
  }

  function showNavigation() {
    setNavigationHidden(false);
    lastScrollY = scrollPosition();
  }

  function updateNavigation() {
    scrollTicking = false;
    if (!navigation) return;
    var currentY = scrollPosition();
    var focused = document.activeElement;
    if (currentY <= topThreshold ||
        (navigation.contains(focused) && focused.matches(":focus-visible"))) {
      showNavigation();
      return;
    }
    var delta = currentY - lastScrollY;
    if (delta !== 0) setNavigationHidden(delta > 0);
    lastScrollY = currentY;
  }

  function onScroll() {
    if (scrollTicking) return;
    scrollTicking = true;
    window.requestAnimationFrame(updateNavigation);
  }

  if (navigation) {
    // Focus must never leave the keyboard user on an off-screen navigation bar.
    navigation.addEventListener("focusin", showNavigation);
    window.addEventListener("scroll", onScroll, { passive: true });
    showNavigation();
  }

  updateAll();
})();
