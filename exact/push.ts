// Register this phone's APNs or FCM token with the Mac. app.ts supplies @exact/push and @exact/attestation.

export type PushSubscription = { apple?: { deviceToken: string; appId: string } | null;
  android?: { token: string; appId: string } | null };
export type PushEnvironment = 'development' | 'production' | 'fcm';
// GET /v1/push/config: whether the Mac seals notifications for the relay (backend/coconut/push_relay.py).
// `route` and `direct` are what this Mac can use to reach this phone (a team Mac only; an older Mac sends neither).
export type PushConfig = { configured: boolean; relay_url?: string; sender_public_key?: string; route?: boolean; direct?: boolean; fcm?: boolean };
export type RelayRoute = { route_id: string; send_token: string; public_key: string };
type Write = (method: string, path: string, body: unknown) => Promise<unknown>;

// `extra` carries the work hours of the Notifications screen (`schedule`, `outside_work_hours`), which the Mac merges
// over what it kept; a registration without them keeps them as they are (push.py registration).
// `environment` is the one of the build's profile: @exact/push does not say it, and a token of the other one fails.
export const registerPush = async (write: Write, subscription: PushSubscription, config: PushConfig,
  environment: PushEnvironment, relay?: RelayRoute, extra: Record<string, unknown> = {}): Promise<{ registered: boolean; configured: boolean }> => {
  const token = environment === 'fcm' ? subscription.android?.token ?? '' : subscription.apple?.deviceToken.toLowerCase() ?? '';
  if (environment === 'fcm') {
    if (!config.fcm || !config.configured || !relay || !/^[!-~]{32,4096}$/.test(token)) throw new Error('This phone has no notification route.');
  } else if (!/^[0-9a-f]{32,512}$/.test(token) || token.length % 2) throw new Error('This iPhone has no notification token.');
  // A Mac without the relay refuses a route (push.py registration), so the route goes only to a Mac that has it.
  const route = relay && config.configured ? { relay } : {};
  // The preferences of the first launch: each question for the person notifies, a finished turn and a reply do not. A phone that
  // sends none is an app from before them for the Mac (push.py allows), and gets a notification for each finished turn.
  return (await write('PUT', '/v1/device/push', { token, environment, enabled: true,
    preferences: { level: 'every', messages: false }, ...route, ...extra })) as
    { registered: boolean; configured: boolean };
};

// Notifications turned off: the Mac forgets the token.
export const unregisterPush = (write: Write): Promise<unknown> => write('DELETE', '/v1/device/push', {});

// MARK: The relay route

// What the phone keeps in its secret store (secret.keep coconut-push), for good: the routing key, which picks the
// relay's Durable Object, the X25519 key the Mac seals to, and the route of the last registration with what it was for.
// The notification service (modules/apple/notification-service) reads this item too: the key, the Mac's sender key
// that it opens with, and the device ID that the opened payload must name.
// `route.at` is when the relay gave the route, in ms.
type Kept = { keyId: string; privateKey: string; publicKey: string; signature?: string; route?: RelayRoute & { manage_token: string; at?: number };
  deviceId?: string; sender?: string };
type Proof = { format: string; token: string; keyId?: string | null };
export type RelayDeps = {
  relay: string;
  appId: string;
  fetch: (url: string, init: { method: string; headers: Record<string, string>; body: string }) => Promise<{ ok: boolean; status: number; json(): Promise<unknown> }>;
  // @exact/attestation: one attestation of a key, then assertions; `account` names the key.
  attest: (options: { clientData: string; account: string; android?: { cloudProjectNumber: string; request: 'standard' } }) => Promise<Proof>;
  resetAttestation: (options: { account: string }) => Promise<unknown>;
  get: () => string | null | undefined;
  set: (value: string) => void;
  keys: () => Promise<{ privateKey: Uint8Array; publicKey: Uint8Array }>;
  random: (length: number) => Uint8Array;
};

