import { createHash, randomBytes, timingSafeEqual } from 'node:crypto';
import { verifyRegistration } from './attest.js';
import { sendAPNs } from './apns.js';
import { androidEnabled, sendFCM, verifyAndroid } from './fcm.js';

const hash = value => createHash('sha256').update(value).digest('hex');
const uuid = value => typeof value === 'string' && /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(value);
const reply = (value, status = 200) => Response.json(value, { status, headers: { 'Cache-Control': 'no-store' } });
const matches = (value, digest) => typeof value === 'string' && !!digest && timingSafeEqual(Buffer.from(hash(value)), Buffer.from(digest));
// Records that removed code wrote for routes that are gone: nothing reads them.
const LEFTOVER = ['glance', 'glance-quota', 'activity-token', 'widget-token'];
// A registration that sent nothing and was not renewed for this long is erased (alarm). The phone renews its route
// every 30 days while it runs (exact/push.ts, RENEW), so only a phone that is gone reaches it.
export const RETENTION = 180 * 86400000;

export class PushDevice {
  constructor(ctx, env, verify = verifyRegistration, send = sendAPNs) {
    this.ctx = ctx; this.env = env; this.verify = verify; this.send = send;
    this.pending = Promise.resolve();
  }

  fetch(request) {
    const response = this.pending.then(() => this.handle(request));
    this.pending = response.catch(() => {});
    return response.catch(error => error instanceof SyntaxError
      ? reply({ error: 'Invalid request' }, 400)
      : reply({ error: 'Service unavailable' }, 503));
  }

  async alarm() {
    const store = this.ctx.storage;
    const now = Date.now();
    for (const key of ['challenge', 'registration-reply']) {
      const value = await store.get(key);
      if (value?.expires <= now) await store.delete(key);
    }
    for (const [key, receipt] of await store.list({ prefix: 'receipt:' })) if (receipt.expires <= now) await store.delete(key);
    await store.delete(LEFTOVER);
    const registration = await store.get('registration');
    if (registration?.enabled && registration.active === undefined) {
      // A registration from before the retention limit: its time starts now.
      registration.active = now;
      await store.put('registration', registration);
    }
    if (registration?.enabled && registration.active + RETENTION <= now) await this.erase(registration);
    // A route that an older relay turned off kept its token: it is erased now.
    else if (registration && !registration.enabled && registration.token) await this.erase(registration);
    await this.schedule(now);
  }

  // One alarm for the object: the next expiry of a receipt, a challenge or a reply, else the end of the retention of an
  // enabled registration.
  async schedule(now) {
    const store = this.ctx.storage;
    const registration = await store.get('registration');
    const receipts = await store.list({ prefix: 'receipt:', limit: 1 });
    const short = receipts.size || await store.get('challenge') || await store.get('registration-reply');
    let next = short ? now + 3600000 : Infinity;
    if (registration?.enabled) next = Math.min(next, (registration.active ?? now) + RETENTION);
    if (next < Infinity) await store.setAlarm(next);
  }

  // Unpair, a retired token and the retention limit end a registration the same way: the provider token, the
  // device ID, the key ID and the app identity are deleted. Only the hashes of the two random tokens stay, so a
  // send answers 410 (the Mac then forgets the route) and a second DELETE answers as the first.
  async erase({ sendHash, manageHash }) {
    const store = this.ctx.storage;
    const receipts = [...(await store.list({ prefix: 'receipt:' })).keys()];
    const keys = ['identity', 'challenge', 'registration-reply', 'quota', ...LEFTOVER, ...receipts];
    for (let i = 0; i < keys.length; i += 100) await store.delete(keys.slice(i, i + 100));
    await store.put('registration', { sendHash, manageHash, enabled: false, erased: Date.now() });
  }

