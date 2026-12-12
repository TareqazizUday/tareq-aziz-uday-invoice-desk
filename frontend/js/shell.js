/** Shared shell: nav active state, mobile menu, API status, footer year. */

(function initShell() {
  const path = window.location.pathname.replace(/\/$/, "") || "/";

  document.querySelectorAll("[data-nav]").forEach((link) => {
    const target = link.getAttribute("data-nav");
    const onQueue = target === "/app" && (path === "/app" || path.startsWith("/app/"));
    if (target === path || onQueue || (target === "/" && path === "")) {
      link.classList.add("active");
    }
  });

  const toggle = document.getElementById("navToggle");
  const links = document.getElementById("navLinks");

  function setMenuOpen(open) {
    if (!toggle || !links) return;
    links.classList.toggle("open", open);
    toggle.setAttribute("aria-expanded", open ? "true" : "false");
    toggle.setAttribute("aria-label", open ? "Close menu" : "Open menu");
  }

  if (toggle && links) {
    toggle.addEventListener("click", (event) => {
      event.stopPropagation();
      setMenuOpen(!links.classList.contains("open"));
    });

    links.querySelectorAll("a").forEach((anchor) => {
      anchor.addEventListener("click", () => setMenuOpen(false));
    });

    document.addEventListener("click", (event) => {
      if (!links.classList.contains("open")) return;
      const nav = document.querySelector(".site-nav");
      if (nav && !nav.contains(event.target)) {
        setMenuOpen(false);
      }
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") setMenuOpen(false);
    });

    window.addEventListener("resize", () => {
      if (window.innerWidth > 860) setMenuOpen(false);
    });
  }

  const yearEl = document.getElementById("footerYear");
  if (yearEl) {
    yearEl.textContent = String(new Date().getFullYear());
  }

  function setNavStatus(online, checking) {
    const statusNodes = document.querySelectorAll("[data-nav-status]");
    statusNodes.forEach((statusEl) => {
      statusEl.classList.toggle("online", !!online && !checking);
      statusEl.classList.toggle("offline", !online && !checking);
      statusEl.setAttribute(
        "title",
        checking
          ? "Checking accounting system connection"
          : online
            ? "Accounting system is reachable — invoices can be registered"
            : "Accounting system is offline — registration is unavailable"
      );
      statusEl.setAttribute(
        "aria-label",
        checking
          ? "Checking accounting system"
          : online
            ? "Accounting system online"
            : "Accounting system offline"
      );

      let label = statusEl.querySelector(".label");
      if (!label) {
        label = document.createElement("span");
        label.className = "label";
        statusEl.appendChild(label);
      }
      label.innerHTML = checking
        ? `<span class="label-full">Checking connection…</span><span class="label-short">Checking…</span>`
        : online
          ? `<span class="label-full">Accounting online</span><span class="label-short">API online</span>`
          : `<span class="label-full">Accounting offline</span><span class="label-short">API offline</span>`;
    });
  }

  const statusNodes = document.querySelectorAll("[data-nav-status]");
  if (statusNodes.length && typeof apiGetStatus === "function") {
    setNavStatus(false, true);
    apiGetStatus()
      .then((st) => setNavStatus(!!st.accounting_api_ok, false))
      .catch(() => setNavStatus(false, false));
  }
})();
