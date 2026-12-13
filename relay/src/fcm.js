// A dedicated service account authorizes two calls, each with its own scope. Only Google sees these
// credentials. The URLs are fixed here, including the audience of the signed assertion.
import { createHash, sign } from 'node:crypto';

const audience = 'https://oauth2.googleapis.com/token';
const sessions = new Map();
const encode = value => Buffer.from(JSON.stringify(value)).toString('base64url');
const digest = data => createHash('sha256').update(data).digest();

async function google(env, scope, url, body) {
  const account = JSON.parse(env.FCM_SERVICE_ACCOUNT);
  const fingerprint = digest(env.FCM_SERVICE_ACCOUNT).toString('hex');
  const now = Math.floor(Date.now() / 1000);
  const options = { method: 'POST', signal: AbortSignal.timeout(12000), redirect: 'manual' };
  let session = sessions.get(scope);
  if (!session || session.fingerprint !== fingerprint || session.expires <= now + 60) {
    const claims = { iss: account.client_email, scope: 'https://www.googleapis.com/auth/' + scope,
      aud: audience, iat: now, exp: now + 3600 };
    const input = encode({ alg: 'RS256', typ: 'JWT', kid: account.private_key_id }) + '.' + encode(claims);
    const assertion = input + '.' + sign('sha256', Buffer.from(input), account.private_key).toString('base64url');
    const reply = await fetch(audience, { ...options,
      body: new URLSearchParams({ grant_type: 'urn:ietf:params:oauth:grant-type:jwt-bearer', assertion }) });
    if (!reply.ok) throw new Error('Authorization unavailable');
    const { access_token, expires_in } = await reply.json();
    if (!access_token || !Number.isFinite(expires_in)) throw new Error('Invalid authorization');
    session = { fingerprint, token: access_token, expires: now + expires_in };
    sessions.set(scope, session);
  }
  const result = await fetch(url, { ...options, body: JSON.stringify(body),
    headers: { authorization: 'Bearer ' + session.token, 'content-type': 'application/json' } });
  if (result.status === 401) sessions.delete(scope);
  return result;
}

export function androidEnabled(env) {
  return !!env.FCM_SERVICE_ACCOUNT && !!env.ANDROID_PACKAGE && /^[1-9][0-9]{0,18}$/.test(env.ANDROID_PROJECT_NUMBER)
    && /^[0-9a-f]{64}$/.test(env.ANDROID_CERT_SHA256);
}

// The app sends a Standard Play Integrity proof over the exact bytes of the challenge response.
// A beta outside the store must additionally match the one version explicitly allowed by the operator.
export async function verifyAndroid(env, token, payload) {
  if (!androidEnabled(env) || typeof token !== 'string' || !token) return false;
  const url = 'https://playintegrity.googleapis.com/v1/' + encodeURIComponent(env.ANDROID_PACKAGE) + ':decodeIntegrityToken';
  const response = await google(env, 'playintegrity', url, { integrity_token: token });
  if (response.status === 400) return false;
  if (!response.ok) throw new Error('Verification unavailable');
  const { requestDetails: request, appIntegrity: app, deviceIntegrity: device } = (await response.json()).tokenPayloadExternal ?? {};
  const age = Date.now() - Number(request?.timestampMillis);
  const recognized = app?.appRecognitionVerdict === 'PLAY_RECOGNIZED'
    || (app?.appRecognitionVerdict === 'UNRECOGNIZED_VERSION' && /^[1-9][0-9]*$/.test(env.ANDROID_BETA_VERSION)
      && app.versionCode === env.ANDROID_BETA_VERSION);
  const certificate = Buffer.from(env.ANDROID_CERT_SHA256, 'hex').toString('base64url');
  return recognized && request?.requestPackageName === env.ANDROID_PACKAGE && app.packageName === env.ANDROID_PACKAGE
    && request.requestHash === digest(payload).toString('base64url') && age >= -30000 && age <= 300000
    && Array.isArray(app.certificateSha256Digest)
    && app.certificateSha256Digest.some(value => value === certificate || value === certificate + '=')
    && Array.isArray(device?.deviceRecognitionVerdict) && device.deviceRecognitionVerdict.includes('MEETS_DEVICE_INTEGRITY');
}

// Data-only delivery wakes the phone to open the envelope. Neither the message nor its tap location
// is in the clear. Only an explicit per-token failure retires the route on the Mac.
export async function sendFCM(env, registration, envelope) {
  if (!androidEnabled(env) || registration.topic !== env.ANDROID_PACKAGE) return { status: 503, reason: 'PushNotConfigured' };
  try {
    const project = JSON.parse(env.FCM_SERVICE_ACCOUNT).project_id;
    const url = 'https://fcm.googleapis.com/v1/projects/' + encodeURIComponent(project) + '/messages:send';
    const ttl = Math.max(0, envelope.expires - Math.floor(Date.now() / 1000));
    const message = { token: registration.token, data: { coconut_encrypted: JSON.stringify(envelope) },
      android: { priority: 'high', ttl: ttl + 's', restricted_package_name: registration.topic } };
    const response = await google(env, 'firebase.messaging', url, { message });
    if (response.ok) return { status: 200, reason: 'Accepted' };
    if (response.status === 404) {
      const details = (await response.json()).error?.details;
      if (details?.some(d => d['@type'] === 'type.googleapis.com/google.firebase.fcm.v1.FcmError'
          && d.errorCode === 'UNREGISTERED')) return { status: 410, reason: 'Unregistered' };
    }
    if (response.status === 429) return { status: 429, reason: 'RateLimited' };
    if (response.status === 400) return { status: 400, reason: 'Rejected' };
    // A 401 from the provider is about our credential. The Mac treats a 401 from the relay as a lost route.
  } catch { /* Provider failures leave the registration intact. */ }
  return { status: 503, reason: 'TransportUnavailable' };
}
