"use strict";

(function () {
  const PREFS_KEY = "fise_prefs";
  const DEFAULT_PREFS = {
    theme: "light",
    textSize: "normal",
    dyslexia: false,
    uiLang: "en",
  };

  function loadPrefs() {
    try {
      const raw = localStorage.getItem(PREFS_KEY);
      if (!raw) return Object.assign({}, DEFAULT_PREFS);
      const parsed = JSON.parse(raw);
      return Object.assign({}, DEFAULT_PREFS, parsed || {});
    } catch (_err) {
      return Object.assign({}, DEFAULT_PREFS);
    }
  }

  function savePrefs(prefs) {
    try {
      localStorage.setItem(PREFS_KEY, JSON.stringify(prefs));
    } catch (_err) {
      // Ignore storage quota errors in restricted browsing modes
    }
  }

  function applyPrefs(prefs) {
    const root = document.documentElement;
    root.setAttribute("data-theme", prefs.theme || "light");
    root.setAttribute("data-text-size", prefs.textSize || "normal");
    root.setAttribute("data-dyslexia", prefs.dyslexia ? "true" : "false");

    if (window.FISE_I18N) {
      window.FISE_I18N.applyTranslations(prefs.uiLang || "en");
    }
  }

  function syncPopoverControls(container, prefs) {
    container.querySelectorAll("[data-a11y-theme]").forEach((btn) => {
      const active = btn.getAttribute("data-a11y-theme") === prefs.theme;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-pressed", String(active));
    });
    container.querySelectorAll("[data-a11y-size]").forEach((btn) => {
      const active = btn.getAttribute("data-a11y-size") === prefs.textSize;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-pressed", String(active));
    });
    const dysCheckbox = container.querySelector("#a11y-dyslexia-toggle");
    if (dysCheckbox) dysCheckbox.checked = Boolean(prefs.dyslexia);

    const langSelect = container.querySelector("#a11y-ui-lang");
    if (langSelect) langSelect.value = prefs.uiLang || "en";
  }

  function initToolbar() {
    const toggleBtn = document.getElementById("a11y-toggle-btn");
    const popover = document.getElementById("a11y-popover");
    let prefs = loadPrefs();
    applyPrefs(prefs);

    if (!toggleBtn || !popover) return;
    syncPopoverControls(popover, prefs);

    function setOpen(isOpen) {
      popover.classList.toggle("hidden", !isOpen);
      toggleBtn.setAttribute("aria-expanded", String(isOpen));
    }

    toggleBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      const willOpen = popover.classList.contains("hidden");
      setOpen(willOpen);
    });

    popover.addEventListener("click", (e) => {
      const themeBtn = e.target.closest("[data-a11y-theme]");
      if (themeBtn) {
        prefs.theme = themeBtn.getAttribute("data-a11y-theme") || "light";
        savePrefs(prefs);
        applyPrefs(prefs);
        syncPopoverControls(popover, prefs);
        return;
      }
      const sizeBtn = e.target.closest("[data-a11y-size]");
      if (sizeBtn) {
        prefs.textSize = sizeBtn.getAttribute("data-a11y-size") || "normal";
        savePrefs(prefs);
        applyPrefs(prefs);
        syncPopoverControls(popover, prefs);
        return;
      }
      if (e.target.id === "a11y-reset-btn") {
        prefs = Object.assign({}, DEFAULT_PREFS);
        savePrefs(prefs);
        applyPrefs(prefs);
        syncPopoverControls(popover, prefs);
      }
    });

    const dysCheckbox = popover.querySelector("#a11y-dyslexia-toggle");
    if (dysCheckbox) {
      dysCheckbox.addEventListener("change", () => {
        prefs.dyslexia = dysCheckbox.checked;
        savePrefs(prefs);
        applyPrefs(prefs);
      });
    }

    const langSelect = popover.querySelector("#a11y-ui-lang");
    if (langSelect) {
      langSelect.addEventListener("change", () => {
        prefs.uiLang = langSelect.value || "en";
        savePrefs(prefs);
        applyPrefs(prefs);
      });
    }

    document.addEventListener("click", (e) => {
      if (!popover.classList.contains("hidden") && !e.target.closest(".a11y-wrap")) {
        setOpen(false);
      }
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !popover.classList.contains("hidden")) {
        setOpen(false);
        toggleBtn.focus();
      }
    });
  }

  // Apply saved theme immediately before DOMContentLoaded to minimize flash
  applyPrefs(loadPrefs());
  document.addEventListener("DOMContentLoaded", initToolbar);
})();
