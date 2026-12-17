// "Deeper analysis" section: the kind of work an in-house analyst or data scientist runs on quarterly results.
// Reads window.QTR (same data as quarters.js) and inserts after the quarterly section.
(function () {
  const Q = window.QTR; if (!Q || !Q.items || Q.items.length < 2) return;
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const lab = d => MON[+d.slice(5, 7) - 1] + " " + d.slice(2, 4);
  const sum = a => a.reduce((x, y) => x + y, 0), mean = a => sum(a) / a.length;
  const sd = a => { const m = mean(a); return Math.sqrt(sum(a.map(x => (x - m) ** 2)) / Math.max(1, a.length - 1)); };
  const f0 = v => Math.abs(v) >= 100 ? Math.round(v).toLocaleString("en-US") : v.toFixed(1);
  const sg = (v, dp = 1) => (v >= 0 ? "+" : "") + v.toFixed(dp);
  const ols = (x, y) => { const mx = mean(x), my = mean(y); let sxy = 0, sxx = 0, syy = 0; x.forEach((xi, i) => { sxy += (xi - mx) * (y[i] - my); sxx += (xi - mx) ** 2; syy += (y[i] - my) ** 2; });
    const b = sxx ? sxy / sxx : 0, a = my - b * mx, r = sxx && syy ? sxy / Math.sqrt(sxx * syy) : 0; return { a, b, r, r2: r * r }; };
  const corr = (x, y) => ols(x, y).r;
  const I = Q.items, n = I[0].ni.length, t = [...Array(n).keys()];

  // 1. trend, forecast, volatility, outliers
  const TR = I.map(it => {
    const y = it.ni, f = ols(t, y), fit = t.map(i => f.a + f.b * i), res = y.map((v, i) => v - fit[i]), rsd = sd(res) || 1;
    const m = mean(y), fc = f.a + f.b * n, z = res.map(r => r / rsd);
    const pos = y.filter(v => v > 0), cv = pos.length >= 6 ? sd(pos) / mean(pos) : null;
    let dd = 0; for (let i = 1; i < n; i++) if (y[i - 1] > 0) dd = Math.min(dd, (y[i] / y[i - 1] - 1) * 100);
    const out = z.map((v, i) => ({ i, z: v })).filter(o => Math.abs(o.z) >= 1.8);
    return { it, f, m, slopePct: m > 0 ? f.b / m * 100 : null, fc, lo: fc - rsd, hi: fc + rsd, cv, dd, out, fit };
  });
  const read = x => x.slopePct == null ? "Loss-making on average" : x.f.r2 >= 0.6 ? (x.f.b > 0 ? "Rising steadily" : "Falling steadily") : x.f.r2 >= 0.25 ? (x.f.b > 0 ? "Rising, with noise" : "Falling, with noise") : "No clear trend";

  // 2. operating leverage (incremental margin)
  const OL = I.filter(it => it.rev && it.rev.length === n).map(it => {
    const f = ols(it.rev, it.ni), avg = sum(it.ni) / sum(it.rev) * 100, inc = f.b * 100;
    return { it, avg, inc, r: f.r, el: f.b * mean(it.rev) / (mean(it.ni) || 1) };
  });

  // 3. seasonality by calendar quarter (index, 100 = company's average quarter)
  const seas = [[], [], [], []];
  I.forEach(it => { const m = mean(it.ni); if (m <= 0 || it.ni.some(v => v < 0)) return; it.d.forEach((d, i) => seas[Math.ceil(+d.slice(5, 7) / 3) - 1].push(it.ni[i] / m * 100)); });
  const SI = seas.map(a => a.length ? mean(a) : null);

  // 4. correlation of quarter-on-quarter profit changes
  const dif = I.map(it => it.ni.slice(1).map((v, i) => v - it.ni[i]));
  const C = I.map((_, a) => I.map((_, b) => a === b ? 1 : corr(dif[a], dif[b])));
  const pairs = []; I.forEach((_, a) => I.forEach((_, b) => { if (b > a) pairs.push({ a, b, r: C[a][b] }); })); pairs.sort((x, y) => y.r - x.r);

  // 5. peer z-scores (latest-quarter margin, four-quarter momentum)
  const mom = it => { const p = sum(it.ni.slice(n - 8, n - 4)); return p > 0 ? (sum(it.ni.slice(n - 4)) / p - 1) * 100 : null; };
  const mq = it => it.rev ? it.ni[n - 1] / it.rev[n - 1] * 100 : null;
  const zs = (vals) => { const v = vals.filter(x => x != null); if (v.length < 3) return vals.map(() => null); const m = mean(v), s = sd(v) || 1; return vals.map(x => x == null ? null : (x - m) / s); };
  const MQ = I.map(mq), MO = I.map(mom), zM = zs(MQ), zG = zs(MO);

  // ---------- render ----------
  const BLUE = "var(--c4, #2d64a8)", GREY = "var(--c3, #94a3b8)", RED = "var(--dn, #c0392b)";
  const trendRows = TR.map(x => `<tr><td>${esc(x.it.name)}</td><td class="n">${x.slopePct == null ? "–" : sg(x.slopePct) + "%"}</td><td class="n">${(x.f.r2 * 100).toFixed(0)}%</td><td class="tx">${read(x)}</td><td class="n">${x.cv == null ? "–" : x.cv.toFixed(2)}</td><td class="n">${x.dd < 0 ? x.dd.toFixed(0) + "%" : "none"}</td><td class="n"><b>${f0(x.fc)}</b></td><td class="n">${f0(x.lo)} to ${f0(x.hi)}</td></tr>`).join("");
  const outs = TR.flatMap(x => x.out.map(o => ({ x, o }))).sort((a, b) => Math.abs(b.o.z) - Math.abs(a.o.z));
  const olRows = OL.map(o => `<tr><td>${esc(o.it.name)}</td><td class="n">${o.avg.toFixed(1)}%</td><td class="n">${Math.abs(o.r) < 0.3 ? "–" : o.inc.toFixed(1) + "%"}</td><td class="n">${o.r.toFixed(2)}</td><td class="tx">${Math.abs(o.r) < 0.3 ? "Profit doesn't follow revenue: costs, prices or one-offs drive it" : o.inc > o.avg * 1.2 ? "Operating leverage: extra revenue earns more than average" : o.inc < o.avg * 0.8 ? "Extra revenue earns less than average (thin margin on growth)" : "Extra revenue earns about the average margin"}</td></tr>`).join("");
  const W = 420, H = 150, TOP = 20, bw = 70, mx = Math.max(130, ...SI.filter(v => v != null));
  const seasSvg = `<svg viewBox="0 ${-TOP} ${W} ${H + 24 + TOP}" role="img" aria-label="Seasonality index">${SI.map((v, i) => { if (v == null) return ""; const h = v / mx * H, x = 30 + i * (bw + 25);
    return `<rect x="${x}" y="${H - h}" width="${bw}" height="${h}" rx="4" fill="${v >= 100 ? BLUE : GREY}"/><text x="${x + bw / 2}" y="${H - h - 5}" text-anchor="middle" font-size="12" font-family="var(--mono)" fill="var(--ink-2)">${v.toFixed(0)}</text><text x="${x + bw / 2}" y="${H + 16}" text-anchor="middle" font-size="12" fill="var(--muted)">${["Jan–Mar", "Apr–Jun", "Jul–Sep", "Oct–Dec"][i]}</text>`; }).join("")}<line x1="20" x2="${W - 10}" y1="${H - 100 / mx * H}" y2="${H - 100 / mx * H}" stroke="var(--ink-2)" stroke-dasharray="4 3"/></svg>`;
  const cell = r => { const a = Math.min(1, Math.abs(r)); return r >= 0 ? `rgba(45,100,168,${(0.12 + a * 0.75).toFixed(2)})` : `rgba(192,57,43,${(0.12 + a * 0.75).toFixed(2)})`; };
  const heat = `<table class="hm"><thead><tr><th></th>${I.map(it => `<th>${esc(it.name)}</th>`).join("")}</tr></thead><tbody>${I.map((it, a) => `<tr><td>${esc(it.name)}</td>${I.map((_, b) => `<td style="background:${a === b ? "var(--line)" : cell(C[a][b])};color:${Math.abs(C[a][b]) > 0.55 && a !== b ? "#fff" : "inherit"}">${a === b ? "" : C[a][b].toFixed(2)}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
  const peerRows = I.map((it, i) => `<tr><td>${esc(it.name)}</td><td class="n">${MQ[i] == null ? "–" : MQ[i].toFixed(1) + "%"}</td><td class="n ${zM[i] == null ? "" : zM[i] >= 0 ? "up" : "dn"}">${zM[i] == null ? "–" : sg(zM[i], 1)}</td><td class="n">${MO[i] == null ? "–" : sg(MO[i], 0) + "%"}</td><td class="n ${zG[i] == null ? "" : zG[i] >= 0 ? "up" : "dn"}">${zG[i] == null ? "–" : sg(zG[i], 1)}</td><td class="tx">${zM[i] == null || zG[i] == null ? "–" : zM[i] >= 0 && zG[i] >= 0 ? "Better margin and faster growth than peers" : zM[i] >= 0 ? "Better margin, slower growth" : zG[i] >= 0 ? "Thinner margin, faster growth" : "Behind peers on both"}</td></tr>`).join("");

  // analyst notes
  const N = [], steady = TR.filter(x => x.f.b > 0 && x.f.r2 >= 0.6).map(x => esc(x.it.name)), fall = TR.filter(x => x.f.b < 0 && x.f.r2 >= 0.4).map(x => esc(x.it.name));
  if (steady.length) N.push(`<b>Clear uptrends:</b> ${steady.join(", ")}: profit rises quarter by quarter with little noise (trend explains 60%+ of the movement).`);
  if (fall.length) N.push(`<b>Clear downtrends:</b> ${fall.join(", ")}.`);
  const fcU = TR.filter(x => x.m > 0 && x.it.ni[n - 1] > 0.4 * x.m).map(x => ({ x, ch: (x.fc / x.it.ni[n - 1] - 1) * 100 })).sort((a, b) => b.ch - a.ch);
  if (fcU.length > 1) N.push(`<b>Next quarter, if the trend holds:</b> ${esc(fcU[0].x.it.name)} looks set to improve most on its latest quarter (${sg(fcU[0].ch, 0)}%), ${esc(fcU[fcU.length - 1].x.it.name)} to slip most (${sg(fcU[fcU.length - 1].ch, 0)}%). A straight-line trend is a baseline, not a forecast of one-offs.`);
  const lev = OL.filter(o => Math.abs(o.r) >= 0.3 && o.inc > o.avg * 1.2).map(o => `${esc(o.it.name)} (${o.inc.toFixed(0)}% on extra revenue vs ${o.avg.toFixed(0)}% average)`);
  if (lev.length) N.push(`<b>Operating leverage:</b> ${lev.join(", ")}. Growing revenue lifts profit more than proportionally, because fixed costs are already covered.`);
  const dec = OL.filter(o => Math.abs(o.r) < 0.3).map(o => esc(o.it.name));
  if (dec.length) N.push(`<b>Revenue doesn't explain profit</b> for ${dec.join(", ")}: costs, selling prices, provisions or one-offs move profit more than sales do. Watch margins, not just revenue.`);
  const sv = SI.map((v, i) => ({ v, i })).filter(o => o.v != null).sort((a, b) => b.v - a.v);
  if (sv.length === 4 && sv[0].v - sv[3].v > 12) N.push(`<b>Seasonality:</b> ${["January–March", "April–June", "July–September", "October–December"][sv[0].i]} quarters are typically strongest (index ${sv[0].v.toFixed(0)}) and ${["January–March", "April–June", "July–September", "October–December"][sv[3].i]} weakest (${sv[3].v.toFixed(0)}). Compare a quarter with the same quarter a year earlier, not with the quarter before.`);
  else if (sv.length) N.push(`<b>Little seasonality:</b> no quarter is consistently much stronger than another, so quarter-on-quarter changes mean more here.`);
  if (pairs.length) { const hi = pairs[0], lo = pairs[pairs.length - 1]; N.push(`<b>Who moves together:</b> ${esc(I[hi.a].name)} and ${esc(I[hi.b].name)} have the most similar quarterly swings (correlation ${hi.r.toFixed(2)}): they react to the same drivers. ${lo.r < 0.2 ? `${esc(I[lo.a].name)} and ${esc(I[lo.b].name)} move least alike (${lo.r.toFixed(2)}), so holding both spreads risk.` : ""}`); }
  if (outs.length) N.push(`<b>Unusual quarters:</b> ${outs.slice(0, 4).map(o => `${esc(o.x.it.name)} ${lab(o.x.it.d[o.o.i])} (${f0(o.x.it.ni[o.o.i])} against a trend of about ${f0(o.x.fit[o.o.i])})`).join("; ")}. Quarters this far from trend are usually one-off gains, write-downs or revaluations; analysts strip them out before judging the business.`);

  const host = document.createElement("section"); host.className = "card dsec";
  host.innerHTML = `<style>
    .dsec h3 { margin: 18px 0 6px; font: 700 16px var(--display); } .dsec h3:first-of-type { margin-top: 6px; }
    .dsec .hm { border-collapse: separate; border-spacing: 2px; } .dsec .hm td, .dsec .hm th { text-align: center; font: 500 11px var(--mono); padding: 6px 4px; border: 0; min-width: 54px; }
    .dsec .hm td:first-child, .dsec .hm th { text-align: left; font-weight: 600; } .dsec .hm thead th { writing-mode: initial; text-align: center; }
    .dsec td.tx, .dsec th.tx { text-align: left; white-space: normal; font-family: inherit; }
    .dsec .up { color: var(--c4); } .dsec .dn { color: var(--dn); } .dsec svg { max-width: 460px; width: 100%; height: auto; }
  </style>
  <h2>Deeper analysis: what an in-house analyst would run</h2>
  <p class="sub">Statistics on the last eight quarters: trend and a baseline forecast, volatility, unusual quarters, how profit responds to revenue, seasonality, which companies move together, and how far each one sits from its peers. Eight quarters is a small sample, so treat these as pointers for questions, not answers.</p>
  <h3>Analyst notes</h3><ul class="take">${N.map(x => `<li>${x}</li>`).join("")}</ul>
  <h3>Trend, volatility and next-quarter baseline</h3>
  <p class="sub">A straight line fitted through eight quarters of profit. <b>Trend</b> is the line's slope as a share of the average quarter. <b>Steadiness</b> (R²) is how much of the movement the trend explains. <b>Volatility</b> is the coefficient of variation (standard deviation ÷ average; above 0.5 is very lumpy). <b>Worst drop</b> is the biggest fall from one quarter to the next. The <b>baseline</b> extends the line one quarter; the range is ± one standard deviation of past misses (roughly two chances in three).</p>
  <div class="scroll"><table><thead><tr><th>Company</th><th>Trend per quarter</th><th>Steadiness</th><th class="tx">Reading</th><th>Volatility</th><th>Worst drop</th><th>Next-quarter baseline</th><th>Likely range</th></tr></thead><tbody>${trendRows}</tbody></table></div>
  ${OL.length ? `<h3>Operating leverage: what extra revenue is worth</h3>
  <p class="sub">A regression of quarterly profit on quarterly revenue. <b>Incremental margin</b> is the extra profit from each extra RM100 of revenue; when it is above the average margin, growth is very profitable (fixed costs are already paid). <b>Link</b> is the correlation between revenue and profit (1 = profit moves exactly with revenue; near 0 = something else drives profit).</p>
  <div class="scroll"><table><thead><tr><th>Company</th><th>Average margin</th><th>Incremental margin</th><th>Link</th><th class="tx">Reading</th></tr></thead><tbody>${olRows}</tbody></table></div>` : ""}
  <div class="two"><div><h3>Seasonality</h3><p class="sub">Average profit in each calendar quarter, as an index (100 = a company's average quarter), across the companies on this page without loss quarters. Blue is above average.</p>${SI.some(v => v != null) ? seasSvg : "<p class='note'>Not enough loss-free data.</p>"}</div>
  <div><h3>Who moves together</h3><p class="sub">Correlation of quarter-on-quarter changes in profit (−1 to 1). Blue: move together. Red: move oppositely. Pale: unrelated. Seven changes per company, so read only the strong ones.</p><div class="scroll">${heat}</div></div></div>
  <h3>Against peers</h3>
  <p class="sub">Z-scores: how many standard deviations each company sits above (+) or below (−) the average of the companies on this page, on latest-quarter margin and four-quarter momentum.</p>
  <div class="scroll"><table><thead><tr><th>Company</th><th>Latest-quarter margin</th><th>Margin vs peers</th><th>Momentum</th><th>Momentum vs peers</th><th class="tx">Position</th></tr></thead><tbody>${peerRows}</tbody></table></div>
  <p class="note">Method: ordinary least squares on eight quarters; correlations on seven quarter-on-quarter changes; z-scores within this page's companies. Units as in the quarterly section above. ${Q.note || ""}</p>`;
  const after = document.querySelector(".qsec");
  if (after) after.after(host);
})();
