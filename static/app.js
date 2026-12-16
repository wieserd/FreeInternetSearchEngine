"use strict";

(function () {
  const hero = document.getElementById("hero");
  const form = document.getElementById("search-form");
  const input = document.getElementById("search-input");
  const suggestionsBox = document.getElementById("suggestions-list");
  const modeTabsContainer = document.getElementById("mode-tabs");
  const modeButtons = Array.from(document.querySelectorAll(".mode-tab"));
  const topicChips = Array.from(document.querySelectorAll(".topic-chip"));
  const resultsSection = document.getElementById("results-section");
  const statusBanner = document.getElementById("status-banner");
  const resultsMeta = document.getElementById("results-meta");
  const resultsList = document.getElementById("results-list");
  const providerPill = document.getElementById("provider-pill");
  const footerCount = document.getElementById("footer-index-count");

  let activeMode = "hybrid";
  let forceSchoolOnly = false;
  let suggestTimer = null;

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
      if (forceSchoolOnly && mode !== "school_only") {
        btn.classList.add("hidden");
      } else {
        btn.classList.remove("hidden");
      }
      btn.classList.toggle("active", mode === activeMode);
    });
  }

  async function loadPublicPolicy() {
    try {
      const resp = await fetch("/api/policy/public");
      if (!resp.ok) return;
      const data = await resp.json();
      forceSchoolOnly = Boolean(data.force_school_only);
      if (forceSchoolOnly) {
        activeMode = "school_only";
      } else if (data.default_search_mode) {
        activeMode = data.default_search_mode;
      }

      const modeBadge = data.allowlist_only_mode
        ? "Allowlist Only"
        : data.active_provider_label;
      providerPill.textContent = forceSchoolOnly
        ? "Mode: School Index Only"
        : `Web: ${modeBadge}`;
      footerCount.textContent = `${data.indexed_page_count} curated pages in School Index`;
      updateModeButtons();
    } catch (_err) {
      providerPill.textContent = "Index Ready";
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

  function renderResults(data) {
    hero.classList.add("compact");
    resultsSection.classList.remove("hidden");
    suggestionsBox.classList.add("hidden");

    if (data.blocked) {
      showBanner(
        data.blocked_reason || "This search was blocked by school SafeSearch policy.",
        "blocked"
      );
      resultsMeta.textContent = "";
      resultsList.innerHTML = "";
      return;
    }

    if (data.provider_status === "unconfigured" || data.provider_status === "error") {
      showBanner(
        `${data.provider_message} Showing available School Index results.`,
        "warn"
      );
    } else if (data.filtered_count > 0) {
      showBanner(
        `SafeSearch filtered ${data.filtered_count} result(s) that did not meet school policy.`,
        ""
      );
    } else {
      showBanner("", "");
    }

    const cacheLabel = data.cached ? " • Cached" : "";
    const allowLabel = data.allowlist_only_mode ? " • Allowlist Active" : "";
    resultsMeta.textContent = `${data.total} result(s) for "${data.query}" • Mode: ${data.mode.replace("_", " ")}${cacheLabel}${allowLabel}`;

    if (!data.results || data.results.length === 0) {
      resultsList.innerHTML = `
        <div class="result-card">
          <p class="result-snippet">No safe results matched <strong>${escapeHtml(data.query)}</strong>. Try broader keywords or crawl additional educational sites in the Admin Console.</p>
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
        const badgeClass = item.source_type === "school" ? "school" : "web";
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
      const nextUrl = `/?q=${encodeURIComponent(clean)}&mode=${encodeURIComponent(activeMode)}`;
      window.history.pushState({ q: clean, mode: activeMode }, "", nextUrl);
    }

    resultsMeta.textContent = "Searching…";
    hero.classList.add("compact");
    resultsSection.classList.remove("hidden");

    try {
      const url = `/api/search?q=${encodeURIComponent(clean)}&mode=${encodeURIComponent(activeMode)}`;
      const resp = await fetch(url);
      if (!resp.ok) {
        showBanner("Search request failed. Please try again.", "warn");
        return;
      }
      const data = await resp.json();
      renderResults(data);
    } catch (_err) {
      showBanner("Unable to reach the FreeInternetSearchEngine server.", "warn");
    }
  }

  async function fetchSuggestions(prefix) {
    if (prefix.trim().length < 2) {
      suggestionsBox.classList.add("hidden");
      return;
    }
    try {
      const resp = await fetch(`/api/suggestions?q=${encodeURIComponent(prefix.trim())}`);
      if (!resp.ok) return;
      const data = await resp.json();
      const items = data.suggestions || [];
      if (items.length === 0) {
        suggestionsBox.classList.add("hidden");
        return;
      }
      suggestionsBox.innerHTML = items
        .map(
          (title) =>
            `<button type="button" class="suggestion-item" data-title="${escapeHtml(title)}">${escapeHtml(title)}</button>`
        )
        .join("");
      suggestionsBox.classList.remove("hidden");
    } catch (_err) {
      suggestionsBox.classList.add("hidden");
    }
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    executeSearch(input.value);
  });

  input.addEventListener("input", () => {
    clearTimeout(suggestTimer);
    suggestTimer = setTimeout(() => fetchSuggestions(input.value), 160);
  });

  suggestionsBox.addEventListener("click", (event) => {
    const btn = event.target.closest(".suggestion-item");
    if (!btn) return;
    const title = btn.dataset.title || "";
    suggestionsBox.classList.add("hidden");
    executeSearch(title);
  });

  document.addEventListener("click", (event) => {
    if (!event.target.closest(".search-box-wrap")) {
      suggestionsBox.classList.add("hidden");
    }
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

  topicChips.forEach((chip) => {
    chip.addEventListener("click", () => {
      executeSearch(chip.dataset.query || "");
    });
  });

  window.addEventListener("popstate", () => {
    const params = new URLSearchParams(window.location.search);
    const q = params.get("q") || "";
    const m = params.get("mode");
    if (m && ["hybrid", "school_only", "web_only"].includes(m) && !forceSchoolOnly) {
      activeMode = m;
      updateModeButtons();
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
    if (
      initialMode &&
      ["hybrid", "school_only", "web_only"].includes(initialMode) &&
      !forceSchoolOnly
    ) {
      activeMode = initialMode;
      updateModeButtons();
    }
    if (initialQ) {
      executeSearch(initialQ, false);
    }
  })();
})();
