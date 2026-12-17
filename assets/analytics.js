// "Analysis by role" section: BI analyst (what happened) -> data analyst (why) -> data scientist (what next).
// Reads window.QTR (same data as quarters.js) and inserts after the quarterly section.
(function () {
  const Q = window.QTR; if (!Q || !Q.items || Q.items.length < 2) return;
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const lab = d => MON[+d.slice(5, 7) - 1] + " " + d.slice(2, 4);
  const sum = a => a.reduce((x, y) => x + y, 0), mean = a => sum(a) / a.length;
  const sd = a => { const m = mean(a); return Math.sqrt(sum(a.map(x => (x - m) ** 2)) / Math.max(1, a.length - 1)); };
  const f0 = v => v == null || !isFinite(v) ? "–" : Math.abs(v) >= 100 ? Math.round(v).toLocaleString("en-US") : v.toFixed(1);
  const sg = (v, dp = 1) => v == null || !isFinite(v) ? "–" : (v >= 0 ? "+" : "") + v.toFixed(dp);
  const pc = (a, b) => b > 0 ? (a / b - 1) * 100 : null;
  const cls = v => v == null || !isFinite(v) ? "" : v >= 0 ? "up" : "dn";
  const ols = (x, y) => { const mx = mean(x), my = mean(y); let sxy = 0, sxx = 0, syy = 0; x.forEach((xi, i) => { sxy += (xi - mx) * (y[i] - my); sxx += (xi - mx) ** 2; syy += (y[i] - my) ** 2; });
    const b = sxx ? sxy / sxx : 0, a = my - b * mx, r = sxx && syy ? sxy / Math.sqrt(sxx * syy) : 0;
    const res = y.map((v, i) => v - a - b * x[i]), s2 = sum(res.map(e => e * e)) / Math.max(1, x.length - 2);
    return { a, b, r, r2: r * r, se: sxx ? Math.sqrt(s2 / sxx) : 0, s: Math.sqrt(s2) }; };
  const Phi = z => { const t = 1 / (1 + 0.2316419 * Math.abs(z)), d = 0.3989423 * Math.exp(-z * z / 2), p = d * t * (0.3193815 + t * (-0.3565638 + t * (1.781478 + t * (-1.821256 + t * 1.330274)))); return z > 0 ? 1 - p : p; };
  let seed = 7; const rnd = () => { seed = (seed * 16807) % 2147483647; return (seed - 1) / 2147483646; };
  const gauss = () => { let u = 0, v = 0; while (!u) u = rnd(); while (!v) v = rnd(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v); };
  const I = Q.items, n = I[0].ni.length, t = [...Array(n).keys()], hasRev = it => it.rev && it.rev.length === n && it.rev.every(v => v > 0);
  const BLUE = "var(--c4, #2d64a8)", GREY = "var(--c3, #94a3b8)", RED = "var(--dn, #c0392b)";
  const SEAS = ["January–March", "April–June", "July–September", "October–December"];
  const ttm = (a, end) => sum(a.slice(end - 4, end));

  // ======================= 1. BI ANALYST: what happened =======================
  const K = I.map(it => {
    const y = it.ni, L = y[n - 1], t1 = ttm(y, n), t0 = ttm(y, n - 4), m1 = hasRev(it) ? L / it.rev[n - 1] * 100 : null, m0 = hasRev(it) ? y[n - 5] / it.rev[n - 5] * 100 : null;
    return { it, L, qoq: pc(L, y[n - 2]), yoy: pc(L, y[n - 5]), t1, t0, tg: pc(t1, t0), m1, mpp: m1 != null && m0 != null ? m1 - m0 : null };
  });
  const T1 = sum(K.map(k => k.t1)), T0 = sum(K.map(k => k.t0));
  K.forEach(k => { k.sh1 = T1 > 0 ? k.t1 / T1 * 100 : null; k.sh0 = T0 > 0 ? k.t0 / T0 * 100 : null; });
  const pos = K.filter(k => k.t1 > 0), hhi = pos.length ? sum(pos.map(k => (k.t1 / sum(pos.map(x => x.t1)) * 100) ** 2)) : null;
  const kpiRows = K.map(k => `<tr><td>${esc(k.it.name)}</td><td class="n">${lab(k.it.d[n - 1])}</td><td class="n">${f0(k.L)}</td><td class="n ${cls(k.qoq)}">${k.qoq == null ? "–" : sg(k.qoq, 0) + "%"}</td><td class="n ${cls(k.yoy)}">${k.yoy == null ? "–" : sg(k.yoy, 0) + "%"}</td><td class="n">${f0(k.t1)}</td><td class="n ${cls(k.tg)}">${k.tg == null ? "–" : sg(k.tg, 0) + "%"}</td><td class="n">${k.m1 == null ? "–" : k.m1.toFixed(1) + "%"}</td><td class="n ${cls(k.mpp)}">${k.mpp == null ? "–" : sg(k.mpp) + " pts"}</td><td class="n">${k.sh1 == null ? "–" : k.sh1.toFixed(0) + "%"}</td><td class="n ${k.sh1 == null || k.sh0 == null ? "" : cls(k.sh1 - k.sh0)}">${k.sh1 == null || k.sh0 == null ? "–" : sg(k.sh1 - k.sh0) + " pts"}</td></tr>`).join("");
  let WFB = 0;
  const wf = (() => {
    const steps = [{ l: "Year before", v: T0, tot: true }, ...K.slice().sort((a, b) => (b.t1 - b.t0) - (a.t1 - a.t0)).map(k => ({ l: k.it.name, v: k.t1 - k.t0 })), { l: "Last 4 quarters", v: T1, tot: true }];
    let run = 0; const lv = []; steps.forEach(s => { run = s.tot ? s.v : run + s.v; lv.push(run); });
    const mn = Math.min(...lv), mxl = Math.max(...lv), base = mn > 0 ? Math.max(0, mn - Math.max(mxl - mn, mxl * 0.02) * 1.5) : Math.min(0, mn);
    run = 0; const bars = steps.map(s => { if (s.tot) { run = s.v; return { ...s, a: base, b: s.v }; } const a = run; run += s.v; return { ...s, a, b: run }; });
    const lo = Math.min(base, ...bars.map(b => Math.min(b.a, b.b))), hi = Math.max(...bars.map(b => Math.max(b.a, b.b))), W = 760, H = 220, P = 26, bw = (W - 20) / bars.length;
    const y = v => P + (hi - v) / ((hi - lo) || 1) * (H - P - 40);
    WFB = base;
    return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Profit bridge">${bars.map((b, i) => { const x = 10 + i * bw, top = y(Math.max(b.a, b.b)), h = Math.max(1.5, Math.abs(y(b.a) - y(b.b)));
      const c = b.tot ? (i === 0 ? GREY : BLUE) : b.v >= 0 ? BLUE : RED, lbl = b.tot ? f0(b.v) : sg(b.v, 0);
      return `<rect x="${(x + 6).toFixed(1)}" y="${top.toFixed(1)}" width="${(bw - 12).toFixed(1)}" height="${h.toFixed(1)}" rx="3" fill="${c}" opacity="${b.tot ? 1 : 0.85}"/><text x="${(x + bw / 2).toFixed(1)}" y="${(top - 5).toFixed(1)}" text-anchor="middle" font-size="11" font-family="var(--mono)" fill="var(--ink-2)">${lbl}</text><text x="${(x + bw / 2).toFixed(1)}" y="${H - 22}" text-anchor="middle" font-size="11" fill="var(--muted)">${esc(b.l.length > 13 ? b.l.slice(0, 12) + "…" : b.l)}</text>`; }).join("")}</svg>`;
  })();
  const NB = [];
  const ch = pc(T1, T0);
  if (ch != null) NB.push(`<b>Group profit:</b> the last four quarters total ${f0(T1)}, <span class="${cls(ch)}">${sg(ch, 1)}%</span> on the four before. ${K.filter(k => k.tg > 0).length} of ${K.length} companies grew.`);
  const cont = K.slice().sort((a, b) => Math.abs(b.t1 - b.t0) - Math.abs(a.t1 - a.t0))[0];
  if (cont && Math.abs(T1 - T0) > 0) NB.push(`<b>Biggest swing:</b> ${esc(cont.it.name)} moved ${sg(cont.t1 - cont.t0, 0)}, against a net change for the group of ${sg(T1 - T0, 0)}.`);
  const gain = K.filter(k => k.sh1 != null && k.sh0 != null).sort((a, b) => (b.sh1 - b.sh0) - (a.sh1 - a.sh0));
  if (gain.length > 1) NB.push(`<b>Share of profit:</b> ${esc(gain[0].it.name)} gained most (${sg(gain[0].sh1 - gain[0].sh0)} pts to ${gain[0].sh1.toFixed(0)}%), ${esc(gain[gain.length - 1].it.name)} lost most (${sg(gain[gain.length - 1].sh1 - gain[gain.length - 1].sh0)} pts).`);
  if (hhi != null) NB.push(`<b>Concentration:</b> Herfindahl index ${hhi.toFixed(0)} (out of 10,000) on profit share: ${hhi > 2500 ? "highly concentrated, one or two companies dominate the group's profit" : hhi > 1500 ? "moderately concentrated" : "spread out across the companies"}.`);
  const mg = K.filter(k => k.mpp != null).sort((a, b) => b.mpp - a.mpp);
  if (mg.length > 1) NB.push(`<b>Margins against a year ago:</b> ${mg.filter(k => k.mpp > 0).length} of ${mg.length} improved. Best ${esc(mg[0].it.name)} (${sg(mg[0].mpp)} pts), worst ${esc(mg[mg.length - 1].it.name)} (${sg(mg[mg.length - 1].mpp)} pts).`);

  // ======================= 2. DATA ANALYST: why it happened =======================
  const TR = I.map(it => {
    const y = it.ni, f = ols(t, y), fit = t.map(i => f.a + f.b * i), res = y.map((v, i) => v - fit[i]), rsd = sd(res) || 1;
    const z = res.map(r => r / rsd);
    return { it, f, fit, res, out: z.map((v, i) => ({ i, z: v })).filter(o => Math.abs(o.z) >= 1.8) };
  });
  const DEC = I.filter(hasRev).map(it => { const r1 = it.rev[n - 1], r0 = it.rev[n - 5], m1 = it.ni[n - 1] / r1, m0 = it.ni[n - 5] / r0;
    return { it, d: it.ni[n - 1] - it.ni[n - 5], vol: (r1 - r0) * m0, mar: (m1 - m0) * r1 }; });
  const OL = I.filter(hasRev).map(it => { const f = ols(it.rev, it.ni); return { it, avg: sum(it.ni) / sum(it.rev) * 100, inc: f.b * 100, r: f.r }; });
  const seas = [[], [], [], []];
  I.forEach(it => { const m = mean(it.ni); if (m <= 0 || it.ni.some(v => v < 0)) return; it.d.forEach((d, i) => seas[Math.ceil(+d.slice(5, 7) / 3) - 1].push(it.ni[i] / m * 100)); });
  const SI = seas.map(a => a.length ? mean(a) : null);
  const dif = I.map(it => it.ni.slice(1).map((v, i) => v - it.ni[i]));
  const C = I.map((_, a) => I.map((_, b) => a === b ? 1 : ols(dif[a], dif[b]).r));
  const pairs = []; I.forEach((_, a) => I.forEach((_, b) => { if (b > a) pairs.push({ a, b, r: C[a][b] }); })); pairs.sort((x, y) => y.r - x.r);
  const zs = vals => { const v = vals.filter(x => x != null); if (v.length < 3) return vals.map(() => null); const m = mean(v), s = sd(v) || 1; return vals.map(x => x == null ? null : (x - m) / s); };
  const MQ = K.map(k => k.m1), MO = K.map(k => k.tg), zM = zs(MQ), zG = zs(MO);

  const decRows = DEC.map(d => { const big = Math.abs(d.vol) >= Math.abs(d.mar);
    return `<tr><td>${esc(d.it.name)}</td><td class="n">${lab(d.it.d[n - 5])} → ${lab(d.it.d[n - 1])}</td><td class="n ${cls(d.d)}">${sg(d.d, 0)}</td><td class="n ${cls(d.vol)}">${sg(d.vol, 0)}</td><td class="n ${cls(d.mar)}">${sg(d.mar, 0)}</td><td class="tx">${big ? (d.vol >= 0 ? "Mostly more sales" : "Mostly lower sales") : (d.mar >= 0 ? "Mostly a better margin (prices or costs)" : "Mostly a thinner margin (prices or costs)")}</td></tr>`; }).join("");
  const olRows = OL.map(o => `<tr><td>${esc(o.it.name)}</td><td class="n">${o.avg.toFixed(1)}%</td><td class="n">${Math.abs(o.r) < 0.3 ? "–" : o.inc.toFixed(1) + "%"}</td><td class="n">${o.r.toFixed(2)}</td><td class="tx">${Math.abs(o.r) < 0.3 ? "Profit doesn't follow revenue: costs, prices or one-offs drive it" : o.inc > o.avg * 1.2 ? "Operating leverage: extra revenue earns more than average" : o.inc < o.avg * 0.8 ? "Extra revenue earns less than average" : "Extra revenue earns about the average margin"}</td></tr>`).join("");
  const sW = 420, sH = 150, sT = 20, bw = 70, smx = Math.max(130, ...SI.filter(v => v != null));
  const seasSvg = `<svg viewBox="0 ${-sT} ${sW} ${sH + 24 + sT}" role="img" aria-label="Seasonality index">${SI.map((v, i) => { if (v == null) return ""; const h = v / smx * sH, x = 30 + i * (bw + 25);
    return `<rect x="${x}" y="${sH - h}" width="${bw}" height="${h}" rx="4" fill="${v >= 100 ? BLUE : GREY}"/><text x="${x + bw / 2}" y="${sH - h - 5}" text-anchor="middle" font-size="12" font-family="var(--mono)" fill="var(--ink-2)">${v.toFixed(0)}</text><text x="${x + bw / 2}" y="${sH + 16}" text-anchor="middle" font-size="12" fill="var(--muted)">${["Jan–Mar", "Apr–Jun", "Jul–Sep", "Oct–Dec"][i]}</text>`; }).join("")}<line x1="20" x2="${sW - 10}" y1="${sH - 100 / smx * sH}" y2="${sH - 100 / smx * sH}" stroke="var(--ink-2)" stroke-dasharray="4 3"/></svg>`;
  const cell = r => { const a = Math.min(1, Math.abs(r)); return r >= 0 ? `rgba(45,100,168,${(0.12 + a * 0.75).toFixed(2)})` : `rgba(192,57,43,${(0.12 + a * 0.75).toFixed(2)})`; };
  const heat = `<table class="hm"><thead><tr><th></th>${I.map(it => `<th>${esc(it.name)}</th>`).join("")}</tr></thead><tbody>${I.map((it, a) => `<tr><td>${esc(it.name)}</td>${I.map((_, b) => `<td style="background:${a === b ? "var(--line)" : cell(C[a][b])};color:${Math.abs(C[a][b]) > 0.55 && a !== b ? "#fff" : "inherit"}">${a === b ? "" : C[a][b].toFixed(2)}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
  const peerRows = I.map((it, i) => `<tr><td>${esc(it.name)}</td><td class="n">${MQ[i] == null ? "–" : MQ[i].toFixed(1) + "%"}</td><td class="n ${cls(zM[i])}">${sg(zM[i])}</td><td class="n">${MO[i] == null ? "–" : sg(MO[i], 0) + "%"}</td><td class="n ${cls(zG[i])}">${sg(zG[i])}</td><td class="tx">${zM[i] == null || zG[i] == null ? "–" : zM[i] >= 0 && zG[i] >= 0 ? "Better margin and faster growth than peers" : zM[i] >= 0 ? "Better margin, slower growth" : zG[i] >= 0 ? "Thinner margin, faster growth" : "Behind peers on both"}</td></tr>`).join("");
  const outs = TR.flatMap(x => x.out.map(o => ({ x, o }))).sort((a, b) => Math.abs(b.o.z) - Math.abs(a.o.z));
  const ND = [];
  const dv = DEC.filter(d => Math.abs(d.d) > 0), dm = dv.filter(d => Math.abs(d.mar) > Math.abs(d.vol));
  if (dv.length) ND.push(`<b>Margin or sales?</b> For ${dm.length} of ${dv.length} companies, the year-on-year change in the latest quarter came mainly from margin (selling prices and costs), not sales${dm.length ? ": " + dm.map(d => esc(d.it.name)).join(", ") : ""}.`);
  const lev = OL.filter(o => Math.abs(o.r) >= 0.3 && o.inc > o.avg * 1.2).map(o => `${esc(o.it.name)} (${o.inc.toFixed(0)}% on extra revenue vs ${o.avg.toFixed(0)}% average)`);
  if (lev.length) ND.push(`<b>Operating leverage:</b> ${lev.join(", ")}. Extra revenue lifts profit more than proportionally, because fixed costs are already covered.`);
  const unl = OL.filter(o => Math.abs(o.r) < 0.3).map(o => esc(o.it.name));
  if (unl.length) ND.push(`<b>Revenue doesn't explain profit</b> for ${unl.join(", ")}: watch margins, provisions and one-offs, not just sales.`);
  const sv = SI.map((v, i) => ({ v, i })).filter(o => o.v != null).sort((a, b) => b.v - a.v);
  if (sv.length === 4 && sv[0].v - sv[3].v > 12) ND.push(`<b>Seasonality:</b> ${SEAS[sv[0].i]} quarters are typically strongest (index ${sv[0].v.toFixed(0)}), ${SEAS[sv[3].i]} weakest (${sv[3].v.toFixed(0)}). Compare a quarter with the same quarter a year earlier.`);
  else if (sv.length) ND.push(`<b>Little seasonality:</b> no quarter is consistently much stronger, so quarter-on-quarter changes mean more here.`);
  if (pairs.length) { const hi = pairs[0], lo = pairs[pairs.length - 1]; ND.push(`<b>Who moves together:</b> ${esc(I[hi.a].name)} and ${esc(I[hi.b].name)} (correlation ${hi.r.toFixed(2)}) react to the same drivers.${lo.r < 0.2 ? ` ${esc(I[lo.a].name)} and ${esc(I[lo.b].name)} move least alike (${lo.r.toFixed(2)}).` : ""}`); }
  if (outs.length) ND.push(`<b>Unusual quarters:</b> ${outs.slice(0, 4).map(o => `${esc(o.x.it.name)} ${lab(o.x.it.d[o.o.i])} (${f0(o.x.it.ni[o.o.i])} against a trend of about ${f0(o.x.fit[o.o.i])})`).join("; ")}. Usually one-off gains, write-downs or revaluations.`);

  // ======================= 3. DATA SCIENTIST: what next =======================
  const mk = y => { let S = 0; for (let i = 0; i < y.length; i++) for (let j = i + 1; j < y.length; j++) S += Math.sign(y[j] - y[i]);
    const N = y.length, v = N * (N - 1) * (2 * N + 5) / 18, z = S > 0 ? (S - 1) / Math.sqrt(v) : S < 0 ? (S + 1) / Math.sqrt(v) : 0; return { S, z, p: 2 * (1 - Phi(Math.abs(z))) }; };
  const holt = (y, alpha = 0.5, beta = 0.3, phi = 0.9) => { let l = y[0], b = y.length > 1 ? y[1] - y[0] : 0;
    for (let i = 1; i < y.length; i++) { const lp = l; l = alpha * y[i] + (1 - alpha) * (l + phi * b); b = beta * (l - lp) + (1 - beta) * phi * b; }
    return h => { let s = 0, p = 1; for (let k = 1; k <= h; k++) { p *= phi; s += p; } return l + s * b; }; };
  const holtBest = y => { let best = null; for (const a of [0.2, 0.4, 0.6, 0.8]) for (const bt of [0.1, 0.3]) { let e = 0; for (let k = 3; k < y.length; k++) e += (holt(y.slice(0, k), a, bt)(1) - y[k]) ** 2; if (!best || e < best.e) best = { e, a, bt }; } return best; };
  const MODELS = [
    ["Last quarter", (y, h) => y[y.length - 1]],
    ["Same quarter last year", (y, h) => y.length >= 4 ? y[y.length - 4 + ((h - 1) % 4)] : y[y.length - 1]],
    ["Average of last 4", (y, h) => mean(y.slice(-4))],
    ["Straight-line trend", (y, h) => { const f = ols([...y.keys()], y); return f.a + f.b * (y.length - 1 + h); }],
    ["Damped trend (Holt)", (y, h) => { const p = y.length >= 5 ? holtBest(y) : { a: 0.5, bt: 0.3 }; return holt(y, p.a, p.bt)(h); }],
    ["Seasonal + trend", (y, h) => { if (y.length < 6) return y[y.length - 1]; const f = ols([...y.keys()], y); const r = y.map((v, i) => v - f.a - f.b * i), s = [0, 1, 2, 3].map(q => { const v = r.filter((_, i) => i % 4 === q); return v.length ? mean(v) : 0; }); const k = y.length - 1 + h; return f.a + f.b * k + s[k % 4]; }]
  ];
  const DS = I.map((it, idx) => {
    const y = it.ni, scale = mean(y.map(Math.abs)) || 1;
    const bt = MODELS.map(([name, fn]) => { const e = []; for (let k = 5; k < n; k++) e.push(fn(y.slice(0, k), 1) - y[k]); return { name, fn, e, mae: mean(e.map(Math.abs)), rmse: Math.sqrt(mean(e.map(x => x * x))) }; });
    const naive = bt[0].mae, best = bt.slice().sort((a, b) => a.mae - b.mae)[0], fc = best.fn(y, 1), w = 1.28 * Math.max(best.rmse, scale * 0.03);
    const trend = mk(y), f = ols(t, y);
    const errs = best.e.concat(TR[idx].res), base = [1, 2, 3, 4].map(h => best.fn(y, h)), last4 = ttm(y, n), N = 4000, sims = [];
    seed = 11 + idx;
    for (let s = 0; s < N; s++) { const db = gauss() * f.se; let tot = 0; for (let h = 1; h <= 4; h++) tot += base[h - 1] + db * h + errs[Math.floor(rnd() * errs.length)]; sims.push(tot); }
    sims.sort((a, b) => a - b); const q = p => sims[Math.floor(p * (N - 1))];
    return { it, bt, best, skill: naive > 0 ? (1 - best.mae / naive) * 100 : 0, fc, lo: fc - w, hi: fc + w, mae: best.mae / scale * 100, trend, slope: f.b, se: f.se, last4,
      pUp: sims.filter(v => v > last4).length / N, p10: q(0.1), p50: q(0.5), p90: q(0.9), pLoss: sims.filter(v => v < 0).length / N };
  });
  const sig = d => d.trend.p < 0.05 ? (d.trend.S > 0 ? "Significant uptrend" : "Significant downtrend") : d.trend.p < 0.15 ? (d.trend.S > 0 ? "Weak uptrend" : "Weak downtrend") : "No real trend";
  const trRows = DS.map(d => `<tr><td>${esc(d.it.name)}</td><td class="n">${d.trend.S}</td><td class="n">${d.trend.z.toFixed(2)}</td><td class="n">${d.trend.p < 0.001 ? "<0.001" : d.trend.p.toFixed(3)}</td><td class="n">${sg(d.slope, 1)} ± ${f0(1.96 * d.se)}</td><td class="tx ${d.trend.p < 0.05 ? (d.trend.S > 0 ? "up" : "dn") : ""}">${sig(d)}</td></tr>`).join("");
  const mRows = DS.map(d => `<tr><td>${esc(d.it.name)}</td>${d.bt.map(b => `<td class="n" style="${b === d.best ? "font-weight:700;color:var(--c4)" : ""}">${f0(b.mae)}</td>`).join("")}<td class="tx">${esc(d.best.name)}</td><td class="n ${cls(d.skill)}">${sg(d.skill, 0)}%</td></tr>`).join("");
  const fRows = DS.map(d => `<tr><td>${esc(d.it.name)}</td><td class="n">${f0(d.it.ni[n - 1])}</td><td class="n"><b>${f0(d.fc)}</b></td><td class="n">${f0(d.lo)} to ${f0(d.hi)}</td><td class="tx">${esc(d.best.name)}</td><td class="n">±${d.mae.toFixed(0)}%</td></tr>`).join("");
  const mcRows = DS.map(d => `<tr><td>${esc(d.it.name)}</td><td class="n">${f0(d.last4)}</td><td class="n">${f0(d.p10)}</td><td class="n"><b>${f0(d.p50)}</b></td><td class="n">${f0(d.p90)}</td><td class="n ${d.pUp >= 0.5 ? "up" : "dn"}">${(d.pUp * 100).toFixed(0)}%</td><td class="n">${d.pLoss > 0.005 ? (d.pLoss * 100).toFixed(0) + "%" : "<1%"}</td></tr>`).join("");
  const pW = 760, pH = I.length * 30 + 30, pL = 170;
  const pSvg = `<svg viewBox="0 0 ${pW} ${pH}" role="img" aria-label="Chance profit grows">${[0, 25, 50, 75, 100].map(v => { const x = pL + v / 100 * (pW - pL - 60); return `<line x1="${x}" x2="${x}" y1="6" y2="${pH - 22}" stroke="${v === 50 ? "var(--ink-2)" : "var(--line)"}" ${v === 50 ? 'stroke-dasharray="4 3"' : ""}/><text x="${x}" y="${pH - 6}" text-anchor="middle" font-size="11" font-family="var(--mono)" fill="var(--muted)">${v}%</text>`; }).join("")}${DS.slice().sort((a, b) => b.pUp - a.pUp).map((d, i) => { const y = 8 + i * 30, w = d.pUp * (pW - pL - 60);
    return `<text x="${pL - 8}" y="${y + 15}" text-anchor="end" font-size="12" fill="var(--ink-2)">${esc(d.it.name)}</text><rect x="${pL}" y="${y + 3}" width="${Math.max(1.5, w).toFixed(1)}" height="18" rx="3" fill="${d.pUp >= 0.5 ? BLUE : RED}"/><text x="${(pL + w + 6).toFixed(1)}" y="${y + 16}" font-size="11" font-family="var(--mono)" fill="var(--ink-2)">${(d.pUp * 100).toFixed(0)}%</text>`; }).join("")}</svg>`;
  const NS = [];
  const sigU = DS.filter(d => d.trend.p < 0.05 && d.trend.S > 0).map(d => esc(d.it.name)), sigD = DS.filter(d => d.trend.p < 0.05 && d.trend.S < 0).map(d => esc(d.it.name)), none = DS.filter(d => d.trend.p >= 0.15).map(d => esc(d.it.name));
  NS.push(`<b>Is the trend real?</b> ${sigU.length ? `Statistically significant uptrend (Mann-Kendall test, 95% confidence): ${sigU.join(", ")}.` : "No company has a statistically significant uptrend over eight quarters."}${sigD.length ? ` Significant downtrend: ${sigD.join(", ")}.` : ""}${none.length ? ` No trend that can be told apart from noise: ${none.join(", ")}.` : ""}`);
  const skilled = DS.filter(d => d.skill > 15).map(d => `${esc(d.it.name)} (${esc(d.best.name.toLowerCase())}, ${d.skill.toFixed(0)}% better)`), unskilled = DS.filter(d => d.skill <= 0).map(d => esc(d.it.name));
  NS.push(`<b>Which forecasts can be trusted:</b> ${skilled.length ? `a model clearly beats "same as last quarter" for ${skilled.join(", ")}.` : "no model clearly beats a simple \"same as last quarter\" guess."}${unskilled.length ? ` For ${unskilled.join(", ")}, nothing beats the naive guess: on this data profit behaves close to a random walk.` : ""}`);
  const mc = DS.slice().sort((a, b) => b.pUp - a.pUp);
  NS.push(`<b>Monte Carlo, next four quarters:</b> the highest chance of beating the last four quarters' profit is ${esc(mc[0].it.name)} (${(mc[0].pUp * 100).toFixed(0)}%), the lowest ${esc(mc[mc.length - 1].it.name)} (${(mc[mc.length - 1].pUp * 100).toFixed(0)}%).${DS.some(d => d.pLoss > 0.05) ? ` A loss over the next four quarters is a real risk (5%+) for ${DS.filter(d => d.pLoss > 0.05).map(d => `${esc(d.it.name)} (${(d.pLoss * 100).toFixed(0)}%)`).join(", ")}.` : ""}`);
  const wide = DS.filter(d => d.p50 > 0).sort((a, b) => (b.p90 - b.p10) / b.p50 - (a.p90 - a.p10) / a.p50)[0];
  if (wide) NS.push(`<b>Most uncertain outlook:</b> ${esc(wide.it.name)}, with a 10–90% range of ${f0(wide.p10)} to ${f0(wide.p90)} over the next four quarters. Treat any single-number forecast for it with caution.`);

  // ======================= render =======================
  const host = document.createElement("section"); host.className = "card dsec";
  const th = a => `<thead><tr>${a.map(([h, c]) => `<th${c ? ` class="${c}"` : ""}>${h}</th>`).join("")}</tr></thead>`;
  host.innerHTML = `<style>
    .dsec h3 { margin: 18px 0 6px; font: 700 16px var(--display); }
    .dsec .hm { border-collapse: separate; border-spacing: 2px; } .dsec .hm td, .dsec .hm th { text-align: center; font: 500 11px var(--mono); padding: 6px 4px; border: 0; min-width: 54px; }
    .dsec .hm td:first-child, .dsec .hm th { text-align: left; font-weight: 600; }
    .dsec td.tx, .dsec th.tx { text-align: left; white-space: normal; font-family: inherit; min-width: 130px; }
    .dsec .up { color: var(--c4); } .dsec .dn { color: var(--dn); } .dsec .two svg { max-width: 460px; } .dsec svg { width: 100%; height: auto; }
    .dsec .roles { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin: 12px 0 6px; }
    .dsec .roles button { text-align: left; padding: 10px 12px; border-radius: 12px; border: 1px solid var(--line); background: var(--surface); color: var(--ink); cursor: pointer; font: 700 14px var(--display); }
    .dsec .roles button span { display: block; font: 400 12px var(--body, inherit); color: var(--muted); margin-top: 2px; }
    .dsec .roles button[aria-selected="true"] { background: var(--c4, #2d64a8); border-color: transparent; color: #fff; } .dsec .roles button[aria-selected="true"] span { color: #e2e8f0; }
    .dsec .lvl { display: inline-block; font: 600 11px var(--mono); padding: 2px 8px; border-radius: 999px; background: var(--line); color: var(--ink-2); margin-top: 8px; }
    @media (max-width: 640px) { .dsec .roles { grid-template-columns: 1fr; } }
  </style>
  <h2>Analysis by role: BI analyst → data analyst → data scientist</h2>
  <p class="sub">The same eight quarters, read three ways, as an in-house team would: a BI analyst reports <b>what happened</b>, a data analyst explains <b>why</b>, a data scientist tests <b>what is likely next</b> and how sure we can be. Units as in the quarterly section above.</p>
  <div class="roles" role="tablist">
    <button type="button" role="tab" data-r="0" aria-selected="true">1 · BI analyst<span>What happened: KPIs, variances, profit bridge, share</span></button>
    <button type="button" role="tab" data-r="1" aria-selected="false">2 · Data analyst<span>Why: sales vs margin, leverage, seasonality, links</span></button>
    <button type="button" role="tab" data-r="2" aria-selected="false">3 · Data scientist<span>What next: trend tests, model backtests, Monte Carlo</span></button>
  </div>

  <div class="rp" data-r="0">
    <span class="lvl">Descriptive</span>
    <h3>Key findings</h3><ul class="take">${NB.map(x => `<li>${x}</li>`).join("")}</ul>
    <h3>KPI scorecard</h3>
    <p class="sub">Latest quarter against the quarter before (QoQ) and the same quarter a year earlier (YoY); the last four quarters (TTM, trailing twelve months) against the four before; margin and its change in percentage points; each company's share of the group's TTM profit.</p>
    <div class="scroll"><table>${th([["Company"], ["Latest quarter"], ["Profit"], ["QoQ"], ["YoY"], ["TTM profit"], ["TTM change"], ["Margin"], ["Margin vs year ago"], ["Profit share"], ["Share change"]])}<tbody>${kpiRows}</tbody></table></div>
    <h3>Profit bridge: from the four quarters before to the last four</h3>
    <p class="sub">A variance waterfall. Grey is the four quarters before; each bar is one company's change (blue added, red took away); the final blue bar is the last four quarters.${WFB > 0 ? ` The scale starts at ${f0(WFB)}, not zero, so the changes are visible.` : ""}</p>
    <div class="chart">${wf}</div>
  </div>

  <div class="rp" data-r="1" hidden>
    <span class="lvl">Diagnostic</span>
    <h3>Key findings</h3><ul class="take">${ND.map(x => `<li>${x}</li>`).join("")}</ul>
    ${DEC.length ? `<h3>Why profit changed: more sales or a better margin?</h3>
    <p class="sub">Price-volume style decomposition of the year-on-year change in the latest quarter. <b>From sales</b> = change in revenue × last year's margin. <b>From margin</b> = change in margin × this year's revenue. The two add up to the total change.</p>
    <div class="scroll"><table>${th([["Company"], ["Quarters compared"], ["Profit change"], ["From sales"], ["From margin"], ["Main driver", "tx"]])}<tbody>${decRows}</tbody></table></div>
    <h3>Operating leverage: what extra revenue is worth</h3>
    <p class="sub">Regression of quarterly profit on quarterly revenue. <b>Incremental margin</b> = extra profit per extra RM100 of revenue. <b>Link</b> = correlation between revenue and profit.</p>
    <div class="scroll"><table>${th([["Company"], ["Average margin"], ["Incremental margin"], ["Link"], ["Reading", "tx"]])}<tbody>${olRows}</tbody></table></div>` : ""}
    <div class="two"><div><h3>Seasonality</h3><p class="sub">Average profit in each calendar quarter as an index (100 = a company's average quarter), across companies without loss quarters. Blue is above average.</p>${SI.some(v => v != null) ? seasSvg : "<p class='note'>Not enough loss-free data.</p>"}</div>
    <div><h3>Who moves together</h3><p class="sub">Correlation of quarter-on-quarter profit changes (−1 to 1). Blue: together. Red: opposite. Seven changes each, so read only strong values.</p><div class="scroll">${heat}</div></div></div>
    <h3>Against peers</h3>
    <p class="sub">Z-scores: standard deviations above (+) or below (−) the average of this page's companies, on latest-quarter margin and TTM profit growth.</p>
    <div class="scroll"><table>${th([["Company"], ["Latest margin"], ["Margin vs peers"], ["TTM growth"], ["Growth vs peers"], ["Position", "tx"]])}<tbody>${peerRows}</tbody></table></div>
  </div>

  <div class="rp" data-r="2" hidden>
    <span class="lvl">Predictive</span>
    <h3>Key findings</h3><ul class="take">${NS.map(x => `<li>${x}</li>`).join("")}</ul>
    <h3>Is the trend statistically real?</h3>
    <p class="sub">Mann-Kendall test: counts how often a later quarter beats an earlier one (S, from −28 to +28 over eight quarters). The p-value is the chance of a pattern this strong if profit were only noise; below 0.05 counts as significant. Slope is the straight-line change per quarter with its 95% confidence interval.</p>
    <div class="scroll"><table>${th([["Company"], ["S"], ["z"], ["p-value"], ["Slope per quarter"], ["Verdict", "tx"]])}<tbody>${trRows}</tbody></table></div>
    <h3>Model backtest: which forecasting method works best?</h3>
    <p class="sub">Walk-forward test: each model forecasts quarters 6, 7 and 8 using only the quarters before them, as if in real time. Numbers are the mean absolute error (lower is better); each company's best model is in blue. <b>Skill</b> = how much better the best model is than "same as last quarter".</p>
    <div class="scroll"><table>${th([["Company"], ...MODELS.map(m => [m[0]]), ["Best model", "tx"], ["Skill"]])}<tbody>${mRows}</tbody></table></div>
    <h3>Next-quarter forecast</h3>
    <p class="sub">From each company's best model. The range is an 80% interval from that model's backtest errors. Typical error is the backtest error as a share of an average quarter.</p>
    <div class="scroll"><table>${th([["Company"], ["Latest quarter"], ["Forecast"], ["80% range"], ["Model", "tx"], ["Typical error"]])}<tbody>${fRows}</tbody></table></div>
    <h3>Monte Carlo: the next four quarters</h3>
    <p class="sub">4,000 simulated paths per company: the best model's path, plus random draws from its past errors, plus uncertainty in the trend slope. P10 / P50 / P90 are the pessimistic, middle and optimistic outcomes (one path in ten ends below P10).</p>
    <div class="scroll"><table>${th([["Company"], ["Last 4 quarters"], ["P10"], ["P50"], ["P90"], ["Chance of growth"], ["Chance of a loss"]])}<tbody>${mcRows}</tbody></table></div>
    <h3>Chance the next four quarters beat the last four</h3>
    <div class="chart">${pSvg}</div>
    <p class="note">Eight quarters is a small sample: these models can't see one-offs, policy changes or commodity swings that haven't happened yet. Use them to rank and question, not to predict exactly. Simulations use a fixed random seed so the page shows the same numbers on each visit.</p>
  </div>
  <p class="note">${Q.note || ""}</p>`;
  const tabs = host.querySelectorAll(".roles button"), panes = host.querySelectorAll(".rp");
  tabs.forEach(b => b.addEventListener("click", () => { tabs.forEach(x => x.setAttribute("aria-selected", x === b)); panes.forEach(p => p.hidden = p.dataset.r !== b.dataset.r); }));
  const after = document.querySelector(".qsec");
  if (after) after.after(host);
})();
