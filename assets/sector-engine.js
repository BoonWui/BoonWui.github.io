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
      const a = x(Math.min(0, v)), b = x(Math.max(0, v)), neg = v < 0 && opt.redNeg, col = neg ? "var(--dn)" : opt.colors[j];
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
