/* ShowMe dashboard behaviour. Everything here is progressive enhancement:
   every action is a plain form or link that works without JavaScript. */

function legacyCopy(text) {
  const input = document.createElement("textarea");
  input.value = text;
  input.setAttribute("readonly", "");
  input.style.position = "fixed";
  input.style.opacity = "0";
  document.body.appendChild(input);
  input.select();
  const copied = document.execCommand("copy");
  input.remove();
  if (!copied) throw new Error("Copy failed");
}

/* ---------- Toasts ---------- */

const toastHost = () => {
  let host = document.querySelector("[data-toasts]");
  if (!host) {
    host = document.createElement("div");
    host.className = "toasts";
    host.dataset.toasts = "";
    host.setAttribute("aria-live", "polite");
    document.body.appendChild(host);
  }
  return host;
};

const dismissToast = (toast, delay = 3200) => {
  window.setTimeout(() => {
    toast.classList.add("is-leaving");
    toast.addEventListener("animationend", () => toast.remove(), { once: true });
    window.setTimeout(() => toast.remove(), 600);
  }, delay);
};

const showToast = (message, { error = false } = {}) => {
  const toast = document.createElement("div");
  toast.className = `toast${error ? " is-error" : ""}`;
  toast.setAttribute("role", "status");
  const span = document.createElement("span");
  span.textContent = message;
  toast.append(span);
  toastHost().append(toast);
  dismissToast(toast);
};

document.querySelectorAll(".toast").forEach((toast) => dismissToast(toast));

/* ---------- Appearance ----------
   The choice lives in a cookie so the server renders the right theme on the
   first paint; this applies it instantly without a reload. */

const THEME_COOKIE = "showme_theme";

const applyTheme = (choice) => {
  const root = document.documentElement;
  if (choice === "light" || choice === "dark") {
    root.dataset.theme = choice;
  } else {
    delete root.dataset.theme;
  }
  document.querySelectorAll('meta[name="color-scheme"]').forEach((meta) => {
    meta.content = choice === "light" || choice === "dark" ? choice : "light dark";
  });
  const secure = window.location.protocol === "https:" ? "; secure" : "";
  document.cookie = choice === "light" || choice === "dark"
    ? `${THEME_COOKIE}=${choice}; path=/; max-age=31536000; samesite=lax${secure}`
    : `${THEME_COOKIE}=; path=/; max-age=0; samesite=lax${secure}`;
  document.querySelectorAll("[data-theme-choice]").forEach((option) => {
    option.setAttribute("aria-checked", option.dataset.themeChoice === choice ? "true" : "false");
  });
};

document.addEventListener("click", (event) => {
  const option = event.target.closest("[data-theme-choice]");
  if (!option) return;
  event.preventDefault();
  applyTheme(option.dataset.themeChoice);
  option.closest("details.menu")?.removeAttribute("open");
});

/* ---------- Copy ---------- */

document.addEventListener("click", async (event) => {
  const button = event.target.closest("[data-copy-target]");
  if (!button) return;
  const target = document.getElementById(button.dataset.copyTarget);
  if (!target) return;
  const text = target.textContent.trim();
  const name = button.dataset.copyName || "Value";
  const label = button.querySelector(".copy-label");
  const feedback = button.parentElement.querySelector(".copy-feedback");
  if (button.dataset.copyBusy) return;
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
    } else {
      legacyCopy(text);
    }
    button.dataset.copyBusy = "1";
    button.classList.add("is-copied");
    if (label) {
      button.dataset.copyLabel = label.textContent;
      label.textContent = "Copied";
    }
    if (feedback) feedback.textContent = `${name} copied to clipboard.`;
    if (name === "Link") showToast("Link copied");
    window.setTimeout(() => {
      button.classList.remove("is-copied");
      if (label && button.dataset.copyLabel) label.textContent = button.dataset.copyLabel;
      if (feedback) feedback.textContent = "";
      delete button.dataset.copyBusy;
    }, 1600);
  } catch (_error) {
    if (feedback) feedback.textContent = "Could not copy automatically. Select the value and copy it manually.";
    showToast("Couldn’t copy automatically", { error: true });
  }
});

