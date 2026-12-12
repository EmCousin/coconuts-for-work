"""Encrypt on the Mac and send through Coconuts' shared push service."""
from __future__ import annotations

import base64
import http.client
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import quote, urlencode, urlsplit

# The release uses one public relay. No user supplies Apple credentials.
RELAY_URL = 'https://coconut-push.gumroad.workers.dev'
MAX_CONTENT_BYTES = 2200


def notification_content(payload):
    # Preserve routing fields while fitting the bytes that PushEnvelope encrypts.
    alert = dict(payload['aps']['alert'])
    payload = dict(payload, aps=dict(payload['aps'], alert=alert))

    def encode():
        return json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode()

    content = encode()
    for field in ('body', 'subtitle', 'title'):
        text = alert.get(field, '')
        while text and len(content) > MAX_CONTENT_BYTES:
            text = text[:-1]
            alert[field] = text + '…' if text else ''
            content = encode()
        if len(content) <= MAX_CONTENT_BYTES:
            return content
    raise ValueError('Notification routing fields exceed the content bound.')


class RelayTransport:
    def __init__(self, root):
        self.directory = Path(root) / 'push'

    @property
    def configured(self):
        return bool(RELAY_URL and self._private_file('push-encrypt') and self._private_file('sender.key'))

    def _private_file(self, name):
        path = self.directory / name
        return (not self.directory.is_symlink() and path.is_file() and not path.is_symlink()
                and not path.stat().st_mode & 0o077)

    def configuration(self):
        if not self.configured:
            return {'configured': False}
        result = subprocess.run([str(self.directory / 'push-encrypt'), str(self.directory), 'public'],
                                capture_output=True, timeout=5, check=True)
        return {'configured': True, 'relay_url': RELAY_URL, **json.loads(result.stdout)}

    def seal(self, public_key, payload, notification_id, expires):
        request = dict(publicKey=public_key, id=notification_id, expires=int(expires),
                       content=base64.b64encode(notification_content(payload)).decode())
        result = subprocess.run([str(self.directory / 'push-encrypt'), str(self.directory), 'seal'],
                                input=json.dumps(request).encode(), capture_output=True, timeout=5, check=True)
        return json.loads(result.stdout)

    def send(self, route, envelope, notification_id, collapse_id, expires):
        if not self.configured:
            return 0, 'PushNotConfigured'
        url = urlsplit(RELAY_URL)
        if url.scheme != 'https' or not url.hostname or url.username or url.password or url.query or url.fragment:
            return 0, 'InvalidRelay'
        connection = http.client.HTTPSConnection(url.hostname, url.port or 443, timeout=15)
        request = dict(envelope=envelope, id=notification_id, collapse_id=collapse_id, expires=int(expires))
        try:
            connection.request('POST', f'/v1/routes/{route["route_id"]}/send',
                               json.dumps(request, separators=(',', ':')).encode(),
                               {'Authorization': 'Bearer ' + route['send_token'], 'Content-Type': 'application/json'})
            response = connection.getresponse()
            data = response.read(4097)
            if response.status != 200:
                return response.status, 'RelayRejected'
            result = json.loads(data)
            status, reason = result['status'], result['reason']
            if type(status) is not int or not isinstance(reason, str) or not re.fullmatch(r'[A-Za-z]{1,80}', reason):
                return 0, 'InvalidRelayResponse'
            return status, reason
        except (OSError, ValueError, KeyError, http.client.HTTPException):
            return 0, 'TransportUnavailable'
        finally:
            connection.close()


def direct_thread(room, chat):
    """The thread of the alerts of one direct chat (PushDelivery.direct_chat): the space ID, a colon, and the member ID
    of the other member, or the entry ID of the `bot` entry of a chat with an agent."""
    member, agent = chat or (None, None)
    return f'{room}:{agent or member}'


def direct_target(room, chat):
    """The `direct` part of the `coconut` part of one direct chat: the space and the other member, or the space and the
    space agent ID of a chat with an agent. The second has no `member`, so an older app opens the app and nothing more."""
    member, agent = chat or (None, None)
    return {'team': room, 'bot': f't-{room}-{agent}'} if agent else {'team': room, 'member': member}


def chat_location(chat, **params):
    """The `navigate` of a payload for the Exact app: its chat screen `/chat/<id>` with the chat ID of exact/app.ts, and
    `from=push`, which the app reads to mark the chat read. A caller can add other parameters."""
    return '/chat/' + quote(chat, safe='') + '?' + urlencode({'from': 'push', **{k: v for k, v in params.items() if v}})


def validate_route(route):
    if not isinstance(route, dict) or set(route) != {'route_id', 'send_token', 'public_key'}:
        return False
    if not all(isinstance(route.get(key), str) and re.fullmatch(r'[a-f0-9]{64}', route[key]) for key in ('route_id', 'send_token')):
        return False
    try:
        return isinstance(route['public_key'], str) and len(base64.b64decode(route['public_key'], validate=True)) == 32
    except ValueError:
        return False


# The body of one notification: the message itself, as much as the sealed content holds. An expanded notification
# shows all of it, with its lines and its list items.
BODY_LIMIT, BODY_BYTES = 1200, 1800


def notification_text(value, limit=240, byte_limit=960, lines=False):
    """Plain text of Markdown for a notification. With `lines`, the text keeps its paragraphs and list items (a bullet
    becomes "•"), so a long message reads as it does in the chat. Without it, the text is one line."""
    text = str(value or '')
    text = re.sub(r'^\s*(`{3,}|~{3,})[^\n]*$', '', text, flags=re.MULTILINE)
    text = re.sub(r'!?\[([^\]\n]+)\]\([^\n]*?\)', r'\1', text)
    if lines:
        text = re.sub(r'^[ \t]{0,3}[-*+][ \t]+', '• ', text, flags=re.MULTILINE)
        text = re.sub(r'^[ \t]{0,3}(?:#{1,6}[ \t]+|>[ \t]*)', '', text, flags=re.MULTILINE)
    else:
        text = re.sub(r'^\s{0,3}(?:#{1,6}\s+|>\s*|[-*+]\s+|\d+[.)]\s+)', '', text, flags=re.MULTILINE)
    for marker in ('**', '__', '~~', '`'):
        text = re.sub(re.escape(marker) + r'(?=\S)(.+?)' + re.escape(marker), r'\1', text)
    if lines:
        rows = [' '.join(row.split()) for row in text.split('\n')]
        text = re.sub(r'\n{3,}', '\n\n', '\n'.join(rows)).strip()
    else:
        text = ' '.join(text.split())
    if len(text) > limit or len(text.encode()) > byte_limit:
        text = text[:limit - 1].encode()[:byte_limit - 3].decode(errors='ignore').rstrip() + '…'
    return text


def body_text(value):
    return notification_text(value, limit=BODY_LIMIT, byte_limit=BODY_BYTES, lines=True)


def message_text(service, message):
    """The text of a message of an agent. A file card names the file and its preview."""
    if message.get('artifact_id'):
        artifact = service._get('artifacts', message['artifact_id'])
        if artifact.get('kind') == 'file':
            return 'File: ' + artifact['title']
        return '\n\n'.join(part for part in (artifact['title'], artifact.get('preview')) if part)
    return message['text']


def message_alert(message, team):
    """The alert of one direct message (direct_alert) from its row and the name of its space."""
    writer = notification_text(message['bot_name'] if message['bot'] else message['member_name'], limit=80,
                               byte_limit=256)
    title = writer or notification_text(team, limit=80, byte_limit=256)
    return {'title': title, 'body': body_text(message['text'])}
