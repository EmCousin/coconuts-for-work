// The push registration of the relay (src/device.js), with a storage in memory and fakes for App Attest and APNs:
// node --test test/
import assert from 'node:assert/strict';
import { createHash, generateKeyPairSync, randomUUID, verify } from 'node:crypto';
import { test } from 'node:test';
import { PushDevice, RETENTION } from '../src/device.js';

const TOKEN = 'ab'.repeat(32);
const DEVICE = randomUUID();
const KEY = Buffer.alloc(32, 7).toString('base64');

function device({ apns = { status: 200 } } = {}) {
  const stored = new Map();
  let alarm = null;
  const storage = {
    get: async (key) => stored.get(key),
    put: async (key, value) => {
      if (typeof key === 'object') for (const [k, v] of Object.entries(key)) stored.set(k, v);
      else stored.set(key, value);
    },
    delete: async (keys) => { for (const key of [keys].flat()) stored.delete(key); },
    list: async ({ prefix, limit = Infinity }) => new Map([...stored].filter(([key]) => key.startsWith(prefix)).slice(0, limit)),
    setAlarm: async (time) => { alarm = time; },
    getAlarm: async () => alarm,
  };
  const env = { APP_BUNDLE_IDS: 'com.example.app' };
  const sent = [];
  const object = new PushDevice({ storage }, env, () => ({ publicKey: 'pk', environment: 'production', signCount: 0 }),
    async (_env, registration) => { sent.push(registration.token); return apns; });
  const call = (method, path, body, token) => object.fetch(new Request('https://relay' + path, {
    method, body: body === undefined ? undefined : JSON.stringify(body),
    headers: { 'x-route-id': 'f'.repeat(64), ...(token ? { authorization: 'Bearer ' + token } : {}) },
  })).then((reply) => reply.json());
  const register = async () => {
    const { challenge } = await call('POST', '/v1/challenge', {});
    const payload = Buffer.from(JSON.stringify({ app_id: 'com.example.app', challenge, device_id: DEVICE,
      encryption_key: KEY, environment: 'production', token: TOKEN })).toString('base64');
    return call('POST', '/v1/register', { payload, attestation: 'x' });
  };
  const send = (token) => {
    const id = randomUUID();
    const expires = Math.floor(Date.now() / 1000) + 3600;
    const envelope = { version: 1, id, keyId: stored.get('registration').keyId ?? '0'.repeat(64), expires,
      encapsulatedKey: Buffer.alloc(32).toString('base64'), ciphertext: Buffer.alloc(32).toString('base64') };
    return call('POST', '/v1/routes/x/send', { id, expires, collapse_id: 'e'.repeat(64), envelope }, token);
  };
  return { stored, call, register, send, sent, object, alarm: () => alarm };
}

// What of a registration names the phone: none of it may stay after it ends.
const personal = (stored) => JSON.stringify([...stored]).match(new RegExp(`${TOKEN}|${DEVICE}|"identity"|"keyId"`, 'g'));

test('a registration sends and holds the token', async () => {
  const relay = device();
  const route = await relay.register();
  assert.equal((await relay.send(route.send_token)).status, 200);
  assert.deepEqual(relay.sent, [TOKEN]);
  assert.ok(relay.stored.get('registration').active <= Date.now());
});

