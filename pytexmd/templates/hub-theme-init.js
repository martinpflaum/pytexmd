(() => {
  const root = document.documentElement;
  const target = document.currentScript?.dataset.hubTheme === "landing" ? root : document.body;
  const now = new Date();
  const month = now.getMonth();
  const christmas = month === 11 && now.getDate() <= 26;
  const seasonal = month === 11 || month < 2 ? "winter" : month < 5 ? "spring" : month < 8 ? "summer" : "fall";
  let saved;
  try { saved = localStorage.getItem("theme"); } catch { /* Storage is optional. */ }
  const defaultTheme = christmas && now.getDate() >= 24 ? "christmas" : "auto";
  const allowed = ["auto", "light", "dark", christmas ? "christmas" : "seasonal"];
  let selected = saved || defaultTheme;
  if (selected === "seasonal" && christmas) selected = "christmas";
  if (!allowed.includes(selected)) selected = "auto";

  if (christmas) root.dataset.season = "christmas";
  if (christmas && now.getDate() >= 24) root.dataset.santa = "true";
  if (selected === "seasonal") target.dataset.pytexmdSeason = seasonal;
  else delete target.dataset.pytexmdSeason;
  target.dataset.theme = selected === "seasonal" ? "light" : selected;
})();
