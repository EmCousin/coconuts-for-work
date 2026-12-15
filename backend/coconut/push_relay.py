"""Encrypt on the Mac and send through Coconuts' shared push service."""
from __future__ import annotations

import base64
import html
import http.client
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import quote, urlencode, urlsplit

from . import company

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
        # A deployment has one relay, the one of its company file. No user supplies Apple credentials.
        self.relay_url = company.relay_url(root)

    @property
    def configured(self):
        return bool(self.relay_url and self._private_file('push-encrypt') and self._private_file('sender.key'))

    def _private_file(self, name):
        path = self.directory / name
        return (not self.directory.is_symlink() and path.is_file() and not path.is_symlink()
                and not path.stat().st_mode & 0o077)

    def configuration(self):
        if not self.configured:
            return {'configured': False}
        result = subprocess.run([str(self.directory / 'push-encrypt'), str(self.directory), 'public'],
                                capture_output=True, timeout=5, check=True)
        return {'configured': True, 'relay_url': self.relay_url, **json.loads(result.stdout)}

    def seal(self, public_key, payload, notification_id, expires):
        request = dict(publicKey=public_key, id=notification_id, expires=int(expires),
                       content=base64.b64encode(notification_content(payload)).decode())
        result = subprocess.run([str(self.directory / 'push-encrypt'), str(self.directory), 'seal'],
                                input=json.dumps(request).encode(), capture_output=True, timeout=5, check=True)
        return json.loads(result.stdout)

    def send(self, route, envelope, notification_id, collapse_id, expires):
        if not self.configured:
            return 0, 'PushNotConfigured'
        url = urlsplit(self.relay_url)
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


# An agent's message that is one HTML document shows in the chat as a card with the document's title (`htmlIn` and
# `htmlTitle` of exact/app.ts). Its notification says that title, not the source.
HTML_FENCE = re.compile(r'^```html[ \t]*\n([\s\S]*?)\n```$', re.IGNORECASE)
HTML_START = re.compile(r'^(<!doctype\s+html|<html[\s>])', re.IGNORECASE)
HTML_BLOCK = re.compile(r'^<(body|div|section|article|main|header|table|style|svg|h[1-6])[\s>][\s\S]*</[a-z0-9]+>$',
                        re.IGNORECASE)
HTML_TITLE = re.compile(r'<title[^>]*>([^<]{1,120})</title>', re.IGNORECASE)


def html_title(text):
    """The title of a message that is one HTML document (its `<title>`, else "HTML"), or None for any other text."""
    t = str(text or '').strip()
    fenced = HTML_FENCE.match(t)
    doc = fenced.group(1).strip() if fenced else t
    if not (HTML_START.match(doc) or HTML_BLOCK.match(doc)) or not doc.endswith('>'):
        return None
    found = HTML_TITLE.search(doc)
    title = ' '.join(found.group(1).split()) if found else ''
    for code, char in (('&lt;', '<'), ('&gt;', '>'), ('&quot;', '"'), ('&#39;', "'"), ('&amp;', '&')):
        title = title.replace(code, char)
    return title or 'HTML'


# An agent's message with HTML marks in its words, not a whole document (`htmlMarksIn` of exact/app.ts): the chat
# draws its marks as Markdown, so a notification keeps the words and lines and drops the tags.
HTML_MARK = re.compile(r'</?(p|br|b|strong|i|em|u|s|del|strike|code|pre|a|h[1-6]|ul|ol|li|blockquote|hr|div|span|font|'
                       r'small|sup|sub|mark|table|thead|tbody|tr|td|th|img)\b[^<>]*>', re.IGNORECASE)


def html_marks_text(text):
    """The text of a message with HTML marks, as plain lines: a block ends a line, a list item is a bullet."""
    t = re.sub(r'<!--[\s\S]*?-->', '', text)
    t = re.sub(r'<(script|style|head|title)\b[^>]*>[\s\S]*?</\1\s*>', '', t, flags=re.IGNORECASE)
    t = re.sub(r'<br\s*/?>', '\n', t, flags=re.IGNORECASE)
    t = re.sub(r'<li\b[^>]*>', '\n- ', t, flags=re.IGNORECASE)
    t = re.sub(r'</?(p|div|ul|ol|h[1-6]|blockquote|pre|table|tr|hr|section|article|header|footer|main)\b[^>]*>',
               '\n\n', t, flags=re.IGNORECASE)
    t = re.sub(r'</t[dh]\s*>', ' ', t, flags=re.IGNORECASE)
    t = html.unescape(re.sub(r'</?[a-z][a-z0-9-]*\b[^<>]*>', '', t, flags=re.IGNORECASE))
    t = re.sub(r'[ \t]+\n', '\n', t)
    t = re.sub(r'\n[ \t]*\n(?=- )', '\n', t)
    return re.sub(r'\n{3,}', '\n\n', t).strip()


def agent_text(text):
    """What a notification says of an agent's message: the title of an HTML document, else the text, with any HTML
    marks taken out of it."""
    title = html_title(text)
    if title:
        return title
    return html_marks_text(text) if HTML_MARK.search(str(text or '')) else text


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
    return {'title': title, 'body': body_text(agent_text(message['text']) if message['bot'] else message['text'])}
