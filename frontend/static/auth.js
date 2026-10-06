/* Login overlay shared by the map page and the field recorder. The session lives in an HttpOnly cookie. */
(function () {
  'use strict';
  let pending = null, current = null;
  function build() {
    const wrap = document.createElement('div');
    wrap.id = 'login-overlay';
    wrap.setAttribute('role', 'dialog'); wrap.setAttribute('aria-modal', 'true'); wrap.setAttribute('aria-labelledby', 'login-title');
    wrap.style.cssText = 'position:fixed;inset:0;background:rgba(20,40,34,.82);display:flex;align-items:center;justify-content:center;z-index:9999;font:16px system-ui,sans-serif';
    wrap.innerHTML = '<form id="login-form" style="background:#fff;padding:20px;border-radius:8px;width:min(320px,88vw);box-sizing:border-box">' +
      '<h2 id="login-title" style="margin:0 0 4px;font-size:20px">Log in</h2>' +
      '<p id="login-note" style="margin:0 0 12px;color:#444;font-size:14px"></p>' +
      '<label style="display:block;font-weight:600;margin-top:8px">Username<input id="login-user" autocomplete="username" required style="display:block;width:100%;box-sizing:border-box;padding:10px;font:inherit;margin-top:2px"></label>' +
      '<label style="display:block;font-weight:600;margin-top:8px">Password<input id="login-pass" type="password" autocomplete="current-password" required style="display:block;width:100%;box-sizing:border-box;padding:10px;font:inherit;margin-top:2px"></label>' +
      '<p id="login-error" role="alert" style="color:#b00020;min-height:1.2em;margin:8px 0;font-size:14px"></p>' +
      '<button id="login-submit" type="submit" style="width:100%;padding:12px;font:inherit;background:#236b59;color:#fff;border:0;border-radius:6px">Log in</button></form>';
    document.body.appendChild(wrap);
    return wrap;
  }
  /* Resolves with the user once login succeeds. Only one dialog at a time. */
  function prompt(note) {
    if (pending) return pending;
    pending = new Promise(resolve => {
      const wrap = build();
      wrap.querySelector('#login-note').textContent = note || 'Log in to continue. Records saved on this device are kept.';
      wrap.querySelector('#login-user').focus();
      wrap.querySelector('#login-form').addEventListener('submit', async event => {
        event.preventDefault();
        const err = wrap.querySelector('#login-error'), btn = wrap.querySelector('#login-submit');
        err.textContent = ''; btn.disabled = true;
        try {
          const r = await fetch('/auth/login', {method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({username: wrap.querySelector('#login-user').value.trim(), password: wrap.querySelector('#login-pass').value})});
          if (r.status === 401) throw new Error('Wrong username or password.');
          if (r.status === 429) throw new Error('Too many attempts. Wait 15 minutes.');
          if (!r.ok) throw new Error('Login failed (' + r.status + '). Try again.');
          const user = await r.json(); current = {username: user.username, role: user.role};
          wrap.remove(); pending = null; resolve(current);
        } catch (e) { err.textContent = e.name === 'TypeError' ? 'No connection. Try again when online.' : e.message; btn.disabled = false; }
      });
    });
    return pending;
  }
  /* user object, null when logged out, 'offline' when the server cannot be reached. */
  async function me() {
    try {
      const r = await fetch('/auth/me', {signal: AbortSignal.timeout(8000)});
      if (r.status === 401) return null;
      if (!r.ok) return 'offline';
      current = await r.json(); return current;
    } catch (e) { return 'offline'; }
  }
  /* fetch that asks for login on 401 and then retries once. */
  async function apiFetch(url, opts) {
    let r = await fetch(url, opts);
    if (r.status === 401) { await prompt(); r = await fetch(url, opts); }
    return r;
  }
  async function logout() { await fetch('/auth/logout', {method: 'POST'}); current = null; }
  window.CorsAuth = {prompt, me, fetch: apiFetch, logout, get user() { return current; }};
})();
