/* Holo3D: a holographic 3D view for the "How it connects" maps (Palm Oil Connections, US Market Connections).
   Loads three.js on first use. API: Holo3D.mount(el, {nodes, links, center, onPick}) -> {destroy()}
   nodes: {id, x, z (2D layout), h (height: + floats up, - sinks), r, color ('up'|'down'|'flat' or hex), label, big, pulse (0 none .. 1 fast)}
   links: {a, b (node ids or 'center'), color, op (opacity), flow (true = particles run a -> b), speed}
   center: {label, sub, color}
*/
(function () {
  'use strict';
  var THREE_URL = 'https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js';
  var loading = null;
  function loadThree() {
    if (window.THREE) return Promise.resolve(window.THREE);
    if (loading) return loading;
    loading = new Promise(function (ok, bad) {
      var s = document.createElement('script'); s.src = THREE_URL; s.async = true;
      s.onload = function () { ok(window.THREE); }; s.onerror = function () { loading = null; bad(new Error('three.js failed to load')); };
      document.head.appendChild(s);
    });
    return loading;
  }
  var PAL = { up: 0x4da3ff, down: 0xff5470, flat: 0x8aa0bf, cyan: 0x5fd4ff, grid: 0x2a6f9e };
  function hex(c) { return typeof c === 'number' ? c : PAL[c] != null ? PAL[c] : parseInt(String(c).replace('#', ''), 16) || PAL.flat; }
  var still = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  function glowTexture(T) {
    var c = document.createElement('canvas'); c.width = c.height = 64;
    var g = c.getContext('2d'), gr = g.createRadialGradient(32, 32, 0, 32, 32, 32);
    gr.addColorStop(0, 'rgba(255,255,255,1)'); gr.addColorStop(0.25, 'rgba(255,255,255,.55)'); gr.addColorStop(1, 'rgba(255,255,255,0)');
    g.fillStyle = gr; g.fillRect(0, 0, 64, 64);
    var t = new T.CanvasTexture(c); return t;
  }

  function mount(el, cfg) {
    var dead = false, api = { destroy: function () { dead = true; } };
    el.innerHTML = '<div class="h3-wrap" style="position:relative;width:100%;height:100%;overflow:hidden;border-radius:10px;background:radial-gradient(ellipse at 50% 45%,#0b2340 0%,#06111f 55%,#03070e 100%);touch-action:none;cursor:grab">' +
      '<div class="h3-load" style="position:absolute;inset:0;display:grid;place-items:center;color:#7fc8ff;font:600 13px ui-monospace,monospace;letter-spacing:.12em">INITIALISING HOLOGRAM…</div>' +
      '<div class="h3-labels" style="position:absolute;inset:0;pointer-events:none"></div>' +
      '<div class="h3-tip" style="position:absolute;pointer-events:none;display:none;padding:5px 9px;border:1px solid rgba(95,212,255,.55);border-radius:6px;background:rgba(4,16,31,.88);color:#dff3ff;font:600 12px ui-monospace,monospace;white-space:nowrap;box-shadow:0 0 14px rgba(95,212,255,.35)"></div>' +
      '<div style="position:absolute;left:12px;bottom:10px;color:rgba(160,210,255,.75);font:500 11px ui-monospace,monospace;letter-spacing:.05em;pointer-events:none">DRAG TO ROTATE · SCROLL OR PINCH TO ZOOM · TAP A NODE</div>' +
      '<div style="position:absolute;left:12px;top:10px;color:rgba(160,210,255,.75);font:500 11px ui-monospace,monospace;letter-spacing:.05em;pointer-events:none">ABOVE THE GRID = PUSHING UP<br>BELOW = PUSHING DOWN</div></div>';
    var wrap = el.firstChild, labelsEl = wrap.querySelector('.h3-labels'), tip = wrap.querySelector('.h3-tip');
    loadThree().then(function (T) {
      if (dead) return;
      wrap.querySelector('.h3-load').remove();
      var W = wrap.clientWidth, H = wrap.clientHeight;
      var renderer = new T.WebGLRenderer({ antialias: true, alpha: true });
      renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1)); renderer.setSize(W, H);
      wrap.insertBefore(renderer.domElement, labelsEl);
      var scene = new T.Scene(); scene.fog = new T.FogExp2(0x03070e, 0.006);
      var cam = new T.PerspectiveCamera(45, W / H, 0.1, 2000);
      var tex = glowTexture(T);
      var root = new T.Group(); scene.add(root);

      // floor: polar grid, rings and a scanning pulse
      var grid = new T.PolarGridHelper(62, 24, 8, 96, PAL.grid, PAL.grid);
      grid.material.transparent = true; grid.material.opacity = 0.28; grid.material.blending = T.AdditiveBlending; root.add(grid);
      var ringGeo = new T.RingGeometry(0.98, 1, 128), scan = new T.Mesh(ringGeo, new T.MeshBasicMaterial({ color: PAL.cyan, transparent: true, opacity: 0.6, side: T.DoubleSide, blending: T.AdditiveBlending, depthWrite: false }));
      scan.rotation.x = -Math.PI / 2; root.add(scan);
      var edge = new T.Mesh(new T.RingGeometry(61.6, 62.2, 160), new T.MeshBasicMaterial({ color: PAL.cyan, transparent: true, opacity: 0.45, side: T.DoubleSide, blending: T.AdditiveBlending }));
      edge.rotation.x = -Math.PI / 2; root.add(edge);

      // centre: arc-reactor core
      var core = new T.Group(); root.add(core);
      var cc = hex(cfg.center && cfg.center.color || 'cyan');
      var ico = new T.Mesh(new T.IcosahedronGeometry(4.2, 1), new T.MeshBasicMaterial({ color: cc, wireframe: true, transparent: true, opacity: 0.85, blending: T.AdditiveBlending }));
      core.add(ico);
      var rings = [];
      [[6.2, 0.12, 0.9], [7.6, 0.08, 0.6], [9.2, 0.06, 0.4]].forEach(function (q, i) {
        var m = new T.Mesh(new T.TorusGeometry(q[0], q[1], 8, 96), new T.MeshBasicMaterial({ color: i ? PAL.cyan : cc, transparent: true, opacity: q[2], blending: T.AdditiveBlending }));
        m.rotation.x = Math.PI / 2 + i * 0.5; m.rotation.y = i * 0.7; core.add(m); rings.push(m); });
      var cglow = new T.Sprite(new T.SpriteMaterial({ map: tex, color: cc, transparent: true, blending: T.AdditiveBlending, depthWrite: false })); cglow.scale.set(26, 26, 1); core.add(cglow);
      core.position.y = 0;

      // nodes
      var NS = 0.1, byId = { center: { pos: new T.Vector3(0, 0, 0) } }, picks = [], labelEls = [];
      cfg.nodes.forEach(function (n) {
        var col = hex(n.color), r = Math.max(0.55, n.r * NS * 0.9);
        var pos = new T.Vector3(n.x * NS, n.h || 0, n.z * NS);
        var mesh = new T.Mesh(new T.SphereGeometry(r, 18, 14), new T.MeshBasicMaterial({ color: col, transparent: true, opacity: 0.95 }));
        mesh.position.copy(pos); mesh.userData = n; root.add(mesh); picks.push(mesh);
        var halo = new T.Sprite(new T.SpriteMaterial({ map: tex, color: col, transparent: true, opacity: 0.75, blending: T.AdditiveBlending, depthWrite: false }));
        halo.position.copy(pos); halo.scale.set(r * 5, r * 5, 1); root.add(halo);
        // stem down (or up) to the grid
        if (Math.abs(pos.y) > 0.3) {
          var sg = new T.BufferGeometry().setFromPoints([pos.clone(), new T.Vector3(pos.x, 0, pos.z)]);
          root.add(new T.Line(sg, new T.LineBasicMaterial({ color: col, transparent: true, opacity: 0.35, blending: T.AdditiveBlending })));
          var foot = new T.Mesh(new T.RingGeometry(r * 0.8, r * 1.05, 24), new T.MeshBasicMaterial({ color: col, transparent: true, opacity: 0.5, side: T.DoubleSide, blending: T.AdditiveBlending }));
          foot.rotation.x = -Math.PI / 2; foot.position.set(pos.x, 0.02, pos.z); root.add(foot);
        }
        byId[n.id] = { pos: pos, mesh: mesh, halo: halo, r: r, n: n, ph: Math.random() * 6.28 };
        if (n.big) { var d = document.createElement('div'); d.textContent = n.label; d.style.cssText = 'position:absolute;transform:translate(-50%,-140%);color:#cfeaff;font:600 11px ui-sans-serif,system-ui,sans-serif;text-shadow:0 0 6px rgba(95,212,255,.9),0 0 2px #000;white-space:nowrap'; labelsEl.appendChild(d); labelEls.push([d, pos]); }
      });
      var cl = document.createElement('div');
      cl.innerHTML = '<b style="font:700 14px ui-sans-serif,system-ui,sans-serif;letter-spacing:.08em">' + (cfg.center ? cfg.center.label : '') + '</b><br><span style="font:600 11px ui-monospace,monospace">' + (cfg.center && cfg.center.sub || '') + '</span>';
      cl.style.cssText = 'position:absolute;transform:translate(-50%,-50%);text-align:center;color:#e6f6ff;text-shadow:0 0 10px rgba(95,212,255,1),0 0 3px #000;pointer-events:none';
      labelsEl.appendChild(cl); labelEls.push([cl, new T.Vector3(0, 13, 0)]);

      // links and flowing particles
      var flows = [];
      cfg.links.forEach(function (l) {
        var A = byId[l.a], B = byId[l.b]; if (!A || !B) return;
        var col = hex(l.color || 'cyan');
        var g = new T.BufferGeometry().setFromPoints([A.pos, B.pos]);
        root.add(new T.Line(g, new T.LineBasicMaterial({ color: col, transparent: true, opacity: l.op == null ? 0.35 : l.op, blending: T.AdditiveBlending, depthWrite: false })));
        if (l.flow) for (var k = 0; k < (l.count || 2); k++) {
          var sp = new T.Sprite(new T.SpriteMaterial({ map: tex, color: col, transparent: true, blending: T.AdditiveBlending, depthWrite: false }));
          var s0 = l.size || 1.4; sp.scale.set(s0, s0, 1); root.add(sp);
          flows.push({ s: sp, a: A.pos, b: B.pos, t: Math.random(), v: (l.speed || 0.4) * (0.8 + Math.random() * 0.4) });
        }
      });

      // camera orbit
      var th = 0.6, ph = 1.0, dist = 100, auto = !still, drag = null, pinch = null;
      function place() { cam.position.set(dist * Math.sin(ph) * Math.sin(th), dist * Math.cos(ph), dist * Math.sin(ph) * Math.cos(th)); cam.lookAt(0, 2, 0); }
      var cv = renderer.domElement;
      cv.addEventListener('pointerdown', function (e) { drag = { x: e.clientX, y: e.clientY, th: th, ph: ph, moved: false }; auto = false; wrap.style.cursor = 'grabbing'; cv.setPointerCapture(e.pointerId); });
      cv.addEventListener('pointermove', function (e) {
        if (drag) { var dx = e.clientX - drag.x, dy = e.clientY - drag.y; if (Math.abs(dx) + Math.abs(dy) > 4) drag.moved = true; th = drag.th - dx * 0.006; ph = Math.max(0.25, Math.min(1.5, drag.ph - dy * 0.005)); }
        hover(e);
      });
      cv.addEventListener('pointerup', function (e) { if (drag && !drag.moved) pick(e, true); drag = null; wrap.style.cursor = 'grab'; });
      cv.addEventListener('pointerleave', function () { tip.style.display = 'none'; hot = null; });
      cv.addEventListener('wheel', function (e) { e.preventDefault(); dist = Math.max(45, Math.min(220, dist * (1 + Math.sign(e.deltaY) * 0.08))); }, { passive: false });
      cv.addEventListener('touchmove', function (e) { if (e.touches.length === 2) { var d = Math.hypot(e.touches[0].clientX - e.touches[1].clientX, e.touches[0].clientY - e.touches[1].clientY); if (pinch) dist = Math.max(45, Math.min(220, dist * pinch / d)); pinch = d; drag = null; } }, { passive: true });
      cv.addEventListener('touchend', function () { pinch = null; });

      var ray = new T.Raycaster(), mv = new T.Vector2(), hot = null;
      function hit(e) { var b = cv.getBoundingClientRect(); mv.x = (e.clientX - b.left) / b.width * 2 - 1; mv.y = -(e.clientY - b.top) / b.height * 2 + 1; ray.setFromCamera(mv, cam); var h = ray.intersectObjects(picks)[0]; return h ? h.object : null; }
      function hover(e) {
        if (drag && drag.moved) return;
        var o = hit(e), b = wrap.getBoundingClientRect();
        if (o) { var n = o.userData; tip.innerHTML = n.label + (n.note ? '<br><span style="font-weight:500;color:#9fd2ff">' + n.note + '</span>' : ''); tip.style.display = 'block';
          tip.style.left = Math.min(e.clientX - b.left + 14, b.width - tip.offsetWidth - 6) + 'px'; tip.style.top = (e.clientY - b.top + 14) + 'px'; cv.style.cursor = 'pointer'; }
        else { tip.style.display = 'none'; cv.style.cursor = ''; }
        if (o !== hot) { hot = o; if (o && cfg.onPick) cfg.onPick(o.userData.id, false); }
      }
      function pick(e) { var o = hit(e); if (o && cfg.onPick) cfg.onPick(o.userData.id, true); }

      var ro = new ResizeObserver(function () { W = wrap.clientWidth; H = wrap.clientHeight; if (!W || !H) return; renderer.setSize(W, H); cam.aspect = W / H; cam.updateProjectionMatrix(); });
      ro.observe(wrap);
      var t0 = performance.now(), raf, v = new T.Vector3();
      function frame(now) {
        if (dead) return;
        var t = (now - t0) / 1000, dt = Math.min(0.05, (now - (frame.last || now)) / 1000); frame.last = now;
        if (auto) th += dt * 0.08;
        place();
        if (!still) {
          ico.rotation.y += dt * 0.5; ico.rotation.x += dt * 0.2;
          rings[0].rotation.z += dt * 0.7; rings[1].rotation.z -= dt * 0.45; rings[2].rotation.x += dt * 0.3;
          var beat = 1 + 0.18 * Math.max(0, Math.sin(t * (cfg.center && cfg.center.fast ? 4.8 : 2.4))); cglow.scale.set(26 * beat, 26 * beat, 1);
          var sc = (t * 0.35) % 1; scan.scale.set(4 + sc * 58, 4 + sc * 58, 1); scan.material.opacity = 0.55 * (1 - sc);
          Object.keys(byId).forEach(function (k) { var q = byId[k]; if (!q.halo) return; var p = q.n.pulse || 0;
            var s = q.r * 5 * (1 + (p ? 0.45 * Math.max(0, Math.sin(t * (1.5 + p * 4) + q.ph)) : 0.08 * Math.sin(t * 1.2 + q.ph)));
            if (hot && hot.userData.id === k) s *= 1.6; q.halo.scale.set(s, s, 1); });
          flows.forEach(function (f) { f.t = (f.t + dt * f.v) % 1; f.s.position.lerpVectors(f.a, f.b, f.t); f.s.material.opacity = Math.sin(f.t * Math.PI); });
        }
        renderer.render(scene, cam);
        labelEls.forEach(function (q) { v.copy(q[1]).project(cam); var hidden = v.z > 1; q[0].style.display = hidden ? 'none' : ''; q[0].style.left = ((v.x + 1) / 2 * W) + 'px'; q[0].style.top = ((1 - v.y) / 2 * H) + 'px'; });
        raf = requestAnimationFrame(frame);
      }
      raf = requestAnimationFrame(frame);
      api.destroy = function () { dead = true; cancelAnimationFrame(raf); ro.disconnect(); renderer.dispose(); scene.traverse(function (o) { if (o.geometry) o.geometry.dispose(); if (o.material) o.material.dispose(); }); el.innerHTML = ''; };
    }).catch(function () { wrap.querySelector('.h3-load').textContent = '3D view could not load here. Use the 2D map.'; });
    return api;
  }
  window.Holo3D = { mount: mount };
})();
