// The Christmas look's two pieces (xmas.css): the seven balls of the Reachy challenge on a string, and a little snow.
// Plain script, no build step. Fills every element with data-garland or data-snow. On the website (<html
// class="xmas-auto">) only in the season set below (SEASON, FORCE), or always with ?xmas=1 (never with ?xmas=0); the study's
// pages (<html class="xmas">) always. data-snow="local": snow only inside that element (it needs position: relative).
(function () {
  // ---- The one switch for the website ------------------------------------------------------------------------------
  // The website shows the Christmas look from SEASON.from to SEASON.to (month-day; the span may cross New Year) and
  // is its normal self the rest of the year, by itself. FORCE = "on" or "off" overrides the dates (null = by date).
  // Change one of these two lines and push to main: the website follows within a minute (pages.yml).
  const SEASON = { from: "12-01", to: "01-06" };
  const FORCE = null;
  // -------------------------------------------------------------------------------------------------------------------

  const BALLS = ["white", "red", "blue", "yellow", "purple", "green", "orange"];
  const NS = "http://www.w3.org/2000/svg";

  function inSeason(d) {
    if (FORCE === "on" || FORCE === "off") return FORCE === "on";
    const md = String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
    return SEASON.from <= SEASON.to ? md >= SEASON.from && md <= SEASON.to : md >= SEASON.from || md <= SEASON.to;
  }

  function el(name, attrs, parent) {
    const e = document.createElementNS(NS, name);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }

  // A string sagging between the two upper corners, the balls hanging from it on threads of different lengths.
  // width/height: the drawing's own units; the SVG scales to its box.
  function garland(box, opts) {
    opts = opts || {};
    const H = +(opts.height || 150), sag = +(opts.sag || 46), r = +(opts.radius || 17);
    // as wide as the box is, in the drawing's units, so the balls keep their shape on any screen
    const W = box.clientHeight > 0 ? Math.max(600, Math.round(H * box.clientWidth / box.clientHeight)) : 1000;
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "x-garland", "aria-hidden": "true", preserveAspectRatio: "xMidYMin meet" });
    const y = t => 8 + 4 * sag * t * (1 - t);   // the string's height at t = 0..1
    el("path", { d: `M0 8 Q ${W / 2} ${8 + 2 * sag} ${W} 8`, fill: "none", stroke: "var(--x-frost)", "stroke-width": 2, opacity: 0.55 }, svg);
    const drops = [34, 58, 26, 64, 30, 52, 38];
    BALLS.forEach((name, i) => {
      const t = (i + 1) / (BALLS.length + 1), x = t * W, top = y(t), drop = drops[i] * (H / 150);
      const g = el("g", { class: "x-ball", style: `transform-origin: ${x}px ${top}px` }, svg);
      el("line", { x1: x, y1: top, x2: x, y2: top + drop, stroke: "var(--x-frost)", "stroke-width": 1.5, opacity: 0.6 }, g);
      el("rect", { x: x - r * 0.32, y: top + drop, width: r * 0.64, height: r * 0.42, rx: 2, fill: "#c9a24a" }, g);
      el("circle", { cx: x, cy: top + drop + r * 0.42 + r - 1, r, fill: `var(--b-${name})` }, g);
      el("ellipse", { cx: x - r * 0.35, cy: top + drop + r * 0.42 + r * 0.55, rx: r * 0.26, ry: r * 0.16, fill: "#fff", opacity: 0.55,
                      transform: `rotate(-30 ${x - r * 0.35} ${top + drop + r * 0.42 + r * 0.55})` }, g);
    });
    box.appendChild(svg);
    return svg;
  }

  // Slow snow on a canvas behind everything; stops when the page is hidden. Not drawn with reduced motion.
  function snow(box, opts) {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const n = +((opts && opts.count) || 70);
    const c = document.createElement("canvas");
    c.className = "x-snow" + (opts && opts.snow === "local" ? " local" : "");
    box.prepend(c);
    const ctx = c.getContext("2d");
    let w = 0, h = 0;
    const flakes = [];
    function size() {
      const dpr = devicePixelRatio || 1;
      w = c.clientWidth; h = c.clientHeight;
      c.width = w * dpr; c.height = h * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
    size();
    addEventListener("resize", size);
    for (let i = 0; i < n; i++)
      flakes.push({ x: Math.random(), y: Math.random(), r: 0.8 + Math.random() * 2.2, v: 0.015 + Math.random() * 0.03, p: Math.random() * 6.28 });
    let last = performance.now();
    function frame(now) {
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      ctx.clearRect(0, 0, w, h);
      for (const f of flakes) {
        f.y += f.v * dt;
        f.p += dt * 0.8;
        if (f.y > 1.02) { f.y = -0.02; f.x = Math.random(); }
        ctx.globalAlpha = 0.18 + f.r * 0.08;
        ctx.beginPath();
        ctx.arc((f.x + 0.008 * Math.sin(f.p)) * w, f.y * h, f.r, 0, 6.283);
        ctx.fillStyle = "#fff";
        ctx.fill();
      }
      requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  }

  function start() {
    const root = document.documentElement;
    const q = new URLSearchParams(location.search).get("xmas");
    const on = root.classList.contains("xmas") || (root.classList.contains("xmas-auto") && q !== "0" && (q === "1" || inSeason(new Date())));
    if (!on) return;
    root.classList.add("xmas");
    document.querySelectorAll("[data-garland]").forEach(b => garland(b, b.dataset));
    document.querySelectorAll("[data-snow]").forEach(b => snow(b, b.dataset));
  }

  window.Xmas = { garland, snow, inSeason, BALLS };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