/* ---------- Menus ----------
   One open at a time, dismissed by click-away or Escape. An open popover
   overlaps the rows beneath it — including destructive actions — so the
   dismissing click is swallowed instead of falling through. */

const closeMenus = (except) => {
  document.querySelectorAll("details.menu[open], details.side-new[open]").forEach((menu) => {
    if (menu !== except) menu.removeAttribute("open");
  });
};

document.addEventListener("pointerdown", (event) => {
  const open = document.querySelector("details.menu[open], details.side-new[open]");
  if (!open || open.contains(event.target)) return;
  open.removeAttribute("open");

  const swallow = (dismissed) => {
    dismissed.stopPropagation();
    dismissed.preventDefault();
  };
  document.addEventListener("click", swallow, { capture: true, once: true });
  window.setTimeout(() => document.removeEventListener("click", swallow, true), 400);
}, true);

document.addEventListener("toggle", (event) => {
  const menu = event.target;
  if (!menu.matches || !menu.matches("details.menu[open], details.side-new[open]")) return;
  closeMenus(menu);
  if (menu.matches(".side-new")) {
    menu.querySelector("input")?.focus();
    return;
  }
  // Open upwards when there is no room below.
  menu.classList.remove("is-up");
  const popover = menu.querySelector(".menu-popover");
  if (!popover) return;
  const rect = popover.getBoundingClientRect();
  const summary = menu.querySelector("summary").getBoundingClientRect();
  if (rect.bottom > window.innerHeight - 8 && summary.top - rect.height - 12 > 0) {
    menu.classList.add("is-up");
  }
}, true);

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    const open = document.querySelector("details.menu[open], details.side-new[open]");
    if (!open) return;
    open.removeAttribute("open");
    open.querySelector("summary")?.focus();
    return;
  }
  const search = document.querySelector("[data-page-search]");
  const typing = event.target.closest("input, textarea, select, [contenteditable]");
  if (search && !typing && !event.metaKey && !event.ctrlKey && !event.altKey && event.key === "/") {
    event.preventDefault();
    search.focus();
  }
});

/* ---------- Confirmations ---------- */

document.addEventListener("submit", (event) => {
  const form = event.target;
  if (form.dataset.confirm && !window.confirm(form.dataset.confirm)) {
    event.preventDefault();
    event.stopImmediatePropagation();
  }
}, true);

/* ---------- Library ----------
   The server remains the source of truth and renders the whole library;
   this script filters it client-side, refreshes it in place, and submits
   row actions without a full page load. */

