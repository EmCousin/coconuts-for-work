// The values of the company in the pages of the links Worker (wrangler.toml [vars], scripts/company.py).
import assert from 'node:assert/strict';
import { test } from 'node:test';
import worker from '../src/worker.js';

const env = {
  APP_BUNDLE_ID: 'com.acme.coconuts', MAC_BUNDLE_ID: 'com.acme.coconuts.mac', APPLE_TEAM_ID: 'A1B2C3D4E5',
  LINKS_HOST: 'coconuts.acme.example', DOWNLOAD_URL: 'https://coconuts-updates.acme.example/mac/download',
};
const get = (path, variables = env, host = 'coconuts.acme.example') => worker.fetch(new Request(`https://${host}${path}`), variables);

test('the first page names the host of the links and the download of the company', async () => {
  const body = await (await get('/')).text();
  assert.ok(body.includes('<code>coconuts.acme.example/i/&lt;token&gt;</code>'));
  assert.ok(body.includes('<a href="https://coconuts-updates.acme.example/mac/download">Download Coconuts for Mac</a>'));
});

test('the host of the page is the host of the company, not of the request', async () => {
  const body = await (await get('/', env, 'acme-coconuts-links.example.workers.dev')).text();
  assert.ok(body.includes('<code>coconuts.acme.example/i/'));
});

test('a value of the company is text in a page, never markup', async () => {
  const body = await (await get('/', { ...env, LINKS_HOST: '<b>x</b>', DOWNLOAD_URL: '"><script>' })).text();
  assert.ok(body.includes('&lt;b&gt;x&lt;/b&gt;/i/'));
  assert.ok(!body.includes('<script>'));
});

test('a Worker without the two variables still answers', async () => {
  const response = await get('/', { APPLE_TEAM_ID: 'A1B2C3D4E5' });
  assert.equal(response.status, 200);
  assert.ok((await response.text()).includes('<code>coconuts.acme.example/i/'));
});

test('the associated domains file names the apps of the company', async () => {
  const file = await (await get('/.well-known/apple-app-site-association')).json();
  assert.deepEqual(file.applinks.details[0].appIDs, ['A1B2C3D4E5.com.acme.coconuts', 'A1B2C3D4E5.com.acme.coconuts.mac']);
});
