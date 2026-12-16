"use strict";

(function () {
  const STORAGE_KEY = "school_search_admin_pin";
  let adminPin = sessionStorage.getItem(STORAGE_KEY) || "";
  let crawlPollTimer = null;

  const loginCard = document.getElementById("login-card");
  const loginForm = document.getElementById("login-form");
  const pinInput = document.getElementById("pin-input");
  const loginError = document.getElementById("login-error");
  const logoutBtn = document.getElementById("logout-btn");
  const dashboard = document.getElementById("dashboard");
  const toast = document.getElementById("admin-toast");

  const tabButtons = Array.from(document.querySelectorAll(".admin-tab"));
  const tabPanels = Array.from(document.querySelectorAll(".tab-panel"));

  function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text == null ? "" : String(text);
    return div.innerHTML;
  }

  function showToast(msg, kind) {
    toast.textContent = msg;
    toast.className = `status-banner ${kind || ""}`;
    toast.classList.remove("hidden");
    setTimeout(() => {
      toast.classList.add("hidden");
    }, 4500);
  }

  async function adminFetch(url, options = {}) {
    const headers = Object.assign({}, options.headers || {}, {
      "X-Admin-Token": adminPin,
    });
    if (options.body && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }
    const resp = await fetch(url, Object.assign({}, options, { headers }));
    if (resp.status === 401) {
      sessionStorage.removeItem(STORAGE_KEY);
      adminPin = "";
      dashboard.classList.add("hidden");
      logoutBtn.classList.add("hidden");
      loginCard.classList.remove("hidden");
      throw new Error("Unauthorized");
    }
    return resp;
  }

  function switchTab(tabName) {
    tabButtons.forEach((btn) =>
      btn.classList.toggle("active", btn.dataset.tab === tabName)
    );
    tabPanels.forEach((panel) =>
      panel.classList.toggle("hidden", panel.id !== `tab-${tabName}`)
    );
  }

  function linesToList(text) {
    return String(text || "")
      .split(/\r?\n/)
      .map((s) => s.trim())
      .filter(Boolean);
  }

  function populateOverview(data) {
    document.getElementById("stat-pages").textContent = data.indexed_page_count;
    document.getElementById("stat-searches").textContent = data.stats.total_searches;
    document.getElementById("stat-blocked").textContent = data.stats.blocked_searches;
    document.getElementById("stat-cache").textContent = data.stats.cache_hits;

    const p = data.policy;
    document.getElementById("force-school-only").checked = Boolean(p.force_school_only);
    document.getElementById("allowlist-only-mode").checked = Boolean(p.allowlist_only_mode);
    document.getElementById("default-search-mode").value = p.default_search_mode || "hybrid";
    document.getElementById("allowed-domains").value = (p.allowed_domains || []).join("\n");
    document.getElementById("blocked-domains").value = (p.blocked_domains || []).join("\n");
    document.getElementById("custom-keywords").value = (p.custom_blocked_keywords || []).join("\n");

    document.getElementById("active-provider").value = p.active_provider || "wikipedia";
    document.getElementById("cache-ttl").value = p.cache_ttl_seconds ?? 3600;
    document.getElementById("searxng-url").value = p.searxng_url || "";
    document.getElementById("brave-status").textContent = p.brave_configured
      ? `(Configured: ${p.brave_api_key_masked})`
      : "(Not configured)";
    document.getElementById("mojeek-status").textContent = p.mojeek_configured
      ? `(Configured: ${p.mojeek_api_key_masked})`
      : "(Not configured)";

    renderCrawlJobs(data.crawl_jobs || []);
  }

  function renderCrawlJobs(jobs) {
    const tbody = document.getElementById("crawl-jobs-body");
    if (!jobs.length) {
      tbody.innerHTML = '<tr><td colspan="7" class="muted">No crawl jobs run yet.</td></tr>';
      return;
    }
    tbody.innerHTML = jobs
      .map(
        (job) => `
      <tr>
        <td>#${escapeHtml(job.id)}</td>
        <td>${escapeHtml(job.seed_url)}</td>
        <td><strong>${escapeHtml(job.status)}</strong></td>
        <td>${escapeHtml(job.pages_crawled)}</td>
        <td>${escapeHtml(job.pages_indexed)}</td>
        <td>${escapeHtml(job.pages_blocked)}</td>
        <td class="muted">${escapeHtml(job.error_message || job.finished_at || job.started_at)}</td>
      </tr>
    `
      )
      .join("");

    const hasActive = jobs.some((j) => j.status === "queued" || j.status === "running");
    if (hasActive && !crawlPollTimer) {
      crawlPollTimer = setInterval(refreshCrawlJobs, 1500);
    } else if (!hasActive && crawlPollTimer) {
      clearInterval(crawlPollTimer);
      crawlPollTimer = null;
    }
  }

  async function refreshCrawlJobs() {
    try {
      const resp = await adminFetch("/api/admin/crawl");
      if (!resp.ok) return;
      const data = await resp.json();
      renderCrawlJobs(data.crawl_jobs || []);
      await loadPages();
    } catch (_err) {
      if (crawlPollTimer) {
        clearInterval(crawlPollTimer);
        crawlPollTimer = null;
      }
    }
  }

  async function loadPages() {
    const q = document.getElementById("pages-filter-input").value.trim();
    const resp = await adminFetch(`/api/admin/pages?q=${encodeURIComponent(q)}&limit=100`);
    if (!resp.ok) return;
    const data = await resp.json();
    document.getElementById("pages-total-label").textContent = data.total;
    const tbody = document.getElementById("pages-table-body");
    if (!data.pages.length) {
      tbody.innerHTML = '<tr><td colspan="5" class="muted">No matching pages found.</td></tr>';
      return;
    }
    tbody.innerHTML = data.pages
      .map(
        (p) => `
      <tr>
        <td><a href="${escapeHtml(p.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(p.title)}</a></td>
        <td>${escapeHtml(p.domain)}</td>
        <td>${escapeHtml(p.source_type)}</td>
        <td>${escapeHtml(p.word_count)}</td>
        <td><button type="button" class="btn btn-sm btn-danger delete-page-btn" data-id="${escapeHtml(p.id)}">Remove</button></td>
      </tr>
    `
      )
      .join("");
  }

  async function loadAll() {
    const resp = await adminFetch("/api/admin/overview");
    if (!resp.ok) throw new Error("Failed to load overview");
    const data = await resp.json();
    populateOverview(data);
    await loadPages();
  }

  loginForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    loginError.classList.add("hidden");
    adminPin = pinInput.value;
    try {
      await loadAll();
      sessionStorage.setItem(STORAGE_KEY, adminPin);
      loginCard.classList.add("hidden");
      dashboard.classList.remove("hidden");
      logoutBtn.classList.remove("hidden");
      pinInput.value = "";
    } catch (_err) {
      loginError.textContent = "Invalid administrator PIN.";
      loginError.classList.remove("hidden");
    }
  });

  logoutBtn.addEventListener("click", () => {
    sessionStorage.removeItem(STORAGE_KEY);
    adminPin = "";
    dashboard.classList.add("hidden");
    logoutBtn.classList.add("hidden");
    loginCard.classList.remove("hidden");
  });

  tabButtons.forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  document.getElementById("clear-cache-btn").addEventListener("click", async () => {
    const resp = await adminFetch("/api/admin/cache/clear", { method: "POST" });
    if (resp.ok) {
      const data = await resp.json();
      showToast(`Cleared ${data.cleared_entries} cached search entries.`, "");
      await loadAll();
    }
  });

  document.getElementById("policy-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      force_school_only: document.getElementById("force-school-only").checked,
      allowlist_only_mode: document.getElementById("allowlist-only-mode").checked,
      default_search_mode: document.getElementById("default-search-mode").value,
      allowed_domains: linesToList(document.getElementById("allowed-domains").value),
      blocked_domains: linesToList(document.getElementById("blocked-domains").value),
      custom_blocked_keywords: linesToList(document.getElementById("custom-keywords").value),
    };
    const resp = await adminFetch("/api/admin/policy", {
      method: "PUT",
      body: JSON.stringify(payload),
    });
    if (resp.ok) {
      showToast("SafeSearch and access policy saved.", "");
      await loadAll();
    } else {
      showToast("Failed to save policy.", "blocked");
    }
  });

  document.getElementById("provider-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      active_provider: document.getElementById("active-provider").value,
      cache_ttl_seconds: parseInt(document.getElementById("cache-ttl").value || "3600", 10),
      searxng_url: document.getElementById("searxng-url").value.trim(),
    };
    const braveVal = document.getElementById("brave-key").value.trim();
    const mojeekVal = document.getElementById("mojeek-key").value.trim();
    if (braveVal) payload.brave_api_key = braveVal;
    if (mojeekVal) payload.mojeek_api_key = mojeekVal;

    const resp = await adminFetch("/api/admin/policy", {
      method: "PUT",
      body: JSON.stringify(payload),
    });
    if (resp.ok) {
      document.getElementById("brave-key").value = "";
      document.getElementById("mojeek-key").value = "";
      showToast("External provider settings saved.", "");
      await loadAll();
    } else {
      showToast("Failed to save provider settings.", "blocked");
    }
  });

  document.getElementById("test-provider-btn").addEventListener("click", async () => {
    const box = document.getElementById("provider-test-result");
    const provider = document.getElementById("active-provider").value;
    box.className = "status-banner";
    box.textContent = "Testing connection…";
    box.classList.remove("hidden");

    const resp = await adminFetch("/api/admin/provider/test", {
      method: "POST",
      body: JSON.stringify({ provider }),
    });
    if (resp.ok) {
      const data = await resp.json();
      box.className = `status-banner ${data.status === "ok" ? "" : "warn"}`;
      box.textContent = `${data.provider_label}: ${data.message}`;
    } else {
      box.className = "status-banner blocked";
      box.textContent = "Provider test failed.";
    }
  });

  document.querySelectorAll(".crawl-preset").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.getElementById("crawl-seed-url").value = btn.dataset.url || "";
    });
  });

  document.getElementById("crawl-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      seed_url: document.getElementById("crawl-seed-url").value.trim(),
      max_pages: parseInt(document.getElementById("crawl-max-pages").value || "15", 10),
      max_depth: parseInt(document.getElementById("crawl-max-depth").value || "1", 10),
      same_domain_only: document.getElementById("crawl-same-domain").checked,
    };
    const resp = await adminFetch("/api/admin/crawl", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    const data = await resp.json();
    if (resp.ok) {
      showToast(`Crawl job #${data.job_id} queued for ${data.seed_url}.`, "");
      await refreshCrawlJobs();
    } else {
      showToast(data.detail || "Crawl rejected.", "blocked");
    }
  });

  document.getElementById("manual-page-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      url: document.getElementById("manual-url").value.trim(),
      title: document.getElementById("manual-title").value.trim(),
      category: document.getElementById("manual-category").value.trim() || "Curated",
      description: document.getElementById("manual-description").value.trim(),
      body: document.getElementById("manual-body").value.trim(),
    };
    const resp = await adminFetch("/api/admin/pages", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    const data = await resp.json();
    if (resp.ok) {
      e.target.reset();
      showToast("Curated page added to School Index.", "");
      await loadAll();
    } else {
      showToast(data.detail || "Could not add page.", "blocked");
    }
  });

  document.getElementById("pages-filter-input").addEventListener("input", () => {
    loadPages();
  });

  document.getElementById("pages-table-body").addEventListener("click", async (e) => {
    const btn = e.target.closest(".delete-page-btn");
    if (!btn) return;
    const pageId = btn.dataset.id;
    const resp = await adminFetch(`/api/admin/pages/${encodeURIComponent(pageId)}`, {
      method: "DELETE",
    });
    if (resp.ok) {
      showToast("Page removed from School Index.", "");
      await loadAll();
    }
  });

  (async function init() {
    if (!adminPin) return;
    try {
      await loadAll();
      loginCard.classList.add("hidden");
      dashboard.classList.remove("hidden");
      logoutBtn.classList.remove("hidden");
    } catch (_err) {
      // Fall back to PIN gate
    }
  })();
})();
