// The public pages of the relay (src/published.js), with SQLite in memory: node --test test/
import assert from 'node:assert/strict';
import { DatabaseSync } from 'node:sqlite';
import { test } from 'node:test';
import { handlePublished, PublishedSite, MAX_HTML } from '../src/published.js';

const ROOM = 'a'.repeat(64);
const OTHER = 'b'.repeat(64);
const TOKEN = 'c'.repeat(64);
const OTHER_TOKEN = 'e'.repeat(64);
const HTML = '<!doctype html><p>Hello</p>';

function relay() {
  const sites = new Map();
  const make = (slug) => {
    if (!sites.has(slug)) {
      const db = new DatabaseSync(':memory:');
      const sql = { exec: (query, ...values) => {
        const statement = db.prepare(query);
        const rows = /^\s*(select|pragma)/i.test(query) ? statement.all(...values) : (statement.run(...values), []);
        return { toArray: () => rows, one: () => rows[0] };
      } };
      sites.set(slug, new PublishedSite({ storage: { sql } }));
    }
    return sites.get(slug);
  };
  const env = {
    PUBLIC_DOMAIN: 'pages.acme.example',
    PUBLISHED: { idFromName: (name) => name, get: (slug) => ({ fetch: (request) => make(slug).fetch(request) }) },
  };
  const verify = async (request, room) => request.headers.get('authorization') === 'Bearer ' + { [ROOM]: TOKEN, [OTHER]: OTHER_TOKEN }[room];
  const call = (method, url, { body, token = TOKEN, host } = {}) => handlePublished(new Request(url, {
    method, body: body === undefined ? undefined : JSON.stringify(body),
    headers: { ...(token ? { authorization: 'Bearer ' + token } : {}), ...(host ? { host } : {}) },
  }), env, verify);
  const put = (slug, key, html = HTML, room = ROOM, options) =>
    call('PUT', `https://relay/v1/rooms/${room}/published/${slug}/${key}`, { body: { html }, ...options });
  const read = (slug, key, method = 'GET') => call(method, `https://${slug}.pages.acme.example/${key}`, { token: null });
  return { put, read, call };
}

test('a stored page opens for anyone with the link, with the safe headers', async () => {
  const r = relay();
  assert.equal((await r.put('acme', 'finance')).status, 200);
  const page = await r.read('acme', 'finance');
  assert.equal(page.status, 200);
  assert.equal(await page.text(), HTML);
  assert.match(page.headers.get('content-security-policy'), /default-src 'none'/);
  assert.equal(page.headers.get('x-robots-tag'), 'noindex, nofollow');
  assert.equal(page.headers.get('x-content-type-options'), 'nosniff');
});

test('there is no index, no list and no page that was not stored', async () => {
  const r = relay();
  await r.put('acme', 'finance');
  assert.equal((await r.read('acme', '')).status, 404);
  assert.equal((await r.read('acme', 'other')).status, 404);
  assert.equal((await r.read('nobody', 'finance')).status, 404);
});

test('a write needs the token of a member of the room', async () => {
  const r = relay();
  assert.equal((await r.put('acme', 'finance', HTML, ROOM, { token: null })).status, 401);
  assert.equal((await r.put('acme', 'finance', HTML, ROOM, { token: 'd'.repeat(64) })).status, 401);
  assert.equal((await r.put('acme', 'finance', HTML, OTHER)).status, 401); // the token of another room
  assert.equal((await r.read('acme', 'finance')).status, 404);
});

test('the first room that stores a page owns the slug', async () => {
  const r = relay();
  await r.put('acme', 'finance');
  const other = await r.put('acme', 'other', HTML, OTHER, { token: OTHER_TOKEN });
  assert.equal(other.status, 409);
  assert.equal((await r.read('acme', 'other')).status, 404);
  assert.equal((await r.put('acme', 'finance', 'again')).status, 200); // the same room may replace its page
  assert.equal(await (await r.read('acme', 'finance')).text(), 'again');
  // A room that has no page left gives up its slug.
  await r.call('DELETE', `https://relay/v1/rooms/${ROOM}/published/acme/finance`);
  assert.equal((await r.put('acme', 'other', HTML, OTHER, { token: OTHER_TOKEN })).status, 200);
});

test('a delete removes the page, and a repeat is no error', async () => {
  const r = relay();
  await r.put('acme', 'finance');
  const path = `https://relay/v1/rooms/${ROOM}/published/acme/finance`;
  assert.equal((await r.call('DELETE', path)).status, 204);
  assert.equal((await r.call('DELETE', path)).status, 204);
  assert.equal((await r.read('acme', 'finance')).status, 404);
});

test('a page over the limit and a bad slug or key are refused', async () => {
  const r = relay();
  assert.equal((await r.put('acme', 'finance', 'x'.repeat(MAX_HTML + 1))).status, 413);
  assert.equal((await r.put('Bad_Slug', 'finance')).status, 400);
  assert.equal((await r.put('www', 'finance')).status, 400);
  assert.equal((await r.put('acme', 'Bad Key')).status, 400);
  assert.equal((await r.put('acme', 'finance', '')).status, 400);
});

test('a request that is no public page is not handled here', async () => {
  const r = relay();
  assert.equal(await r.call('GET', 'https://relay/v1/rooms/' + ROOM + '/members'), null);
  assert.equal((await r.call('POST', 'https://acme.pages.acme.example/finance', { token: null })).status, 405);
});