  async handle(request) {
    const path = new URL(request.url).pathname;
    const now = Date.now();
    const store = this.ctx.storage;
    // The worker's operator route runs the alarm once, so a registration made before the retention limit gets it.
    if (path === '/sweep') {
      await this.alarm();
      return reply({ swept: true });
    }
    if (path === '/v1/challenge') {
      const android = (await request.json())?.environment === 'fcm';
      if (android && !androidEnabled(this.env)) return reply({ error: 'Android notifications are unavailable' }, 503);
      const challenge = randomBytes(32).toString('base64');
      await store.put('challenge', { value: challenge, expires: now + 300000 });
      await store.setAlarm(now + 300000);
      const identity = await store.get('identity');
      return reply({ challenge, registered: !!identity, project_number: android ? this.env.ANDROID_PROJECT_NUMBER : undefined });
    }
    if (path === '/v1/register') {
      const input = await request.json();
      if (typeof input?.payload !== 'string') return reply({ error: 'Invalid registration' }, 400);
      const fingerprint = hash(JSON.stringify(input));
      const previousReply = await store.get('registration-reply');
      if (previousReply?.fingerprint === fingerprint && previousReply.expires > now) return reply(previousReply.value);
      const payload = Buffer.from(input.payload, 'base64');
      const data = JSON.parse(payload.toString('utf8'));
      const challenge = await store.get('challenge');
      if (!challenge || challenge.expires <= now || data.challenge !== challenge.value) return reply({ error: 'Challenge expired' }, 401);
      if (!uuid(data.device_id) || typeof data.token !== 'string'
          || typeof data.encryption_key !== 'string' || Buffer.from(data.encryption_key, 'base64').length !== 32) {
        return reply({ error: 'Invalid registration' }, 400);
      }
      const identity = await store.get('identity');
      let verified;
      if (data.environment === 'fcm') {
        if (!androidEnabled(this.env)) return reply({ error: 'Android notifications are unavailable' }, 503);
        if (data.app_id !== this.env.ANDROID_PACKAGE || !/^[!-~]{32,4096}$/.test(data.token)) {
          return reply({ error: 'Invalid registration' }, 400);
        }
        // Play verifies each registration independently. To replace an existing token the phone must
        // also hold its management secret. Neither platform can replace a route of the other.
        if (identity && (identity.environment !== 'fcm'
            || !matches(input.manage_token, (await store.get('registration'))?.manageHash))) {
          return reply({ error: 'App verification failed' }, 401);
        }
        if (!await verifyAndroid(this.env, input.integrity_token, payload)) return reply({ error: 'App verification failed' }, 401);
        verified = { environment: 'fcm' };
      } else {
        if (!/^[a-f0-9]{32,512}$/.test(data.token) || data.token.length % 2
            || !['development', 'production'].includes(data.environment) || !this.env.APP_BUNDLE_IDS?.split(',').includes(data.app_id)) {
          return reply({ error: 'Invalid registration' }, 400);
        }
        if (identity?.environment === 'fcm') return reply({ error: 'App verification failed' }, 401);
        try { verified = this.verify(input, payload, identity, this.env, data.app_id); }
        catch { return reply({ error: 'App verification failed' }, 401); }
        if (data.environment === 'production' && verified.environment !== 'production') return reply({ error: 'Environment mismatch' }, 401);
      }
      const sendToken = randomBytes(32).toString('hex');
      // An Android renewal requires the phone's management token. Keep the verified token for
      // this route so a lost reply cannot lock the phone out of both renewal and revocation.
      const manageToken = identity && data.environment === 'fcm' ? input.manage_token : randomBytes(32).toString('hex');
      const registration = { token: data.token, environment: data.environment, deviceId: data.device_id,
        keyId: hash(Buffer.from(data.encryption_key, 'base64')), sendHash: hash(sendToken), manageHash: hash(manageToken), enabled: true, topic: data.app_id,
        active: now };
      const result = { route_id: request.headers.get('x-route-id'), send_token: sendToken, manage_token: manageToken };
      await store.put({ identity: verified, registration,
        'registration-reply': { fingerprint, value: result, expires: now + 300000 } });
      await store.delete('challenge');
      await this.schedule(now);
      return reply(result);
    }
    const registration = await store.get('registration');
    const token = request.headers.get('authorization')?.replace(/^Bearer /, '');
    if (request.method === 'DELETE') {
      if (!registration || !matches(token, registration.manageHash)) return reply({ error: 'Unauthorized' }, 401);
      if (registration.enabled !== false || registration.token) await this.erase(registration);
      return reply({ revoked: true });
    }
    if (!registration || !matches(token, registration.sendHash)) return reply({ error: 'Unauthorized' }, 401);
    if (!registration.enabled) {
      // A route that an older relay turned off kept its token: it is erased now.
      if (registration.token) await this.erase(registration);
      return reply({ status: 410, reason: 'Unregistered' });
    }
    const input = await request.json();
    if (!input || typeof input !== 'object') return reply({ error: 'Invalid envelope' }, 400);
    const envelope = input.envelope;
    if (!uuid(input.id) || !envelope || envelope.version !== 1 || envelope.id !== input.id
        || Object.keys(input).some(key => !['id', 'expires', 'collapse_id', 'envelope'].includes(key))
        || envelope.keyId !== registration.keyId || !Number.isSafeInteger(input.expires)
        || input.expires !== envelope.expires || input.expires * 1000 <= now || input.expires * 1000 > now + 86400000
        || !/^[a-f0-9]{64}$/.test(input.collapse_id)
        || typeof envelope.encapsulatedKey !== 'string' || Buffer.from(envelope.encapsulatedKey, 'base64').length !== 32
        || typeof envelope.ciphertext !== 'string' || Buffer.from(envelope.ciphertext, 'base64').length > 2216
        || Buffer.from(envelope.ciphertext, 'base64').length < 16
        || Object.keys(envelope).some(key => !['version', 'id', 'keyId', 'expires', 'encapsulatedKey', 'ciphertext'].includes(key))) {
      return reply({ error: 'Invalid envelope' }, 400);
    }
    const receiptKey = `receipt:${input.id}`;
    const fingerprint = hash(JSON.stringify(input));
    const receipt = await store.get(receiptKey);
    if (receipt && receipt.fingerprint !== fingerprint) return reply({ error: 'Notification ID conflict' }, 409);
    if (receipt?.result?.status === 200) return reply(receipt.result);
    if (receipt && receipt.retryAt > now) return reply({ status: 429, reason: 'RetryLater' });
    const quota = await store.get('quota') || { minute: 0, minuteCount: 0, day: 0, dayCount: 0 };
    const minute = Math.floor(now / 60000), day = Math.floor(now / 86400000);
    if (quota.minute !== minute) { quota.minute = minute; quota.minuteCount = 0; }
    if (quota.day !== day) { quota.day = day; quota.dayCount = 0; }
    if (quota.minuteCount >= 30 || quota.dayCount >= 1000) return reply({ status: 429, reason: 'RateLimited' });
    quota.minuteCount++; quota.dayCount++;
    await store.put({ quota, [receiptKey]: { fingerprint, retryAt: now + 30000, expires: now + 172800000 } });
    await store.setAlarm(Math.min(now + 3600000, (await store.getAlarm()) ?? Infinity));
    const result = registration.environment === 'fcm'
      ? await sendFCM(this.env, registration, envelope)
      : await this.send(this.env, registration, envelope, input.collapse_id, input.id, input.expires);
    await store.put(receiptKey, { fingerprint, result, retryAt: now + 30000, expires: now + 172800000 });
    if (result.status === 410 || (result.status === 400 && ['BadDeviceToken', 'DeviceTokenNotForTopic'].includes(result.reason))) {
      await this.erase(registration);
    } else if (result.status === 200) {
      registration.active = now;
      await store.put('registration', registration);
    }
    return reply(result);
  }
}
