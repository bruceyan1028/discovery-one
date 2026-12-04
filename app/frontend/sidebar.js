/* Discovery sidebar — behaviour for the generated site's left rail.
 *
 * The rail is rendered by app/site.py into every page, so it is there with JS off;
 * this module only adds what needs a script:
 *   - collapse to an 88 px icon rail (remembered in localStorage);
 *   - a tighter rail below 1180 px, where the content only gets ~1000 px;
 *   - a tooltip for whatever sits on the collapsed rail (hover, or focus);
 *   - a drawer on phones and portrait tablets, toggled from the header;
 *   - N / S / Esc shortcuts. No network, no storage besides one key.
 *
 * Markup contract: <aside data-sidebar>, with [data-collapse] and [data-nav-toggle]
 * buttons, a [data-scrim], and rows carrying [data-tip] (and optionally
 * [data-tip-note]). The CSS does the rest: sidebar.css keys everything off
 * .is-collapsed / .is-narrow / .is-open on the root.
 */
(function () {
  "use strict";

  var KEY = "discovery-lite:sidebar";
  var WIDE = 1180; // below this the rail narrows to 64 px
  var DRAWER = 900; // at or below this the sidebar becomes a drawer
  var GAP = 12; // px between the rail's edge and its tooltip
  var TIP_WAIT = 140; // ms before a tooltip appears, so a cursor passing through stays quiet

  var root = document.querySelector("[data-sidebar]");
  if (!root) return;
  // the top bar's own links are what highlight the current page when the rail is away
  var tabs = document.querySelector(".site-bar .top");
  var mqNarrow = window.matchMedia("(max-width: " + WIDE + "px)");
  var mqDrawer = window.matchMedia("(max-width: " + DRAWER + "px)");

  function readPref() {
    try {
      return localStorage.getItem(KEY) === "collapsed";
    } catch (err) {
      return false; // private mode: start open
    }
  }

  var collapsed = readPref();
  var narrow = mqNarrow.matches;
  var drawer = mqDrawer.matches;

  function savePref() {
    try {
      localStorage.setItem(KEY, collapsed ? "collapsed" : "open");
    } catch (err) {
      /* the choice just doesn't survive a reload */
    }
  }

  function syncToggles() {
    var open = root.classList.contains("is-open");
    if (tabs) tabs.hidden = !drawer;
    root.querySelectorAll("[data-collapse]").forEach(function (btn) {
      var label = collapsed ? "展开侧栏" : "收起侧栏";
      btn.setAttribute("aria-label", label);
      btn.title = label + "（N）";
      btn.setAttribute("aria-expanded", String(drawer ? open : !collapsed));
    });
    document.querySelectorAll("[data-nav-toggle]").forEach(function (btn) {
      btn.setAttribute("aria-expanded", String(open));
      btn.setAttribute("aria-label", open ? "关闭侧栏" : "打开侧栏");
    });
    document.querySelectorAll("[data-scrim]").forEach(function (el) {
      el.hidden = !open;
    });
  }

  /** put the classes on the root from the three states; CSS draws every layout. The
   *  drawer on a phone opens as the full panel; its own collapse key still works. */
  function apply() {
    var open = root.classList.contains("is-open");
    root.classList.toggle("is-collapsed", collapsed && (!drawer || open));
    root.classList.toggle("is-narrow", narrow);
    root.classList.toggle("is-open", open);
    document.documentElement.classList.toggle("nav-open", drawer ? open : !collapsed);
    syncToggles();
  }

  function setCollapsed(next) {
    collapsed = next;
    savePref();
    apply();
  }

  function drawerOpen() {
    root.classList.add("is-open");
    apply();
    var first = root.querySelector(".sb-nav [href]");
    if (first) first.focus();
  }

  function drawerClose(refocus) {
    root.classList.remove("is-open");
    apply();
    var btn = document.querySelector("[data-nav-toggle]");
    if (refocus && btn) btn.focus();
  }

  // ---- tooltips: only the compact rail needs them; the open view says its names ----

  var tipEl = null;
  var tipAt = null;
  var tipTimer = 0;

  function buildTip() {
    tipEl = document.createElement("div");
    tipEl.className = "sb-tip";
    tipEl.setAttribute("role", "tooltip");
    tipEl.hidden = true;
    tipEl.appendChild(document.createElement("span"));
    var note = document.createElement("span");
    note.className = "sb-tip-note";
    tipEl.appendChild(note);
    document.body.appendChild(tipEl);
    return tipEl;
  }

  function showTip(el) {
    if (!tipEl) buildTip();
    var name = el.getAttribute("data-tip") || "";
    var noteEl = el.querySelector("[data-tip-note]");
    var note = noteEl ? noteEl.textContent : "";
    tipEl.firstChild.textContent = name;
    tipEl.lastChild.textContent = note;
    tipEl.lastChild.hidden = !note;

    var box = root.getBoundingClientRect();
    var row = el.getBoundingClientRect();
    var left = drawer; // in the drawer the bubble goes to the page side
    tipEl.classList.toggle("is-left", left);
    tipEl.style.left = left ? "" : Math.round(box.right + GAP) + "px";
    tipEl.style.right = left ? Math.round(window.innerWidth - box.left + GAP) + "px" : "";
    tipEl.style.top = Math.max(8, Math.min(Math.round(row.top + row.height / 2 - 16), window.innerHeight - 40)) + "px";
    tipEl.hidden = false;
    // the notch points at the middle of the row it explains
    var placed = tipEl.getBoundingClientRect();
    var x = (left ? row.left : row.right) - placed.left;
    tipEl.style.setProperty("--tip-x", Math.round(x) + "px");
  }

  function hideTip() {
    clearTimeout(tipTimer);
    tipAt = null;
    if (tipEl) tipEl.hidden = true;
  }

  function targetFor(node) {
    var el = node && node.closest ? node.closest("[data-tip]") : null;
    if (!el) return null;
    if (!root.classList.contains("is-collapsed")) return null;
    return el;
  }

  root.addEventListener("pointerover", function (e) {
    var el = targetFor(e.target);
    if (!el) return;
    if (el === tipAt) return;
    clearTimeout(tipTimer);
    tipTimer = setTimeout(function () {
      tipAt = el;
      showTip(el);
    }, TIP_WAIT);
  });
  root.addEventListener("pointerleave", hideTip);
  addEventListener("pointerdown", function (e) {
    if (!root.contains(e.target)) hideTip();
  }, { passive: true });
  root.addEventListener("focusin", function (e) {
    var el = targetFor(e.target);
    if (el) {
      clearTimeout(tipTimer);
      tipAt = el;
      showTip(el);
    }
  });
  root.addEventListener("focusout", hideTip);
  addEventListener("scroll", function () {
    if (tipAt) showTip(tipAt);
  }, { passive: true });

  // ---- clicks and keys ---------------------------------------------------

  // the rail marks the page the server rendered; following a link marks it at once
  root.addEventListener("click", function (e) {
    var link = e.target.closest && e.target.closest("[data-go]");
    if (!link || !link.getAttribute("href")) return;
    root.querySelectorAll("[data-go][data-row]").forEach(function (el) {
      var on = el === link || el.contains(link);
      el.classList.toggle("is-active", on);
      if (on) el.setAttribute("aria-current", "page");
      else el.removeAttribute("aria-current");
      var row = el.closest("[data-row]");
      if (row) {
        var index = [...row.parentElement.querySelectorAll("[data-row]")].indexOf(row);
        var nav = row.closest(".sb-nav");
        if (nav && index >= 0) nav.style.setProperty("--sb-active", String(index));
      }
    });
  }, { capture: true });

  root.addEventListener("click", function (e) {
    if (e.target.closest("[data-collapse]")) {
      if (drawer && !narrow) drawerClose(false);
      setCollapsed(!collapsed);
      return;
    }
    if (e.target.closest("[data-scrim]")) {
      drawerClose(true);
      return;
    }
    // an empty lane and the call to action have no page to go to: they say so instead
    var empty = e.target.closest("[data-empty], .sb-newroll");
    if (empty) {
      e.preventDefault();
      flash(empty);
    }
  });

  document.addEventListener("click", function (e) {
    if (e.target.closest("[data-nav-toggle]")) {
      if (root.classList.contains("is-open")) drawerClose(true);
      else drawerOpen();
    }
  });

  function flash(el) {
    el.classList.remove("is-nudged");
    void el.offsetWidth; // restart the animation
    el.classList.add("is-nudged");
    setTimeout(function () {
      el.classList.remove("is-nudged");
    }, 420);
  }

  addEventListener("keydown", function (e) {
    var t = e.target;
    if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    var open = root.classList.contains("is-open");
    if (e.key === "Escape" && open) {
      drawerClose(true);
      hideTip();
    } else if (e.key === "n" || e.key === "N") {
      if (drawer && !narrow && open) drawerClose(false);
      setCollapsed(!collapsed);
    } else if ((e.key === "s" || e.key === "S") && drawer) {
      if (open) drawerClose(true);
      else drawerOpen();
    } else {
      return;
    }
    e.preventDefault();
  });

  // ---- load and resize ---------------------------------------------------

  function relayout() {
    narrow = mqNarrow.matches;
    drawer = mqDrawer.matches;
    if (!drawer) root.classList.remove("is-open");
    hideTip();
    apply();
  }

  addEventListener("resize", relayout, { passive: true });

  apply();
  // open the page in the rail it was left in, without a 0.34 s collapse on arrival
  if (collapsed) {
    root.classList.add("sb-static");
    requestAnimationFrame(function () {
      root.classList.remove("sb-static");
    });
  }
})();
