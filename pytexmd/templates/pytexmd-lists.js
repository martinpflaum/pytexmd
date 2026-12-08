(function () {
  "use strict";

  // Existing MyST pages use identical HTML for enumerations and definitions.
  const marker = /^(?:\((?:[a-z]*\d+[a-z]*|[a-z]|[ivxlcdm]+|tm)\)|(?:\d+|[a-z]|[ivxlcdm]+)[.)])$/i;
  document.querySelectorAll("article dl.simple.myst").forEach(list => {
    const terms = Array.from(list.children).filter(child => child.tagName === "DT");
    if (terms.length && terms.every(term => marker.test(term.textContent.trim()))) {
      list.classList.add("pytexmd-enumeration");
    }
  });
})();