const liveRegion = document.getElementById("dashboard-live-region");
if (liveRegion) {
  let refreshInFlight = false;
  const VIEWS = new Set(["all", "pinned", "live", "private", "archived", "ungrouped"]);
  let currentView = (window.location.hash || "").replace(/^#/, "") || "all";

  const viewExists = (view) => VIEWS.has(view) || Boolean(liveRegion.querySelector(`.side-item[data-view="${CSS.escape(view)}"]`));

  const rowMatchesView = (row, view) => {
    const state = row.dataset.state.split(" ");
    if (view === "all") return true;
    if (view === "ungrouped") return row.dataset.group === "ungrouped";
    if (view.startsWith("group-")) return row.dataset.group === view;
    return state.includes(view);
  };

  const emptyMessage = (view, query) => {
    if (query) return `No pages match “${query}”.`;
    if (view === "pinned") return "Nothing pinned yet. Use the pin button on a page to keep it at the top.";
    if (view === "archived") return "Nothing archived. Archiving takes a page offline but keeps its files.";
    if (view === "private") return "No private pages.";
    if (view === "live") return "No live pages right now.";
    if (view.startsWith("group-")) return "This group is empty. Use a page’s ••• menu → Move to group.";
    return "No pages here.";
  };

  const applyPageFilters = () => {
    if (!viewExists(currentView)) currentView = "all";
    const rawQuery = (liveRegion.querySelector("[data-page-search]")?.value || "").trim();
    const query = rawQuery.toLowerCase();
    const machine = liveRegion.querySelector("[data-machine-filter]")?.value || "";
    let visible = 0;

    liveRegion.querySelectorAll(".list").forEach((list) => {
      const shown = [];
      list.querySelectorAll(":scope > .row").forEach((row) => {
        const match = rowMatchesView(row, currentView)
          && (!query || row.dataset.search.includes(query))
          && (!machine || row.dataset.machine === machine);
        row.hidden = !match;
        row.classList.remove("is-first", "is-last");
        if (match) shown.push(row);
      });
      if (shown.length) {
        shown[0].classList.add("is-first");
        shown[shown.length - 1].classList.add("is-last");
      }
      const section = list.closest(".list-section");
      if (section) section.hidden = shown.length === 0;
      visible += shown.length;
    });

    const pinnedSection = liveRegion.querySelector('[data-section="pinned"]');
    const restLabel = liveRegion.querySelector("[data-rest-label]");
    if (restLabel) restLabel.hidden = !pinnedSection || pinnedSection.hidden || currentView === "pinned";

    liveRegion.querySelectorAll(".side-item[data-view]").forEach((item) => {
      item.setAttribute("aria-pressed", item.dataset.view === currentView ? "true" : "false");
    });
    const active = liveRegion.querySelector(`.side-item[data-view="${CSS.escape(currentView)}"]`);
    const heading = liveRegion.querySelector("[data-view-heading]");
    if (heading && active) heading.textContent = active.dataset.viewTitle;
    document.title = `${active ? active.dataset.viewTitle : "Pages"} · ShowMe`;

    const count = liveRegion.querySelector("[data-view-count]");
    if (count) {
      const noun = visible === 1 ? "page" : "pages";
      count.textContent = query || machine ? `${visible} matching ${noun}` : `${visible} ${noun}`;
    }
    liveRegion.querySelectorAll("[data-group-tools]").forEach((tools) => {
      tools.hidden = tools.dataset.groupTools !== currentView;
    });
    liveRegion.querySelectorAll("[data-view-note]").forEach((note) => {
      note.hidden = note.dataset.viewNote !== currentView;
    });
    const empty = liveRegion.querySelector(".filter-empty");
    if (empty) {
      empty.classList.toggle("is-visible", visible === 0);
      const text = empty.querySelector("[data-empty-text]");
      if (text) text.textContent = emptyMessage(currentView, rawQuery);
    }
  };

  const setView = (view) => {
    currentView = viewExists(view) ? view : "all";
    const url = currentView === "all" ? window.location.pathname + window.location.search : `#${currentView}`;
    window.history.replaceState(null, "", url);
    applyPageFilters();
  };

  liveRegion.addEventListener("click", (event) => {
    const item = event.target.closest(".side-item[data-view]");
    if (!item) return;
    setView(item.dataset.view);
    if (window.matchMedia("(max-width: 860px)").matches) {
      item.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "center" });
    }
  });
  liveRegion.addEventListener("input", (event) => {
    if (event.target.matches("[data-page-search]")) applyPageFilters();
  });
  liveRegion.addEventListener("change", (event) => {
    if (event.target.matches("[data-machine-filter]")) applyPageFilters();
  });
  window.addEventListener("hashchange", () => setView((window.location.hash || "").replace(/^#/, "") || "all"));

  const setLiveStatus = (online) => {
    const status = document.querySelector("[data-live-status]");
    if (!status) return;
    status.classList.toggle("is-offline", !online);
    const label = status.querySelector("span");
    if (label) label.textContent = online ? "Up to date" : "Reconnecting…";
  };

  const assetsChanged = (incomingDocument) => {
    const pairs = [
      ['[data-showme-asset="style"]', "href"],
      ['[data-showme-asset="script"]', "src"],
    ];
    return pairs.some(([selector, attribute]) => {
      const current = document.querySelector(selector);
      const incoming = incomingDocument.querySelector(selector);
      return current && incoming && current.getAttribute(attribute) !== incoming.getAttribute(attribute);
    });
  };

  /* Swap in a freshly rendered library, keeping the viewer's place. */
  const applyIncoming = (incomingDocument, { force = false } = {}) => {
    const incoming = incomingDocument.getElementById("dashboard-live-region");
    if (!incoming) return false;
    if (!force && incoming.dataset.dashboardVersion === liveRegion.dataset.dashboardVersion) return true;

    const searchInput = liveRegion.querySelector("[data-page-search]");
    const searchValue = searchInput?.value || "";
    const searchFocused = document.activeElement === searchInput;
    const machineValue = liveRegion.querySelector("[data-machine-filter]")?.value || "";

    // One-time secrets already on screen survive the swap.
    liveRegion.querySelectorAll(".row[data-page-id]").forEach((row) => {
      const secret = row.querySelector(":scope > .secret");
      if (!secret) return;
      const destination = Array.from(incoming.querySelectorAll(".row[data-page-id]"))
        .find((candidate) => candidate.dataset.pageId === row.dataset.pageId);
      if (!destination || destination.querySelector(":scope > .secret")) return;
      destination.append(secret.cloneNode(true));
    });

    const incomingSearch = incoming.querySelector("[data-page-search]");
    if (incomingSearch) incomingSearch.value = searchValue;
    const incomingMachine = incoming.querySelector("[data-machine-filter]");
    if (incomingMachine && Array.from(incomingMachine.options).some((option) => option.value === machineValue)) {
      incomingMachine.value = machineValue;
    }
    const scrollY = window.scrollY;
    liveRegion.replaceChildren(...incoming.childNodes);
    liveRegion.dataset.dashboardVersion = incoming.dataset.dashboardVersion;
    applyPageFilters();
    window.scrollTo({ top: scrollY });
    if (searchFocused) {
      const fresh = liveRegion.querySelector("[data-page-search]");
      fresh?.focus();
      fresh?.setSelectionRange(fresh.value.length, fresh.value.length);
    }
    return true;
  };

  // Don't swap the DOM out from under someone mid-interaction.
  const busy = () => {
    if (liveRegion.querySelector("details[open]")) return true;
    const focused = document.activeElement;
    return Boolean(focused && liveRegion.contains(focused) && focused.matches("input:not([data-page-search]), select, textarea"));
  };

  const refreshDashboard = async ({ force = false } = {}) => {
    if (refreshInFlight || (!force && busy())) return;
    refreshInFlight = true;
    try {
      const response = await fetch(liveRegion.dataset.liveUrl, {
        credentials: "same-origin",
        cache: "no-store",
        headers: { "X-ShowMe-Live": "1" },
      });
      if (!response.ok || response.redirected) throw new Error("Dashboard refresh failed");
      const incomingDocument = new DOMParser().parseFromString(await response.text(), "text/html");
      if (assetsChanged(incomingDocument)) {
        window.location.reload();
        return;
      }
      if (!applyIncoming(incomingDocument)) throw new Error("Dashboard fragment missing");
      setLiveStatus(true);
    } catch (_error) {
      setLiveStatus(false);
    } finally {
      refreshInFlight = false;
    }
  };

  /* Row and group actions post in the background and swap in the result. */
  liveRegion.addEventListener("submit", async (event) => {
    const form = event.target.closest("form[data-inline]");
    if (!form || event.defaultPrevented) return;
    event.preventDefault();
    if (form.dataset.pending) return;
    form.dataset.pending = "1";
    const submitter = event.submitter;
    if (submitter) submitter.disabled = true;
    closeMenus();
    try {
      const response = await fetch(form.action, {
        method: "POST",
        body: new FormData(form),
        credentials: "same-origin",
        headers: { "X-ShowMe-Live": "1" },
      });
      const finalPath = new URL(response.url).pathname;
      if (finalPath.endsWith("/admin/login")) {
        window.location.reload();
        return;
      }
      const incomingDocument = new DOMParser().parseFromString(await response.text(), "text/html");
      if (!response.ok || !applyIncoming(incomingDocument, { force: true })) {
        throw new Error(`Action failed (${response.status})`);
      }
      incomingDocument.querySelectorAll("[data-toasts] .toast span").forEach((span) => showToast(span.textContent));
      setLiveStatus(true);
    } catch (_error) {
      showToast("Something went wrong. Please try again.", { error: true });
      if (submitter) submitter.disabled = false;
    } finally {
      delete form.dataset.pending;
    }
  });

  applyPageFilters();
  refreshDashboard();
  window.setInterval(refreshDashboard, 2500);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) refreshDashboard();
  });
}
