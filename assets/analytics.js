// Analytics section for industry pages, in three tiers:
// Business intelligence (performance review) -> Data analytics (drivers) -> Data science (statistical outlook).
// Reads window.QTR (same data as quarters.js) and inserts after the quarterly section.
(function () {
  const Q = window.QTR; if (!Q || !Q.items || Q.items.length < 2) return;
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const lab = d => MON[+d.slice(5, 7) - 1] + " " + d.slice(2, 4);
  const qlab = d => "Q" + Math.ceil(+d.slice(5, 7) / 3) + " " + d.slice(0, 4);
  const sum = a => a.reduce((x, y) => x + y, 0), mean = a => sum(a) / a.length;
  const sd = a => { const m = mean(a); return Math.sqrt(sum(a.map(x => (x - m) ** 2)) / Math.max(1, a.length - 1)); };
  const ok = v => v != null && isFinite(v);
  const f0 = v => !ok(v) ? "–" : Math.abs(v) >= 100 ? Math.round(v).toLocaleString("en-US") : v.toFixed(1);
  const sg = (v, dp = 1) => !ok(v) ? "–" : (v >= 0 ? "+" : "−") + Math.abs(v).toFixed(dp);
  const sgp = (v, dp = 1) => !ok(v) ? "–" : sg(v, dp) + "%";
  const pc = (a, b) => b > 0 ? (a / b - 1) * 100 : null;
  const cls = v => !ok(v) ? "" : v >= 0 ? "up" : "dn";
  const ols = (x, y) => { const mx = mean(x), my = mean(y); let sxy = 0, sxx = 0, syy = 0; x.forEach((xi, i) => { sxy += (xi - mx) * (y[i] - my); sxx += (xi - mx) ** 2; syy += (y[i] - my) ** 2; });
    const b = sxx ? sxy / sxx : 0, a = my - b * mx, r = sxx && syy ? sxy / Math.sqrt(sxx * syy) : 0;
    const res = y.map((v, i) => v - a - b * x[i]), s2 = sum(res.map(e => e * e)) / Math.max(1, x.length - 2);
    return { a, b, r, r2: r * r, se: sxx ? Math.sqrt(s2 / sxx) : 0 }; };
  const Phi = z => { const t = 1 / (1 + 0.2316419 * Math.abs(z)), d = 0.3989423 * Math.exp(-z * z / 2), p = d * t * (0.3193815 + t * (-0.3565638 + t * (1.781478 + t * (-1.821256 + t * 1.330274)))); return z > 0 ? 1 - p : p; };
  let seed = 7; const rnd = () => { seed = (seed * 16807) % 2147483647; return (seed - 1) / 2147483646; };
  const gauss = () => { let u = 0, v = 0; while (!u) u = rnd(); while (!v) v = rnd(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v); };

  const I = Q.items, n = I[0].ni.length, t = [...Array(n).keys()], hasRev = it => it.rev && it.rev.length === n && it.rev.every(v => v > 0);
  const BLUE = "var(--c4, #2d64a8)", GREY = "var(--c3, #94a3b8)", RED = "var(--dn, #c0392b)", INK = "var(--ink-2, #334155)", MUT = "var(--muted, #64748b)", LINE = "var(--line, #e2e8f0)";
  const SEAS = ["Q1 (Jan–Mar)", "Q2 (Apr–Jun)", "Q3 (Jul–Sep)", "Q4 (Oct–Dec)"];
  const ttm = (a, end) => sum(a.slice(end - 4, end));
  // currencies: group totals are converted to ringgit at rough rates
  const FX = { "RM m": 1, "S$ m": 3.3, "US$ m": 4.2, "Rp bn": 0.26 };
  const units = [...new Set(I.map(it => it.unit || "RM m"))], mixed = units.length > 1, fx = it => FX[it.unit || "RM m"] || 1;
  const rm = v => !ok(v) ? "–" : Math.abs(v) >= 1000 ? "RM" + (v / 1000).toFixed(2) + "bn" : "RM" + Math.round(v).toLocaleString("en-US") + "m";
  const rmd = v => !ok(v) ? "–" : (v >= 0 ? "+" : "−") + rm(Math.abs(v));
  const uu = it => mixed ? ` <span class="u">${esc(it.unit || "RM m")}</span>` : "";
  const UNIT = mixed ? "each company's own currency" : esc(units[0]);
  const short = s => s.length > 14 ? s.slice(0, 13) + "…" : s;

  // ======================= 1. BUSINESS INTELLIGENCE =======================
  const K = I.map(it => {
    const y = it.ni, L = y[n - 1], t1 = ttm(y, n), t0 = ttm(y, n - 4), m1 = hasRev(it) ? L / it.rev[n - 1] * 100 : null, m0 = hasRev(it) ? y[n - 5] / it.rev[n - 5] * 100 : null;
    return { it, L, qoq: pc(L, y[n - 2]), yoy: pc(L, y[n - 5]), t1, t0, r1: t1 * fx(it), r0: t0 * fx(it), tg: pc(t1, t0), m1, mpp: ok(m1) && ok(m0) ? m1 - m0 : null };
  });
  const T1 = sum(K.map(k => k.r1)), T0 = sum(K.map(k => k.r0)), TG = pc(T1, T0);
  const P1 = sum(K.filter(k => k.r1 > 0).map(k => k.r1)), P0 = sum(K.filter(k => k.r0 > 0).map(k => k.r0));
  K.forEach(k => { k.sh1 = k.r1 > 0 && P1 > 0 ? k.r1 / P1 * 100 : null; k.sh0 = k.r0 > 0 && P0 > 0 ? k.r0 / P0 * 100 : null; k.dsh = ok(k.sh1) && ok(k.sh0) ? k.sh1 - k.sh0 : null; });
  const pos = K.filter(k => k.r1 > 0), PT = sum(pos.map(k => k.r1)), hhi = pos.length ? sum(pos.map(k => (k.r1 / PT * 100) ** 2)) : null;
  const growers = K.filter(k => k.tg > 0).length;
  const hhiTxt = hhi == null ? "" : hhi > 2500 ? "highly concentrated" : hhi > 1500 ? "moderately concentrated" : "unconcentrated";
  const spark = y => { const W = 92, H = 24, mx = Math.max(0, ...y), mn = Math.min(0, ...y), sp = (mx - mn) || 1, bw = W / y.length, yy = v => (mx - v) / sp * H;
    return `<svg class="spk" viewBox="0 0 ${W} ${H}" aria-hidden="true">${y.map((v, i) => `<rect x="${(i * bw + 1).toFixed(1)}" y="${Math.min(yy(v), yy(0)).toFixed(1)}" width="${(bw - 2).toFixed(1)}" height="${Math.max(1, Math.abs(yy(v) - yy(0))).toFixed(1)}" rx="1" fill="${v < 0 ? RED : i === y.length - 1 ? BLUE : GREY}"/>`).join("")}</svg>`; };
  const shareBar = v => !ok(v) ? "–" : `<span class="sb"><i style="width:${Math.max(2, Math.min(100, v)).toFixed(0)}%"></i></span>${v.toFixed(0)}%`;
  const kpiRows = K.slice().sort((a, b) => b.r1 - a.r1).map(k => `<tr><td class="nm">${esc(k.it.name)}</td><td>${spark(k.it.ni)}</td><td class="n">${f0(k.L)}${uu(k.it)}</td><td class="n ${cls(k.qoq)}">${sgp(k.qoq, 0)}</td><td class="n ${cls(k.yoy)}">${sgp(k.yoy, 0)}</td><td class="n">${f0(k.t1)}</td><td class="n ${cls(k.tg)}">${sgp(k.tg, 1)}</td><td class="n">${ok(k.m1) ? k.m1.toFixed(1) + "%" : "–"}</td><td class="n ${cls(k.mpp)}">${ok(k.mpp) ? sg(k.mpp) + " pp" : "–"}</td><td class="n">${shareBar(k.sh1)}</td><td class="n ${cls(k.dsh)}">${ok(k.dsh) ? sg(k.dsh) + " pp" : "–"}</td></tr>`).join("");
  // profit bridge (waterfall, ringgit)
  const wf = (() => {
    const steps = [{ l: "Prior 4Q", v: T0, tot: true }, ...K.slice().sort((a, b) => (b.r1 - b.r0) - (a.r1 - a.r0)).map(k => ({ l: k.it.name, v: k.r1 - k.r0 })), { l: "Latest 4Q", v: T1, tot: true }];
    let run = 0; const lv = []; steps.forEach(s => { run = s.tot ? s.v : run + s.v; lv.push(run); });
    const mn = Math.min(...lv), mxl = Math.max(...lv), base = mn > 0 ? Math.max(0, mn - Math.max(mxl - mn, mxl * 0.02) * 1.5) : Math.min(0, mn);
    run = 0; const bars = steps.map(s => { if (s.tot) { run = s.v; return { ...s, a: base, b: s.v }; } const a = run; run += s.v; return { ...s, a, b: run }; });
    const lo = Math.min(base, ...bars.map(b => Math.min(b.a, b.b))), hi = Math.max(...bars.map(b => Math.max(b.a, b.b))), W = 760, H = 240, P = 28, bw = (W - 20) / bars.length;
    const y = v => P + (hi - v) / ((hi - lo) || 1) * (H - P - 44);
    let g = `<line x1="10" x2="${W - 10}" y1="${y(lo).toFixed(1)}" y2="${y(lo).toFixed(1)}" stroke="${LINE}"/>`;
    bars.forEach((b, i) => { const x = 10 + i * bw, top = y(Math.max(b.a, b.b)), h = Math.max(2, Math.abs(y(b.a) - y(b.b)));
      const c = b.tot ? (i === 0 ? GREY : BLUE) : b.v >= 0 ? BLUE : RED;
      if (i > 0) { const prev = bars[i - 1].tot ? bars[i - 1].b : bars[i - 1].b; g += `<line x1="${(x - bw + 6 + (bw - 12)).toFixed(1)}" x2="${(x + 6).toFixed(1)}" y1="${y(prev).toFixed(1)}" y2="${y(prev).toFixed(1)}" stroke="${MUT}" stroke-dasharray="2 2"/>`; }
      g += `<rect x="${(x + 6).toFixed(1)}" y="${top.toFixed(1)}" width="${(bw - 12).toFixed(1)}" height="${h.toFixed(1)}" rx="3" fill="${c}" fill-opacity="${b.tot ? 1 : 0.8}"/><text x="${(x + bw / 2).toFixed(1)}" y="${(top - 6).toFixed(1)}" text-anchor="middle" font-size="11.5" font-weight="600" font-family="var(--mono)" fill="${INK}">${b.tot ? rm(b.v) : rmd(b.v)}</text><text x="${(x + bw / 2).toFixed(1)}" y="${H - 20}" text-anchor="middle" font-size="11.5" fill="${MUT}">${esc(short(b.l))}</text>`; });
    return { svg: `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Profit bridge">${g}</svg>`, base };
  })();
  // profit mix (stacked share bars, prior vs latest)
  const mix = (() => {
    const C = K.filter(k => k.r1 > 0 && k.r0 > 0).sort((a, b) => b.r1 - a.r1); if (C.length < 2) return "";
    const PAL = ["#1e3a5f", "#2d64a8", "#5b8bc9", "#8fb0db", "#94a3b8", "#64748b", "#cbd5e1", "#475569"];
    const W = 760, L = 96, bw = W - L - 10, rows = [["Prior 4Q", "r0"], ["Latest 4Q", "r1"]];
    let g = ""; rows.forEach(([lbl, key], r) => { const tot = sum(C.map(k => k[key])), y = 8 + r * 46; let x = L;
      g += `<text x="${L - 10}" y="${y + 22}" text-anchor="end" font-size="12" font-weight="600" fill="${INK}">${lbl}</text>`;
      C.forEach((k, i) => { const w = k[key] / tot * bw, p = k[key] / tot * 100; g += `<rect x="${x.toFixed(1)}" y="${y}" width="${Math.max(0, w - 1.5).toFixed(1)}" height="34" fill="${PAL[i % PAL.length]}"><title>${esc(k.it.name)}: ${p.toFixed(1)}%</title></rect>${(() => { const full = `${short(k.it.name)} ${p.toFixed(0)}%`, txt = w > full.length * 6.4 + 14 ? full : w > 34 ? p.toFixed(0) + "%" : ""; return txt ? `<text x="${(x + 7).toFixed(1)}" y="${y + 21}" font-size="11.5" font-weight="600" style="fill:${i < 3 || i === 5 || i === 7 ? "#fff" : "#0f172a"}">${esc(txt)}</text>` : ""; })()}`; x += w; }); });
    const leg = C.map((k, i) => `<span><i style="background:${PAL[i % PAL.length]}"></i>${esc(k.it.name)}</span>`).join("");
    return `<svg viewBox="0 0 ${W} 106" role="img" aria-label="Profit mix">${g}</svg><div class="leg">${leg}</div>`;
  })();
  const best = K.filter(k => ok(k.tg)).sort((a, b) => b.tg - a.tg), mover = K.slice().sort((a, b) => Math.abs(b.r1 - b.r0) - Math.abs(a.r1 - a.r0))[0];
  const shg = K.filter(k => ok(k.dsh)).sort((a, b) => b.dsh - a.dsh), mgs = K.filter(k => ok(k.mpp)).sort((a, b) => b.mpp - a.mpp);
  const NB = [];
  if (ok(TG)) NB.push(`Aggregate net profit for the trailing four quarters (TTM) was <b>${rm(T1)}</b>, ${TG >= 0 ? "up" : "down"} <span class="${cls(TG)}">${Math.abs(TG).toFixed(1)}%</span> year on year; ${growers} of ${K.length} companies reported higher TTM earnings.`);
  if (mover && T1 !== T0) NB.push(`<b>${esc(mover.it.name)}</b> was the largest single driver of the change (${rmd(mover.r1 - mover.r0)} against a net group movement of ${rmd(T1 - T0)}).`);
  if (best.length > 1) NB.push(`Growth leadership: <b>${esc(best[0].it.name)}</b> (${sgp(best[0].tg)}) led on TTM earnings growth; <b>${esc(best[best.length - 1].it.name)}</b> (${sgp(best[best.length - 1].tg)}) trailed.`);
  if (shg.length > 1) NB.push(`Profit share shifted towards <b>${esc(shg[0].it.name)}</b> (${sg(shg[0].dsh)} pp to ${shg[0].sh1.toFixed(0)}%); <b>${esc(shg[shg.length - 1].it.name)}</b> ceded the most (${sg(shg[shg.length - 1].dsh)} pp).`);
  if (hhi != null) NB.push(`Market structure: a Herfindahl-Hirschman Index of <b>${Math.round(hhi).toLocaleString("en-US")}</b> indicates a ${hhiTxt} profit pool${hhi > 2500 ? ", dominated by one or two companies" : ""}.`);
  if (mgs.length > 1) NB.push(`Net margins expanded year on year at ${mgs.filter(k => k.mpp > 0).length} of ${mgs.length} companies; <b>${esc(mgs[0].it.name)}</b> improved most (${sg(mgs[0].mpp)} pp) and <b>${esc(mgs[mgs.length - 1].it.name)}</b> contracted most (${sg(mgs[mgs.length - 1].mpp)} pp).`);
  const tiles1 = [["Group TTM net profit", rm(T1), mixed ? "Converted to ringgit" : "Latest four quarters"], ["Year-on-year change", `<span class="${cls(TG)}">${sgp(TG)}</span>`, `${rmd(T1 - T0)}`], ["Companies growing", `${growers} / ${K.length}`, "Higher TTM profit"], ["Concentration (HHI)", hhi == null ? "–" : Math.round(hhi).toLocaleString("en-US"), hhiTxt ? hhiTxt[0].toUpperCase() + hhiTxt.slice(1) : ""]];

  // ======================= 2. DATA ANALYTICS =======================
  const TR = I.map(it => {
    const y = it.ni, f = ols(t, y), fit = t.map(i => f.a + f.b * i), res = y.map((v, i) => v - fit[i]), rsd = sd(res) || 1;
    return { it, f, fit, res, out: res.map((r, i) => ({ i, z: r / rsd })).filter(o => Math.abs(o.z) >= 1.8) };
  });
  const DEC = I.filter(hasRev).map(it => { const r1 = it.rev[n - 1], r0 = it.rev[n - 5], m1 = it.ni[n - 1] / r1, m0 = it.ni[n - 5] / r0;
    return { it, d: it.ni[n - 1] - it.ni[n - 5], vol: (r1 - r0) * m0, mar: (m1 - m0) * r1, base: Math.abs(it.ni[n - 5]) || 1 }; });
  const OL = I.filter(hasRev).map(it => { const f = ols(it.rev, it.ni); return { it, avg: sum(it.ni) / sum(it.rev) * 100, inc: f.b * 100, r: f.r }; });
  const seas = [[], [], [], []];
  I.forEach(it => { const m = mean(it.ni); if (m <= 0 || it.ni.some(v => v < 0)) return; it.d.forEach((d, i) => seas[Math.ceil(+d.slice(5, 7) / 3) - 1].push(it.ni[i] / m * 100)); });
  const SI = seas.map(a => a.length ? mean(a) : null);
  const dif = I.map(it => it.ni.slice(1).map((v, i) => v - it.ni[i]));
  const C = I.map((_, a) => I.map((_, b) => a === b ? 1 : ols(dif[a], dif[b]).r));
  const pairs = []; I.forEach((_, a) => I.forEach((_, b) => { if (b > a) pairs.push({ a, b, r: C[a][b] }); })); pairs.sort((x, y) => y.r - x.r);
  const zs = vals => { const v = vals.filter(ok); if (v.length < 3) return vals.map(() => null); const m = mean(v), s = sd(v) || 1; return vals.map(x => ok(x) ? (x - m) / s : null); };
  const zM = zs(K.map(k => k.m1)), zG = zs(K.map(k => k.tg));
  const quad = i => !ok(zM[i]) || !ok(zG[i]) ? null : zM[i] >= 0 && zG[i] >= 0 ? "Leader" : zM[i] >= 0 ? "Profitable, slower growth" : zG[i] >= 0 ? "Growing, thinner margin" : "Lagging";

  // decomposition chart: sales effect and margin effect per company, as % of the year-ago quarter's profit
  const decSvg = (() => { if (!DEC.length) return "";
    const rows = DEC.map(d => ({ d, s: d.vol / d.base * 100, m: d.mar / d.base * 100, t: d.d / d.base * 100 }));
    const ext = Math.min(150, Math.max(10, ...rows.flatMap(r => [Math.abs(r.s), Math.abs(r.m), Math.abs(r.t)]))), W = 760, L = 150, R = 64, rh = 46, H = rows.length * rh + 34, x0 = L + (W - L - R) / 2, sx = v => x0 + Math.max(-ext, Math.min(ext, v)) / ext * (W - L - R) / 2;
    let g = `<line x1="${x0}" x2="${x0}" y1="4" y2="${H - 24}" stroke="${MUT}"/>`;
    [-ext, -ext / 2, ext / 2, ext].forEach(v => { g += `<line x1="${sx(v)}" x2="${sx(v)}" y1="4" y2="${H - 24}" stroke="${LINE}"/><text x="${sx(v)}" y="${H - 8}" text-anchor="middle" font-size="10.5" font-family="var(--mono)" fill="${MUT}">${sg(v, 0)}%</text>`; });
    rows.forEach((r, i) => { const y = 6 + i * rh;
      g += `<text x="${L - 10}" y="${y + 20}" text-anchor="end" font-size="12" font-weight="600" fill="${INK}">${esc(short(r.d.it.name))}</text>`;
      [[r.s, 0, 1], [r.m, 17, 0.45]].forEach(([v, dy, op]) => { const a = sx(0), b = sx(v); g += `<rect x="${Math.min(a, b).toFixed(1)}" y="${y + dy + 2}" width="${Math.max(1.5, Math.abs(b - a)).toFixed(1)}" height="14" rx="2" fill="${v >= 0 ? BLUE : RED}" fill-opacity="${op}"/>`; });
      g += `<path d="M${sx(r.t).toFixed(1)} ${y} v34" stroke="${INK}" stroke-width="2.5"/><text x="${W - 4}" y="${y + 20}" text-anchor="end" font-size="11.5" font-weight="600" font-family="var(--mono)" fill="${r.t >= 0 ? BLUE : RED}">${sgp(r.t, 0)}</text>`; });
    return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Profit change decomposition">${g}</svg><div class="leg"><span><i style="background:${BLUE}"></i>Volume effect (revenue)</span><span><i style="background:${BLUE};opacity:.45"></i>Margin effect (price and cost)</span><span><i style="background:${INK};width:3px"></i>Net change</span></div>`; })();
  const decRows = DEC.map(d => { const vm = Math.abs(d.vol) >= Math.abs(d.mar);
    return `<tr><td class="nm">${esc(d.it.name)}</td><td class="n">${qlab(d.it.d[n - 5])} → ${qlab(d.it.d[n - 1])}</td><td class="n ${cls(d.d)}">${sg(d.d, 0)}</td><td class="n ${cls(d.vol)}">${sg(d.vol, 0)}</td><td class="n ${cls(d.mar)}">${sg(d.mar, 0)}</td><td class="tx"><span class="pill ${vm ? (d.vol >= 0 ? "pu" : "pd") : (d.mar >= 0 ? "pu" : "pd")}">${vm ? "Volume-led" : "Margin-led"}</span></td></tr>`; }).join("");
  const olRows = OL.map(o => { const weak = Math.abs(o.r) < 0.3, lev = !weak && o.inc > o.avg * 1.2, dil = !weak && o.inc < o.avg * 0.8;
    return `<tr><td class="nm">${esc(o.it.name)}</td><td class="n">${o.avg.toFixed(1)}%</td><td class="n">${weak ? "–" : o.inc.toFixed(1) + "%"}</td><td class="n">${o.r.toFixed(2)}</td><td class="tx"><span class="pill ${weak ? "pn" : lev ? "pu" : dil ? "pd" : "pn"}">${weak ? "Decoupled" : lev ? "Positive leverage" : dil ? "Dilutive growth" : "Proportional"}</span></td></tr>`; }).join("");
  const sW = 420, sH = 150, sT = 22, bw = 70, smx = Math.max(130, ...SI.filter(ok));
  const seasSvg = `<svg viewBox="0 ${-sT} ${sW} ${sH + 26 + sT}" role="img" aria-label="Seasonality index">${SI.map((v, i) => { if (!ok(v)) return ""; const h = v / smx * sH, x = 30 + i * (bw + 25);
    return `<rect x="${x}" y="${sH - h}" width="${bw}" height="${h}" rx="4" fill="${v >= 100 ? BLUE : GREY}"/><text x="${x + bw / 2}" y="${sH - h - 6}" text-anchor="middle" font-size="12" font-weight="600" font-family="var(--mono)" fill="${INK}">${v.toFixed(0)}</text><text x="${x + bw / 2}" y="${sH + 17}" text-anchor="middle" font-size="12" fill="${MUT}">${SEAS[i].slice(0, 2)}</text>`; }).join("")}<line x1="20" x2="${sW - 10}" y1="${sH - 100 / smx * sH}" y2="${sH - 100 / smx * sH}" stroke="${INK}" stroke-dasharray="4 3"/><text x="${sW - 6}" y="${sH - 100 / smx * sH + 13}" text-anchor="end" font-size="10.5" fill="${MUT}">avg 100</text></svg>`;
  const cell = r => { const a = Math.min(1, Math.abs(r)); return r >= 0 ? `rgba(45,100,168,${(0.1 + a * 0.75).toFixed(2)})` : `rgba(192,57,43,${(0.1 + a * 0.75).toFixed(2)})`; };
  const heat = `<table class="hm"><thead><tr><th></th>${I.map(it => `<th title="${esc(it.name)}">${esc(short(it.name))}</th>`).join("")}</tr></thead><tbody>${I.map((it, a) => `<tr><td>${esc(short(it.name))}</td>${I.map((_, b) => `<td style="background:${a === b ? LINE : cell(C[a][b])};color:${Math.abs(C[a][b]) > 0.55 && a !== b ? "#fff" : "inherit"}">${a === b ? "" : C[a][b].toFixed(2)}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
  // peer quadrant
  const quadSvg = (() => { const P = K.map((k, i) => ({ k, x: zG[i], y: zM[i] })).filter(p => ok(p.x) && ok(p.y)); if (P.length < 3) return "";
    const W = 760, H = 320, M = 40, ext = Math.max(1.5, ...P.flatMap(p => [Math.abs(p.x), Math.abs(p.y)])) * 1.15, sx = v => W / 2 + v / ext * (W / 2 - M), sy = v => H / 2 - v / ext * (H / 2 - 26);
    let g = `<rect x="${W / 2}" y="6" width="${W / 2 - M + 20}" height="${H / 2 - 6}" fill="${BLUE}" fill-opacity="0.06"/><rect x="${M - 20}" y="${H / 2}" width="${W / 2 - M + 20}" height="${H / 2 - 20}" fill="${RED}" fill-opacity="0.05"/>`;
    g += `<line x1="${M - 20}" x2="${W - M + 20}" y1="${H / 2}" y2="${H / 2}" stroke="${MUT}"/><line x1="${W / 2}" x2="${W / 2}" y1="6" y2="${H - 20}" stroke="${MUT}"/>`;
    g += [["Leaders", W - M + 14, 22, "end"], ["Profitable, slower growth", M - 14, 22, "start"], ["Growing, thinner margin", W - M + 14, H - 28, "end"], ["Lagging", M - 14, H - 28, "start"]].map(([s, x, y, a]) => `<text x="${x}" y="${y}" text-anchor="${a}" font-size="11.5" font-weight="700" fill="${MUT}" letter-spacing=".04em">${s.toUpperCase()}</text>`).join("");
    g += `<text x="${W / 2}" y="${H - 4}" text-anchor="middle" font-size="11" fill="${MUT}">TTM profit growth vs peers (z-score) →</text><text x="12" y="${H / 2 - 8}" font-size="11" fill="${MUT}" transform="rotate(-90 12 ${H / 2 - 8})" text-anchor="middle">Net margin vs peers →</text>`;
    P.forEach(p => { const x = sx(p.x), y = sy(p.y), lead = p.x >= 0 && p.y >= 0; g += `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="7" fill="${lead ? BLUE : p.x < 0 && p.y < 0 ? RED : GREY}" stroke="#fff" stroke-width="1.5"/><text x="${(x + 11).toFixed(1)}" y="${(y + 4).toFixed(1)}" font-size="12" font-weight="600" fill="${INK}">${esc(short(p.k.it.name))}</text>`; });
    return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Peer positioning">${g}</svg>`; })();
  const outs = TR.flatMap(x => x.out.map(o => ({ x, o }))).sort((a, b) => Math.abs(b.o.z) - Math.abs(a.o.z));
  const ND = [];
  const dv = DEC.filter(d => Math.abs(d.d) > 0), dm = dv.filter(d => Math.abs(d.mar) > Math.abs(d.vol));
  if (dv.length) ND.push(`Year-on-year earnings movements in the latest quarter were <b>${dm.length > dv.length / 2 ? "predominantly margin-driven" : dm.length ? "predominantly volume-driven" : "entirely volume-driven"}</b>: ${dm.length} of ${dv.length} companies saw pricing and cost effects outweigh revenue effects${dm.length ? ` (${dm.map(d => esc(d.it.name)).join(", ")})` : ""}.`);
  const lev = OL.filter(o => Math.abs(o.r) >= 0.3 && o.inc > o.avg * 1.2);
  if (lev.length) ND.push(`Positive operating leverage at ${lev.map(o => `<b>${esc(o.it.name)}</b> (incremental margin ${o.inc.toFixed(0)}% vs average ${o.avg.toFixed(0)}%)`).join(", ")}: incremental revenue converts to profit at above-average rates, given a largely fixed cost base.`);
  const unl = OL.filter(o => Math.abs(o.r) < 0.3);
  if (unl.length) ND.push(`Earnings at ${unl.map(o => `<b>${esc(o.it.name)}</b>`).join(", ")} are decoupled from revenue; margin, provisioning and non-recurring items are the more relevant indicators.`);
  const sv = SI.map((v, i) => ({ v, i })).filter(o => ok(o.v)).sort((a, b) => b.v - a.v);
  if (sv.length === 4 && sv[0].v - sv[3].v > 12) ND.push(`Pronounced seasonality: ${SEAS[sv[0].i]} is typically the strongest quarter (index ${sv[0].v.toFixed(0)}) and ${SEAS[sv[3].i]} the weakest (${sv[3].v.toFixed(0)}). Year-on-year comparisons are more meaningful than sequential ones.`);
  else if (sv.length) ND.push(`Seasonality is limited (quarterly indices between ${sv[3].v.toFixed(0)} and ${sv[0].v.toFixed(0)}), so sequential quarter-on-quarter changes carry genuine information.`);
  if (pairs.length) { const hi = pairs[0], lo = pairs[pairs.length - 1]; ND.push(`Earnings co-movement is highest between <b>${esc(I[hi.a].name)}</b> and <b>${esc(I[hi.b].name)}</b> (ρ = ${hi.r.toFixed(2)}), suggesting shared drivers${lo.r < 0.2 ? `; <b>${esc(I[lo.a].name)}</b> and <b>${esc(I[lo.b].name)}</b> are the least correlated (ρ = ${lo.r.toFixed(2)}), offering the most diversification` : ""}.`); }
  const ld = K.map((k, i) => ({ k, q: quad(i) })).filter(x => x.q === "Leader").map(x => `<b>${esc(x.k.it.name)}</b>`);
  if (ld.length) ND.push(`Peer positioning: ${ld.join(", ")} ${ld.length > 1 ? "combine" : "combines"} above-average margin with above-average growth.`);
  if (outs.length) ND.push(`Statistical outliers (more than 1.8 standard deviations from trend): ${outs.slice(0, 3).map(o => `${esc(o.x.it.name)} ${qlab(o.x.it.d[o.o.i])} (${f0(o.x.it.ni[o.o.i])} vs trend ${f0(o.x.fit[o.o.i])})`).join("; ")}. These typically reflect non-recurring items and should be normalised before drawing conclusions.`);

  // ======================= 3. DATA SCIENCE =======================
  const mk = y => { let S = 0; for (let i = 0; i < y.length; i++) for (let j = i + 1; j < y.length; j++) S += Math.sign(y[j] - y[i]);
    const N = y.length, v = N * (N - 1) * (2 * N + 5) / 18, z = S > 0 ? (S - 1) / Math.sqrt(v) : S < 0 ? (S + 1) / Math.sqrt(v) : 0; return { S, z, p: 2 * (1 - Phi(Math.abs(z))) }; };
  const holt = (y, alpha = 0.5, beta = 0.3, phi = 0.9) => { let l = y[0], b = y.length > 1 ? y[1] - y[0] : 0;
    for (let i = 1; i < y.length; i++) { const lp = l; l = alpha * y[i] + (1 - alpha) * (l + phi * b); b = beta * (l - lp) + (1 - beta) * phi * b; }
    return h => { let s = 0, p = 1; for (let k = 1; k <= h; k++) { p *= phi; s += p; } return l + s * b; }; };
  const holtBest = y => { let b = null; for (const a of [0.2, 0.4, 0.6, 0.8]) for (const bt of [0.1, 0.3]) { let e = 0; for (let k = 3; k < y.length; k++) e += (holt(y.slice(0, k), a, bt)(1) - y[k]) ** 2; if (!b || e < b.e) b = { e, a, bt }; } return b; };
  const MODELS = [
    ["Naive", "Last quarter repeated", (y, h) => y[y.length - 1]],
    ["Seasonal naive", "Same quarter a year earlier", (y, h) => y.length >= 4 ? y[y.length - 4 + ((h - 1) % 4)] : y[y.length - 1]],
    ["Moving average", "Average of the last four quarters", (y, h) => mean(y.slice(-4))],
    ["Linear trend", "Least-squares straight line", (y, h) => { const f = ols([...y.keys()], y); return f.a + f.b * (y.length - 1 + h); }],
    ["Holt (damped)", "Exponential smoothing, damped trend", (y, h) => { const p = y.length >= 5 ? holtBest(y) : { a: 0.5, bt: 0.3 }; return holt(y, p.a, p.bt)(h); }],
    ["Trend + seasonal", "Linear trend plus quarterly effects", (y, h) => { if (y.length < 6) return y[y.length - 1]; const f = ols([...y.keys()], y); const r = y.map((v, i) => v - f.a - f.b * i), s = [0, 1, 2, 3].map(q => { const v = r.filter((_, i) => i % 4 === q); return v.length ? mean(v) : 0; }); const k = y.length - 1 + h; return f.a + f.b * k + s[k % 4]; }]
  ];
  const DS = I.map((it, idx) => {
    const y = it.ni, scale = mean(y.map(Math.abs)) || 1;
    const bt = MODELS.map(([name, desc, fn]) => { const e = []; for (let k = 5; k < n; k++) e.push(fn(y.slice(0, k), 1) - y[k]); return { name, fn, e, mae: mean(e.map(Math.abs)), rmse: Math.sqrt(mean(e.map(x => x * x))) }; });
    const naive = bt[0].mae, best = bt.slice().sort((a, b) => a.mae - b.mae)[0], fc = best.fn(y, 1), w = 1.28 * Math.max(best.rmse, scale * 0.03);
    const trend = mk(y), f = ols(t, y);
    const errs = best.e.concat(TR[idx].res), base = [1, 2, 3, 4].map(h => best.fn(y, h)), last4 = ttm(y, n), N = 4000, sims = [];
    seed = 11 + idx;
    for (let s = 0; s < N; s++) { const db = gauss() * f.se; let tot = 0; for (let h = 1; h <= 4; h++) tot += base[h - 1] + db * h + errs[Math.floor(rnd() * errs.length)]; sims.push(tot); }
    sims.sort((a, b) => a - b); const q = p => sims[Math.floor(p * (N - 1))];
    return { it, idx, bt, best, scale, skill: naive > 0 ? (1 - best.mae / naive) * 100 : 0, fc, lo: fc - w, hi: fc + w, mape: best.mae / scale * 100, trend, slope: f.b, se: f.se, last4,
      pUp: sims.filter(v => v > last4).length / N, p10: q(0.1), p50: q(0.5), p90: q(0.9), pLoss: sims.filter(v => v < 0).length / N };
  });
  const verdict = d => d.trend.p < 0.05 ? (d.trend.S > 0 ? ["Significant uptrend", "pu"] : ["Significant downtrend", "pd"]) : d.trend.p < 0.15 ? (d.trend.S > 0 ? ["Weak uptrend", "pn"] : ["Weak downtrend", "pn"]) : ["No significant trend", "pn"];
  const trRows = DS.map(d => { const [v, c] = verdict(d); return `<tr><td class="nm">${esc(d.it.name)}</td><td class="n">${d.trend.S > 0 ? "+" : ""}${d.trend.S}</td><td class="n">${d.trend.z.toFixed(2)}</td><td class="n">${d.trend.p < 0.001 ? "&lt;0.001" : d.trend.p.toFixed(3)}</td><td class="n">${sg(d.slope, 1)} <span class="u">± ${f0(1.96 * d.se)}</span></td><td class="tx"><span class="pill ${c}">${v}</span></td></tr>`; }).join("");
  const mRows = DS.map(d => `<tr><td class="nm">${esc(d.it.name)}</td>${d.bt.map(b => `<td class="n${b === d.best ? " bst" : ""}">${(b.mae / d.scale * 100).toFixed(0)}%</td>`).join("")}<td class="tx"><b>${esc(d.best.name)}</b></td><td class="n"><span class="pill ${d.skill > 15 ? "pu" : d.skill > 0 ? "pn" : "pd"}">${d.skill > 0 ? sg(d.skill, 0) + "%" : "None"}</span></td></tr>`).join("");
  // forecast small multiples
  const fcCards = DS.map(d => { const y = d.it.ni, all = y.concat([d.lo, d.hi, d.fc]), mx = Math.max(0, ...all), mn = Math.min(0, ...all), W = 230, H = 110, L = 6, R = 6, T = 10, B = 18, sp = (mx - mn) || 1;
    const sx = i => L + i * (W - L - R) / n, sy = v => T + (mx - v) / sp * (H - T - B);
    let g = mn < 0 ? `<line x1="${L}" x2="${W - R}" y1="${sy(0)}" y2="${sy(0)}" stroke="${LINE}"/>` : "";
    g += `<polyline fill="none" stroke="${GREY}" stroke-width="2" points="${y.map((v, i) => `${sx(i).toFixed(1)},${sy(v).toFixed(1)}`).join(" ")}"/>`;
    g += y.map((v, i) => `<circle cx="${sx(i).toFixed(1)}" cy="${sy(v).toFixed(1)}" r="${i === n - 1 ? 3.5 : 2.5}" fill="${v < 0 ? RED : i === n - 1 ? BLUE : GREY}"/>`).join("");
    const xf = sx(n); g += `<line x1="${sx(n - 1).toFixed(1)}" x2="${xf.toFixed(1)}" y1="${sy(y[n - 1]).toFixed(1)}" y2="${sy(d.fc).toFixed(1)}" stroke="${BLUE}" stroke-dasharray="3 3" stroke-width="1.5"/><rect x="${(xf - 6).toFixed(1)}" y="${sy(d.hi).toFixed(1)}" width="12" height="${Math.max(2, sy(d.lo) - sy(d.hi)).toFixed(1)}" rx="3" fill="${BLUE}" fill-opacity=".18"/><circle cx="${xf.toFixed(1)}" cy="${sy(d.fc).toFixed(1)}" r="4" fill="#fff" stroke="${BLUE}" stroke-width="2"/>`;
    g += `<text x="${L}" y="${H - 3}" font-size="10" fill="${MUT}">${qlab(y.length ? d.it.d[0] : "")}</text><text x="${W - R}" y="${H - 3}" text-anchor="end" font-size="10" fill="${BLUE}">Next quarter</text>`;
    const ch = pc(d.fc, y[n - 1]);
    return `<div class="fc"><div class="fh"><b>${esc(d.it.name)}</b><span>${f0(d.fc)}${uu(d.it)} <i class="${cls(ch)}">${ok(ch) ? sgp(ch, 0) : ""}</i></span></div><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(d.it.name)} forecast">${g}</svg><div class="fs">80% range ${f0(d.lo)} – ${f0(d.hi)}<br>${esc(d.best.name)} · typical error ±${d.mape.toFixed(0)}%</div></div>`; }).join("");
  // Monte Carlo range chart (as % vs last four quarters)
  const mcSvg = (() => { const R = DS.filter(d => d.last4 > 0).map(d => ({ d, a: pc(d.p10, d.last4), m: pc(d.p50, d.last4), b: pc(d.p90, d.last4) })).sort((x, y) => y.d.pUp - x.d.pUp); if (!R.length) return "";
    const ext = Math.min(100, Math.max(5, ...R.flatMap(r => [Math.abs(r.a), Math.abs(r.b)])) * 1.1), W = 760, L = 150, Rr = 110, rh = 34, H = R.length * rh + 50, x0 = L + (W - L - Rr) / 2, sx = v => x0 + Math.max(-ext, Math.min(ext, v)) / ext * (W - L - Rr) / 2;
    let g = `<line x1="${x0}" x2="${x0}" y1="20" y2="${H - 24}" stroke="${INK}" stroke-dasharray="4 3"/>`;
    [-ext, -ext / 2, ext / 2, ext].forEach(v => { g += `<line x1="${sx(v)}" x2="${sx(v)}" y1="4" y2="${H - 24}" stroke="${LINE}"/><text x="${sx(v)}" y="${H - 8}" text-anchor="middle" font-size="10.5" font-family="var(--mono)" fill="${MUT}">${sg(v, 0)}%</text>`; });
    g += `<text x="${x0}" y="${H - 8}" text-anchor="middle" font-size="10.5" font-family="var(--mono)" fill="${INK}">0%</text><text x="${W - 4}" y="14" text-anchor="end" font-size="10.5" font-weight="700" fill="${MUT}">P(GROWTH)</text>`;
    R.forEach((r, i) => { const y = 34 + i * rh;
      g += `<text x="${L - 10}" y="${y + 5}" text-anchor="end" font-size="12" font-weight="600" fill="${INK}">${esc(short(r.d.it.name))}</text><rect x="${sx(r.a).toFixed(1)}" y="${y - 7}" width="${Math.max(2, sx(r.b) - sx(r.a)).toFixed(1)}" height="14" rx="7" fill="${r.m >= 0 ? BLUE : RED}" fill-opacity=".22"/><rect x="${(sx(r.m) - 1.5).toFixed(1)}" y="${y - 9}" width="3" height="18" fill="${r.m >= 0 ? BLUE : RED}"/>`;
      g += `<text x="${W - 4}" y="${y + 5}" text-anchor="end" font-size="12" font-weight="700" font-family="var(--mono)" fill="${r.d.pUp >= 0.5 ? BLUE : RED}">${(r.d.pUp * 100).toFixed(0)}%</text>`; });
    return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Simulated outcomes">${g}</svg><div class="leg"><span><i style="background:${BLUE};opacity:.25;border-radius:6px"></i>P10 to P90 range</span><span><i style="background:${BLUE};width:3px"></i>Median (P50)</span><span><i style="border-top:2px dashed ${INK};height:0;width:16px;background:none"></i>Last four quarters</span></div>`; })();
  const mcRows = DS.map(d => `<tr><td class="nm">${esc(d.it.name)}</td><td class="n">${f0(d.last4)}${uu(d.it)}</td><td class="n">${f0(d.p10)}</td><td class="n"><b>${f0(d.p50)}</b></td><td class="n">${f0(d.p90)}</td><td class="n ${d.pUp >= 0.5 ? "up" : "dn"}"><b>${(d.pUp * 100).toFixed(0)}%</b></td><td class="n">${d.pLoss > 0.005 ? (d.pLoss * 100).toFixed(0) + "%" : "&lt;1%"}</td></tr>`).join("");
  const NS = [];
  const sigU = DS.filter(d => d.trend.p < 0.05 && d.trend.S > 0), sigD = DS.filter(d => d.trend.p < 0.05 && d.trend.S < 0);
  NS.push(sigU.length || sigD.length ? `Statistically significant trends (Mann-Kendall, 95% confidence): ${sigU.length ? `upward at ${sigU.map(d => `<b>${esc(d.it.name)}</b>`).join(", ")}` : ""}${sigU.length && sigD.length ? "; " : ""}${sigD.length ? `downward at ${sigD.map(d => `<b>${esc(d.it.name)}</b>`).join(", ")}` : ""}. Other series cannot be distinguished from noise at this sample size.` : `No company exhibits a statistically significant earnings trend over eight quarters (Mann-Kendall, 95% confidence); observed movements cannot be distinguished from noise at this sample size.`);
  const sk = DS.filter(d => d.skill > 15), nsk = DS.filter(d => d.skill <= 0);
  NS.push(`${sk.length ? `Out-of-sample testing shows forecastable earnings at ${sk.map(d => `<b>${esc(d.it.name)}</b> (${esc(d.best.name)}, ${d.skill.toFixed(0)}% error reduction)`).join(", ")}.` : "No model materially outperforms a naive benchmark out of sample."}${nsk.length ? ` For ${nsk.map(d => `<b>${esc(d.it.name)}</b>`).join(", ")}, no model beats the naive benchmark: earnings behave close to a random walk.` : ""}`);
  const mc = DS.slice().sort((a, b) => b.pUp - a.pUp);
  NS.push(`Monte Carlo simulation (4,000 paths) assigns the highest probability of TTM earnings growth over the next four quarters to <b>${esc(mc[0].it.name)}</b> (${(mc[0].pUp * 100).toFixed(0)}%) and the lowest to <b>${esc(mc[mc.length - 1].it.name)}</b> (${(mc[mc.length - 1].pUp * 100).toFixed(0)}%).${DS.some(d => d.pLoss > 0.05) ? ` Material probability of a loss: ${DS.filter(d => d.pLoss > 0.05).map(d => `<b>${esc(d.it.name)}</b> (${(d.pLoss * 100).toFixed(0)}%)`).join(", ")}.` : ""}`);
  const wide = DS.filter(d => d.p50 > 0).sort((a, b) => (b.p90 - b.p10) / b.p50 - (a.p90 - a.p10) / a.p50)[0];
  if (wide) NS.push(`Forecast uncertainty is greatest for <b>${esc(wide.it.name)}</b> (80% interval ${f0(wide.p10)} to ${f0(wide.p90)}, ±${((wide.p90 - wide.p10) / 2 / wide.p50 * 100).toFixed(0)}% around the median); point estimates there warrant the most caution.`);
  const avgUp = mean(DS.map(d => d.pUp)) * 100;
  const tiles3 = [["Significant trends", `${sigU.length + sigD.length} / ${DS.length}`, "Mann-Kendall, p < 0.05"], ["Forecastable series", `${sk.length} / ${DS.length}`, "Beat naive by 15%+"], ["Avg. probability of growth", `<span class="${avgUp >= 50 ? "up" : "dn"}">${avgUp.toFixed(0)}%</span>`, "Next four quarters"], ["Simulated paths", "4,000", "Per company"]];
  const tiles2 = [["Margin-led changes", `${dm.length} / ${dv.length}`, "Latest quarter, YoY"], ["Positive leverage", `${lev.length} / ${OL.length}`, "Incremental > average margin"], ["Seasonal spread", sv.length === 4 ? `${(sv[0].v - sv[3].v).toFixed(0)} pts` : "–", sv.length === 4 ? `Peak ${SEAS[sv[0].i].slice(0, 2)}, trough ${SEAS[sv[3].i].slice(0, 2)}` : ""], ["Peer leaders", `${ld.length}`, "Above-average margin and growth"]];

  // ======================= render =======================
  const tiles = a => `<div class="kt">${a.map(([k, v, s]) => `<div><div class="k">${k}</div><div class="v">${v}</div><div class="s">${s}</div></div>`).join("")}</div>`;
  const th = a => `<thead><tr>${a.map(h => Array.isArray(h) ? `<th class="${h[1]}">${h[0]}</th>` : `<th>${h}</th>`).join("")}</tr></thead>`;
  const sum3 = a => `<div class="exec"><div class="eh">Key findings</div><ol>${a.map(x => `<li>${x}</li>`).join("")}</ol></div>`;
  const host = document.createElement("section"); host.className = "card dsec";
  host.innerHTML = `<style>
    .dsec h3 { margin: 26px 0 4px; font: 700 16px var(--display); } .dsec .sub { margin-bottom: 10px; }
    .dsec .hm { border-collapse: separate; border-spacing: 2px; } .dsec .hm td, .dsec .hm th { text-align: center; font: 500 11px var(--mono); padding: 6px 4px; border: 0; min-width: 58px; }
    .dsec .hm td:first-child, .dsec .hm th { text-align: left; font-weight: 600; }
    .dsec td.tx, .dsec th.tx { text-align: left; white-space: nowrap; font-family: inherit; }
    .dsec td.nm { font-weight: 600; white-space: nowrap; } .dsec td.bst { color: var(--c4); font-weight: 700; background: rgba(45,100,168,.08); }
    .dsec .up { color: var(--c4); } .dsec .dn { color: var(--dn); } .dsec .u { color: var(--muted); font-size: 11px; }
    .dsec .two svg { max-width: 460px; } .dsec svg text:not([font-family]) { font-family: "Source Sans 3", system-ui, sans-serif; } .dsec svg { width: 100%; height: auto; display: block; }
    .dsec .roles { display: grid; grid-template-columns: repeat(3, 1fr); gap: 0; margin: 14px 0 4px; border: 1px solid var(--line); border-radius: 12px; overflow: hidden; }
    .dsec .roles button { text-align: left; padding: 12px 14px; border: 0; border-right: 1px solid var(--line); background: var(--surface); color: var(--ink); cursor: pointer; font: 700 14px var(--display); }
    .dsec .roles button:last-child { border-right: 0; }
    .dsec .roles button small { display: block; font: 600 10.5px var(--mono); letter-spacing: .06em; text-transform: uppercase; color: var(--muted); margin-bottom: 3px; }
    .dsec .roles button span { display: block; font: 400 12px/1.35 var(--body, inherit); color: var(--muted); margin-top: 3px; }
    .dsec .roles button[aria-selected="true"] { background: #1e293b; color: #fff; } .dsec .roles button[aria-selected="true"] span, .dsec .roles button[aria-selected="true"] small { color: #cbd5e1; }
    .dsec .kt { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin: 16px 0 4px; }
    .dsec .kt > div { border: 1px solid var(--line); border-radius: 12px; padding: 12px 14px; background: var(--surface); }
    .dsec .kt .k { font: 600 10.5px var(--mono); letter-spacing: .06em; text-transform: uppercase; color: var(--muted); }
    .dsec .kt .v { font: 800 24px var(--display); margin: 4px 0 2px; } .dsec .kt .s { font-size: 12px; color: var(--muted); }
    .dsec .exec { border-left: 3px solid var(--c4); background: rgba(45,100,168,.05); border-radius: 0 12px 12px 0; padding: 12px 16px 6px; margin: 14px 0 4px; }
    .dsec .exec .eh { font: 700 11px var(--mono); letter-spacing: .08em; text-transform: uppercase; color: var(--c4); margin-bottom: 6px; }
    .dsec .exec ol { margin: 0; padding-left: 20px; } .dsec .exec li { margin: 0 0 8px; line-height: 1.55; }
    .dsec .pill { display: inline-block; font: 600 11.5px var(--body, inherit); padding: 2px 9px; border-radius: 999px; white-space: nowrap; }
    .dsec .pu { background: rgba(45,100,168,.13); color: var(--c4); } .dsec .pd { background: rgba(192,57,43,.12); color: var(--dn); } .dsec .pn { background: var(--line); color: var(--ink-2); }
    .dsec .sb { display: inline-block; width: 46px; height: 6px; border-radius: 3px; background: var(--line); margin-right: 6px; vertical-align: middle; overflow: hidden; } .dsec .sb i { display: block; height: 100%; background: var(--c4); }
    .dsec .spk { width: 92px; height: 24px; vertical-align: middle; display: inline-block; }
    .dsec .leg { display: flex; flex-wrap: wrap; gap: 6px 16px; font-size: 12px; color: var(--muted); margin: 6px 0 0; }
    .dsec .leg i { display: inline-block; width: 12px; height: 12px; border-radius: 3px; margin-right: 6px; vertical-align: -2px; }
    .dsec .fcg { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 12px; }
    .dsec .fc { border: 1px solid var(--line); border-radius: 12px; padding: 10px 12px 8px; background: var(--surface); }
    .dsec .fh { display: flex; justify-content: space-between; gap: 8px; font-size: 13px; } .dsec .fh span { font: 600 12.5px var(--mono); white-space: nowrap; } .dsec .fh i { font-style: normal; }
    .dsec .fs { font: 400 11.5px/1.4 var(--body, inherit); color: var(--muted); margin-top: 2px; }
    .dsec .meth { font-size: 12px; color: var(--muted); border-top: 1px solid var(--line); margin-top: 22px; padding-top: 10px; line-height: 1.55; }
    @media (max-width: 760px) { .dsec .roles { grid-template-columns: 1fr; } .dsec .roles button { border-right: 0; border-bottom: 1px solid var(--line); } .dsec .kt { grid-template-columns: repeat(2, 1fr); } }
  </style>
  <h2>Analytics: performance, drivers and outlook</h2>
  <p class="sub">A three-tier review of the last eight quarters, following the workflow of an in-house analytics team: <b>business intelligence</b> describes performance, <b>data analytics</b> diagnoses its drivers, and <b>data science</b> tests what the data can and cannot say about the outlook. Company figures in ${UNIT}${mixed ? "; group totals converted to ringgit at approximate rates" : ""}.</p>
  <div class="roles" role="tablist">
    <button type="button" role="tab" data-r="0" aria-selected="true"><small>Tier 1 · Descriptive</small>Business intelligence<span>Performance review: KPIs, variance bridge, profit mix</span></button>
    <button type="button" role="tab" data-r="1" aria-selected="false"><small>Tier 2 · Diagnostic</small>Data analytics<span>Drivers: volume vs margin, leverage, seasonality, peers</span></button>
    <button type="button" role="tab" data-r="2" aria-selected="false"><small>Tier 3 · Predictive</small>Data science<span>Outlook: trend tests, model validation, simulation</span></button>
  </div>

  <div class="rp" data-r="0">
    ${tiles(tiles1)}
    ${sum3(NB)}
    <h3>KPI dashboard</h3>
    <p class="sub">Latest quarter against the prior quarter (QoQ) and the same quarter a year earlier (YoY); trailing four quarters (TTM) against the prior four; net margin and its year-on-year change in percentage points (pp); share of the combined profit of companies in profit (loss-makers excluded). Sorted by TTM profit.</p>
    <div class="scroll"><table>${th(["Company", "8 quarters", "Latest Q profit", "QoQ", "YoY", "TTM profit", "TTM growth", "Net margin", "Margin Δ YoY", "Profit share", "Share Δ"])}<tbody>${kpiRows}</tbody></table></div>
    <h3>Profit bridge: prior four quarters to latest four</h3>
    <p class="sub">Variance analysis of group TTM profit by company contribution${mixed ? ", in ringgit" : ""}. Blue increments added to profit, red detracted.${wf.base > 0 ? ` Axis begins at ${rm(wf.base)} to make the changes legible.` : ""}</p>
    <div class="chart">${wf.svg}</div>
    ${mix ? `<h3>Profit mix</h3><p class="sub">Each company's share of group TTM profit, prior four quarters against latest four${mixed ? " (ringgit basis)" : ""}. Companies with a loss in either period are excluded.</p><div class="chart">${mix}</div>` : ""}
  </div>

  <div class="rp" data-r="1" hidden>
    ${tiles(tiles2)}
    ${sum3(ND)}
    ${DEC.length ? `<h3>Earnings bridge: volume effect against margin effect</h3>
    <p class="sub">Decomposition of each company's year-on-year profit change in the latest quarter, as a percentage of the year-ago quarter's profit. Volume effect = change in revenue × prior-year margin; margin effect = change in margin × current revenue. The two sum to the net change.</p>
    <div class="chart">${decSvg}</div>
    <div class="scroll"><table>${th(["Company", "Period", "Net change", "Volume effect", "Margin effect", ["Classification", "tx"]])}<tbody>${decRows}</tbody></table></div>
    <h3>Operating leverage</h3>
    <p class="sub">Ordinary least-squares regression of quarterly profit on quarterly revenue. The incremental margin is the slope (profit generated per additional unit of revenue); ρ is the revenue–profit correlation. Below |0.3| the relationship is treated as decoupled.</p>
    <div class="scroll"><table>${th(["Company", "Average margin", "Incremental margin", "ρ", ["Classification", "tx"]])}<tbody>${olRows}</tbody></table></div>` : ""}
    ${quadSvg ? `<h3>Peer positioning</h3><p class="sub">Each company's latest net margin and TTM profit growth, standardised against the companies on this page (z-scores; 0 = peer average).</p><div class="chart">${quadSvg}</div>` : ""}
    <div class="two"><div><h3>Seasonality index</h3><p class="sub">Mean profit by calendar quarter relative to each company's average quarter (100), pooled across loss-free series.</p>${SI.some(ok) ? seasSvg : "<p class='note'>Insufficient loss-free data.</p>"}</div>
    <div><h3>Correlation matrix</h3><p class="sub">Pearson correlation of quarter-on-quarter profit changes. Blue: positive; red: negative. Based on seven observations per pair; only values above |0.6| should be read as meaningful.</p><div class="scroll">${heat}</div></div></div>
  </div>

  <div class="rp" data-r="2" hidden>
    ${tiles(tiles3)}
    ${sum3(NS)}
    <h3>Next-quarter forecasts</h3>
    <p class="sub">Point forecast from each company's best-performing model (selected by out-of-sample validation below), with an 80% prediction interval derived from that model's validation errors. Grey: reported quarters; blue: forecast.</p>
    <div class="fcg">${fcCards}</div>
    <h3>Monte Carlo simulation: next four quarters</h3>
    <p class="sub">4,000 simulated paths per company, combining the selected model's projection, bootstrapped historical errors and uncertainty in the trend slope. Shown as the change against the last four quarters; the right-hand column is the probability that the next four quarters exceed the last four.</p>
    <div class="chart">${mcSvg}</div>
    <div class="scroll"><table>${th(["Company", "Last 4Q", "P10", "P50 (median)", "P90", "P(growth)", "P(loss)"])}<tbody>${mcRows}</tbody></table></div>
    <h3>Trend significance</h3>
    <p class="sub">Mann-Kendall non-parametric trend test. S counts concordant minus discordant pairs (range ±28 for eight quarters); p &lt; 0.05 indicates a statistically significant monotonic trend. Slope is the OLS change per quarter with its 95% confidence interval.</p>
    <div class="scroll"><table>${th(["Company", "S", "z", "p-value", "Slope / quarter", ["Verdict", "tx"]])}<tbody>${trRows}</tbody></table></div>
    <h3>Model validation</h3>
    <p class="sub">Walk-forward (out-of-sample) backtest: each model forecasts quarters six to eight using only data available at the time. Figures are mean absolute error as a percentage of the average quarter; the best model per company is highlighted. Skill is the error reduction against the naive benchmark.</p>
    <div class="scroll"><table>${th(["Company", ...MODELS.map(m => `<span title="${m[1]}">${m[0]}</span>`), ["Selected", "tx"], "Skill"])}<tbody>${mRows}</tbody></table></div>
    <p class="meth"><b>Methodology and limitations.</b> Eight quarterly observations per company. Models cannot anticipate non-recurring items, policy changes or commodity shocks outside the sample. Results are intended to rank companies and frame questions, not as precise forecasts. Simulations use a fixed random seed for reproducibility. Not investment advice.</p>
  </div>
  ${Q.note ? `<p class="note">${Q.note}</p>` : ""}`;
  const tabs = host.querySelectorAll(".roles button"), panes = host.querySelectorAll(".rp");
  tabs.forEach(b => b.addEventListener("click", () => { tabs.forEach(x => x.setAttribute("aria-selected", x === b)); panes.forEach(p => p.hidden = p.dataset.r !== b.dataset.r); }));
  const after = document.querySelector(".qsec");
  if (after) after.after(host);
})();
