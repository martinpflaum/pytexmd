(function () {
  "use strict";

  var body = document.body;
  var navigation = document.querySelector(".pytexmd-hub-nav");
  var themeButton = document.querySelector("[data-book-theme-toggle]");
  var themeLabel = themeButton ? themeButton.querySelector("[data-theme-label]") : null;
  var diagramMode = navigation ? navigation.dataset.darkDiagrams : "";
  var diagramImages = document.querySelectorAll("img[data-light-src], img[data-light-srcset]");
  var themes = ["auto", "light", "dark"];
  var colorScheme = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;

  function currentTheme() {
    var theme = body.dataset.theme;
    return themes.indexOf(theme) === -1 ? "auto" : theme;
  }

  function effectiveTheme() {
    var theme = currentTheme();
    if (theme === "dark") return "dark";
    if (theme === "light") return "light";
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
    updateThemeLabel();
    updateDiagrams();
  }

  if (themeButton) {
    themeButton.addEventListener("click", function () {
      var theme = themes[(themes.indexOf(currentTheme()) + 1) % themes.length];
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
