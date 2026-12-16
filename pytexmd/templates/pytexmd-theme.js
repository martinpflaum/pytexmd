(() => {
  const preview = document.currentScript?.dataset.previewSeasons === "true";
  const storageKey = preview ? "pytexmd-documentation-theme" : "pytexmd-reading-theme";
  const seasons = ["winter", "christmas", "spring", "summer", "fall"];

  function seasonFor(date) {
    const month = date.getMonth();
    if (month === 11 && date.getDate() <= 26) return "christmas";
    if (month === 11 || month < 2) return "winter";
    if (month < 5) return "spring";
    if (month < 8) return "summer";
    return "fall";
  }

  document.addEventListener("DOMContentLoaded", () => {
    if (document.querySelector(".pytexmd-hub-nav")) return;

    const choices = [
      ["seasonal", "Seasonal"],
      ["light", "Light"],
      ["dark", "Dark"],
      ...(preview ? seasons.map(season => [season, season[0].toUpperCase() + season.slice(1)]) : []),
    ];
    let selected = "seasonal";
    try {
      const saved = localStorage.getItem(storageKey);
      if (choices.some(([value]) => value === saved)) selected = saved;
    } catch { /* Storage is optional. */ }

    const controls = [];
    function applyTheme() {
      const body = document.body;
      const season = selected === "seasonal" ? seasonFor(new Date())
        : seasons.includes(selected) ? selected : "";
      body.dataset.theme = selected === "dark" ? "dark" : "light";
      if (season) body.dataset.pytexmdSeason = season;
      else delete body.dataset.pytexmdSeason;
      for (const control of controls) control.value = selected;
    }

    document.querySelectorAll(".theme-toggle-container .theme-toggle").forEach(button => {
      const control = document.createElement("select");
      control.className = "pytexmd-theme-toggle";
      control.setAttribute("aria-label", "Color theme");
      for (const [value, label] of choices) control.add(new Option(label, value));
      control.addEventListener("change", () => {
        selected = control.value;
        try { localStorage.setItem(storageKey, selected); } catch { /* Storage is optional. */ }
        applyTheme();
      });
      button.replaceWith(control);
      controls.push(control);
    });

    applyTheme();
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) applyTheme();
    });
  });
})();
