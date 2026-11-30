/* Indonesia CPO reference price forecast: shared renderer.
   renderRefForecast(element, data) where data is data/indonesia_ref_forecast.json.
   loadRefForecast(element, url) fetches the file first. */
(function () {
  var MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  function mon(ym) { return MON[+ym.slice(5, 7) - 1] + ' ' + ym.slice(0, 4); }
  function day(s) { return +s.slice(8, 10) + ' ' + MON[+s.slice(5, 7) - 1]; }
  function f(v, d) { return v == null || !isFinite(v) ? '–' : (+v).toLocaleString('en-US', { minimumFractionDigits: d || 0, maximumFractionDigits: d || 0 }); }
  function css() {
    if (document.getElementById('rf-css')) return;
    var s = document.createElement('style'); s.id = 'rf-css';
    s.textContent = '.rf{display:grid;gap:12px;font-size:14px}.rf table{width:100%;border-collapse:collapse;font-size:13px}.rf th,.rf td{padding:5px 6px;text-align:right;white-space:nowrap;border-bottom:1px solid var(--line,#e2e8f0)}.rf th:first-child,.rf td:first-child{text-align:left}.rf th{font:600 11px var(--mono,ui-monospace,monospace);text-transform:uppercase;letter-spacing:.03em;color:var(--muted,#64748b)}.rf td{font-family:var(--mono,ui-monospace,monospace)}.rf .rfw{overflow-x:auto}.rf .rfm{display:grid;gap:6px}.rf .rfm h4{margin:0;font:700 14px var(--display,inherit)}.rf .bar{display:grid;grid-template-columns:190px 1fr 120px;gap:8px;align-items:center;font:12.5px var(--mono,ui-monospace,monospace)}.rf .bar i{display:block;height:12px;border-radius:3px;background:var(--blue,#2563eb)}.rf .bar.best i{background:var(--accent,#1e40af)}.rf .bar span:last-child{text-align:right;color:var(--muted,#64748b)}@media(max-width:560px){.rf .bar{grid-template-columns:120px 1fr 96px;font-size:11px}}.rf details{border:1px solid var(--line,#e2e8f0);border-radius:8px;padding:8px 12px}.rf summary{cursor:pointer;font-weight:600}.rf details p,.rf details li{font-size:13.5px;line-height:1.55;color:var(--ink-2,inherit)}.rf details ol,.rf details ul{padding-left:18px;margin:6px 0}.rf .note{font-size:12.5px;color:var(--muted,#64748b);margin:0}';
    document.head.appendChild(s);
  }
  window.renderRefForecast = function (el, D) {
    if (!el || !D || !D.forecast) return;
    css();
    var F = D.forecast, fit = D.fit, last = D.official[D.official.length - 1];
    var h = '<div class="rf">';
    if (!F.length) h += '<p class="note">No month to forecast yet: the next reference window has not started.</p>';
    else {
      h += '<div class="rfw"><table><tr><th>Month</th><th>Days in</th><th>FCPO US$</th><th>Reference</th><th>Bracket</th><th>Levy + duty</th><th>Total</th></tr>';
      if (last) h += '<tr style="color:var(--muted,#64748b)"><td>' + mon(last.m) + '<br><small>official</small></td><td></td><td></td><td>' + f(last.ref, 1) + '</td><td>' + bk(last.ref) + '</td><td>' + f(last.ref * D.levyPct / 100, 0) + ' + ' + f(D.duty[bk(last.ref) - 1]) + '</td><td><b>' + f(last.ref * D.levyPct / 100 + D.duty[bk(last.ref) - 1], 1) + '</b></td></tr>';
      F.forEach(function (r) {
        h += '<tr><td><b>' + mon(r.m) + '</b><br><small style="color:var(--muted,#64748b)">' + day(r.from) + ' – ' + day(r.to) + '</small></td><td>' + r.daysDone + ' of ' + (r.daysDone + r.daysLeft) + '</td><td>' + f(r.fcpoUsdWindow, 0) + '</td><td><b>' + f(r.est, 0) + '</b> <span style="color:var(--muted,#64748b)">(' + f(r.lo, 0) + '–' + f(r.hi, 0) + ')</span></td><td>' + r.bracket + '</td><td>' + f(r.levy, 0) + ' + ' + f(r.duty) + '</td><td><b>' + f(r.total, 1) + '</b></td></tr>';
      });
      h += '</table></div>';
      F.forEach(function (r) {
        h += '<div class="rfm"><h4>' + mon(r.m) + ': chance of each bracket</h4>';
        var mx = Math.max.apply(null, r.probs.map(function (p) { return p.p; }));
        r.probs.forEach(function (p) {
          h += '<div class="bar' + (p.p === mx ? ' best' : '') + '"><span>Bracket ' + p.bracket + ' ($' + f(p.lo) + '–' + f(p.hi) + ')</span><span><i style="width:' + Math.max(2, p.p * 100) + '%"></i></span><span>' + Math.round(p.p * 100) + '% · $' + f(p.total, 0) + '/t</span></div>';
        });
        h += '<p class="note">' + (r.daysLeft ? r.daysDone + ' of ' + (r.daysDone + r.daysLeft) + ' trading days in; the other ' + r.daysLeft + ' assume FCPO stays near US$' + f(r.fcpoUsdAssumed) + ' (the latest close). Firms up each day.' : 'Price window complete; only the ratio to the official price is uncertain.') + '</p></div>';
      });
    }
    h += '<details><summary>How Indonesia sets the reference price, and how this estimate works</summary>' +
      '<p><b>Official method (Ministry of Trade, each month):</b></p><ol>' +
      '<li><b>Window.</b> Prices from about the 20th of two months before to the 19th of the month before (December uses 20 Oct – 19 Nov).</li>' +
      '<li><b>Three markets.</b> Average CPO price in US$/t for Indonesia (KPBN tender), Malaysia and Rotterdam (CIF).</li>' +
      '<li><b>Combine.</b> If all three are within US$40 of each other: weighted average, Indonesia 60%, Malaysia 20%, Rotterdam 20%. If any two are more than US$40 apart: drop the outlier and average the two closest. Example: 960 / 990 / 995 → 0.6×960 + 0.2×990 + 0.2×995 = 973. Example: 960 / 990 / 1,080 → drop 1,080 → (960 + 990) ÷ 2 = 975.</li>' +
      '<li><b>Bracket and duty.</b> The price falls into a US$50 bracket (bracket 6 is $881–930, 7 is $931–980, 8 is $981–1,030); each bracket has a fixed duty (CPO: $74, $124, $148).</li>' +
      '<li><b>Levy.</b> ' + D.levyPct + '% of the reference price for CPO. Total cost per tonne = levy + duty.</li></ol>' +
      '<p><b>This estimate:</b> the three official input prices are not in free daily data, so the estimate uses FCPO third month converted to US$ over the same window, times the usual ratio of the official price to it. The ratio over the last ' + fit.months.length + ' months averaged <b>' + fit.ratioMean.toFixed(3) + '</b> (spread ±' + fit.ratioSd.toFixed(3) + '): ' +
      fit.months.map(function (m) { return mon(m.m).slice(0, 3) + ' ' + m.ratio.toFixed(3); }).join(', ') + '. The official price sits below FCPO because it is mostly Indonesia’s own spot price, while FCPO third month is a futures price for delivery three months ahead. Bracket chances combine the ratio’s spread with how far FCPO could still move in the days left.</p></details>' +
      '<p class="note">Updated ' + D.updated + ' from FCPO to ' + day(D.asOf) + '. An estimate, not the official figure; the decree is usually published in the first days of the month.</p></div>';
    el.innerHTML = h;
    function bk(p) { return p <= 680 ? 1 : Math.min(17, Math.ceil((p - 680) / 50) + 1); }
  };
  window.loadRefForecast = function (el, url) {
    if (!el) return;
    fetch(url, { cache: 'no-cache' }).then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (d) { window.renderRefForecast(el, d); })
      .catch(function (e) { el.innerHTML = '<p style="color:var(--muted,#64748b);font-size:13px">Forecast unavailable (' + e.message + ').</p>'; });
  };
})();
