// Commercial-as-a-multiple-of-Medicare dot chart. Plain SVG, no libraries. DATA is injected by build.py.
(function () {
  "use strict";
  const NS = "http://www.w3.org/2000/svg";
  const root = document.getElementById("dots");
  const legend = document.getElementById("legend");
  if (!root || typeof DATA !== "object") return;
  const groups = DATA.groups; // [{key, label, color}]
  const color = Object.fromEntries(groups.map((g) => [g.key, g.color]));
  const state = { sort: "median", show: "all" };
  const fmtX = (v) => (v >= 10 ? v.toFixed(0) : v < 1 ? v.toFixed(2) : v.toFixed(1)) + "×";
  const measure = (() => {
    const ctx = document.createElement("canvas").getContext("2d");
    return (t) => { ctx.font = "13px " + getComputedStyle(document.body).fontFamily; return ctx.measureText(t).width; };
  })();
  const fmt$ = (v) => "$" + Math.round(v).toLocaleString("en-US");

  legend.innerHTML = groups.map((g) => `<span><i class="sw" style="background:var(${g.color})"></i>${g.label}</span>`).join("") +
    `<span><i class="tickmark"></i>Hospital median</span>`;

  const tip = document.createElement("div");
  tip.className = "tip";
  tip.hidden = true;
  root.appendChild(tip);

  function el(name, attrs, parent) {
    const e = document.createElementNS(NS, name);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }

  function order() {
    const hs = DATA.hospitals.slice();
    const byName = (a, b) => a.name.localeCompare(b.name);
    if (state.sort === "name") hs.sort(byName);
    else if (state.sort === "system") hs.sort((a, b) => a.system.localeCompare(b.system) || a.median - b.median || byName(a, b));
    else hs.sort((a, b) => a.median - b.median || byName(a, b));
    return hs;
  }

  function showTip(evt, h, p) {
    tip.innerHTML = `<b>${h.name}</b><br>${p.name}<br>Insurers (median): <b>${fmt$(p.com)}</b><br>` +
      `Medicare at this hospital: <b>${fmt$(p.med)}</b><br>Multiple: <b>${fmtX(p.m)}</b>`;
    tip.hidden = false;
    const box = root.getBoundingClientRect();
    const t = evt.target.getBoundingClientRect();
    let x = t.left - box.left + 12, y = t.top - box.top - 8;
    const w = tip.offsetWidth;
    if (x + w > box.width) x = Math.max(0, t.left - box.left - w - 12);
    tip.style.left = x + "px";
    tip.style.top = y + "px";
  }

  function draw() {
    const W = root.clientWidth || 600;
    const narrow = W < 560;
    const hs = order();
    const longest = Math.max(...hs.map((h) => measure(h.name)));
    const labelW = narrow ? 0 : Math.min(Math.ceil(longest) + 4, Math.round(W * 0.45));
    const medW = 46;
    const rowH = narrow ? 42 : 26;
    const top = 26;
    const x0 = labelW + 8, x1 = W - medW - 6;
    const lo = Math.log(DATA.domain[0]), hi = Math.log(DATA.domain[1]);
    const x = (v) => x0 + ((Math.log(v) - lo) / (hi - lo)) * (x1 - x0);
    const H = top + hs.length * rowH + 8;
    root.querySelectorAll("svg").forEach((s) => s.remove());
    root.querySelector(".status")?.remove();
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img",
      "aria-label": "Commercial rate as a multiple of Medicare, one row per hospital; the table below the chart has the same numbers." });
    root.insertBefore(svg, tip);

    for (const t of DATA.ticks) {
      el("line", { x1: x(t), x2: x(t), y1: top - 6, y2: H - 4, class: t === 1 ? "one" : "gridline" }, svg);
      const tx = el("text", { x: x(t), y: top - 10, "text-anchor": "middle" }, svg);
      tx.textContent = t === 1 ? "Medicare" : t + "×";
    }
    const mh = el("text", { x: W - 2, y: top - 10, "text-anchor": "end" }, svg);
    mh.textContent = "median";

    hs.forEach((h, i) => {
      const yTop = top + i * rowH;
      const cy = narrow ? yTop + 29 : yTop + rowH / 2;
      el("line", { x1: narrow ? 0 : x0, x2: W, y1: yTop + rowH, y2: yTop + rowH, class: "rowline" }, svg);
      const lab = el("text", narrow ? { x: 0, y: yTop + 13, class: "lab" } : { x: labelW, y: cy + 4, "text-anchor": "end", class: "lab" }, svg);
      lab.textContent = h.name;
      const mt = el("text", { x: W - 2, y: cy + 4, "text-anchor": "end", class: "med" }, svg);
      mt.textContent = fmtX(h.median);
      for (const p of h.pairs) {
        if (state.show !== "all" && p.group !== state.show) continue;
        const c = el("circle", { cx: x(p.m), cy: cy, r: 5, fill: `var(${color[p.group]})`, "fill-opacity": 0.85, class: "hit" }, svg);
        c.addEventListener("mouseenter", (e) => showTip(e, h, p));
        c.addEventListener("click", (e) => showTip(e, h, p));
        c.addEventListener("mouseleave", () => { tip.hidden = true; });
      }
      el("line", { x1: x(h.median), x2: x(h.median), y1: cy - 8, y2: cy + 8, class: "medmark" }, svg);
    });
  }

  document.querySelectorAll("#multiples .seg").forEach((seg) => {
    seg.addEventListener("click", (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      seg.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      state[seg.dataset.group] = b.dataset.val;
      tip.hidden = true;
      draw();
    });
  });
  document.addEventListener("click", (e) => { if (!e.target.closest("#dots circle")) tip.hidden = true; });
  let rt;
  window.addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(draw, 120); });
  draw();
})();
