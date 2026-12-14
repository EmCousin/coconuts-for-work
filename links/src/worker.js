// The web form of an invite link: https://<LINKS_HOST>/i/<token>. The page tells the person to paste its address
// into `coconuts company join` on the Mac that joins (docs/team-log.md, "Invite and join"). The associated domain file
// is unchanged. The secret of the invite is in the token: this Worker decodes it and keeps no
// copy, so it never logs a link and never asks the relay for one.
//
// It also serves /review on that host, the page where an App Review person gets a pairing link of the
// review Mac (docs/review-instance.md). That page asks the review desk of the relay, and keeps no copy either.

const ALPHABET = 'abcdefghijklmnopqrstuvwxyz234567';

/// Lowercase base32 without padding, as TeamLog spells a token (tunnel/TeamLog.swift).
function base32(text) {
  let bits = 0;
  let value = 0;
  const bytes = [];
  for (const letter of text) {
    const index = ALPHABET.indexOf(letter);
    if (index < 0) return null;
    value = (value << 5) | index;
    bits += 5;
    if (bits >= 8) {
      bytes.push((value >>> (bits - 8)) & 0xff);
      bits -= 8;
    }
  }
  return Uint8Array.from(bytes);
}

/// An invite as the token of a link holds it: version 1, room, secret, expiry time, relay and team name. The app reads
/// the same bytes with `TeamLog.invite(link:)`, so a link that the app refuses gets no page here either.
function invite(token) {
  if (!/^[a-z2-7]{40,2048}$/.test(token)) return null;
  const bytes = base32(token);
  if (!bytes || bytes.length < 1 + 32 + 32 + 4 + 2 || bytes[0] !== 1) return null;
  let offset = 1 + 32 + 32;
  const expires = ((bytes[offset] << 24) | (bytes[offset + 1] << 16) | (bytes[offset + 2] << 8) | bytes[offset + 3]) >>> 0;
  offset += 4;
  const relayLength = (bytes[offset] << 8) | bytes[offset + 1];
  offset += 2;
  if (bytes.length < offset + relayLength) return null;
  const name = new TextDecoder().decode(bytes.slice(offset + relayLength));
  if (!name) return null;
  return { token, name, expires };
}

