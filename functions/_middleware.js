// Login gate for the private Cloudflare Pages copy of the site (sample).
// Cloudflare Pages runs this before every request; GitHub Pages ignores it (it never runs code).
// Set the password in Cloudflare: Pages project -> Settings -> Variables and secrets -> SITE_PASSWORD (type: Secret).
// After a correct password the browser gets a signed cookie for 30 days. Nothing else is stored.
// Data files are read live from the public GitHub Pages copy, so data-only pushes need no Cloudflare redeploy.

const COOKIE = "bw_site";
const DAYS = 30;
const enc = new TextEncoder();

async function sign(secret, msg) {
  const key = await crypto.subtle.importKey("raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = await crypto.subtle.sign("HMAC", key, enc.encode(msg));
  return btoa(String.fromCharCode(...new Uint8Array(sig))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function same(a, b) {               // compare without leaking how many characters matched
  if (a.length !== b.length) return false;
  let r = 0;
  for (let i = 0; i < a.length; i++) r |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return r === 0;
}

async function valid(secret, token) {
  if (!token) return false;
  const [exp, sig] = token.split(".");
  if (!exp || !sig || Date.now() > Number(exp)) return false;
  return same(sig, await sign(secret, "v1:" + exp));
}

function cookie(req, name) {
  const m = (req.headers.get("Cookie") || "").match(new RegExp("(?:^|; )" + name + "=([^;]+)"));
  return m ? decodeURIComponent(m[1]) : null;
}

function page(msg, next) {
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  return new Response(`<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow"><title>BoonWui · private</title>
<style>:root{--bg:#f3f5f8;--panel:#fff;--ink:#17202c;--muted:#5d6a7e;--line:#dde3eb;--accent:#2563c9;--bad:#c8364a}
@media (prefers-color-scheme:dark){:root{--bg:#0e131b;--panel:#151c27;--ink:#e6ebf2;--muted:#8d9aae;--line:#253043;--accent:#5b9bff;--bad:#ef6474}}
body{margin:0;min-height:100vh;display:grid;place-items:center;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;padding:16px}
form{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:24px;width:min(100%,360px);display:grid;gap:12px}
h1{margin:0;font-size:20px}p{margin:0;color:var(--muted);font-size:14px}input{font:15px system-ui;padding:10px 12px;border:1px solid var(--line);border-radius:8px;background:var(--panel);color:var(--ink)}
button{font:600 15px system-ui;padding:10px;border:0;border-radius:8px;background:var(--accent);color:#fff;cursor:pointer}.err{color:var(--bad)}</style></head>
<body><form method="post" action="/__login"><h1>BoonWui</h1><p>This copy of the site is private. Enter the password to continue.</p>
${msg ? `<p class="err">${esc(msg)}</p>` : ""}<input type="password" name="password" autocomplete="current-password" aria-label="Password" placeholder="Password" required autofocus>
<input type="hidden" name="next" value="${esc(next || "/")}"><button type="submit">Open</button></form></body></html>`,
    { status: msg ? 401 : 200, headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store", "x-robots-tag": "noindex" } });
}

export async function onRequest(ctx) {
  const { request, env, next } = ctx;
  const secret = env.SITE_PASSWORD;
  if (!secret) return new Response("Private site: the password has not been set yet (SITE_PASSWORD).", { status: 503 });
  const url = new URL(request.url);

  if (url.pathname === "/__logout") {
    return new Response(null, { status: 302, headers: { location: "/", "set-cookie": `${COOKIE}=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax` } });
  }
  if (url.pathname === "/__login" && request.method === "POST") {
    const form = await request.formData();
    const pw = String(form.get("password") || ""), dest = String(form.get("next") || "/");
    const safe = dest.startsWith("/") && !dest.startsWith("//") ? dest : "/";
    if (!same(pw, secret)) { await new Promise((r) => setTimeout(r, 800)); return page("Wrong password.", safe); }
    const exp = String(Date.now() + DAYS * 864e5);
    const token = exp + "." + (await sign(secret, "v1:" + exp));
    return new Response(null, { status: 303, headers: { location: safe, "set-cookie": `${COOKIE}=${encodeURIComponent(token)}; Path=/; Max-Age=${DAYS * 86400}; HttpOnly; Secure; SameSite=Lax` } });
  }
  if (await valid(secret, cookie(request, COOKIE))) {
    // data files change every few minutes (GitHub Actions jobs): read them live from the public GitHub Pages site,
    // so Cloudflare only needs to redeploy when pages or code change (the free plan allows 500 deployments a month)
    if (/^\/data\/|\/(data|live)\.json$/.test(url.pathname)) {
      const up = await fetch("https://boonwui.github.io" + url.pathname + url.search, { cf: { cacheTtl: 60, cacheEverything: true } });
      if (up.ok) {
        const out = new Response(up.body, up);
        out.headers.set("cache-control", "no-cache");
        out.headers.set("x-robots-tag", "noindex");
        return out;
      }
    }
    const res = await next();
    const out = new Response(res.body, res);
    out.headers.set("x-robots-tag", "noindex");
    return out;
  }
  return page("", url.pathname + url.search);
}
