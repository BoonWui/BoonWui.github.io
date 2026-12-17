// Quarter-by-quarter trend section: small multiples, momentum table and auto insights.
// Reads window.QTR = { items: [{name, unit, d:[dates], rev:[...], ni:[...]}], note, before: "#selector" }
(function () {
  const Q = window.QTR; if (!Q || !Q.items || !Q.items.length) return;
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const lab = d => MON[+d.slice(5, 7) - 1] + " " + d.slice(2, 4);
  const sum = a => a.reduce((x, y) => x + y, 0);
  const f0 = v => Math.abs(v) >= 100 ? Math.round(v).toLocaleString("en-US") : v.toFixed(1);
  const pc = (a, b) => b > 0 ? (a / b - 1) * 100 : null;          // change vs a positive base only
  const pct = v => v == null ? "–" : (v >= 0 ? "+" : "") + v.toFixed(0) + "%";
  const cls = v => v == null ? "" : v >= 0 ? "up" : "dn";
  const BLUE = "var(--c4, #2d64a8)", GREY = "var(--c3, #b8c4d4)", RED = "var(--dn, #c0392b)";

  const S = Q.items.map(it => {
    const n = it.ni.length, ni = it.ni, rev = it.rev || [];
    const last = ni[n - 1], yAgo = ni[n - 5], prev = ni[n - 2];
    const t4 = sum(ni.slice(n - 4)), p4 = sum(ni.slice(n - 8, n - 4));
    const mg = i => rev[i] ? ni[i] / rev[i] * 100 : null;
    const yoyAt = i => i >= 4 ? pc(ni[i], ni[i - 4]) : null;
    let upRun = 0; for (let i = n - 1; i >= 4 && ni[i] > ni[i - 4]; i--) upRun++;
    let dnRun = 0; for (let i = n - 1; i >= 4 && ni[i] < ni[i - 4]; i--) dnRun++;
    return { it, n, last, yAgo, prev, yoy: pc(last, yAgo), qoq: pc(last, prev), t4, p4, ttm: pc(t4, p4),
      mNow: mg(n - 1), mAgo: mg(n - 5), best: last >= Math.max(...ni), worst: last <= Math.min(...ni),
      losses: ni.filter(v => v < 0).length, upRun, dnRun, accel: yoyAt(n - 1) != null && yoyAt(n - 2) != null ? yoyAt(n - 1) - yoyAt(n - 2) : null,
      unit: it.unit || "RM m" };
  });

  // ---- small multiples ----
  const mini = s => {
    const W = 260, H = 120, L = 6, R = 6, T = 16, B = 18, ni = s.it.ni, n = s.n;
    const mx = Math.max(0, ...ni), mn = Math.min(0, ...ni), span = (mx - mn) || 1;
    const y = v => T + (mx - v) / span * (H - T - B), bw = (W - L - R) / n;
    let g = `<line x1="${L}" x2="${W - R}" y1="${y(0)}" y2="${y(0)}" stroke="var(--line, #ccd)" />`;
    ni.forEach((v, i) => {
      const x = L + i * bw + bw * 0.15, top = Math.min(y(v), y(0)), h = Math.max(1, Math.abs(y(v) - y(0)));
      const fill = v < 0 ? RED : i === n - 1 ? BLUE : GREY;
      g += `<rect x="${x.toFixed(1)}" y="${top.toFixed(1)}" width="${(bw * 0.7).toFixed(1)}" height="${h.toFixed(1)}" rx="2" fill="${fill}"><title>${lab(s.it.d[i])}: ${f0(v)} ${esc(s.unit)}</title></rect>`;
    });
    g += `<text x="${L}" y="${H - 4}" font-size="10" fill="var(--muted, #667)">${lab(s.it.d[0])}</text><text x="${W - R}" y="${H - 4}" font-size="10" text-anchor="end" fill="var(--muted, #667)">${lab(s.it.d[n - 1])}</text>`;
    return `<div class="qm"><div class="qh"><b>${esc(s.it.name)}</b><span>${f0(s.last)} <i class="${cls(s.yoy)}">${pct(s.yoy)}</i></span></div><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(s.it.name)} quarterly net profit">${g}</svg></div>`;
  };

  // ---- insights ----
  const ins = [], byTtm = S.filter(s => s.ttm != null).sort((a, b) => b.ttm - a.ttm);
  if (byTtm.length > 1) {
    const a = byTtm[0], z = byTtm[byTtm.length - 1];
    ins.push(`<b>Strongest momentum:</b> ${esc(a.it.name)}'s last four quarters earned ${pct(a.ttm)} more than the four before. ${z.ttm < 0 ? `<b>Weakest:</b> ${esc(z.it.name)} (${pct(z.ttm)}).` : `Even the slowest, ${esc(z.it.name)}, is ${pct(z.ttm)}.`}`);
  }
  const climbers = S.filter(s => s.upRun >= 3).map(s => `${esc(s.it.name)} (${s.upRun} in a row)`);
  if (climbers.length) ins.push(`<b>Steady climbers:</b> ${climbers.join(", ")} beat the same quarter a year earlier quarter after quarter.`);
  const fallers = S.filter(s => s.dnRun >= 3).map(s => `${esc(s.it.name)} (${s.dnRun} in a row)`);
  if (fallers.length) ins.push(`<b>Losing ground:</b> ${fallers.join(", ")} fell short of the year-earlier quarter repeatedly.`);
  const best = S.filter(s => s.best && s.last > 0).map(s => esc(s.it.name));
  if (best.length) ins.push(`<b>Best quarter in two years:</b> ${best.join(", ")} just posted the highest profit of the eight quarters shown.`);
  const worst = S.filter(s => s.worst).map(s => esc(s.it.name));
  if (worst.length) ins.push(`<b>Weakest quarter in two years:</b> ${worst.join(", ")} just posted the lowest of the eight quarters shown.`);
  const acc = S.filter(s => s.accel != null && s.accel > 15 && s.yoy > 0).map(s => esc(s.it.name)), dec = S.filter(s => s.accel != null && s.accel < -15).map(s => esc(s.it.name));
  if (acc.length || dec.length) ins.push(`${acc.length ? `<b>Speeding up:</b> ${acc.join(", ")} grew faster in the latest quarter than in the one before. ` : ""}${dec.length ? `<b>Slowing down:</b> ${dec.join(", ")} grew more slowly (or fell harder) than in the quarter before.` : ""}`);
  const mg = S.filter(s => s.mNow != null && s.mAgo != null).map(s => ({ s, d: s.mNow - s.mAgo })).sort((a, b) => b.d - a.d);
  if (mg.length > 1) {
    const a = mg[0], z = mg[mg.length - 1], w = x => `${esc(x.s.it.name)} (${x.s.mAgo.toFixed(1)}% → ${x.s.mNow.toFixed(1)}%)`;
    ins.push(`<b>Margins:</b> the biggest improvement on a year ago is ${w(a)}${z.d < 0 ? `; the biggest squeeze is ${w(z)}` : ""}. Margin here is quarterly net profit per RM100 of revenue.`);
  }
  const loss = S.filter(s => s.losses > 0).map(s => `${esc(s.it.name)} (${s.losses})`);
  if (loss.length) ins.push(`<b>Loss quarters in the last two years:</b> ${loss.join(", ")}. Most come from one-off write-downs rather than the core business; check the notes on this page.`);
  const lumpy = S.map(s => { const v = s.it.ni.filter(x => x > 0); if (v.length < 6) return null; const m = sum(v) / v.length, sd = Math.sqrt(sum(v.map(x => (x - m) ** 2)) / v.length); return { s, cv: sd / m }; }).filter(Boolean).sort((a, b) => a.cv - b.cv);
  if (lumpy.length > 2) ins.push(`<b>Most predictable:</b> ${esc(lumpy[0].s.it.name)}'s quarterly profit varies least. <b>Lumpiest:</b> ${esc(lumpy[lumpy.length - 1].s.it.name)}, so judge it on full years or four-quarter totals, not single quarters.`);

  const rows = S.map(s => `<tr><td>${esc(s.it.name)}</td><td>${lab(s.it.d[s.n - 1])}</td><td class="n">${f0(s.last)}</td><td class="n ${cls(s.yoy)}">${pct(s.yoy)}</td><td class="n ${cls(s.qoq)}">${pct(s.qoq)}</td><td class="n">${f0(s.t4)}</td><td class="n ${cls(s.ttm)}">${pct(s.ttm)}</td><td class="n">${s.mNow == null ? "–" : s.mNow.toFixed(1) + "%"}</td><td class="n">${s.mAgo == null ? "–" : s.mAgo.toFixed(1) + "%"}</td></tr>`).join("");
  const units = [...new Set(S.map(s => s.unit))];

  const host = document.createElement("section"); host.className = "card qsec";
  host.innerHTML = `<style>
    .qsec .qg { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 12px; margin: 6px 0 16px; }
    .qsec .qm { border: 1px solid var(--line, #dde); border-radius: 10px; padding: 8px 10px 4px; background: var(--surface, #fff); }
    .qsec .qh { display: flex; justify-content: space-between; gap: 8px; font-size: 13px; }
    .qsec .qh span { font: 600 12px var(--mono, monospace); color: var(--ink-2, #445); white-space: nowrap; }
    .qsec .qh i { font-style: normal; } .qsec .up { color: var(--c4, #2d64a8); } .qsec .dn { color: var(--dn, #c0392b); }
    .qsec svg { width: 100%; height: auto; display: block; }
    .qsec ul.take { margin-top: 14px; }
  </style>
  <h2>Quarter by quarter: the last eight quarters</h2>
  <p class="sub">Net profit each quarter (${units.map(esc).join(", ")}). Grey bars are earlier quarters, the blue bar is the latest, red is a loss. The figure beside each name is the latest quarter and its change on the same quarter a year earlier. Hover a bar for its value.</p>
  <div class="legend"><span><i style="background:${GREY}"></i>Earlier quarters</span><span><i style="background:${BLUE}"></i>Latest quarter</span><span><i style="background:${RED}"></i>Loss</span></div>
  <div class="qg">${S.map(mini).join("")}</div>
  <h3 style="margin:6px 0 8px;font:700 16px var(--display)">Momentum</h3>
  <div class="scroll"><table><thead><tr><th>Company</th><th>Latest quarter</th><th>Profit</th><th>vs year ago</th><th>vs previous quarter</th><th>Last 4 quarters</th><th>vs 4 before</th><th>Margin now</th><th>Margin year ago</th></tr></thead><tbody>${rows}</tbody></table></div>
  <h3 style="margin:16px 0 4px;font:700 16px var(--display)">What the quarters say</h3>
  <ul class="take">${ins.map(x => `<li>${x}</li>`).join("")}</ul>
  <p class="note">${Q.note || ""} Quarterly figures from stockanalysis.com (company filings), checked 17 December 2026. Quarters are calendar quarter-ends; companies with non-December years are shown by the month their quarter ends.</p>`;
  const anchor = document.querySelector(Q.after || Q.before || "#tables");
  if (anchor && Q.after) anchor.after(host); else if (anchor) anchor.before(host); else (document.querySelector("main") || document.body).appendChild(host);
})();
