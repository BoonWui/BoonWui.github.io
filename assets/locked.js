/* Lock screen for the private pages.
   The page's own code and its data are published only AES-256-GCM encrypted (key from the password, PBKDF2-SHA256,
   310,000 rounds); they are decrypted here in the browser after the password. The plain pages and the code that
   builds them are kept in a private repository.
   After 5 wrong passwords this browser is locked out (24 hours, then 7 days, then 30 days). */
(function () {
  'use strict';
  var me = document.currentScript, PAGE = me.getAttribute('data-page'), KEY = me.getAttribute('data-key');
  var MAIN = { notes: 'notes_page', method: 'method_page', connections: 'palm_connections' }[PAGE];
  var TRIES = 'bwLock:' + PAGE, MAX = 5, LOCKS = [86400, 7 * 86400, 30 * 86400];
  var LIST = 'bwPrivatePages', HERE = location.pathname.replace(/^\//, '');
  var $ = function (id) { return document.getElementById(id); };
  function get(k) { try { return localStorage.getItem(k); } catch (x) { return null; } }
  function put(k, v) { try { if (v == null) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch (x) {} }
  function tries() { try { return JSON.parse(get(TRIES)) || { n: 0, locks: 0, until: 0 }; } catch (x) { return { n: 0, locks: 0, until: 0 }; } }
  function now() { return Math.floor(Date.now() / 1000); }
  function when(t) { return new Date(t * 1000).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }); }
  function listMe(t, on) { try { var L = JSON.parse(get(LIST) || '[]').filter(function (p) { return p[0] !== HERE; }); if (on) L.push([HERE, t, 'Private page (only on this device)']); put(LIST, L.length ? JSON.stringify(L) : null); } catch (x) {} }
  function b64(s) { var b = atob(s), u = new Uint8Array(b.length); for (var i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); return u; }
  function decrypt(enc, pw) {
    var te = new TextEncoder();
    return crypto.subtle.importKey('raw', te.encode(pw), 'PBKDF2', false, ['deriveKey'])
      .then(function (k) { return crypto.subtle.deriveKey({ name: 'PBKDF2', salt: b64(enc.salt), iterations: enc.iter, hash: 'SHA-256' }, k, { name: 'AES-GCM', length: 256 }, false, ['decrypt']); })
      .then(function (key) { return crypto.subtle.decrypt({ name: 'AES-GCM', iv: b64(enc.iv) }, key, b64(enc.ct)); })
      .then(function (buf) { return JSON.parse(new TextDecoder().decode(buf)); });
  }

  var PRIV = (me.getAttribute('data-private') || '').split(/\s+/).filter(Boolean);   // data files published only encrypted

  function show(d, pw, keep) {
    window.BW_PW = pw;                                   // the page's own code uses it to open its data files
    if (PRIV.length) {                                   // the page asks for data/x.json: fetch x.enc.json and decrypt it here
      var orig = window.fetch.bind(window);
      window.fetch = function (u, o) {
        var m = String(u && u.url || u).match(/data\/([a-z0-9_]+)\.json(\?|$)/);
        if (!m || PRIV.indexOf(m[1]) < 0) return orig(u, o);
        return orig('../data/' + m[1] + '.enc.json', { cache: 'no-cache' }).then(function (r) {
          if (!r.ok) return r;
          return r.json().then(function (e) { return decrypt(e, pw); })
            .then(function (x) { return new Response(JSON.stringify(x), { status: 200, headers: { 'Content-Type': 'application/json' } }); });
        });
      };
    }
    document.title = d.title || 'Private';
    if (d.head) document.head.insertAdjacentHTML('beforeend', d.head);
    var st = document.createElement('style'); st.textContent = d.style || ''; document.head.appendChild(st);
    var spot = $('lockwrap'), holder = document.createElement('div'); holder.innerHTML = d.body;
    while (holder.firstChild) spot.parentNode.insertBefore(holder.firstChild, spot);
    spot.remove(); document.body.classList.remove('locked');
    var srcs = (d.src || []).slice();
    (function next() {
      if (srcs.length) { var s = document.createElement('script'); s.src = srcs.shift(); s.onload = s.onerror = next; document.body.appendChild(s); return; }
      var sc = document.createElement('script'); sc.textContent = d.script; document.body.appendChild(sc);
      if (PAGE === 'connections' && keep) {
        var b = document.createElement('button'); b.type = 'button'; b.className = 'lockbtn'; b.textContent = 'Lock and forget on this device';
        b.onclick = function () { put(KEY, null); listMe(null, false); location.reload(); }; document.body.appendChild(b);
      }
    })();
  }

  function lockedMsg(t) { return 'Too many wrong passwords. This browser is locked out until ' + when(t.until) + '.'; }
  function form(enc, msg) {
    var t = tries(), locked = t.until > now();
    if (locked) msg = lockedMsg(t);
    $('lock').innerHTML = '<form id="pwForm" class="pwf"><h2>Private page</h2><p>Enter the password to open this page.</p>' +
      '<input id="pw" type="password" autocomplete="current-password" aria-label="Password" placeholder="Password" required' + (locked ? ' disabled' : '') + '> <button type="submit"' + (locked ? ' disabled' : '') + '>Open</button>' +
      '<label><input id="pwKeep" type="checkbox"> Remember on this device</label>' + (msg ? '<p class="pwerr">' + msg + '</p>' : '') +
      '<p class="pwnote">After 5 wrong passwords this browser is locked out.</p></form>';
    if (locked) return;
    $('pw').focus();
    $('pwForm').addEventListener('submit', function (e) {
      e.preventDefault();
      var pw = $('pw').value, keep = $('pwKeep').checked, t = tries();
      if (t.until > now()) return form(enc);
      t.n += 1; put(TRIES, JSON.stringify(t));          // count the try before checking it
      $('lock').querySelector('button').disabled = true;
      decrypt(enc, pw).then(function (d) {
        put(TRIES, null);
        if (keep) { put(KEY, pw); listMe(d.title, true); }
        show(d, pw, keep);
      }).catch(function () {
        var t = tries(), left = MAX - t.n;
        if (left <= 0) { t.until = now() + LOCKS[Math.min(t.locks, LOCKS.length - 1)]; t.locks += 1; t.n = MAX; put(TRIES, JSON.stringify(t)); return form(enc); }
        form(enc, 'Wrong password. ' + left + (left === 1 ? ' try' : ' tries') + ' left before this browser is locked out.');
      });
    });
  }

  fetch('../data/' + MAIN + '.enc.json', { cache: 'no-cache' })
    .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then(function (enc) {
      var saved = get(KEY);
      if (!saved || tries().until > now()) return form(enc);
      decrypt(enc, saved).then(function (d) { listMe(d.title, true); show(d, saved, true); })
        .catch(function () { put(KEY, null); listMe(null, false); form(enc, 'The saved password no longer works.'); });
    })
    .catch(function (e) { $('lock').textContent = 'This page is not available right now (' + e.message + ').'; });
})();
