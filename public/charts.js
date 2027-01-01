// Charts for /hospital-prices/; reads its own JSON (built by build.py).
// Every number shown here comes from data/prices.json; all text goes in with textContent, never as HTML.
(function () {
  'use strict';
  const HP = { proc: 'Head CT', dotSort: 'system', heatSort: 'system', measure: 'commercial' };
  let D = null;
  const $ = (id) => document.getElementById(id);
  const mk = (tag, cls) => { const n = document.createElement(tag); if (cls) n.className = cls; return n; };
  const money = (v) => (v >= 100 ? '$' + d3.format(',.0f')(v) : '$' + d3.format(',.2f')(v));
  const moneyShort = (v) => (v >= 1000 ? '$' + d3.format('~s')(v).replace('k', 'K') : '$' + d3.format('~')(v));
  const xLabel = (x) => (x >= 10 ? d3.format(',.0f')(x) : String(x)) + '×';
  const slot = (sys) => (D.slotOf[sys] || 1);
  const color = (sys) => 'var(--sys-' + slot(sys) + ')';
  const heat = (x) => {
    if (!(x > 0)) return null;
    const v = Math.max(-2, Math.min(2, Math.log2(x)));
    return 'color-mix(in oklab, ' + (v < 0 ? 'var(--heat-lo)' : 'var(--heat-hi)') + ' ' + Math.round((Math.abs(v) / 2) * 72) + '%, var(--card))';
  };
  // Order hospitals: 'system' (legend order, then name), 'name', or 'value' (val(h) ascending, blanks last).
  const order = (list, mode, val) => list.slice().sort((a, b) => {
    if (mode === 'name') return a.label.localeCompare(b.label);
    if (mode === 'value') {
      const va = val(a), vb = val(b);
      if (va == null && vb == null) return a.label.localeCompare(b.label);
      if (va == null) return 1;
      if (vb == null) return -1;
      return va - vb || a.label.localeCompare(b.label);
    }
    return slot(a.system) - slot(b.system) || a.label.localeCompare(b.label);
  });
  const status = (el, text) => { const p = mk('p', 'status'); p.textContent = text; el.replaceChildren(p); };

  // A tooltip that lives inside a chart box; rows are [text, bold?].
  function tipIn(el) {
    const tip = mk('div', 'tip'); tip.hidden = true; el.append(tip);
    return {
      show(ev, lines) {
        tip.replaceChildren(...lines.map(([t, b]) => { const d = mk('div'); if (b) { const s = mk('b'); s.textContent = t; d.append(s); } else d.textContent = t; return d; }));
        tip.hidden = false;
        const box = el.getBoundingClientRect();
        const px = ev.clientX - box.left, py = ev.clientY - box.top;
        const tw = tip.offsetWidth;
        tip.style.left = Math.max(0, Math.min(px + 14, box.width - tw)) + 'px';
        tip.style.top = (py + 14) + 'px';
      },
      hide() { tip.hidden = true; },
    };
  }

  function setProc(p) {
    HP.proc = p;
    drawChips(); drawNote(); drawDots(); drawSpread(); drawHeat();
  }
  function gotoProc(p) {
    setProc(p);
    $('one-procedure').scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  // ---------------- Every hospital, every procedure ----------------
  function drawHeat() {
    const el = $('heat');
    const m = HP.measure, xf = m === 'cash' ? 'kx' : 'cx', vf = m === 'cash' ? 'k' : 'c', tf = m === 'cash' ? 'typical_k' : 'typical_c';
    const medf = m === 'cash' ? 'cash_median' : 'commercial_median';
    const procs = D.procNames;
    const mode = HP.heatSort;
    let sm = mode, val = null;
    if (mode === 'typical') { sm = 'value'; val = (h) => h[tf]; }
    else if (mode.startsWith('col:')) { sm = 'value'; const p = mode.slice(4); val = (h) => (D.cell.get(h.name + '\u0000' + p) || {})[xf] ?? null; }
    const list = order(D.hospitals, sm, val);
    const setSort = (v) => {
      HP.heatSort = v;
      document.querySelectorAll('.seg[data-group="heatSort"] button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.val === v)));
      drawHeat();
    };
    const valueCell = (v) => {
      const td = mk('td', 'cell');
      if (v > 0) { td.textContent = xLabel(v); td.style.background = heat(v); }
      return td;
    };
    const table = mk('table', 'heat');
    const cap = mk('caption'); cap.textContent = 'Each hospital’s price as a multiple of the typical hospital’s, by procedure';
    cap.style.cssText = 'position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)';
    table.append(cap);
    const head = mk('tr');
    const thH = mk('th', 'hname'); thH.scope = 'col'; thH.setAttribute('aria-label', 'Hospital'); head.append(thH);
    const thT = mk('th'); thT.scope = 'col'; const bT = mk('button'); bT.type = 'button';
    bT.textContent = 'Typical' + (mode === 'typical' ? ' ▲' : ''); bT.setAttribute('aria-label', 'Sort by typical price level');
    bT.onclick = () => setSort('typical'); thT.append(bT); head.append(thT);
    const thG = mk('th', 'gapcol'); thG.scope = 'col'; thG.setAttribute('aria-hidden', 'true'); head.append(thG);
    procs.forEach((p) => {
      const th = mk('th'); th.scope = 'col'; const b = mk('button'); b.type = 'button';
      b.textContent = p + (mode === 'col:' + p ? ' ▲' : '');
      b.setAttribute('aria-label', 'Sort hospitals by ' + p);
      if (p === HP.proc) b.setAttribute('aria-current', 'true');
      b.onclick = () => setSort('col:' + p);
      th.append(b); head.append(th);
    });
    const thead = mk('thead'); thead.append(head); table.append(thead);
    const tbody = mk('tbody');
    let prev = null;
    list.forEach((h) => {
      if (sm === 'system' && prev !== null && h.system !== prev) {
        const g = mk('tr', 'gap'); const td = mk('td'); td.colSpan = procs.length + 3; g.append(td); tbody.append(g);
      }
      prev = h.system;
      const tr = mk('tr');
      const th = mk('th', 'hname'); th.scope = 'row';
      const sw = mk('i', 'sw'); sw.style.background = color(h.system);
      th.append(sw, h.label); tr.append(th);
      const tdT = valueCell(h[tf]); tdT.classList.add('typ'); tr.append(tdT);
      tr.append(mk('td', 'gapcol'));
      procs.forEach((p) => {
        const r = D.cell.get(h.name + '\u0000' + p);
        const v = r ? r[xf] : null;
        const td = valueCell(v);
        if (v > 0) {
          td.tabIndex = 0; td.dataset.h = h.name; td.dataset.p = p;
          td.setAttribute('aria-label', h.label + ', ' + p + ': ' + xLabel(v) + ' the typical hospital');
          td.onclick = () => gotoProc(p);
          td.onkeydown = (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); gotoProc(p); } };
        }
        tr.append(td);
      });
      tbody.append(tr);
    });
    table.append(tbody);
    const scroll = mk('div', 'heatscroll'); scroll.append(table);
    el.replaceChildren(scroll);
    const tip = tipIn(el);
    const show = (ev) => {
      const td = ev.target.closest('td[data-p]');
      if (!td) { tip.hide(); return; }
      const r = D.cell.get(td.dataset.h + '\u0000' + td.dataset.p);
      const pm = D.procByName[td.dataset.p];
      tip.show(ev, [[D.labelOf[td.dataset.h], true], [td.dataset.p],
        [(m === 'cash' ? 'Cash price: ' : 'What insurers pay (median): ') + money(r[vf]) + ', typical hospital ' + money(pm[medf])],
        [xLabel(r[xf]) + ' the typical hospital. Click to see every hospital.']]);
    };
    tbody.addEventListener('pointermove', show);
    tbody.addEventListener('pointerleave', () => tip.hide());
  }

  // ---------------- One procedure, every hospital ----------------
  function drawChips() {
    const el = $('chips');
    if (!el.childElementCount) {
      D.procNames.forEach((p) => {
        const l = mk('label', 'chip');
        const i = mk('input'); i.type = 'radio'; i.name = 'hp-proc'; i.value = p;
        i.addEventListener('change', () => { if (i.checked) setProc(p); });
        const s = mk('span'); s.textContent = p;
        l.append(i, s); el.append(l);
      });
    }
    el.querySelectorAll('input').forEach((i) => { i.checked = i.value === HP.proc; });
  }

  function drawNote() {
    const r = D.spreadOf[HP.proc];
    const el = $('proc-note');
    if (!r) { el.textContent = ''; return; }
    const b = (t) => { const n = mk('b'); n.textContent = t; return n; };
    el.replaceChildren(HP.proc + ': what insurers pay runs from ', b(money(r.low)), ' to ', b(money(r.high)),
      ' across ', b(String(r.hospitals)), ' hospitals, ', b(r.ratio_label + '×'), ' apart.');
  }

  function drawLegend() {
    const el = $('legend');
    const present = new Set(D.hospitals.map((h) => h.system));
    const items = D.systems.filter((s) => present.has(s.system)).map((s) => {
      const sp = mk('span'); const i = mk('i', 'sw'); i.style.background = 'var(--sys-' + s.slot + ')';
      sp.append(i, s.name); return sp;
    });
    const ring = mk('span'); ring.append(mk('i', 'sw-ring'), 'Cash price (open ring)');
    el.replaceChildren(...items, ring);
  }

  function drawDots() {
    const el = $('dots');
    const cur = D.byProc.get(HP.proc) || new Map();
    const mode = HP.dotSort === 'price' ? 'value' : HP.dotSort;
    const priceOf = (h) => { const r = cur.get(h.name); return r ? (r.c || r.k || null) : null; };
    const hosp = order(D.hospitals, mode, priceOf);
    const rowH = 22, gap = 10;
    let yy = 0, prev = null;
    const rows = hosp.map((h) => {
      if (mode === 'system' && prev !== null && h.system !== prev) yy += gap;
      prev = h.system;
      const r = cur.get(h.name);
      const row = { ...h, com: r ? r.c : null, cashv: r ? r.k : null, grossv: r ? r.g : null, top: yy };
      yy += rowH;
      return row;
    });
    el.replaceChildren();
    const W = el.clientWidth || 600;
    const narrow = W < 520;
    const label = (s) => {
      if (!narrow) return s;
      const t = s.replace(' Hospital', '').replace('HonorHealth ', 'HH ').replace('Community', '').trim();
      return t.length > 20 ? t.slice(0, 19).trim() + '…' : t;
    };
    const svg = d3.select(el).append('svg').attr('role', 'img')
      .attr('aria-label', 'Dot plot of ' + HP.proc + ' prices by hospital: what insurers pay and the cash price');
    const probe = svg.append('text').attr('class', 'lab');
    let lw = 0; rows.forEach((r) => { probe.text(label(r.label)); lw = Math.max(lw, probe.node().getComputedTextLength()); });
    probe.remove();
    const m = { t: 8, r: narrow ? 14 : 24, b: 28, l: Math.ceil(lw) + 12 };
    const H = m.t + m.b + yy;
    svg.attr('viewBox', `0 0 ${W} ${H}`).attr('height', H);
    const y = (d) => m.t + d.top + rowH / 2;
    const vals = rows.flatMap((r) => [r.com, r.cashv].filter((v) => v > 0));
    const ext = vals.length ? d3.extent(vals) : [1, 10];
    const x = d3.scaleLog().domain([ext[0] / 1.15, ext[1] * 1.15]).range([m.l, W - m.r]);
    let ticks = x.ticks(narrow ? 4 : 7).filter((t, i, a) => a.length < 9 || [1, 2, 5].includes(+String(t)[0]));
    // keep at least ~48px between tick labels
    const room = (W - m.r - m.l) / 48;
    if (ticks.length > room) ticks = ticks.filter((t) => +String(t)[0] === 1);
    if (ticks.length > room) ticks = ticks.filter((t, i) => i % 2 === 0);
    const g = svg.append('g').attr('transform', `translate(0,${H - m.b})`)
      .call(d3.axisBottom(x).tickValues(ticks).tickFormat(moneyShort).tickSize(-(H - m.t - m.b)));
    g.select('.domain').remove();
    g.selectAll('.tick line').attr('stroke-dasharray', '2,3');
    const has = (d) => d.com > 0 || d.cashv > 0;
    const row = svg.append('g').selectAll('g').data(rows).join('g');
    row.append('text').attr('class', 'lab').attr('x', m.l - 10).attr('y', y).attr('dy', '0.35em')
      .attr('text-anchor', 'end').style('fill', (d) => (has(d) ? null : 'var(--muted)')).text((d) => label(d.label));
    row.filter((d) => !has(d)).append('text').attr('x', m.l + 4).attr('y', y).attr('dy', '0.35em')
      .style('font-style', 'italic').text('no price posted');
    row.filter((d) => d.com > 0 && d.cashv > 0).append('line').attr('x1', (d) => x(d.com)).attr('x2', (d) => x(d.cashv))
      .attr('y1', y).attr('y2', y).style('stroke', 'var(--rule)').attr('stroke-width', 2);
    row.filter((d) => d.cashv > 0).append('circle').attr('cx', (d) => x(d.cashv)).attr('cy', y).attr('r', 5)
      .style('fill', 'var(--card)').style('stroke', 'var(--muted)').attr('stroke-width', 2);
    row.filter((d) => d.com > 0).append('circle').attr('cx', (d) => x(d.com)).attr('cy', y).attr('r', 6)
      .style('fill', (d) => color(d.system)).style('stroke', 'var(--card)').attr('stroke-width', 2);
    const tip = tipIn(el);
    const show = (ev, d) => tip.show(ev, has(d)
      ? [[d.name, true], ['What insurers pay (median): ' + (d.com ? money(d.com) : 'not posted')],
         ['Cash price: ' + (d.cashv ? money(d.cashv) : 'not posted')], ['List price: ' + (d.grossv ? money(d.grossv) : 'not posted')]]
      : [[d.name, true], ['No price posted for this procedure']]);
    row.append('rect').attr('x', 0).attr('width', W).attr('y', (d) => y(d) - rowH / 2).attr('height', rowH)
      .style('fill', 'transparent').on('pointermove pointerdown', show).on('pointerleave', () => tip.hide());
  }

  // ---------------- How much prices vary ----------------
  function drawSpread() {
    const el = $('spread-bars');
    const rows = D.spread;
    el.replaceChildren();
    const W = el.clientWidth || 600, rowH = 24, narrow = W < 480;
    const shortProc = (s) => (narrow && s.length > 20 ? s.slice(0, 19).trimEnd() + '…' : s);
    const svg = d3.select(el).append('svg').attr('role', 'group')
      .attr('aria-label', 'Bar chart: highest-to-lowest commercial rate ratio for each procedure');
    const probe = svg.append('text').attr('class', 'lab');
    probe.style('font-weight', '600');
    let lw = 0; rows.forEach((r) => { probe.text(shortProc(r.procedure)); lw = Math.max(lw, probe.node().getComputedTextLength()); });
    probe.remove();
    const m = { t: 4, r: 44, b: 8, l: Math.min(Math.ceil(lw) + 14, narrow ? Math.floor(W * 0.5) : 999) };
    const H = m.t + m.b + rows.length * rowH;
    svg.attr('viewBox', `0 0 ${W} ${H}`).attr('height', H);
    const x = d3.scaleLinear().domain([0, d3.max(rows, (r) => r.ratio)]).range([m.l, W - m.r]);
    const tip = tipIn(el);
    const g = svg.append('g').selectAll('g').data(rows).join('g').attr('transform', (d, i) => `translate(0,${m.t + i * rowH})`);
    g.append('text').attr('class', 'lab').attr('x', m.l - 10).attr('y', rowH / 2).attr('dy', '0.35em').attr('text-anchor', 'end')
      .style('font-weight', (d) => (d.procedure === HP.proc ? '600' : null)).text((d) => shortProc(d.procedure));
    g.append('rect').attr('x', m.l).attr('y', 5).attr('height', rowH - 10).attr('rx', 3)
      .attr('width', (d) => Math.max(2, x(d.ratio) - m.l)).style('fill', 'var(--accent)')
      .style('opacity', (d) => (d.procedure === HP.proc ? 1 : 0.5));
    g.append('text').attr('x', (d) => x(d.ratio) + 6).attr('y', rowH / 2).attr('dy', '0.35em').text((d) => d.ratio_label + '×');
    g.append('rect').attr('class', 'hit').attr('x', 0).attr('width', W).attr('height', rowH).style('fill', 'transparent')
      .attr('tabindex', 0).attr('role', 'button').attr('aria-label', (d) => 'Show ' + d.procedure + ' in the chart above')
      .on('click', (ev, d) => gotoProc(d.procedure))
      .on('keydown', (ev, d) => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); gotoProc(d.procedure); } })
      .on('pointermove', (ev, d) => tip.show(ev, [[d.procedure, true], ['Lowest: ' + money(d.low) + ' (' + d.low_hospital + ')'],
        ['Highest: ' + money(d.high) + ' (' + d.high_hospital + ')'], ['Median hospital: ' + money(d.median)]]))
      .on('pointerleave', () => tip.hide());
  }

  // ---------------- Cash vs insurance, by system ----------------
  function drawCash() {
    const el = $('cash-bars');
    const rows = D.cash;
    el.replaceChildren();
    const W = el.clientWidth || 600, rowH = 30;
    const narrow = W < 480;
    const m = { t: 4, r: narrow ? 92 : 120, b: 8, l: narrow ? 96 : 130 };
    const H = m.t + m.b + rows.length * rowH;
    const svg = d3.select(el).append('svg').attr('viewBox', `0 0 ${W} ${H}`).attr('height', H).attr('role', 'img')
      .attr('aria-label', 'Bar chart: share of procedures where the cash price is below what insurers pay, by hospital system');
    const x = d3.scaleLinear().domain([0, 100]).range([m.l, W - m.r]);
    const g = svg.append('g').selectAll('g').data(rows).join('g').attr('transform', (d, i) => `translate(0,${m.t + i * rowH})`);
    g.append('text').attr('class', 'lab').attr('x', m.l - 10).attr('y', rowH / 2).attr('dy', '0.35em').attr('text-anchor', 'end')
      .text((d) => d.name);
    g.append('rect').attr('x', m.l).attr('y', 6).attr('height', rowH - 12).attr('width', x(100) - m.l).attr('rx', 3)
      .style('fill', 'var(--grid)');
    g.append('rect').attr('x', m.l).attr('y', 6).attr('height', rowH - 12).attr('rx', 3)
      .attr('width', (d) => (d.share === 0 ? 0 : Math.max(3, x(d.share) - m.l))).style('fill', (d) => color(d.system));
    g.append('text').attr('x', x(100) + 8).attr('y', rowH / 2).attr('dy', '0.35em')
      .text((d) => (d.share === 0 ? '0 of ' : d.share + '% of ') + d.pairs);
  }

  // ---------------- wiring ----------------
  function init(data) {
    D = data;
    D.slotOf = Object.fromEntries(D.systems.map((s) => [s.system, s.slot]));
    D.labelOf = Object.fromEntries(D.hospitals.map((h) => [h.name, h.label]));
    D.procNames = D.procedures.map((p) => p.short);
    D.procByName = Object.fromEntries(D.procedures.map((p) => [p.short, p]));
    D.cell = new Map(D.rows.map((r) => [r.h + '\u0000' + r.p, r]));
    D.byProc = new Map();
    D.rows.forEach((r) => { if (!D.byProc.has(r.p)) D.byProc.set(r.p, new Map()); D.byProc.get(r.p).set(r.h, r); });
    D.spreadOf = Object.fromEntries(D.spread.map((s) => [s.procedure, s]));
    D.cash = D.cash_share;
    if (!D.procNames.includes(HP.proc)) HP.proc = D.procNames[0];
    document.querySelectorAll('.seg[data-group]').forEach((seg) => {
      seg.querySelectorAll('button[data-val]').forEach((b) => b.addEventListener('click', () => {
        HP[seg.dataset.group] = b.dataset.val;
        seg.querySelectorAll('button[data-val]').forEach((o) => o.setAttribute('aria-pressed', String(o === b)));
        if (seg.dataset.group === 'dotSort') drawDots(); else drawHeat();
      }));
    });
    document.querySelectorAll('[data-step]').forEach((b) => b.addEventListener('click', () => {
      const ps = D.procNames, i = ps.indexOf(HP.proc);
      setProc(ps[(i + +b.dataset.step + ps.length) % ps.length]);
    }));
    drawLegend(); drawChips(); drawNote(); drawHeat(); drawDots(); drawSpread(); drawCash();
    let lastW = document.documentElement.clientWidth, raf = 0;
    window.addEventListener('resize', () => {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => {
        const w = document.documentElement.clientWidth;
        if (w === lastW) return;
        lastW = w; drawDots(); drawSpread(); drawCash();
      });
    });
  }

  const fail = () => ['heat', 'dots', 'spread-bars', 'cash-bars'].forEach((id) => status($(id), 'The chart data didn’t load. The same numbers are in the downloads under “How it was made”.'));
  if (!window.d3) { fail(); return; }
  fetch('/hospital-prices/data/prices.json').then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); }).then(init).catch((e) => { console.warn(e); fail(); });
})();
