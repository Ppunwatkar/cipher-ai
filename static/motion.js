/* CIPHER motion layer. Loaded last on every page; attaches by event delegation, so page scripts are untouched.
   Every effect is optional: if this file fails to load, the app still works. */
(function () {
  "use strict";
  var reduce = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var spring = "cubic-bezier(.34,1.56,.64,1)";
  var realFetch = window.fetch ? window.fetch.bind(window) : null;   /* kept before the progress-line wrapper */
  function restart(el, cls) { el.classList.remove(cls); void el.offsetWidth; el.classList.add(cls); }
  function ready(fn) { if (document.readyState !== "loading") fn(); else document.addEventListener("DOMContentLoaded", fn); }

  /* Doherty threshold: show a progress line when a request takes longer than 300 ms */
  (function () {
    if (!window.fetch) return;
    var real = window.fetch.bind(window), pending = 0, bar;
    function setBar(on) {
      if (!bar) { bar = document.createElement("div"); bar.id = "mo-bar"; bar.setAttribute("aria-hidden", "true"); document.body.appendChild(bar); }
      bar.classList.toggle("on", on);
    }
    window.fetch = function () {
      var timer = setTimeout(function () { pending++; setBar(true); timer = null; }, 300);
      function done() { if (timer) clearTimeout(timer); else if (--pending <= 0) { pending = 0; setBar(false); } }
      var p = real.apply(null, arguments);
      p.then(done, done);
      return p;
    };
  })();

  ready(function () {
    var click = function (sel, fn) {
      document.addEventListener("click", function (e) { var t = e.target.closest(sel); if (t) fn(t, e); });
    };

    /* Content enters once when the page opens (added from JS so it never replays when views are toggled) */
    if (!reduce) {
      $$("body>div>main>*,#tool-sheet").forEach(function (el, i) {
        if (el.classList.contains("hidden") || getComputedStyle(el).display === "none") return;
        el.style.animationDelay = Math.min(i, 5) * 70 + "ms"; el.classList.add("mo-load");
        el.addEventListener("animationend", function () { el.classList.remove("mo-load"); el.style.animationDelay = ""; }, { once: true });
      });
    }

    /* Warm the next page when the pointer is over a link, so moving between sections feels instant */
    var warmed = {};
    function warm(e) {
      var a = e.target.closest && e.target.closest("a[href]"); if (!a || !realFetch) return;
      var u; try { u = new URL(a.href, location.href); } catch (x) { return; }
      if (u.origin !== location.origin || warmed[u.pathname] || u.pathname === location.pathname || /logout|static/.test(u.pathname)) return;
      warmed[u.pathname] = 1; realFetch(u.pathname, { credentials: "same-origin" }).catch(function () {});
    }
    document.addEventListener("pointerover", warm, { passive: true });
    document.addEventListener("touchstart", warm, { passive: true });

    /* 1. Pulse to confirm, only on saves and copies (frequent actions like Send stay quiet) */
    click("#s-save,#m-add,#t-copy,#t-send", function (b) { restart(b, "mo-pulse"); });

    /* 3. Icon swap with scale and blur */
    click("#theme-toggle-btn,#settings-theme-btn,#toggle-pw-btn", function (b) {
      $$(".material-symbols-outlined,svg", b).forEach(function (i) { restart(i, "mo-swap"); });
    });

    /* 10. Liquid pop on pin */
    click("[data-pin]", function (b) { restart(b, "mo-pop"); });

    /* 5. Reveal with masks (landing page headings and cards) */
    if (/^\/(landing)?$/.test(location.pathname) && document.getElementById("features") && "IntersectionObserver" in window && !reduce) {
      var targets = $$("main h1, main h2, #features > *, #how-it-works > *, #features article, #how-it-works article");
      var io = new IntersectionObserver(function (es) {
        es.forEach(function (en) { if (en.isIntersecting) { en.target.classList.add("mo-in"); io.unobserve(en.target); } });
      }, { threshold: 0, rootMargin: "0px 0px -8% 0px" });
      targets.forEach(function (el, i) { el.setAttribute("data-mo-reveal", ""); el.style.transitionDelay = (i % 4) * 70 + "ms"; io.observe(el); });
    }

    /* 2 + 8. Expand from the element that opened it, and stage the focus behind it */
    var origin = null;
    document.addEventListener("click", function (e) {
      var t = e.target.closest("#open-spotlight-btn,#open-case-sheet-btn,#scan-pill-btn");
      origin = t ? { r: t.getBoundingClientRect(), at: Date.now() } : null;
    }, true);
    var layers = $$("#spotlight-backdrop,#case-sheet-backdrop");
    function staged() { document.body.classList.toggle("mo-staged", layers.some(function (l) { return !l.classList.contains("hidden"); })); }
    layers.forEach(function (layer) {
      var was = layer.classList.contains("hidden");
      new MutationObserver(function () {
        var hidden = layer.classList.contains("hidden");
        if (was && !hidden && !reduce && layer.animate) {
          layer.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 220, easing: "ease-out" });
          var panel = layer.firstElementChild;
          if (panel) {
            var p = panel.getBoundingClientRect(), o = origin && Date.now() - origin.at < 600 ? origin.r : null;
            var from = o
              ? "translate(" + (o.left + o.width / 2 - (p.left + p.width / 2)) + "px," + (o.top + o.height / 2 - (p.top + p.height / 2)) + "px) scale(" + Math.max(.2, Math.min(.6, o.width / p.width)) + ")"
              : "translateY(12px) scale(.96)";
            panel.animate([{ transform: from, opacity: .2, filter: "blur(6px)" }, { transform: "none", opacity: 1, filter: "blur(0)" }], { duration: 460, easing: spring });
          }
        }
        was = hidden; staged();
      }).observe(layer, { attributes: true, attributeFilter: ["class"] });
    });

    /* 4. Tap pill glide between tabs */
    var tab = $("#tab-signup,#tab-login");
    if (tab && tab.parentElement) {
      var list = tab.parentElement, pill = document.createElement("span"), tabs = $$("[role=tab]", list);
      pill.className = "mo-pill"; pill.setAttribute("aria-hidden", "true");
      list.classList.add("mo-glide"); list.insertBefore(pill, list.firstChild);
      var place = function (instant) {
        var cur = tabs.filter(function (t) { return t.getAttribute("aria-selected") === "true"; })[0]; if (!cur) return;
        if (instant) pill.style.transition = "none";
        pill.style.width = cur.offsetWidth + "px"; pill.style.height = cur.offsetHeight + "px";
        pill.style.top = cur.offsetTop + "px"; pill.style.left = "0"; pill.style.transform = "translateX(" + cur.offsetLeft + "px)";
        if (instant) { void pill.offsetWidth; pill.style.transition = ""; }
      };
      tabs.forEach(function (t) { new MutationObserver(function () { place(false); }).observe(t, { attributes: true, attributeFilter: ["aria-selected"] }); });
      window.addEventListener("resize", function () { place(true); }); place(true);
      setTimeout(function () { place(true); }, 300);
    }

    /* 2 (Reel B). Hold to confirm for destructive actions. Keyboard users keep the normal confirm dialog. */
    var HOLD = "#s-clear,#m-clear,[data-del]", HOLD_MS = 900, hold = null;
    function hint(b, text) {
      var h = document.createElement("span"); h.className = "mo-hint"; h.textContent = text;
      var host = b.parentElement || b; if (getComputedStyle(host).position === "static") host.style.position = "relative";
      host.appendChild(h); setTimeout(function () { h.remove(); }, 1400);
    }
    document.addEventListener("pointerdown", function (e) {
      var b = e.target.closest(HOLD); if (!b || e.button > 0) return;
      b.classList.add("mo-hold"); b.style.setProperty("--mo-hold", HOLD_MS + "ms"); b.classList.add("mo-holding");
      hold = { b: b, t0: Date.now(), timer: setTimeout(function () {
        var c = window.confirm; window.confirm = function () { return true; };
        b.__moOK = true; b.classList.remove("mo-holding");
        try { b.click(); } finally { window.confirm = c; hold = null; }
      }, HOLD_MS) };
    }, true);
    function release() {
      if (!hold) return; clearTimeout(hold.timer); hold.b.classList.remove("mo-holding");
      if (Date.now() - hold.t0 < HOLD_MS) hint(hold.b, "Hold to confirm"); hold = null;
    }
    ["pointerup", "pointercancel", "pointerleave"].forEach(function (n) { document.addEventListener(n, release, true); });
    document.addEventListener("contextmenu", function (e) { if (e.target.closest(".mo-hold")) e.preventDefault(); });
    document.addEventListener("click", function (e) {
      var b = e.target.closest(HOLD); if (!b || e.detail === 0) return;
      if (b.__moOK) { b.__moOK = false; return; }
      e.stopImmediatePropagation(); e.preventDefault();
    }, true);

    /* 3 (Reel B). Magnetic call-to-action buttons on the landing and login pages only */
    if (!reduce && /^\/(landing|login)?$/.test(location.pathname) && matchMedia("(pointer:fine)").matches) {
      var mags = $$("main a[class*='bg-os-light-accent'],main button[class*='bg-os-light-accent'],a[class*='bg-os-light-accent'],button[type=submit]");
      mags.forEach(function (el) {
        el.classList.add("mo-mag");
        document.addEventListener("pointermove", function (e) {
          var r = el.getBoundingClientRect(), dx = e.clientX - (r.left + r.width / 2), dy = e.clientY - (r.top + r.height / 2), d = Math.hypot(dx, dy), reach = 90 + r.width / 2;
          el.style.transform = d < reach ? "translate(" + (dx * .18).toFixed(1) + "px," + (dy * .22).toFixed(1) + "px)" : "";
        }, { passive: true });
      });
    }

    /* 6 (Reel B). Button to progress: show progress inside the button while it is busy */
    var BUSY = "#t-run,#analyze-btn,button[type=submit]";
    new MutationObserver(function (ms) {
      ms.forEach(function (m) { var b = m.target; if (b.matches && b.matches(BUSY)) b.classList.toggle("mo-busy", b.disabled); });
    }).observe(document.body, { subtree: true, attributes: true, attributeFilter: ["disabled"] });

    /* 5 (Reel B). Skeleton handoff for tool results */
    var watched = new WeakSet(), mine = false;
    document.addEventListener("click", function (e) {
      if (!e.target.closest("#t-run")) return;
      setTimeout(function () {
        var run = $("#t-run"), out = $("#t-out"); if (!run || !out || !run.disabled) return;
        if (!watched.has(out)) {
          watched.add(out);
          new MutationObserver(function () {
            if (mine) return;
            Array.prototype.forEach.call(out.children, function (c) { if (!c.classList.contains("mo-skel")) restart(c, "mo-handoff"); });
          }).observe(out, { childList: true });
        }
        mine = true; out.innerHTML = '<div class="mo-skel" aria-hidden="true"><i></i><i></i><i></i><i></i></div>';
        Promise.resolve().then(function () { mine = false; });
      }, 0);
    });

    /* 4 (Reel A). Rubber band past the edge of scrolling lists */
    if (!reduce) {
      var RB = "#chat-list,#case-files,#spot-list,#t-out,#file-list", rb = new WeakMap();
      document.addEventListener("wheel", function (e) {
        var el = e.target.closest(RB); if (!el || el.scrollHeight <= el.clientHeight + 1) return;
        var top = el.scrollTop <= 0 && e.deltaY < 0, bottom = el.scrollTop + el.clientHeight >= el.scrollHeight - 1 && e.deltaY > 0;
        if (!top && !bottom) return;
        var s = rb.get(el) || { y: 0, t: 0 }; s.y = Math.max(-26, Math.min(26, s.y - e.deltaY * .12 * (1 - Math.abs(s.y) / 30)));
        el.style.transition = "none"; el.style.transform = "translateY(" + s.y + "px)"; rb.set(el, s);
        clearTimeout(s.t); s.t = setTimeout(function () { el.style.transition = "transform .55s " + spring; el.style.transform = ""; s.y = 0; }, 110);
      }, { passive: true });
    }

    /* 9. Velocity tilt: range sliders get a value bubble that leans with drag speed */
    $$("input[type=range]").forEach(function (r) {
      var bub = document.createElement("div"), lastX = 0, lastT = 0, tilt = 0, raf = 0, down = false;
      bub.className = "mo-bubble"; bub.setAttribute("aria-hidden", "true"); document.body.appendChild(bub);
      function x() { var b = r.getBoundingClientRect(), f = (r.value - r.min) / ((r.max - r.min) || 1); return { x: b.left + 8 + f * (b.width - 16), y: b.top }; }
      function draw() {
        var p = x(); bub.textContent = r.value; bub.style.left = p.x + "px"; bub.style.top = (p.y - 30) + "px";
        bub.style.transform = "translate(-50%,0) rotate(" + tilt.toFixed(1) + "deg)";
        tilt *= .86; if (down || Math.abs(tilt) > .3) raf = requestAnimationFrame(draw); else { bub.style.transform = "translate(-50%,0)"; raf = 0; }
      }
      r.addEventListener("pointerdown", function () { down = true; bub.classList.add("on"); lastX = x().x; lastT = performance.now(); if (!raf) raf = requestAnimationFrame(draw); });
      r.addEventListener("input", function () {
        var p = x(), t = performance.now(), v = (p.x - lastX) / Math.max(1, t - lastT);
        tilt = Math.max(-28, Math.min(28, v * 40)); lastX = p.x; lastT = t; if (!raf) raf = requestAnimationFrame(draw);
      });
      ["pointerup", "pointercancel", "blur"].forEach(function (n) { r.addEventListener(n, function () { down = false; bub.classList.remove("on"); }); });
    });
  });
})();
