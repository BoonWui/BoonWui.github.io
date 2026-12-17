// All-companies comparison page. Data in global D (from the generator).
(function () {
  const $ = s => document.querySelector(s);
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const sum = a => a.reduce((x, y) => x + y, 0);
  const pc = (a, b) => b > 0 ? (a / b - 1) * 100 : null;
  const f0 = v => v == null ? "–" : Math.round(v).toLocaleString("en-US");
  const pct = (v, dp = 1) => v == null ? "–" : (v >= 0 ? "+" : "") + v.toFixed(dp) + "%";
  const cls = v => v == null ? "" : v >= 0 ? "up" : "dn";
  const med = a => { const b = a.filter(v => v != null).sort((x, y) => x - y); if (!b.length) return null; const m = b.length >> 1; return b.length % 2 ? b[m] : (b[m - 1] + b[m]) / 2; };
  const rm = v => Math.abs(v) >= 1000 ? "RM" + (v / 1000).toFixed(2) + "bn" : "RM" + f0(v) + "m";

  D.forEach(c => {
    c.rg = c.rev ? pc(c.rev[1], c.rev[0]) : null;
    c.pg = pc(c.np[1], c.np[0]);
    c.mg = c.rev ? c.np[1] / c.rev[1] * 100 : null;
    c.lg = pc(c.lp[1], c.lp[0]);
    c.mom = c.q ? pc(sum(c.q.slice(4)), sum(c.q.slice(0, 4))) : null;
    c.qy = c.q ? pc(c.q[7], c.q[3]) : null;
  });
  // percentile scores
  const pctl = key => { const v = D.filter(c => c[key] != null).sort((a, b) => a[key] - b[key]); v.forEach((c, i) => c["p_" + key] = v.length > 1 ? i / (v.length - 1) * 100 : 50); };
  ["pg", "lg", "mom", "mg"].forEach(pctl);
  const banks = D.filter(c => c.roe != null).sort((a, b) => a.roe - b.roe); banks.forEach((c, i) => c.p_mg = banks.length > 1 ? i / (banks.length - 1) * 100 : 50);
  D.forEach(c => { const p = ["p_pg", "p_lg", "p_mom", "p_mg"].map(k => c[k]).filter(v => v != null); c.score = p.length ? sum(p) / p.length : null; });
  const rankS = D.filter(c => c.score != null).sort((a, b) => b.score - a.score); rankS.forEach((c, i) => c.rank = i + 1);

  // tiles
  const tp1 = sum(D.map(c => c.np[1])), tp0 = sum(D.map(c => c.np[0]));
  const bm = D.filter(c => c.mg != null).sort((a, b) => b.mg - a.mg)[0], bo = rankS[0], bmo = D.filter(c => c.mom != null).sort((a, b) => b.mom - a.mom)[0];
  $("#tiles").innerHTML = [["Companies covered", D.length + "", "across " + new Set(D.map(c => c.ind)).size + " industries"],
    ["Combined net profit", rm(tp1), `<span class="${cls(pc(tp1, tp0))}">${pct(pc(tp1, tp0))}</span> on the year before`],
    ["Highest margin", bm.name, `RM${bm.mg.toFixed(1)} profit per RM100 of revenue`],
    ["Best overall score", bo.name, `${bo.ind} · score ${bo.score.toFixed(0)} of 100`]].map(([k, v, s]) => `<div class="tile"><div class="k">${k}</div><div class="v">${esc(v)}</div><div class="s">${s}</div></div>`).join("");

  // table
  const COLS = [["name", "Company"], ["ind", "Industry"], ["rev1", "Revenue"], ["rg", "Revenue growth"], ["np1", "Net profit"], ["pg", "Profit growth"], ["eff", "Margin / ROE"],
    ["lbl", "Latest period"], ["lg", "Profit growth now"], ["mom", "Momentum"], ["q", "Last 8 quarters"], ["score", "Score"]];
  const val = (c, k) => k === "rev1" ? (c.rev ? c.rev[1] : null) : k === "np1" ? c.np[1] : k === "eff" ? (c.mg ?? c.roe) : c[k];
  let sortK = "np1", dir = -1, ind = "All", query = "";
  const spark = q => { if (!q) return "<span class='cnt'>–</span>"; const mx = Math.max(0, ...q), mn = Math.min(0, ...q), sp = (mx - mn) || 1, W = 84, H = 22, bw = W / 8, y = v => (mx - v) / sp * H;
    return `<svg class="spark" viewBox="0 0 ${W} ${H}">${q.map((v, i) => `<rect x="${(i * bw + 1).toFixed(1)}" y="${Math.min(y(v), y(0)).toFixed(1)}" width="${(bw - 2).toFixed(1)}" height="${Math.max(1, Math.abs(y(v) - y(0))).toFixed(1)}" fill="${v < 0 ? "var(--dn)" : i === 7 ? "var(--c4)" : "var(--c3)"}"/>`).join("")}</svg>`; };
  const shown = () => D.filter(c => (ind === "All" || c.ind === ind) && (!query || (c.name + " " + c.ind).toLowerCase().includes(query)))
    .sort((a, b) => { const x = val(a, sortK), y = val(b, sortK); if (x == null && y == null) return 0; if (x == null) return 1; if (y == null) return -1; return typeof x === "string" ? dir * x.localeCompare(y) : dir * (x - y); });
  const render = () => {
    const S = shown();
    $("#tAll").innerHTML = `<thead><tr>${COLS.map(([k, h]) => `<th data-k="${k}" class="${k === sortK ? "on" : ""}">${h}${k === sortK ? (dir < 0 ? " ↓" : " ↑") : ""}</th>`).join("")}</tr></thead><tbody>${S.map(c => `<tr>
      <td><a href="../${c.slug}/">${esc(c.name)}</a></td><td class="i">${esc(c.ind)}</td>
      <td class="n">${c.rev ? f0(c.rev[1]) : "–"}</td><td class="n ${cls(c.rg)}">${pct(c.rg)}</td>
      <td class="n ${c.np[1] < 0 ? "dn" : ""}">${f0(c.np[1])}</td><td class="n ${cls(c.pg)}">${c.pg == null ? (c.np[0] <= 0 ? "from a loss" : "–") : pct(c.pg)}</td>
      <td class="n">${c.mg != null ? c.mg.toFixed(1) + "%" : c.roe != null ? "ROE " + c.roe.toFixed(1) + "%" : "–"}</td>
      <td class="n">${esc(c.lbl)}</td><td class="n ${cls(c.lg)}">${c.lg == null ? (c.lp[0] <= 0 ? "from a loss" : "–") : pct(c.lg)}</td>
      <td class="n ${cls(c.mom)}">${pct(c.mom)}</td><td class="n">${spark(c.q)}</td>
      <td class="n">${c.score == null ? "–" : `<span class="rk ${c.rank <= 10 ? "t" : ""}" title="Rank ${c.rank} of ${rankS.length}">${c.score.toFixed(0)}</span>`}</td></tr>`).join("")}</tbody>`;
    $("#cnt").textContent = S.length + " of " + D.length + " companies";
    document.querySelectorAll("#tAll th").forEach(th => th.onclick = () => { const k = th.dataset.k; if (k === "q") return; if (k === sortK) dir = -dir; else { sortK = k; dir = (k === "name" || k === "ind" || k === "lbl") ? 1 : -1; } render(); });
    document.querySelectorAll("#inds button").forEach(b => b.setAttribute("aria-pressed", b.dataset.i === ind));
    topChart(S);
  };
  const LBL = { np1: "net profit (RM m)", rev1: "revenue (RM m)", rg: "revenue growth", pg: "profit growth, last year", eff: "net margin (banks: ROE)", lg: "profit growth now", mom: "momentum, last four quarters", score: "overall score" };
  const topChart = S => {
    const k = LBL[sortK] ? sortK : "np1", rows = S.filter(c => val(c, k) != null).slice(0, 12), isP = !["np1", "rev1", "score"].includes(k);
    $("#topH").textContent = `Top ${rows.length}${ind === "All" ? "" : " in " + ind}: ${LBL[k]}${dir > 0 && k === sortK ? " (lowest first)" : ""}`;
    if (!rows.length) { $("#chTop").innerHTML = ""; return; }
    const vals = rows.map(c => val(c, k)), mx = Math.max(0, ...vals), mn = Math.min(0, ...vals), W = 760, L = 170, R = 70, bh = 24, H = rows.length * bh + 10, sx = v => L + (v - mn) / ((mx - mn) || 1) * (W - L - R);
    $("#chTop").innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Top companies">${rows.map((c, i) => { const v = val(c, k), y = 5 + i * bh, x0 = sx(0), x1 = sx(v);
      return `<text x="${L - 8}" y="${y + 15}" text-anchor="end" font-size="12" fill="var(--ink-2)">${esc(c.name)}</text><rect x="${Math.min(x0, x1).toFixed(1)}" y="${y + 3}" width="${Math.max(1, Math.abs(x1 - x0)).toFixed(1)}" height="${bh - 8}" rx="3" fill="${v < 0 ? "var(--dn)" : "var(--c4)"}"/><text x="${(Math.max(x0, x1) + 6).toFixed(1)}" y="${y + 15}" font-size="11" font-family="var(--mono)" fill="var(--ink-2)">${isP ? (k === "eff" && c.mg == null ? "ROE " : "") + (k === "eff" ? v.toFixed(1) + "%" : pct(v, 0)) : k === "score" ? v.toFixed(0) : f0(v)}</text>`; }).join("")}</svg>`;
  };
  const inds = ["All", ...[...new Set(D.map(c => c.ind))].sort()];
  $("#inds").innerHTML = inds.map(i => `<button type="button" data-i="${esc(i)}">${esc(i)}</button>`).join("");
  $("#inds").addEventListener("click", e => { const b = e.target.closest("button"); if (b) { ind = b.dataset.i; render(); } });
  const PRE = [["Biggest profit", "np1", -1], ["Highest margin", "eff", -1], ["Fastest growth last year", "pg", -1], ["Fastest growth now", "lg", -1], ["Best momentum", "mom", -1], ["Best overall", "score", -1], ["Falling now", "lg", 1]];
  $("#presets").innerHTML = PRE.map(([t], i) => `<button type="button" data-p="${i}">${t}</button>`).join("");
  $("#presets").addEventListener("click", e => { const b = e.target.closest("button"); if (!b) return; const [, k, d] = PRE[+b.dataset.p]; sortK = k; dir = d; document.querySelectorAll("#presets button").forEach(x => x.setAttribute("aria-pressed", x === b)); render(); });
  $("#q").addEventListener("input", e => { query = e.target.value.trim().toLowerCase(); render(); });
  render();

  // scorecard
  const scRow = c => `<tr><td><span class="rk ${c.rank <= 10 ? "t" : ""}">${c.rank}</span></td><td><a href="../${c.slug}/">${esc(c.name)}</a></td><td class="i">${esc(c.ind)}</td><td class="n">${c.score.toFixed(0)}</td><td class="n ${cls(c.lg)}">${pct(c.lg, 0)}</td><td class="n ${cls(c.mom)}">${pct(c.mom, 0)}</td></tr>`;
  const scHead = `<thead><tr><th>#</th><th>Company</th><th>Industry</th><th>Score</th><th>Growth now</th><th>Momentum</th></tr></thead>`;
  $("#tBest").innerHTML = scHead + "<tbody>" + rankS.slice(0, 10).map(scRow).join("") + "</tbody>";
  $("#tWorst").innerHTML = scHead + "<tbody>" + rankS.slice(-10).reverse().map(scRow).join("") + "</tbody>";

  // industries
  const IS = inds.slice(1).map(i => { const C = D.filter(c => c.ind === i), r = C.filter(c => c.rev);
    return { i, n: C.length, rev: r.length === C.length ? sum(r.map(c => c.rev[1])) : null, np1: sum(C.map(c => c.np[1])), np0: sum(C.map(c => c.np[0])),
      mg: med(C.map(c => c.mg)), pg: med(C.map(c => c.pg)), lg: med(C.map(c => c.lg)), mom: med(C.map(c => c.mom)), top: C.filter(c => c.score != null).sort((a, b) => b.score - a.score)[0] }; })
    .sort((a, b) => b.np1 - a.np1);
  $("#tInd").innerHTML = `<thead><tr><th>Industry</th><th>Companies</th><th>Revenue</th><th>Net profit</th><th>Change</th><th>Median margin</th><th>Median growth now</th><th>Median momentum</th><th>Top scorer</th></tr></thead><tbody>${IS.map(x => `<tr><td>${esc(x.i)}</td><td class="n">${x.n}</td><td class="n">${x.rev == null ? "–" : f0(x.rev)}</td><td class="n">${f0(x.np1)}</td><td class="n ${cls(pc(x.np1, x.np0))}">${pct(pc(x.np1, x.np0))}</td><td class="n">${x.mg == null ? "–" : x.mg.toFixed(1) + "%"}</td><td class="n ${cls(x.lg)}">${pct(x.lg)}</td><td class="n ${cls(x.mom)}">${pct(x.mom)}</td><td>${x.top ? esc(x.top.name) : "–"}</td></tr>`).join("")}</tbody>`;

  // insights
  const T = [], byNp = D.slice().sort((a, b) => b.np[1] - a.np[1]), top3 = byNp.slice(0, 3);
  T.push(`<b>Profit is concentrated:</b> ${top3.map(c => `${esc(c.name)} (${rm(c.np[1])})`).join(", ")} together earn ${(sum(top3.map(c => c.np[1])) / tp1 * 100).toFixed(0)}% of the ${D.length} companies' combined ${rm(tp1)}.`);
  const mgs = D.filter(c => c.mg != null).sort((a, b) => b.mg - a.mg);
  T.push(`<b>Highest margins:</b> ${mgs.slice(0, 3).map(c => `${esc(c.name)} (${c.mg.toFixed(0)}%)`).join(", ")}. <b>Thinnest:</b> ${mgs.filter(c => c.mg > 0).slice(-3).reverse().map(c => `${esc(c.name)} (${c.mg.toFixed(1)}%)`).join(", ")}. Mall owners, ports and pipelines keep far more of each ringgit than builders, traders and refiners.`);
  const lgs = D.filter(c => c.lg != null).sort((a, b) => b.lg - a.lg);
  T.push(`<b>Fastest growing now:</b> ${lgs.slice(0, 4).map(c => `${esc(c.name)} (${pct(c.lg, 0)})`).join(", ")}. <b>Falling hardest:</b> ${lgs.slice(-4).reverse().map(c => `${esc(c.name)} (${pct(c.lg, 0)})`).join(", ")}.`);
  const up = lgs.filter(c => c.lg > 0).length;
  T.push(`<b>Breadth:</b> ${up} of ${lgs.length} companies are growing profit in their latest reported period${up / lgs.length > 0.6 ? ", a broadly healthy picture" : up / lgs.length < 0.4 ? ", more falling than rising" : ", a mixed picture"}.`);
  const im = IS.filter(x => x.mom != null).sort((a, b) => b.mom - a.mom);
  T.push(`<b>Industries with the most momentum:</b> ${im.slice(0, 3).map(x => `${esc(x.i)} (${pct(x.mom, 0)})`).join(", ")}. <b>Least:</b> ${im.slice(-2).reverse().map(x => `${esc(x.i)} (${pct(x.mom, 0)})`).join(", ")}. Median company, last four quarters against the four before.`);
  T.push(`<b>Best all-rounders:</b> ${rankS.slice(0, 5).map(c => `${esc(c.name)} (${esc(c.ind)})`).join(", ")} score highest across growth, momentum and margins. <b>Weakest:</b> ${rankS.slice(-3).reverse().map(c => esc(c.name)).join(", ")}.`);
  const loss = D.filter(c => c.np[1] < 0);
  if (loss.length) T.push(`<b>Loss-makers last year:</b> ${loss.map(c => `${esc(c.name)} (${rm(c.np[1])})`).join(", ")}. Check each industry page for whether the loss was one-off.`);
  $("#take").innerHTML = T.map(x => `<li>${x}</li>`).join("");
  $("#links").innerHTML = inds.slice(1).map(i => { const c = D.find(x => x.ind === i); return `<a href="../${c.slug}/">${esc(i)}</a>`; }).join(" · ");
})();