const escape = (text) =>
  text.replace(/[&<>"']/g, (letter) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[letter]);

function document({ title, body }) {
  return `<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow,noarchive">
<title>${escape(title)}</title>
<style>
:root{color-scheme:light dark}
*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
padding:24px;font:16px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;
background:#fafafa;color:#111}
@media (prefers-color-scheme:dark){body{background:#0d0d0d;color:#f2f2f2}}
main{max-width:420px;width:100%}
h1{font-size:24px;line-height:1.25;margin:0 0 8px}
p{margin:0 0 20px;opacity:.75}
a.btn,button{display:block;width:100%;text-align:center;text-decoration:none;padding:14px 20px;border-radius:999px;
font:inherit;font-weight:600;background:#111;color:#fff;border:0;-webkit-appearance:none}
@media (prefers-color-scheme:dark){a.btn,button{background:#fff;color:#111}}
label{display:block;font-weight:600;margin:0 0 8px}
input,textarea{display:block;width:100%;margin:0 0 20px;padding:12px 14px;border-radius:12px;border:1px solid #8888;
font:inherit;background:transparent;color:inherit;-webkit-appearance:none}
textarea{font:13px/1.4 ui-monospace,Menlo,monospace;height:9em;resize:none;word-break:break-all}
.small{font-size:14px;opacity:.6;margin-top:24px}
.small a{color:inherit}
</style></head><body><main>${body}</main></body></html>`;
}

// A page about an invite must leave no copy: no cache, no referrer, and no card in a chat that shows the link again.
const pageHeaders = {
  'content-type': 'text/html; charset=utf-8',
  'cache-control': 'no-store, max-age=0',
  'referrer-policy': 'no-referrer',
  'x-robots-tag': 'noindex, nofollow, noarchive',
  'content-security-policy': "default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'",
  'x-content-type-options': 'nosniff',
};

function page({ title, body }, status = 200, headers = pageHeaders) {
  return new Response(document({ title, body }), { status, headers });
}

// The review page posts its form to itself, so its policy allows that one form target and nothing more.
const reviewHeaders = {
  ...pageHeaders,
  'content-security-policy': pageHeaders['content-security-policy'].replace("form-action 'none'", "form-action 'self'"),
};

const reviewForm = (note) => `<h1>Coconuts for App Review</h1>
<p>Enter the password from the sign-in information of the submission. You get a link that pairs this iPhone with
our review Mac.</p>
${note ? `<p role="alert"><strong>${escape(note)}</strong></p>` : ''}
<form method="post" action="/review">
<label for="password">Password</label>
<input id="password" name="password" type="password" required maxlength="200" autocomplete="off" autocapitalize="none"
autocorrect="off" spellcheck="false">
<button type="submit">Continue</button>
</form>`;

// What the page says for each answer of the review desk that is no link (relay/src/review.js).
const REVIEW_NOTES = {
  401: 'This password is not right. Check the sign-in information of the submission.',
  429: 'Too many requests came in. Wait a minute, then try again.',
  off: 'The review is closed now. Please write to the review contact.',
  offline: 'The review Mac is offline now. Try again in a minute. If it stays offline, please write to the review contact.',
};

/// The body of a form as text, or null when it is over the limit. It stops reading at the limit, also for a body
/// that names no length.
async function formText(request, limit) {
  if (Number(request.headers.get('content-length') || 0) > limit) return null;
  if (!request.body) return '';
  const reader = request.body.getReader();
  const decoder = new TextDecoder();
  let text = '';
  let size = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.length;
    if (size > limit) {
      await reader.cancel();
      return null;
    }
    text += decoder.decode(value, { stream: true });
  }
  return text + decoder.decode();
}

/// The page of App Review: a form for the password, then a fresh pairing link of the review Mac. The Worker gives the
/// password to the review desk of the relay over the service binding `RELAY`, with the address of the person for the
/// limit of the desk. It stores nothing and logs nothing, and without the binding the page says that it is closed.
async function review(request, env) {
  const respond = (body, status = 200) => page({ title: 'Coconuts for App Review', body }, status, reviewHeaders);
  if (request.method === 'GET' || request.method === 'HEAD') return respond(reviewForm(''));
  if (request.method !== 'POST') {
    return new Response('Method not allowed', { status: 405, headers: { allow: 'GET, HEAD, POST' } });
  }
  if (!env.RELAY) return respond(reviewForm(REVIEW_NOTES.off), 503);
  const ip = request.headers.get('cf-connecting-ip') || 'unknown';
  if (env.REVIEW_PAGE && !(await env.REVIEW_PAGE.limit({ key: ip })).success) return respond(reviewForm(REVIEW_NOTES[429]), 429);
  const text = await formText(request, 2048);
  if (text === null) return respond(reviewForm(REVIEW_NOTES[401]), 413);
  const key = (new URLSearchParams(text).get('password') || '').trim();
  if (!key) return respond(reviewForm(REVIEW_NOTES[401]), 400);
  let status = 503;
  let answer = {};
  try {
    const response = await env.RELAY.fetch('https://relay/v1/review/links', {
      method: 'POST',
      headers: { 'content-type': 'application/json', 'cf-connecting-ip': ip },
      body: JSON.stringify({ key }),
    });
    status = response.status;
    answer = await response.json();
  } catch {
    // A relay that does not answer is the same for the person as a Mac that is offline.
  }
  if (status !== 200 || !/^coconut:\/\/pair\/[a-z2-7]+$/.test(answer?.link || '')) {
    const note = REVIEW_NOTES[status] || (answer?.error === 'off' ? REVIEW_NOTES.off : REVIEW_NOTES.offline);
    return respond(reviewForm(note), [401, 429].includes(status) ? status : 503);
  }
  const link = escape(answer.link);
  return respond(`<h1>Your link is ready</h1>
<p>It works once, on one iPhone, for ten minutes.</p>
<a class="btn" href="${link}">Open Coconuts</a>
<p class="small">If Coconuts does not open: copy the link below. Open Coconuts and paste it under "Or paste a link from
your Mac".</p>
<textarea readonly aria-label="Pairing link">${link}</textarea>
<p class="small">For another iPhone, or after the ten minutes, <a href="/review">get a new link</a>.</p>`);
}

/// The file that Apple reads before it sends a link to the app: it names the apps of this team and the paths they own
/// (the associated domains of the phone app).
function associatedDomains(env) {
  const appIDs = [env.APP_BUNDLE_ID, env.MAC_BUNDLE_ID].filter(Boolean).map((id) => `${env.APPLE_TEAM_ID}.${id}`);
  return { applinks: { details: [{ appIDs, components: [{ '/': '/i/*' }] }] } };
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === '/review') return review(request, env);
    if (request.method !== 'GET' && request.method !== 'HEAD') {
      return new Response('Method not allowed', { status: 405, headers: { allow: 'GET, HEAD' } });
    }
    if (url.pathname === '/.well-known/apple-app-site-association') {
      return new Response(JSON.stringify(associatedDomains(env)), {
        headers: { 'content-type': 'application/json', 'cache-control': 'public, max-age=3600' },
      });
    }

    const match = url.pathname.match(/^\/i\/(.+)$/);
    if (!match) {
      const body = `<h1>Coconuts for Work</h1><p>An invite link looks like <code>${escape(env.LINKS_HOST || url.host)}/i/&lt;token&gt;</code>.</p>
<p class="small"><a href="${escape(env.DOWNLOAD_URL || '')}">Download Coconuts for Mac</a></p>`;
      return page({ title: 'Coconuts for Work', body }, url.pathname === '/' ? 200 : 404);
    }

    // A browser adds one slash at the end of a path, and the app takes that form too. A path with a broken percent
    // escape is not an invite either.
    let token;
    try {
      token = decodeURIComponent(match[1]);
    } catch {
      token = '';
    }
    const found = invite(token.replace(/\/+$/, ''));
    if (!found) {
      return page(
        { title: 'Invite link not valid', body: '<h1>This invite link is not valid.</h1><p>Ask an admin of the company for a new link.</p>' },
        400,
      );
    }
    if (found.expires * 1000 < Date.now()) {
      return page({
        title: `Invite to ${found.name} expired`,
        body: `<h1>This invite has expired</h1><p>The invite to <strong>${escape(found.name)}</strong> is past its end.
Ask an admin of ${escape(found.name)} for a new link.</p>`,
      }, 410);
    }
    return page({
      title: `Join ${found.name} on Coconuts`,
      body: `<h1>Join ${escape(found.name)} on Coconuts</h1>
<p>This invite ends ${escape(new Date(found.expires * 1000).toUTCString())}.</p>
<p>On the Mac that joins, copy the address of this page. Run this command in Terminal, and paste the address when
it asks for the invite link:</p>
<p><code>/Applications/Coconut.app/Contents/Helpers/coconuts company join</code></p>
<p class="small">No Coconuts on that Mac? <a href="${escape(env.DOWNLOAD_URL || '')}">Download Coconuts for Mac</a>, open it, and choose Set Up
first.</p>`,
    });
  },
};