// Exercise the same Durable Object and envelope checks as an iPhone. Only the provider is simulated.
function android(t) {
  const relay = device();
  const { privateKey, publicKey } = generateKeyPairSync('rsa', { modulusLength: 2048 });
  const env = relay.object.env;
  const cert = Buffer.alloc(32, 5);
  env.ANDROID_PACKAGE = 'com.example.phone';
  env.ANDROID_PROJECT_NUMBER = '1234';
  env.ANDROID_CERT_SHA256 = cert.toString('hex');
  env.FCM_SERVICE_ACCOUNT = JSON.stringify({ project_id: 'test', client_email: 'sender',
    private_key: privateKey.export({ type: 'pkcs8', format: 'pem' }) });
  const calls = [];
  const token = randomUUID() + ':aABc-D_E';
  const app = { packageName: env.ANDROID_PACKAGE, certificateSha256Digest: [cert.toString('base64url')],
    appRecognitionVerdict: 'PLAY_RECOGNIZED', versionCode: '42' };
  const request = { requestPackageName: env.ANDROID_PACKAGE, timestampMillis: String(Date.now()) };
  const integrity = { deviceRecognitionVerdict: ['MEETS_DEVICE_INTEGRITY'] };
  const proof = randomUUID();
  const provider = { response: () => Response.json({ name: 'test' }) };
  t.mock.method(globalThis, 'fetch', async (url, init) => {
    assert.equal(init.redirect, 'manual');
    if (url === 'https://oauth2.googleapis.com/token') {
      const [header, body, signature] = init.body.get('assertion').split('.');
      assert.ok(verify('sha256', Buffer.from(header + '.' + body), publicKey, Buffer.from(signature, 'base64url')));
      const claims = JSON.parse(Buffer.from(body, 'base64url'));
      assert.equal(claims.aud, url);
      return Response.json({ access_token: claims.scope.split('/').at(-1), expires_in: 3600 });
    }
    if (url === 'https://playintegrity.googleapis.com/v1/com.example.phone:decodeIntegrityToken') {
      assert.equal(init.headers.authorization, 'Bearer playintegrity');
      assert.equal(JSON.parse(init.body).integrity_token, proof);
      return Response.json({ tokenPayloadExternal: { requestDetails: request, appIntegrity: app, deviceIntegrity: integrity } });
    }
    assert.equal(url, 'https://fcm.googleapis.com/v1/projects/test/messages:send');
    assert.equal(init.headers.authorization, 'Bearer firebase.messaging');
    calls.push(JSON.parse(init.body).message);
    return provider.response();
  });
  async function register(manage, next = token) {
    const challenge = await relay.call('POST', '/v1/challenge', { environment: 'fcm' });
    assert.equal(challenge.project_number, env.ANDROID_PROJECT_NUMBER);
    const payload = Buffer.from(JSON.stringify({ app_id: env.ANDROID_PACKAGE, challenge: challenge.challenge,
      device_id: DEVICE, encryption_key: KEY, environment: 'fcm', token: next }));
    request.requestHash ??= createHash('sha256').update(payload).digest('base64url');
    const result = await relay.call('POST', '/v1/register', { payload: payload.toString('base64'),
      integrity_token: proof, manage_token: manage });
    delete request.requestHash;
    return result;
  }
  return { relay, env, token, app, request, integrity, calls, register, provider };
}

test('Android binds each route to the app, signer, device, exact payload and recent proof', async t => {
  const { relay, env, app, request, integrity, register } = android(t);
  for (const [target, field, value] of [
    [request, 'requestHash', 'other'], [request, 'requestPackageName', 'other'], [request, 'timestampMillis', '0'],
    [app, 'packageName', 'other'], [app, 'certificateSha256Digest', []], [integrity, 'deviceRecognitionVerdict', []],
    [app, 'appRecognitionVerdict', 'UNEVALUATED'], [app, 'appRecognitionVerdict', 'UNRECOGNIZED_VERSION'],
  ]) {
    const before = target[field];
    target[field] = value;
    assert.equal((await register()).error, 'App verification failed', field);
    target[field] = before;
  }
  assert.equal(relay.stored.has('registration'), false);
  app.appRecognitionVerdict = 'UNRECOGNIZED_VERSION';
  env.ANDROID_BETA_VERSION = '41';
  assert.ok((await register()).error);
  env.ANDROID_BETA_VERSION = '42';
  assert.ok((await register()).send_token);
});

test('an Android phone can retry a renewal when the first reply was lost', async t => {
  const { relay, register, token } = android(t);
  const first = await register();
  const next = token + 'New';
  assert.ok((await register(first.manage_token, next)).send_token);
  // The phone still has only its original management token. Retry with a fresh challenge and proof.
  assert.ok((await register('0'.repeat(64), next)).error);
  const retry = await register(first.manage_token, next);
  assert.ok(retry.send_token);
  assert.equal((await relay.send(first.send_token)).error, 'Unauthorized');
  assert.equal((await relay.send(retry.send_token)).status, 200);
});

