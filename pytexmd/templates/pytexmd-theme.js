document.addEventListener("DOMContentLoaded", function () {
  if (document.querySelector(".pytexmd-hub-nav")) return;

  const buttons = [];
  function availableThemes() {
    const now = new Date();
    return now.getMonth() === 11 && now.getDate() <= 26
      ? ["light", "dark", "christmas"] : ["light", "dark"];
  }

  function updateButtons() {
    if (document.body.dataset.theme === "christmas" && !availableThemes().includes("christmas")) {
      document.body.dataset.theme = "auto";
    }
    const theme = document.body.dataset.theme || "auto";
    const label = theme[0].toUpperCase() + theme.slice(1);
    buttons.forEach(button => {
      button.textContent = "Theme: " + label;
      button.setAttribute("aria-label", "Color theme: " + label + ". Activate to change.");
    });
  }

  document.querySelectorAll(".theme-toggle-container .theme-toggle").forEach(nativeButton => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "pytexmd-theme-toggle";
    button.addEventListener("click", () => {
      const themes = availableThemes();
      const current = themes.indexOf(document.body.dataset.theme);
      const theme = current < 0
        ? (matchMedia("(prefers-color-scheme: dark)").matches ? "light" : "dark")
        : themes[(current + 1) % themes.length];
      document.body.dataset.theme = theme;
      try { localStorage.setItem("theme", theme); } catch { /* Storage is optional. */ }
      updateButtons();
    });
    nativeButton.replaceWith(button);
    buttons.push(button);
  });
  updateButtons();
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) updateButtons();
  });
  new MutationObserver(updateButtons).observe(document.body, {
    attributes: true,
    attributeFilter: ["data-theme"],
  });
});
