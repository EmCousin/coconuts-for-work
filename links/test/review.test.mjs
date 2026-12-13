// The page /review of the links Worker (src/worker.js), with a relay in memory: node --test test/*.test.mjs
import assert from 'node:assert/strict';
import { test } from 'node:test';
import worker from '../src/worker.js';

const LINK = 'coconut://pair/' + 'a2b3c4d5'.repeat(30);

// The Worker with a relay that answers each request with this status and body. `calls` keeps what the relay got.
function site(status = 200, body = { link: LINK }, { most = 1000, binding = true } = {}) {
  const calls = [];
  let used = 0;
  const env = { REVIEW_PAGE: { limit: async () => ({ success: ++used <= most }) } };
  if (binding) {
    env.RELAY = {
      fetch: async (url, init) => {
        calls.push({ url, ...init });
        if (status === 'down') throw new Error('no relay');
        return Response.json(body, { status });
      },
    };
  }
  const post = (password, headers = {}) => worker.fetch(new Request('https://coconuts.acme.example/review', {
    method: 'POST', body: new URLSearchParams({ password }).toString(),
    headers: { 'content-type': 'application/x-www-form-urlencoded', 'cf-connecting-ip': '192.0.2.7', ...headers },
  }), env);
  return { env, calls, post, get: (path = '/review') => worker.fetch(new Request('https://coconuts.acme.example' + path), env) };
}

function checkHeaders(response) {
  assert.equal(response.headers.get('cache-control'), 'no-store, max-age=0');
  assert.equal(response.headers.get('referrer-policy'), 'no-referrer');
  assert.equal(response.headers.get('x-robots-tag'), 'noindex, nofollow, noarchive');
  const policy = response.headers.get('content-security-policy');
  assert.ok(policy.includes("default-src 'none'") && policy.includes("form-action 'self'"));
  assert.ok(!policy.includes('script-src'));
}

test('the form', async () => {
  const s = site();
  const response = await s.get();
  assert.equal(response.status, 200);
  checkHeaders(response);
  const html = await response.text();
  assert.ok(html.includes('<form method="post" action="/review">') && html.includes('type="password"'));
  assert.ok(!html.includes('<script'));
  assert.equal(s.calls.length, 0);
});

test('the right password gives the link, as a button and as text', async () => {
  const s = site();
  const response = await s.post('  four plain review words ');
  assert.equal(response.status, 200);
  checkHeaders(response);
  const html = await response.text();
  assert.ok(html.includes(`<a class="btn" href="${LINK}">Open Coconuts</a>`));
  assert.ok(html.includes(`>${LINK}</textarea>`));
  assert.ok(html.includes('Or paste a link from'));
  assert.ok(!html.includes('<script'));
  assert.equal(s.calls.length, 1);
  assert.equal(s.calls[0].url, 'https://relay/v1/review/links');
  assert.deepEqual(JSON.parse(s.calls[0].body), { key: 'four plain review words' });
  // The desk of the relay limits by the address of the person, not of this Worker.
  assert.equal(s.calls[0].headers['cf-connecting-ip'], '192.0.2.7');
});

test('each answer that is no link shows the form again with one clear line', async () => {
  for (const [status, body, shown, words] of [
    [401, { error: 'key' }, 401, 'This password is not right'],
    [429, { error: 'limit' }, 429, 'Too many requests'],
    [429, { error: 'busy' }, 429, 'Too many requests'],
    [503, { error: 'offline' }, 503, 'The review Mac is offline now'],
    [502, { error: 'failed' }, 503, 'The review Mac is offline now'],
    [503, { error: 'off' }, 503, 'The review is closed now'],
    ['down', {}, 503, 'The review Mac is offline now'],
    [200, { link: 'https://example.com/"><script>' }, 503, 'The review Mac is offline now'],
    [404, {}, 503, 'The review Mac is offline now'],
  ]) {
    const response = await site(status, body).post('a password');
    assert.equal(response.status, shown);
    checkHeaders(response);
    const html = await response.text();
    assert.ok(html.includes(words), `${status}: ${words}`);
    assert.ok(html.includes('<form') && !html.includes('coconut://pair/') && !html.includes('<script'));
  }
});

test('the limit of the page, an empty password and a missing binding ask the relay nothing', async () => {
  const limited = site(200, { link: LINK }, { most: 1 });
  assert.equal((await limited.post('a password')).status, 200);
  assert.equal((await limited.post('a password')).status, 429);
  assert.equal(limited.calls.length, 1);
  const empty = site();
  assert.equal((await empty.post('   ')).status, 400);
  assert.equal((await empty.post('x'.repeat(3000), { 'content-length': '3009' })).status, 413);
  // A body that names no length stops at the limit too.
  const stream = new ReadableStream({ pull(controller) { controller.enqueue(new TextEncoder().encode('x'.repeat(1024))); } });
  const endless = await worker.fetch(new Request('https://coconuts.acme.example/review', {
    method: 'POST', body: stream, duplex: 'half', headers: { 'cf-connecting-ip': '192.0.2.7' },
  }), empty.env);
  assert.equal(endless.status, 413);
  assert.equal(empty.calls.length, 0);
  const closed = site(200, { link: LINK }, { binding: false });
  const response = await closed.post('a password');
  assert.equal(response.status, 503);
  assert.ok((await response.text()).includes('The review is closed now'));
});

test('the page never writes a log, and the other pages are as before', async (t) => {
  const lines = [];
  for (const name of ['log', 'info', 'warn', 'error', 'debug']) t.mock.method(console, name, (...words) => lines.push(words));
  const s = site();
  await s.post('a password');
  await site('down').post('a password');
  assert.equal(lines.length, 0);
  assert.equal((await s.get('/')).status, 200);
  const invite = await s.get('/i/nothing');
  assert.equal(invite.status, 400);
  assert.ok(invite.headers.get('content-security-policy').includes("form-action 'none'"));
  const put = await worker.fetch(new Request('https://coconuts.acme.example/review', { method: 'PUT' }), s.env);
  assert.equal(put.status, 405);
  const other = await worker.fetch(new Request('https://coconuts.acme.example/i/x', { method: 'POST' }), s.env);
  assert.equal(other.status, 405);
});
