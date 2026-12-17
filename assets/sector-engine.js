(function () {
"use strict";
const P = window.SECTOR, T = P.cos, TAX = 0.24;
const $ = s => document.querySelector(s);
const f0 = v => v == null ? "–" : Math.round(v).toLocaleString("en-US");
const f1 = v => v == null ? "–" : v.toFixed(1);
const pct = (a, b) => (a == null || b == null || b <= 0) ? null : (a / b - 1) * 100;   // a: new, b: old
const pctTxt = v => v == null ? "–" : (v > 0 ? "+" : "") + v.toFixed(1) + "%";
const cls = v => v == null ? "na" : v >= 0 ? "n up" : "n down";
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const hasRev = T.every(t => t.rev);
const margin = (t, i) => t.rev ? t.np[i] / t.rev[i] * 100 : null;
const gFY = t => pct(t.np[1], t.np[0]);
const gLatest = t => t.latest ? pct(t.latest.np[1], t.latest.np[0]) : null;
const rm = v => Math.abs(v) >= 1000 ? "RM" + (v / 1000).toFixed(2) + "bn" : "RM" + f0(v) + "m";
const fmtM = (m, v) => v == null ? "–" : m.fmt === "pct" ? v.toFixed(m.dp ?? 1) + "%" : m.fmt === "sen" ? f1(v) + " sen" : (m.pre || "") + v.toFixed(m.dp ?? 1) + (m.unit || "");

// ---------- tiles ----------
const totNp = T.reduce((s, t) => s + t.np[1], 0), totNp0 = T.reduce((s, t) => s + t.np[0], 0);
const tiles = [];
if (hasRev) {
  const tr = T.reduce((s, t) => s + t.rev[1], 0), tr0 = T.reduce((s, t) => s + t.rev[0], 0), g = pct(tr, tr0);
  tiles.push(["Combined revenue", rm(tr), `<span class="${g >= 0 ? "up" : "down"}">${pctTxt(g)}</span> on the year before (latest financial year of each)`]);
}
const gn = pct(totNp, totNp0);
tiles.push(["Combined net profit", rm(totNp), `<span class="${gn >= 0 ? "up" : "down"}">${pctTxt(gn)}</span> on the year before`]);
if (hasRev) {
  const b = T.slice().sort((a, b) => margin(b, 1) - margin(a, 1))[0];
  tiles.push(["Most profitable", b.name, `RM${margin(b, 1).toFixed(1)} profit per RM100 of revenue`]);
} else if (P.tileMetric) {
  const m = P.metrics.find(x => x.key === P.tileMetric), b = T.filter(t => t.m[m.key] != null).sort((a, b) => m.dir * (b.m[m.key] - a.m[m.key]))[0];
  tiles.push([m.tile || "Best " + m.label, b.name, `${m.label} ${fmtM(m, b.m[m.key])}`]);
}
const fl = T.filter(t => gLatest(t) != null && !(P.tileSkip || []).includes(t.id)).sort((a, b) => gLatest(b) - gLatest(a))[0];
if (fl) tiles.push(["Fastest profit growth now", fl.name, `${pctTxt(gLatest(fl))} in ${esc(fl.latest.lbl)}`]);
$("#tiles").innerHTML = tiles.map(([k, v, p]) => `<div class="tile"><span class="k">${k}</span><span class="v">${esc(v)}</span><p>${p}</p></div>`).join("");
$("#who").innerHTML = T.map(t => `<div><b>${esc(t.name)}</b><span class="fy">${esc(t.fy)}</span>${esc(t.what)}</div>`).join("");

// ---------- chart helpers ----------
function hbars(el, rows, opt) {   // rows: [label, [values...]]
  const W = 560, n = rows[0][1].length, bh = n > 1 ? 15 : 22, gap = 3, rowH = n * (bh + gap) + 14, top = 6, left = 132, right = 64;
  const H = top + rows.length * rowH + 22, lo = opt.min, hi = opt.max, x = v => left + (Math.max(lo, Math.min(hi, v)) - lo) / (hi - lo) * (W - left - right);
  let s = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(opt.aria)}">`;
  for (let v = lo; v <= hi + 1e-9; v += opt.step) s += `<line class="grid" x1="${x(v)}" x2="${x(v)}" y1="${top}" y2="${H - 20}"/><text class="ax" x="${x(v)}" y="${H - 5}" text-anchor="middle">${opt.tick ? opt.tick(v) : v + (opt.unit || "")}</text>`;
  if (lo < 0) s += `<line x1="${x(0)}" x2="${x(0)}" y1="${top}" y2="${H - 20}" stroke="var(--ink-2)" stroke-width="1.2"/>`;
  rows.forEach(([lbl, vals], i) => {
    const y0 = top + i * rowH + 4;
    s += `<text class="lb" x="${left - 8}" y="${y0 + n * (bh + gap) / 2 + 4}" text-anchor="end">${esc(lbl)}</text>`;
    vals.forEach((v, j) => {
      const y = y0 + j * (bh + gap);
      if (v == null) { s += `<text class="ax" x="${x(Math.max(lo, 0)) + 4}" y="${y + bh - 4}">${opt.nullTxt || "n/a"}</text>`; return; }
      const a = x(Math.min(0, v)), b = x(Math.max(0, v)), neg = v < 0 && opt.redNeg, col = opt.colorOf ? opt.colorOf(i, j, v) : neg ? "var(--dn)" : opt.colors[j];
      s += `<rect x="${Math.min(a, b)}" y="${y}" width="${Math.max(1, Math.abs(b - a))}" height="${bh}" rx="3" fill="${col}"${neg && n > 1 && j === 0 ? ' opacity=".6"' : ""}><title>${esc(lbl)}: ${opt.fmt(v)}</title></rect>`;
      const lx = v < 0 ? Math.min(a, b) - 4 : b + 4, anchor = v < 0 ? "end" : "start";
      s += `<text class="vl" x="${lx < left + 30 && v < 0 ? b + 4 : lx}" y="${y + bh / 2 + 4}" text-anchor="${lx < left + 30 && v < 0 ? "start" : anchor}"${neg ? ' style="fill:var(--dn)"' : ""}>${opt.fmt(v)}</text>`;
    });
  });
  el.innerHTML = s + "</svg>";
}
const nice = (lo, hi, n = 5) => { const r = (hi - lo) / n, m = Math.pow(10, Math.floor(Math.log10(r || 1))), st = [1, 2, 2.5, 5, 10].map(k => k * m).find(k => k >= r); return { min: Math.floor(lo / st) * st, max: Math.ceil(hi / st) * st, step: st }; };
const sec = (id, title, sub, extra = "") => `<section class="card"><h2>${title}</h2><p class="sub">${sub}</p>${extra}<div class="chart" id="${id}"></div></section>`;

// ---------- build chart sections ----------
const blocks = [];
if (hasRev) blocks.push(sec("chRev", "Revenue and net profit", "RM billion, latest financial year of each company.", `<div class="legend"><span><i style="background:var(--c3)"></i>Revenue</span><span><i style="background:var(--c4)"></i>Net profit</span><span><i style="background:var(--dn)"></i>Loss</span></div>`));
else blocks.push(sec("chRev", "Net profit", "RM billion: the year before (grey), then the latest financial year (blue).", `<div class="legend"><span><i style="background:var(--c3)"></i>Year before</span><span><i style="background:var(--c4)"></i>Latest year</span></div>`));
if (hasRev) blocks.push(sec("chMarg", "Net margin: year before → latest", "Net profit per RM100 of revenue.", `<div class="legend"><span><i style="background:var(--surface);border:2px solid var(--c4);box-sizing:border-box;border-radius:50%"></i>Year before</span><span><i style="background:var(--c4);border-radius:50%"></i>Latest year</span><span><i style="background:var(--dn);border-radius:50%"></i>Margin fell</span></div>`));
blocks.push(sec("chGrow", "Profit growth", "Change in net profit: the last full year (grey) and the most recent reported period (blue), each against a year earlier. Throughout the page, blue is always the newest figure.", `<div class="legend"><span><i style="background:var(--c3)"></i>Last full year</span><span><i style="background:var(--c4)"></i>Most recent period</span><span><i style="background:var(--dn)"></i>Fall</span></div>`));
if (hasRev) blocks.push(sec("chJaws", "Revenue growth against profit growth", "Latest full year. Profit growing faster than revenue means costs are under control or prices rose faster than costs.", `<div class="legend"><span><i style="background:var(--c3)"></i>Revenue growth</span><span><i style="background:var(--c4)"></i>Profit growth</span></div>`));
P.metrics.filter(m => m.chart !== false).forEach(m => blocks.push(sec("m_" + m.key, m.title, m.sub)));
if (P.priceSens) blocks.push(sec("chSens", P.priceSens.title, P.priceSens.sub));
const PAL = ["#1e293b", "#2d64a8", "#9cc3ee", "#c9a96e", "#64748b", "#d6dde6"], LIGHT = [2, 3, 5];
blocks.push(sec("chShare", hasRev ? "Share of revenue against share of profit" : "Share of combined profit", hasRev ? "Latest year of each company. A bigger slice of profit than of revenue means the company turns each ringgit into more profit than its rivals. Loss-makers are left out of the profit bar." : "Each bank's share of the six banks' combined net profit, the year before and the latest year.",
  `<div class="legend">${T.map((t, i) => `<span><i style="background:${PAL[i]}"></i>${esc(t.short || t.name)}</span>`).join("")}</div>`));
blocks.push(sec("chScat", hasRev ? "Size against profitability" : "Size against returns", hasRev ? "Revenue (across, log scale) against net margin (up). Bubble size is net profit. Top-right is big and profitable." : "Net profit (across) against return on equity (up). Top-right is big and earns well on its capital."));
blocks.push(sec("chPace", "Where profit is heading: current pace", "Last full year's profit (grey) and what this year would be if the whole year grew at the same rate as the most recent period (blue). A simple pace check, not a forecast; single fourth-quarter results aren't used.",
  `<div class="legend"><span><i style="background:var(--c3)"></i>Last full year</span><span><i style="background:var(--c4)"></i>At current pace</span><span><i style="background:var(--dn)"></i>Lower</span></div>`));
const html = [];
for (let i = 0; i < blocks.length; i += 2) html.push(blocks[i + 1] ? `<div class="two">${blocks[i]}${blocks[i + 1]}</div>` : `<div class="solo">${blocks[i]}</div>`);
$("#charts").innerHTML = html.join("");

// revenue and profit
(function () {
  const W = 560, rowH = 54, top = 8, left = 132, right = 70, H = top + T.length * rowH + 22;
  const vals = T.flatMap(t => hasRev ? [t.rev[1], t.np[1]] : [t.np[0], t.np[1]]), mx = Math.max(...vals), mn = Math.min(0, ...vals);
  const nn = nice(mn, mx, 6), x = v => left + (v - nn.min) / (nn.max - nn.min) * (W - left - right);
  let s = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Revenue and net profit">`;
  for (let v = nn.min; v <= nn.max + 1e-9; v += nn.step) s += `<line class="grid" x1="${x(v)}" x2="${x(v)}" y1="${top}" y2="${H - 20}"/><text class="ax" x="${x(v)}" y="${H - 5}" text-anchor="middle">${+(v / 1000).toFixed(2)}</text>`;
  T.forEach((t, i) => {
    const y = top + i * rowH + 6, a = hasRev ? t.rev[1] : t.np[0], b = t.np[1];
    s += `<text class="lb" x="${left - 8}" y="${y + 22}" text-anchor="end">${esc(t.short || t.name)}</text>`;
    [[a, 0, "var(--c3)"], [b, 21, "var(--c4)"]].forEach(([v, dy, c]) => {
      const x0 = x(Math.min(0, v)), x1 = x(Math.max(0, v));
      s += `<rect x="${x0}" y="${y + dy}" width="${Math.max(1, x1 - x0)}" height="18" rx="3" fill="${v < 0 ? "var(--dn)" : c}"><title>${esc(t.name)}: RM${f0(v)}m</title></rect>`;
      s += `<text class="vl" x="${x1 + 5}" y="${y + dy + 13}"${v < 0 ? ' style="fill:var(--dn)"' : ""}>${(v / 1000).toFixed(2)}</text>`;
    });
  });
  $("#chRev").innerHTML = s + "</svg>";
})();

// margin dumbbell
if (hasRev) (function () {
  const all = T.flatMap(t => [margin(t, 0), margin(t, 1)]), nn = nice(Math.min(0, ...all), Math.max(...all) * 1.08, 5);
  const W = 560, rowH = 40, top = 6, left = 132, right = 90, H = top + T.length * rowH + 22, x = v => left + (v - nn.min) / (nn.max - nn.min) * (W - left - right);
  let s = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Net margin">`;
  for (let v = nn.min; v <= nn.max + 1e-9; v += nn.step) s += `<line class="grid" x1="${x(v)}" x2="${x(v)}" y1="${top}" y2="${H - 20}"/><text class="ax" x="${x(v)}" y="${H - 5}" text-anchor="middle">RM${v}</text>`;
  T.forEach((t, i) => {
    const y = top + i * rowH + 20, a = margin(t, 0), b = margin(t, 1), col = b >= a ? "var(--c4)" : "var(--dn)";
    s += `<text class="lb" x="${left - 8}" y="${y + 4}" text-anchor="end">${esc(t.short || t.name)}</text>`;
    s += `<line x1="${x(a)}" x2="${x(b)}" y1="${y}" y2="${y}" stroke="${col}" stroke-width="3" opacity=".55"/>`;
    s += `<circle cx="${x(a)}" cy="${y}" r="6" fill="var(--surface)" stroke="${col}" stroke-width="2"/><circle cx="${x(b)}" cy="${y}" r="6.5" fill="${col}"><title>${esc(t.name)}: ${a.toFixed(1)} → ${b.toFixed(1)}</title></circle>`;
    s += `<text class="vl" x="${Math.max(x(a), x(b)) + 10}" y="${y + 4}">${a.toFixed(1)} → ${b.toFixed(1)}</text>`;
  });
  $("#chMarg").innerHTML = s + "</svg>";
})();

// growth
(function () {
  const rows = T.map(t => [t.short || t.name, [gFY(t), gLatest(t)]]), v = rows.flatMap(r => r[1]).filter(x => x != null);
  const nn = nice(Math.max(-100, Math.min(0, ...v)), Math.min(150, Math.max(10, ...v)), 6);
  hbars($("#chGrow"), rows, { ...nn, unit: "%", colors: ["var(--c3)", "var(--c4)"], redNeg: true, fmt: pctTxt, nullTxt: "loss either year", aria: "Profit growth" });
})();
if (hasRev) (function () {
  const rows = T.map(t => [t.short || t.name, [pct(t.rev[1], t.rev[0]), gFY(t)]]), v = rows.flatMap(r => r[1]).filter(x => x != null);
  const nn = nice(Math.max(-100, Math.min(0, ...v)), Math.min(250, Math.max(10, ...v)), 6);
  hbars($("#chJaws"), rows, { ...nn, unit: "%", colors: ["var(--c3)", "var(--c4)"], redNeg: true, fmt: pctTxt, nullTxt: "loss either year", aria: "Revenue against profit growth" });
})();
P.metrics.filter(m => m.chart !== false).forEach(m => {
  const rows = T.map(t => [t.short || t.name, [t.m[m.key] ?? null]]), v = rows.map(r => r[1][0]).filter(x => x != null);
  const nn = m.range ? { min: m.range[0], max: m.range[1], step: m.range[2] } : nice(Math.min(0, ...v), Math.max(...v) * 1.1, 5);
  hbars($("#m_" + m.key), rows, { ...nn, unit: m.fmt === "pct" ? "%" : "", tick: m.tick ? new Function("v", "return " + m.tick) : null, colors: ["var(--c4)"], fmt: v => fmtM(m, v), nullTxt: "not published", aria: m.title });
});
if (P.priceSens) (function () {
  const k = P.priceSens.pct / 100;
  const rows = T.map(t => { const add = t.rev[1] * k * (1 - TAX); return [t.short || t.name, [t.np[1] > 0 ? add / t.np[1] * 100 : null], add, t]; });
  hbars($("#chSens"), rows.map(r => [r[0], r[1]]), { ...nice(0, Math.max(...rows.map(r => r[1][0] ?? 0)) * 1.1, 5), unit: "%", colors: ["var(--c4)"], fmt: v => "+" + v.toFixed(0) + "%", nullTxt: "loss-making: see note", aria: P.priceSens.title });
  $("#chSens").insertAdjacentHTML("beforeend", `<p class="note">${rows.map(([n, , add, t]) => `<b>${esc(n)}</b> +RM${f0(add)}m${t.np[1] <= 0 ? ` (loss of RM${f0(-t.np[1])}m would become ${t.np[1] + add >= 0 ? "a profit of RM" + f0(t.np[1] + add) + "m" : "RM" + f0(-(t.np[1] + add)) + "m"})` : ""}`).join(" · ")}. ${P.priceSens.note || ""}</p>`);
})();

// ---------- share of revenue and profit ----------
(function () {
  const W = 560, left = 96, right = 8, bh = 34, rowsDef = hasRev ? [["Revenue", t => t.rev[1]], ["Net profit", t => Math.max(0, t.np[1])]] : [["Year before", t => Math.max(0, t.np[0])], ["Latest year", t => Math.max(0, t.np[1])]];
  const H = rowsDef.length * 56 + 24, x = v => left + v / 100 * (W - left - right);
  let s = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Share of revenue and profit">`;
  rowsDef.forEach(([lbl, fn], r) => {
    const y = 8 + r * 56, tot = T.reduce((a, t) => a + fn(t), 0); let acc = 0;
    s += `<text class="lb" x="${left - 8}" y="${y + 22}" text-anchor="end">${lbl}</text>`;
    T.forEach((t, i) => {
      const v = fn(t) / tot * 100; if (!v) return; const x0 = x(acc), w = x(acc + v) - x0;
      s += `<rect x="${x0}" y="${y}" width="${w}" height="${bh}" fill="${PAL[i]}" stroke="var(--surface)" stroke-width="1.5"><title>${esc(t.name)}: ${v.toFixed(1)}% of ${lbl.toLowerCase()}</title></rect>`;
      if (w > 28) s += `<text class="in" x="${x0 + w / 2}" y="${y + 21}" text-anchor="middle" style="fill:${LIGHT.includes(i) ? "#1e293b" : "#fff"}">${v.toFixed(0)}%</text>`;
      acc += v;
    });
  });
  for (let v = 0; v <= 100; v += 25) s += `<text class="ax" x="${x(v)}" y="${H - 4}" text-anchor="${v === 0 ? "start" : v === 100 ? "end" : "middle"}">${v}%</text>`;
  $("#chShare").innerHTML = s + "</svg>";
  const tr = hasRev ? T.reduce((a, t) => a + t.rev[1], 0) : 0, tp = T.reduce((a, t) => a + Math.max(0, t.np[1]), 0);
  $("#chShare").insertAdjacentHTML("beforeend", `<p class="note">${T.map(t => `<b>${esc(t.short || t.name)}</b> ${hasRev ? (t.rev[1] / tr * 100).toFixed(1) + "% of revenue, " : ""}${(Math.max(0, t.np[1]) / tp * 100).toFixed(1)}% of profit`).join(" · ")}</p>`);
})();

// ---------- size against profitability ----------
(function () {
  const W = 560, H = 330, L = 52, R = 20, Tp = 16, B = 40;
  const pts = T.map(t => hasRev ? { t, x: t.rev[1], y: margin(t, 1), z: Math.abs(t.np[1]) } : { t, x: t.np[1], y: t.m.roe, z: t.np[1] }).filter(p => p.y != null);
  const xs = pts.map(p => p.x), ys = pts.map(p => p.y);
  const lx = hasRev ? Math.log10 : (v => v), x0 = lx(Math.min(...xs)) - (hasRev ? 0.15 : 800), x1 = lx(Math.max(...xs)) + (hasRev ? 0.15 : 800);
  const ny = nice(Math.min(0, ...ys), Math.max(...ys) * 1.15, 5), zmax = Math.max(...pts.map(p => p.z));
  const X = v => L + (lx(v) - x0) / (x1 - x0) * (W - L - R), Y = v => Tp + (ny.max - v) / (ny.max - ny.min) * (H - Tp - B);
  let s = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Size against profitability">`;
  for (let v = ny.min; v <= ny.max + 1e-9; v += ny.step) s += `<line class="grid" x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}"/><text class="ax" x="${L - 6}" y="${Y(v) + 4}" text-anchor="end">${+v.toFixed(1)}%</text>`;
  const ticks = hasRev ? [500, 1000, 2000, 5000, 10000, 20000, 50000, 100000].filter(v => lx(v) >= x0 && lx(v) <= x1) : (() => { const n = nice(Math.min(...xs) - 800, Math.max(...xs) + 800, 5), a = []; for (let v = n.min; v <= n.max; v += n.step) if (v >= x0 && v <= x1) a.push(v); return a; })();
  ticks.forEach(v => s += `<line class="grid" x1="${X(v)}" x2="${X(v)}" y1="${Tp}" y2="${H - B}"/><text class="ax" x="${X(v)}" y="${H - B + 16}" text-anchor="middle">${v >= 1000 ? "RM" + v / 1000 + "bn" : "RM" + v + "m"}</text>`);
  s += `<text class="ax" x="${(L + W - R) / 2}" y="${H - 4}" text-anchor="middle">${hasRev ? "Revenue" : "Net profit"}</text>`;
  if (ny.min < 0) s += `<line x1="${L}" x2="${W - R}" y1="${Y(0)}" y2="${Y(0)}" stroke="var(--ink-2)"/>`;
  pts.forEach(p => {
    const r = 6 + 16 * Math.sqrt(p.z / zmax), cx = X(p.x), cy = Y(p.y), right = cx > W - 140;
    s += `<circle cx="${cx}" cy="${cy}" r="${r}" fill="${p.t.np[1] < 0 ? "var(--dn)" : "var(--c4)"}" opacity=".7"><title>${esc(p.t.name)}: ${hasRev ? "revenue " + rm(p.x) + ", margin " : "profit " + rm(p.x) + ", ROE "}${p.y.toFixed(1)}%</title></circle>`;
    const above = pts.some(q => q !== p && Math.abs(X(q.x) - cx) < 90 && Y(q.y) > cy);   // a neighbour sits below: label above
    s += `<text class="vl" x="${cx}" y="${above || cy > H - B - 30 ? cy - r - 5 : cy + r + 13}" text-anchor="middle" style="paint-order:stroke;stroke:var(--surface);stroke-width:3px">${esc(p.t.short || p.t.name)}</text>`;
  });
  $("#chScat").innerHTML = s + "</svg>";
})();

// ---------- current pace ----------
(function () {
  const rows = T.map(t => {
    const L = t.latest, g = gLatest(t), ok = L && g != null && !/^4Q/.test(L.lbl) && t.np[1] > 0;
    return { t, ok, pace: ok ? t.np[1] * (1 + g / 100) : null, g, why: !L || /^4Q/.test(L.lbl) ? "only a single fourth quarter reported" : "loss or no comparable period" };
  });
  const vals = rows.flatMap(r => [r.t.np[1], r.pace]).filter(v => v != null), nn = nice(Math.min(0, ...vals), Math.max(...vals) * 1.1, 5);
  hbars($("#chPace"), rows.map(r => [r.t.short || r.t.name, [r.t.np[1], r.pace]]), { ...nn, colors: ["var(--c3)", "var(--c4)"], colorOf: (i, j, v) => j === 1 && v < rows[i].t.np[1] ? "var(--dn)" : ["var(--c3)", "var(--c4)"][j], fmt: v => f0(v), nullTxt: "n/a", tick: v => (v / 1000).toFixed(v % 1000 ? 1 : 0) + "bn", aria: "Profit at current pace" });
  $("#chPace").insertAdjacentHTML("beforeend", `<p class="note">${rows.map(r => r.ok ? `<b>${esc(r.t.short || r.t.name)}</b> RM${f0(r.pace)}m (<span class="${r.g >= 0 ? "up" : "down"}">${pctTxt(r.g)}</span>, pace from ${esc(r.t.latest.lbl)})` : `<b>${esc(r.t.short || r.t.name)}</b> n/a: ${r.why}`).join(" · ")}</p>`);
})();

// ---------- price what-if slider ----------
if (P.priceSens) (function () {
  $("#charts").insertAdjacentHTML("beforeend", `<section class="card"><h2>What-if: change the selling price</h2><p class="sub">Move the slider to see each company's profit if selling prices were higher or lower on the same volume (24% tax, costs unchanged). ${P.priceSens.what || ""}</p>
    <label class="slide"><span>Selling price change <b id="vPx">0%</b></span><input type="range" id="sPx" min="-15" max="15" step="1" value="0"></label><div class="scroll"><table id="tPx"></table></div><p class="note" id="nPx"></p></section>`);
  const run = () => {
    const k = +$("#sPx").value; $("#vPx").textContent = (k > 0 ? "+" : "") + k + "%";
    $("#tPx").innerHTML = `<thead><tr><th>Company</th><th>Profit, latest year</th><th>Change</th><th>Profit at new price</th><th>Change</th></tr></thead><tbody>` + T.map(t => {
      const d = t.rev[1] * k / 100 * (1 - TAX), np = t.np[1] + d;
      return `<tr><td>${esc(t.name)}</td><td class="${t.np[1] < 0 ? "n down" : "n"}">${f0(t.np[1])}</td><td class="${cls(d)}">${d > 0 ? "+" : ""}${f0(d)}</td><td class="${np < 0 ? "n down" : "n"}">${f0(np)}</td><td class="${cls(np - t.np[1])}">${t.np[1] > 0 ? pctTxt(pct(np, t.np[1])) : np >= 0 ? "back to profit" : "still a loss"}</td></tr>`;
    }).join("") + `</tbody>`;
    const be = T.filter(t => t.np[1] < 0).map(t => `${esc(t.name)} would need prices about ${(-t.np[1] / (t.rev[1] * (1 - TAX)) * 100).toFixed(0)}% higher to break even`);
    const wipe = T.filter(t => t.np[1] > 0).map(t => [t, t.np[1] / (t.rev[1] * (1 - TAX)) * 100]).sort((a, b) => a[1] - b[1])[0];
    $("#nPx").innerHTML = (be.length ? be.join("; ") + ". " : "") + (wipe ? `A price fall of about ${wipe[1].toFixed(0)}% would wipe out ${esc(wipe[0].name)}'s profit, the most exposed of the profitable companies.` : "");
  };
  $("#sPx").addEventListener("input", run); run();
})();

// ---------- profit tree ----------
if (P.tree && hasRev) (function () {
  const parts = t => { const pre = t.np[1] / (1 - TAX), costs = t.rev[1] - pre, v = costs * P.tree.var; return { pre, costs, v, f: costs - v }; };
  const host = document.createElement("section"); host.className = "card";
  host.innerHTML = `<h2>Profit tree: which lever is worth the most</h2><p class="sub">${P.tree.sub}</p><div class="seg" id="trSeg"></div>
    <label class="slide"><span>Size of each move <b id="vTr">1%</b></span><input type="range" id="sTr" min="1" max="10" step="1" value="1"></label>
    <div class="two"><div class="chart" id="chTree"></div><div class="note" id="trNote"></div></div>`;
  $("#tables").before(host);
  let id = T[0].id;
  const run = () => {
    const t = T.find(x => x.id === id), k = +$("#sTr").value / 100;
    $("#vTr").textContent = (k * 100) + "%";
    const c = parts(t), L = [["Selling price", t.rev[1] * k], ["Sales volume", (t.rev[1] - c.v) * k], [P.tree.varLbl, c.v * k], [P.tree.fixLbl, c.f * k]].map(([n, v]) => [n, v * (1 - TAX)]).sort((a, b) => b[1] - a[1]);
    hbars($("#chTree"), L.map(([n, v]) => [n.split(" (")[0], [v]]), { ...nice(0, Math.max(...L.map(l => l[1])) * 1.15, 5), colors: ["var(--c4)"], fmt: v => "+RM" + f0(v) + "m", tick: v => f0(v), aria: "Profit tree" });
    const base = t.np[1], top = L[0];
    $("#trNote").innerHTML = `<p style="margin-top:0"><b>${esc(t.name)}</b>, latest year: revenue RM${f0(t.rev[1])}m, costs about RM${f0(c.costs)}m (about ${Math.round(P.tree.var * 100)}% of them rise with volume), net profit RM${f0(t.np[1])}m.</p><p>A ${k * 100}% move in <b>${esc(top[0].toLowerCase())}</b> is worth the most: about RM${f0(top[1])}m of net profit${base > 0 ? ` (+${(top[1] / base * 100).toFixed(0)}% on RM${f0(base)}m)` : ` (it lost RM${f0(-base)}m)`}.</p>` +
      `<table><tbody>${L.map(([n, v]) => `<tr><td>${esc(n)}</td><td class="n up">+RM${f0(v)}m</td><td class="n">${base > 0 ? "+" + (v / base * 100).toFixed(1) + "%" : "–"}</td></tr>`).join("")}</tbody></table><p class="sub" style="margin:8px 0 0">${P.tree.note}</p>`;
    document.querySelectorAll("#trSeg button").forEach(b => b.setAttribute("aria-pressed", b.dataset.id === id));
  };
  $("#trSeg").innerHTML = T.map(t => `<button type="button" data-id="${t.id}">${esc(t.short || t.name)}</button>`).join("");
  $("#trSeg").addEventListener("click", e => { const b = e.target.closest("button"); if (b) { id = b.dataset.id; run(); } });
  $("#sTr").addEventListener("input", run); run();
})();

// ---------- inside-the-company playbook ----------
if (P.playbook) (function () {
  const B = P.playbook, host = document.createElement("section"); host.className = "card";
  host.innerHTML = `<h2>From the inside: how management lifts profit</h2><p class="sub">Profit = price × volume × mix − costs, and the return depends on the capital used. These are the levers a management team in this industry actually pulls, and how it finds the right one.</p>
    <div class="lev">${[["Grow revenue", B.revenue], ["Cut costs without losing revenue", B.cost], ["Use less capital", B.capital], ["How to find the right lever", B.find]].map(([h, items]) => `<div><h3>${h}</h3><ul>${items.map(i => `<li>${i}</li>`).join("")}</ul></div>`).join("")}</div>
    <h3 style="margin:18px 0 8px;font:700 16px var(--display)">Traps to avoid</h3><ul class="take">${B.traps.map(i => `<li>${i}</li>`).join("")}</ul>`;
  $("#tables").before(host);
})();

// ---------- extra tables ----------
if (P.tables) $("#tables").innerHTML = P.tables.map(tb => `<section class="card"><h2>${tb.title}</h2><p class="sub">${tb.sub}</p><div class="scroll"><table class="${tb.wrap ? "risk" : ""}"><thead><tr>${tb.head.map(h => `<th>${h}</th>`).join("")}</tr></thead><tbody>${tb.rows.map(r => `<tr>${r.map((c, i) => `<td class="${i && !tb.wrap ? (c === "–" ? "na" : "n") : ""}">${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div>${tb.note ? `<p class="note">${tb.note}</p>` : ""}</section>`).join("");

// ---------- scorecard ----------
(function () {
  const M = [];
  if (hasRev) M.push(["Revenue growth", t => pct(t.rev[1], t.rev[0]), 1, pctTxt], ["Net margin", t => margin(t, 1), 1, v => v.toFixed(1) + "%"]);
  M.push(["Profit growth, full year", gFY, 1, pctTxt], ["Profit growth, latest period", gLatest, 1, pctTxt]);
  P.metrics.filter(m => m.score !== false).forEach(m => M.push([m.label + (m.dir < 0 ? " (lower is better)" : ""), t => t.m[m.key] ?? null, m.dir, v => fmtM(m, v)]));
  const ranks = T.map(() => []);
  const body = M.map(([lbl, fn, dir, fmt]) => {
    const vals = T.map(fn), order = vals.map((v, i) => [v, i]).filter(p => p[0] != null).sort((a, b) => dir * (b[0] - a[0])), r = {};
    order.forEach(([, i], k) => { r[i] = k + 1; ranks[i].push((k + 1) / order.length * T.length); });
    return `<tr><td>${lbl}</td>` + vals.map((v, i) => v == null ? `<td class="na">–</td>` : `<td class="n">${fmt(v)} <span class="rk ${r[i] === 1 ? "rk1" : r[i] === 2 ? "rk2" : ""}">${r[i]}</span></td>`).join("") + `</tr>`;
  }).join("");
  const avg = ranks.map(a => a.reduce((s, x) => s + x, 0) / a.length), place = {};
  avg.map((v, i) => [v, i]).sort((a, b) => a[0] - b[0]).forEach(([, i], k) => place[i] = k + 1);
  $("#tScore").innerHTML = `<thead><tr><th>Measure</th>${T.map(t => `<th>${esc(t.short || t.name)}</th>`).join("")}</tr></thead><tbody>${body}` +
    `<tr class="grp"><td>Overall</td>${avg.map((v, i) => `<td class="n"><span class="rk ${place[i] === 1 ? "rk1" : place[i] === 2 ? "rk2" : ""}">#${place[i]}</span></td>`).join("")}</tr></tbody>`;
})();

// ---------- full figures ----------
(function () {
  const head = `<thead><tr><th>Company</th><th>Latest year</th>${hasRev ? "<th>Revenue</th><th>Change</th>" : ""}<th>Profit before</th><th>Profit latest</th><th>Change</th>${hasRev ? "<th>Net margin</th>" : ""}<th>Recent period</th><th>Profit</th><th>Change</th></tr></thead>`;
  $("#tFull").innerHTML = head + "<tbody>" + T.map(t => {
    const L = t.latest, gl = gLatest(t);
    return `<tr><td>${esc(t.name)}</td><td class="n">${esc(t.fy)}</td>` +
      (hasRev ? `<td class="n">${f0(t.rev[1])}</td><td class="${cls(pct(t.rev[1], t.rev[0]))}">${pctTxt(pct(t.rev[1], t.rev[0]))}</td>` : "") +
      `<td class="${t.np[0] < 0 ? "n down" : "n"}">${f0(t.np[0])}</td><td class="${t.np[1] < 0 ? "n down" : "n"}">${f0(t.np[1])}</td><td class="${cls(gFY(t))}">${gFY(t) == null ? "loss" : pctTxt(gFY(t))}</td>` +
      (hasRev ? `<td class="n">${f1(margin(t, 1))}%</td>` : "") +
      `<td class="n">${L ? esc(L.lbl) : "–"}</td><td class="${L && L.np[1] < 0 ? "n down" : "n"}">${L ? f0(L.np[1]) : "–"}</td><td class="${cls(gl)}">${L && gl == null ? "from a loss" : pctTxt(gl)}</td></tr>`;
  }).join("") + "</tbody>";
  $("#fullNotes").innerHTML = T.filter(t => t.note).map(t => `<b>${esc(t.short || t.name)}:</b> ${t.note}`).join("<br>");
})();

// ---------- extra table (sector-specific) ----------
if (P.extra) {
  $("#tExtra").innerHTML = `<thead><tr>${P.extra.head.map(h => `<th>${h}</th>`).join("")}</tr></thead><tbody>${P.extra.rows.map(r => `<tr>${r.map((c, i) => `<td class="${i ? (c === "–" ? "na" : "n") : ""}">${c}</td>`).join("")}</tr>`).join("")}</tbody>`;
}

// ---------- levers and risks ----------
$("#lev").innerHTML = P.levers.map(([n, items, q]) => `<div><h3>${n}</h3><ul>${items.map(i => `<li>${i}</li>`).join("")}</ul><p class="q">${q}</p></div>`).join("");
$("#tRisk").innerHTML = `<thead><tr><th>Company</th><th>Main risk</th><th>Number to watch</th></tr></thead><tbody>` + P.risks.map(([a, b, c]) => `<tr><td>${a}</td><td>${b}</td><td>${c}</td></tr>`).join("") + `</tbody>`;
})();