const b64 = (bytes: Uint8Array): string => {
  let binary = '';
  for (const b of bytes) binary += String.fromCharCode(b);
  return btoa(binary);
};
const std = (url: string): string => url.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - (url.length % 4)) % 4);
const read = (deps: Pick<RelayDeps, 'get'>): Kept | null => {
  try { return JSON.parse(deps.get() ?? '') as Kept; } catch { return null; }
};
const fresh = async (deps: RelayDeps): Promise<Kept> => {
  const keys = await deps.keys();
  return { keyId: b64(deps.random(32)), privateKey: b64(keys.privateKey), publicKey: b64(keys.publicKey) };
};
// A step of the relay route that failed, in words for the Notifications screen: which step, and the HTTP status with the
// relay's own short text, or the error name. It never holds a token or a key.
const detail = (error: unknown): string => {
  const { status, message, code, kind, name } = error as { status?: number; message?: string; code?: unknown; kind?: unknown; name?: string };
  // Nothing that looks like a token or a key (32 or more characters of hex or base64) goes into the line.
  const text = String(message ?? '').replace(/[A-Za-z0-9+/_=-]{32,}/g, '…').slice(0, 80);
  if (status) return `HTTP ${status}, ${text.slice(0, 60)}`;
  const extra = [typeof kind === 'string' ? kind : '', typeof code === 'string' || typeof code === 'number' ? String(code) : ''].filter(Boolean);
  return [name || 'Error', ...extra].join(' ') + (text ? `: ${text}` : '');
};
const fault = (what: string, error: unknown): Error => Object.assign(new Error(`${what} (${detail(error)}).`), { fault: true, kind: (error as { kind?: unknown })?.kind });
const post = async (deps: RelayDeps, path: string, body: unknown): Promise<Record<string, unknown>> => {
  const reply = await deps.fetch(`${deps.relay}/v1/${path}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const value = (await reply.json().catch(() => ({}))) as Record<string, unknown>;
  if (!reply.ok) throw Object.assign(new Error(String(value.error ?? `The relay answered ${reply.status}.`)), { status: reply.status });
  return value;
};

const RENEW = 30 * 86400000;

// The relay's route for this phone: challenge, app proof over the payload, register. The payload carries `app_id`,
// so the relay sends with this app's topic; `attest_key_id` names Exact's App Attest key, which is not
// the routing key. A route the relay gave for the same device, token, environment and Mac is used again.
// `now` is the time since 1970 in ms, 0 when the app does not know it yet (a data module reads no clock).
export const relayRoute = async (deps: RelayDeps, deviceId: string, token: string, environment: PushEnvironment,
  config: PushConfig, now = 0): Promise<RelayRoute | undefined> => {
  const android = environment === 'fcm';
  if (android && !config.fcm) throw fault('This Mac does not support Android notifications', { name: 'UpdateRequired' });
  if (!config.configured || !config.sender_public_key) throw fault('This Mac gave no relay setup', { name: 'NoRelayConfig' });
  if (config.relay_url !== deps.relay) throw fault('This Mac names another relay', { name: 'OtherRelay' });
  const keep = (value: Kept): void => deps.set(JSON.stringify({ ...value, deviceId, sender: config.sender_public_key }));
  let kept = read(deps) ?? (await fresh(deps));
  keep(kept);
  const address = android ? token : token.toLowerCase();
  const signature = () => [deviceId, address, environment, kept.keyId, config.sender_public_key].join(':');
  // The relay erases a route that sent nothing for 180 days (relay/src/device.js, RETENTION), so a route older than
  // RENEW is asked for again: a phone that runs keeps its route, one that is gone loses it.
  if (kept.signature === signature() && kept.route && (!now || now - (kept.route.at ?? 0) < RENEW)) {
    return { route_id: kept.route.route_id, send_token: kept.route.send_token, public_key: kept.publicKey };
  }
  for (let attempt = 0; ; attempt++) {
    const account = kept.keyId;
    const { challenge, registered, project_number } = await post(deps, 'challenge', { key_id: kept.keyId, ...(android ? { environment } : {}) }).catch((error) => {
      throw fault('The relay refused the challenge', error);
    });
    // Sorted keys, as JSONSerialization's .sortedKeys; the relay reads the payload from these bytes.
    const payload = JSON.stringify({ app_id: deps.appId, challenge, device_id: deviceId, encryption_key: kept.publicKey,
      environment, token: address });
    const body: Record<string, string> = { key_id: kept.keyId, payload: b64(new TextEncoder().encode(payload)) };
    if (android) {
      if (typeof project_number !== 'string' || !/^[1-9][0-9]{0,18}$/.test(project_number)) {
        throw fault('This relay does not support Android notifications', { name: 'NoProject' });
      }
      // An interrupted first registration can leave a route whose answer never reached the phone.
      if (registered && !kept.route && attempt === 0) {
        kept = await fresh(deps);
        keep(kept);
        continue;
      }
      const proof = await deps.attest({ clientData: payload, account, android: { cloudProjectNumber: project_number, request: 'standard' } })
        .catch((error) => { throw fault('Play Integrity is not available', error); });
      if (proof.format !== 'play-integrity' || !proof.token) throw fault('This app could not be verified', { name: 'NoProof' });
      body.integrity_token = proof.token;
      if (registered && kept.route) body.manage_token = kept.route.manage_token;
    } else {
      const proof = await deps.attest({ clientData: payload, account }).catch((error) => {
        throw fault('App Attest is not available', error);
      });
      const asserted = proof.format === 'apple-appattest-assertion';
      // If the app and the relay remember different keys, retry once with a fresh key.
      if (asserted !== Boolean(registered) || !proof.token) {
        if (attempt > 0) throw fault('App Attest and the relay disagree about this phone', { name: 'KeyMismatch' });
        await deps.resetAttestation({ account });
        kept = await fresh(deps);
        keep(kept);
        continue;
      }
      if (asserted) body.assertion = std(proof.token);
      else {
        body.attestation = std(proof.token);
        if (proof.keyId) body.attest_key_id = proof.keyId;
      }
    }
    let route: Record<string, unknown>;
    try {
      route = await post(deps, 'register', body);
    } catch (error) {
      // The relay refuses the proof (an App Attest key it never saw): the same way out, once.
      if (android || (error as Error).message !== 'App verification failed' || attempt > 0) throw fault('The relay refused the registration', error);
      await deps.resetAttestation({ account });
      kept = await fresh(deps);
      keep(kept);
      continue;
    }
    const hex = (v: unknown): string => (typeof v === 'string' && /^[0-9a-f]{64}$/.test(v) ? v : '');
    const [route_id, send_token, manage_token] = [hex(route.route_id), hex(route.send_token), hex(route.manage_token)];
    if (!route_id || !send_token || !manage_token) throw fault('The relay gave a bad route', { name: 'BadRoute' });
    kept = { ...kept, signature: signature(), route: { route_id, send_token, manage_token, public_key: kept.publicKey, ...(now ? { at: now } : {}) } };
    keep(kept);
    return { route_id, send_token, public_key: kept.publicKey };
  }
};

// A phone that is no longer paired keeps no route: it asks the relay to erase the registration (DELETE with the manage
// token; the relay keeps only a mark that answers the Mac 410), forgets its routing key and its App Attest key, and a
// new pairing makes a new route. A relay that does not answer erases the registration after 180 days.
export const dropRoute = async (deps: Pick<RelayDeps, 'relay' | 'fetch' | 'resetAttestation' | 'get'>, forget: () => void): Promise<void> => {
  const kept = read(deps);
  forget();
  if (!kept) return;
  const reset = deps.resetAttestation({ account: kept.keyId }).catch(() => undefined);
  if (kept.route?.manage_token) {
    await deps.fetch(`${deps.relay}/v1/routes/${kept.route.route_id}`, { method: 'DELETE',
      headers: { Authorization: `Bearer ${kept.route.manage_token}` }, body: '' }).catch(() => undefined);
  }
  await reset;
};

// A build that the relay refuses (one of another team, as a build installed by cable with a personal team: App Attest
// names that team and bundle id) or a phone without App Attest gets no route. The Mac then sends that phone nothing (a
// Mac has no path to Apple of its own, since 2026-12-05). After a failure, the app asks the relay again only when `force` is set: the
// launch, a token change and a new connection ask once, and the Notifications screen asks once for each opening and for
// each press of Try again. `pushFault` keeps the reason of the last failure, empty after a success.
let failed = false;
let reason = '';
let aborted = 0;
export const pushFault = (): string => reason;
export const relayOrDirect = async (deps: RelayDeps, deviceId: string, token: string, environment: PushEnvironment,
  config: PushConfig, force = false, now = 0): Promise<RelayRoute | undefined> => {
  if (failed && !force) return undefined;
  try {
    const route = await relayRoute(deps, deviceId, token, environment, config, now);
    failed = false;
    reason = '';
    aborted = 0;
    return route;
  } catch (error) {
    // A call that the runtime let go (kind Aborted) is no refusal: it keeps no reason over the relay's own refusal (a
    // line with an HTTP status), which stays latched, and only three of them in a row stay unlatched otherwise.
    const let_go = (error as { kind?: unknown }).kind === 'Aborted';
    if (!(let_go && reason.includes('HTTP '))) reason = (error as { fault?: boolean }).fault ? (error as Error).message : `The relay route failed (${detail(error)}).`;
    failed = !let_go || reason.includes('HTTP ') || ++aborted >= 3;
    return undefined;
  }
};