test('FCM carries the sealed envelope and rotated token, with no plaintext or Apple fallback', async t => {
  const { relay, calls, provider, register, token } = android(t);
  const first = await register();
  assert.equal((await relay.register()).error, 'App verification failed');
  assert.ok((await register()).error);
  const route = await register(first.manage_token, token + 'New');
  assert.equal((await relay.send(first.send_token)).error, 'Unauthorized');
  assert.equal((await relay.send(route.send_token)).status, 200);
  assert.equal(calls[0].token, token + 'New');
  assert.deepEqual(Object.keys(calls[0].data), ['coconut_encrypted']);
  assert.equal(JSON.parse(calls[0].data.coconut_encrypted).keyId, relay.stored.get('registration').keyId);
  assert.equal(calls[0].notification, undefined);
  assert.equal(calls[0].android.restricted_package_name, 'com.example.phone');
  const ttl = Number(calls[0].android.ttl.match(/^(\d+)s$/)[1]);
  assert.ok(ttl > 0 && ttl <= 3600);
  assert.deepEqual(relay.sent, []);
  for (const status of [401, 404, 429, 500]) {
    provider.response = () => Response.json({}, { status });
    assert.equal((await relay.send(route.send_token)).status, status === 429 ? 429 : 503);
    assert.equal(relay.stored.get('registration').enabled, true);
  }
  const failure = { '@type': 'type.googleapis.com/google.firebase.fcm.v1.FcmError', errorCode: 'UNREGISTERED' };
  provider.response = () => Response.json({ error: { details: [failure] } }, { status: 404 });
  assert.equal((await relay.send(route.send_token)).status, 410);
  assert.equal(relay.stored.get('registration').token, undefined);
});

test('without Android settings the relay still serves Apple and cannot issue an FCM challenge', async () => {
  const relay = device();
  assert.ok((await relay.call('POST', '/v1/challenge', { environment: 'fcm' })).error);
  assert.ok((await relay.register()).send_token);
});

test('unpair erases the token, the device ID and the identity, and a send then answers 410', async () => {
  const relay = device();
  const route = await relay.register();
  await relay.send(route.send_token);
  assert.deepEqual(await relay.call('DELETE', '/v1/routes/x', undefined, 'cd'.repeat(32)), { error: 'Unauthorized' });
  assert.deepEqual(await relay.call('DELETE', '/v1/routes/x', undefined, route.manage_token), { revoked: true });
  assert.equal(personal(relay.stored), null);
  assert.deepEqual([...relay.stored.keys()], ['registration']);
  assert.deepEqual(await relay.send(route.send_token), { status: 410, reason: 'Unregistered' });
  assert.deepEqual(await relay.call('DELETE', '/v1/routes/x', undefined, route.manage_token), { revoked: true });
  assert.deepEqual(relay.sent, [TOKEN]);
  // The challenge says the routing key has no identity, so the phone attests a new key.
  assert.equal((await relay.call('POST', '/v1/challenge', {})).registered, false);
});

test('a token that APNs refuses is erased', async () => {
  const relay = device({ apns: { status: 410, reason: 'Unregistered' } });
  const route = await relay.register();
  assert.equal((await relay.send(route.send_token)).status, 410);
  assert.equal(personal(relay.stored), null);
});

test('a route that an older relay turned off is erased at its next send', async () => {
  const relay = device();
  const route = await relay.register();
  relay.stored.get('registration').enabled = false;
  assert.equal((await relay.send(route.send_token)).status, 410);
  assert.equal(personal(relay.stored), null);
});

test('a registration with no send for the retention time is erased by the alarm', async () => {
  const relay = device();
  const route = await relay.register();
  const registration = relay.stored.get('registration');
  assert.ok(relay.alarm() > Date.now());
  // The reply of the registration keeps the alarm short until it expires.
  relay.stored.get('registration-reply').expires = 0;
  await relay.object.alarm();
  assert.ok(personal(relay.stored));
  assert.equal(relay.alarm(), registration.active + RETENTION);
  registration.active = Date.now() - RETENTION - 1;
  await relay.object.alarm();
  assert.equal(personal(relay.stored), null);
  assert.equal((await relay.send(route.send_token)).status, 410);
});

test('a registration from before the limit starts its time at the first alarm', async () => {
  const relay = device();
  await relay.register();
  delete relay.stored.get('registration').active;
  relay.stored.get('registration-reply').expires = 0;
  await relay.object.alarm();
  const { active } = relay.stored.get('registration');
  assert.ok(Date.now() - active < 1000);
  assert.equal(relay.alarm(), active + RETENTION);
});

test('a sweep gives an old registration its retention time and erases a route an older relay turned off', async () => {
  const kept = device();
  await kept.register();
  delete kept.stored.get('registration').active;
  kept.stored.get('registration-reply').expires = 0;
  await kept.call('POST', '/sweep');
  assert.equal(kept.alarm(), kept.stored.get('registration').active + RETENTION);
  const off = device();
  await off.register();
  off.stored.get('registration').enabled = false;
  await off.call('POST', '/sweep');
  assert.equal(personal(off.stored), null);
});
