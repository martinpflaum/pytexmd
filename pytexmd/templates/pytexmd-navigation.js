window.pytexmdConfigureNavigation = function (navigation) {
  if (!navigation) return;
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
};
