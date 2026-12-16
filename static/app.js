"use strict";

(function () {
  const hero = document.getElementById("hero");
  const form = document.getElementById("search-form");
  const input = document.getElementById("search-input");
  const suggestionsBox = document.getElementById("suggestions-list");
  const modeTabsContainer = document.getElementById("mode-tabs");
  const modeButtons = Array.from(document.querySelectorAll(".mode-tab"));
  const resultLangSelect = document.getElementById("result-lang-select");
  const quickTopicsContainer = document.getElementById("quick-topics");
  const resultsSection = document.getElementById("results-section");
  const statusBanner = document.getElementById("status-banner");
  const resultsMeta = document.getElementById("results-meta");
  const resultsList = document.getElementById("results-list");
  const providerPill = document.getElementById("provider-pill");
  const footerCount = document.getElementById("footer-index-count");

  let activeMode = "hybrid";
  let activeLang = "any";
  let forceLocalOnly = false;
  let suggestTimer = null;
  let activeSuggestionIdx = -1;
  let lastPolicyData = null;
  let lastSearchData = null;

  function t(key, vars) {
    if (window.FISE_I18N) {
      return window.FISE_I18N.t(key, vars);
    }
    return key;
  }

  function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text == null ? "" : String(text);
    return div.innerHTML;
  }

  function sanitizeSnippetHtml(raw) {
    // Allow only <mark> and </mark> emitted by server; escape everything else
    const startToken = "__MARK_OPEN__";
    const endToken = "__MARK_CLOSE__";
    const marked = String(raw || "")
      .replace(/<mark>/gi, startToken)
      .replace(/<\/mark>/gi, endToken);
    return escapeHtml(marked)
      .replaceAll(startToken, "<mark>")
      .replaceAll(endToken, "</mark>");
  }

  function updateModeButtons() {
    modeButtons.forEach((btn) => {
      const mode = btn.dataset.mode;
      if (forceLocalOnly && mode !== "local_only") {
        btn.classList.add("hidden");
      } else {
        btn.classList.remove("hidden");
      }
      const isActive = mode === activeMode;
      btn.classList.toggle("active", isActive);
      btn.setAttribute("aria-selected", String(isActive));
    });
  }

  function renderPolicyIndicators(data) {
    if (!data) {
      providerPill.textContent = t("pill.ready");
      return;
    }
    const modeBadge = data.allowlist_only_mode
      ? t("pill.allowlist")
      : data.active_provider_label;
    providerPill.textContent = forceLocalOnly
      ? t("pill.local_only")
      : t("pill.web", { label: modeBadge });
    footerCount.textContent = t("footer.curated_count", {
      count: data.indexed_page_count,
    });
  }

  async function loadPublicPolicy() {
    try {
      const resp = await fetch("/api/policy/public");
      if (!resp.ok) return;
      const data = await resp.json();
      lastPolicyData = data;
      forceLocalOnly = Boolean(data.force_local_only);
      if (forceLocalOnly) {
        activeMode = "local_only";
      } else if (data.default_search_mode) {
        activeMode = data.default_search_mode;
      }

      renderPolicyIndicators(data);
      updateModeButtons();
    } catch (_err) {
      providerPill.textContent = t("pill.ready");
    }
  }

  function showBanner(message, kind) {
    if (!message) {
      statusBanner.classList.add("hidden");
      statusBanner.textContent = "";
      statusBanner.className = "status-banner hidden";
      return;
    }
    statusBanner.className = `status-banner ${kind || ""}`;
    statusBanner.textContent = message;
  }

  function hideSuggestions() {
    suggestionsBox.classList.add("hidden");
    activeSuggestionIdx = -1;
  }

  function renderResults(data) {
    lastSearchData = data;
    hero.classList.add("compact");
    resultsSection.classList.remove("hidden");
    hideSuggestions();

    if (data.blocked) {
      showBanner(data.blocked_reason || t("results.blocked"), "blocked");
      resultsMeta.textContent = "";
      resultsList.innerHTML = "";
      return;
    }

    if (data.provider_status === "unconfigured" || data.provider_status === "error") {
      showBanner(
        t("results.provider_fallback", { msg: data.provider_message }),
        "warn"
      );
    } else if (data.filtered_count > 0) {
      showBanner(t("results.filtered", { count: data.filtered_count }), "");
    } else {
      showBanner("", "");
    }

    const cacheLabel = data.cached ? t("results.cached") : "";
    const allowLabel = data.allowlist_only_mode ? t("results.allowlist") : "";
    const modeLabel = t(`mode.${data.mode}`);
    resultsMeta.textContent =
      t("results.summary", {
        total: data.total,
        query: data.query,
        mode: modeLabel,
      }) +
      cacheLabel +
      allowLabel;

    if (!data.results || data.results.length === 0) {
      resultsList.innerHTML = `
        <div class="result-card">
          <p class="result-snippet">${escapeHtml(t("results.empty", { query: data.query }))}</p>
        </div>
      `;
      return;
    }

    const cardsHtml = data.results
      .map((item) => {
        const domain = item.domain || "web";
        const initial = escapeHtml(domain.charAt(0).toUpperCase() || "W");
        const safeUrl = escapeHtml(item.url);
        const safeTitle = escapeHtml(item.title);
        const badgeClass = item.source_type === "local" ? "local" : "web";
        const safeBadge = escapeHtml(item.source_label || "Web");
        const snippetHtml = sanitizeSnippetHtml(item.snippet || "");

        return `
          <article class="result-card">
            <div class="result-header">
              <div class="result-domain-wrap">
                <span class="domain-avatar" aria-hidden="true">${initial}</span>
                <span class="result-url">${safeUrl}</span>
              </div>
              <span class="source-badge ${badgeClass}">${safeBadge}</span>
            </div>
            <a class="result-title" href="${safeUrl}" target="_blank" rel="noopener noreferrer">${safeTitle}</a>
            <p class="result-snippet">${snippetHtml}</p>
          </article>
        `;
      })
      .join("");

    resultsList.innerHTML = cardsHtml;
  }

  async function executeSearch(query, pushUrl = true) {
    const clean = query.trim();
    if (!clean) return;
    input.value = clean;

    if (pushUrl) {
      const nextUrl = `/?q=${encodeURIComponent(clean)}&mode=${encodeURIComponent(activeMode)}&lang=${encodeURIComponent(activeLang)}`;
      window.history.pushState(
        { q: clean, mode: activeMode, lang: activeLang },
        "",
        nextUrl
      );
    }

    resultsMeta.textContent = t("results.searching");
    hero.classList.add("compact");
    resultsSection.classList.remove("hidden");

    try {
      const url = `/api/search?q=${encodeURIComponent(clean)}&mode=${encodeURIComponent(activeMode)}&lang=${encodeURIComponent(activeLang)}`;
      const resp = await fetch(url);
      if (!resp.ok) {
        showBanner(t("results.request_failed"), "warn");
        return;
      }
      const data = await resp.json();
      renderResults(data);
    } catch (_err) {
      showBanner(t("results.server_error"), "warn");
    }
  }

  async function fetchSuggestions(prefix) {
    if (prefix.trim().length < 2) {
      hideSuggestions();
      return;
    }
    try {
      const resp = await fetch(`/api/suggestions?q=${encodeURIComponent(prefix.trim())}`);
      if (!resp.ok) return;
      const data = await resp.json();
      const items = data.suggestions || [];
      if (items.length === 0) {
        hideSuggestions();
        return;
      }
      activeSuggestionIdx = -1;
      suggestionsBox.innerHTML = items
        .map(
          (title) =>
            `<button type="button" role="option" aria-selected="false" class="suggestion-item" data-title="${escapeHtml(title)}">${escapeHtml(title)}</button>`
        )
        .join("");
      suggestionsBox.classList.remove("hidden");
    } catch (_err) {
      hideSuggestions();
    }
  }

  function updateSuggestionHighlight(items) {
    items.forEach((el, idx) => {
      const isSelected = idx === activeSuggestionIdx;
      el.classList.toggle("active", isSelected);
      el.setAttribute("aria-selected", String(isSelected));
    });
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    executeSearch(input.value);
  });

  input.addEventListener("input", () => {
    clearTimeout(suggestTimer);
    suggestTimer = setTimeout(() => fetchSuggestions(input.value), 160);
  });

  input.addEventListener("keydown", (event) => {
    if (suggestionsBox.classList.contains("hidden")) return;
    const items = Array.from(suggestionsBox.querySelectorAll(".suggestion-item"));
    if (!items.length) return;

    if (event.key === "ArrowDown") {
      event.preventDefault();
      activeSuggestionIdx = (activeSuggestionIdx + 1) % items.length;
      updateSuggestionHighlight(items);
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      activeSuggestionIdx = (activeSuggestionIdx - 1 + items.length) % items.length;
      updateSuggestionHighlight(items);
    } else if (event.key === "Enter" && activeSuggestionIdx >= 0) {
      event.preventDefault();
      const selected = items[activeSuggestionIdx];
      hideSuggestions();
      executeSearch(selected.dataset.title || "");
    } else if (event.key === "Escape") {
      hideSuggestions();
    }
  });

  suggestionsBox.addEventListener("click", (event) => {
    const btn = event.target.closest(".suggestion-item");
    if (!btn) return;
    const title = btn.dataset.title || "";
    hideSuggestions();
    executeSearch(title);
  });

  document.addEventListener("click", (event) => {
    if (!event.target.closest(".search-box-wrap")) {
      hideSuggestions();
    }
  });

  // Keyboard shortcut: '/' focuses search bar when not typing in a field
  document.addEventListener("keydown", (event) => {
    if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey) return;
    const tag = (document.activeElement && document.activeElement.tagName) || "";
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
    event.preventDefault();
    input.focus();
  });

  modeTabsContainer.addEventListener("click", (event) => {
    const btn = event.target.closest(".mode-tab");
    if (!btn) return;
    activeMode = btn.dataset.mode || "hybrid";
    updateModeButtons();
    if (input.value.trim()) {
      executeSearch(input.value);
    }
  });

  if (resultLangSelect) {
    resultLangSelect.addEventListener("change", () => {
      activeLang = resultLangSelect.value || "any";
      if (input.value.trim()) {
        executeSearch(input.value);
      }
    });
  }

  if (quickTopicsContainer) {
    quickTopicsContainer.addEventListener("click", (event) => {
      const chip = event.target.closest(".topic-chip");
      if (!chip) return;
      executeSearch(chip.dataset.query || "");
    });
  }

  document.addEventListener("fise:lang-change", () => {
    renderPolicyIndicators(lastPolicyData);
    if (lastSearchData) {
      renderResults(lastSearchData);
    }
  });

  window.addEventListener("popstate", () => {
    const params = new URLSearchParams(window.location.search);
    const q = params.get("q") || "";
    const m = params.get("mode");
    const lang = params.get("lang");
    if (m && ["hybrid", "local_only", "web_only"].includes(m) && !forceLocalOnly) {
      activeMode = m;
      updateModeButtons();
    }
    if (lang && ["any", "en", "de", "es", "fr"].includes(lang)) {
      activeLang = lang;
      if (resultLangSelect) resultLangSelect.value = lang;
    }
    if (q) {
      executeSearch(q, false);
    } else {
      hero.classList.remove("compact");
      resultsSection.classList.add("hidden");
      input.value = "";
    }
  });

  (async function init() {
    await loadPublicPolicy();
    const params = new URLSearchParams(window.location.search);
    const initialQ = params.get("q");
    const initialMode = params.get("mode");
    const initialLang = params.get("lang");
    if (
      initialMode &&
      ["hybrid", "local_only", "web_only"].includes(initialMode) &&
      !forceLocalOnly
    ) {
      activeMode = initialMode;
      updateModeButtons();
    }
    if (initialLang && ["any", "en", "de", "es", "fr"].includes(initialLang)) {
      activeLang = initialLang;
      if (resultLangSelect) resultLangSelect.value = initialLang;
    }
    if (initialQ) {
      executeSearch(initialQ, false);
    }
  })();
})();
