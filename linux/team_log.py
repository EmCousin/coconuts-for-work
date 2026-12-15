"""The company log wire format from tunnel/TeamLog.swift and docs/team-log.md."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import unicodedata

import regex
from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

VERSION = 1
LINK_VERSION = 1
LONG = 32
ENTRY = 16
OVERHEAD = 1 + 4 + 12 + 64 + 16
MINIMUM_BODY = OVERHEAD + 2
MAXIMUM_BODY = 1024 * 1024
MAXIMUM_WELCOME = 1024
MAXIMUM_NAME = 80
LINK_FIXED = 1 + 2 * LONG + 4 + 2
BOX_OVERHEAD = 12 + 16
KEY_BOX_LENGTH = 12 + LONG + 16
DIRECT_LABEL = 'coconut room direct'
KEY_LABEL = 'coconut room key'
LINK_PREFIX = 'coconut://team/'
WEB_PATH = '/i/'
UINT32 = 0xFFFFFFFF


class Failure(Exception):
    """A failure with the code of the contract: malformed, unknown_version, unknown_epoch, seal or signature."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _malformed() -> Failure:
    return Failure('malformed')


# MARK: Bytes and text

def _hex(data: bytes) -> str:
    return data.hex()


_HEX = re.compile(r'(?:[0-9a-f]{2})*')
_B64URL = re.compile(r'[A-Za-z0-9_-]+')
_B32 = re.compile(r'[a-z2-7]+')


def _bytes_hex(text) -> bytes | None:
    """Lowercase hex only."""
    if not isinstance(text, str) or not _HEX.fullmatch(text):
        return None
    return bytes.fromhex(text)


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip('=')


def _bytes_b64url(text) -> bytes | None:
    """One value has one text: the text must be what `_b64url` makes for its bytes."""
    if not isinstance(text, str) or not _B64URL.fullmatch(text) or len(text) % 4 == 1:
        return None
    data = base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))
    return data if _b64url(data) == text else None


def _bytes_b64(text) -> bytes | None:
    """Standard padded base64, as Foundation reads a Data field."""
    if not isinstance(text, str) or len(text) % 4:
        return None
    try:
        return base64.b64decode(text, validate=True)
    except ValueError:
        return None


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def _base32(data: bytes) -> str:
    return base64.b32encode(data).decode().lower().rstrip('=')


def _bytes_base32(text: str) -> bytes | None:
    """The unused last bits must be zero, so one token has one text."""
    if not _B32.fullmatch(text):
        return None
    try:
        data = base64.b32decode(text.upper() + '=' * (-len(text) % 8))
    except ValueError:
        return None
    return data if _base32(data) == text else None


def _big(value: int) -> bytes:
    return value.to_bytes(4, 'big')


def _derive(data: bytes, label: str) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=label.encode()).derive(data)


def _digest(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def hash_token(token: str) -> str:
    return _digest(token).hex()


# MARK: Name and relay

_SPACE = {'\t', '\n', '\v', '\f', '\r', '\x85', ' ', ' '}


def _is_space(character: str) -> bool:
    return character in _SPACE or unicodedata.category(character) in ('Zs', 'Zl', 'Zp')


def _valid_name(name) -> bool:
    if not isinstance(name, str) or not name or any(unicodedata.category(c) in ('Cc', 'Cf') for c in name):
        return False
    if _is_space(name[0]) or _is_space(name[-1]):
        return False
    try:
        name.encode()
    except UnicodeEncodeError:
        return False
    return len(regex.findall(r'\X', name)) <= MAXIMUM_NAME


_RELAY = re.compile(r'(https?)://([0-9A-Za-z.\-]+)(?::([0-9]+))?')


def valid_relay(value) -> bool:
    """An HTTPS origin without a path or account details, with a host name: not an address in numbers and not a name
    without a dot. The watch mode uses the same rule before it sends a member token to a relay."""
    if not isinstance(value, str) or not value.isascii() or len(value) > 255:
        return False
    if not all(33 <= ord(c) <= 126 for c in value):
        return False
    match = _RELAY.fullmatch(value)
    if match is None or match.group(1) != 'https':
        return False
    if match.group(3) is not None and not 1 <= int(match.group(3)) <= 65535:
        return False
    labels = match.group(2).split('.')
    return len(labels) >= 2 and all(labels) and any(c.isalpha() for c in labels[-1])


# MARK: Entry

def _additional(epoch: int, room: bytes, entry: bytes, member: bytes) -> bytes:
    return bytes([VERSION]) + _big(epoch) + room + entry + member


def _signed(payload: bytes, room: bytes, entry: bytes, epoch: int) -> bytes:
    return b'coconut room entry v1' + room + entry + _big(epoch) + payload


def _combined(key: bytes, plain: bytes, data: bytes) -> bytes:
    nonce = os.urandom(12)
    return nonce + ChaCha20Poly1305(key).encrypt(nonce, plain, data)


def _open_combined(key: bytes, box: bytes, data: bytes) -> bytes:
    """ChaChaPoly.SealedBox(combined:) and open: any failure is a `seal` failure."""
    if len(box) < BOX_OVERHEAD:
        raise Failure('seal')
    try:
        return ChaCha20Poly1305(key).decrypt(box[:12], box[12:], data)
    except InvalidTag:
        raise Failure('seal') from None


def seal_entry(payload: bytes, room: bytes, entry: bytes, epoch: int, key: bytes, member: Ed25519PrivateKey) -> bytes:
    if len(room) != LONG or len(entry) != ENTRY or not 2 <= len(payload) <= MAXIMUM_BODY - OVERHEAD:
        raise _malformed()
    signature = member.sign(_signed(payload, room, entry, epoch))
    public = member.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    data = _additional(epoch, room, entry, public)
    return bytes([VERSION]) + _big(epoch) + _combined(key, signature + payload, data)


def open_entry(body: bytes, room: bytes, entry: bytes, member: bytes, keys: dict, seen: list) -> tuple[int, bytes]:
    """Opens the body of an entry. `seen` receives the epoch that the body names, as soon as it is looked up."""
    if len(room) != LONG or len(entry) != ENTRY or len(member) != LONG or not body:
        raise _malformed()
    if body[0] > VERSION:
        raise Failure('unknown_version')
    if body[0] != VERSION or not MINIMUM_BODY <= len(body) <= MAXIMUM_BODY:
        raise _malformed()
    epoch = int.from_bytes(body[1:5], 'big')
    seen.append(epoch)
    key = keys.get(epoch)
    if key is None:
        raise Failure('unknown_epoch')
    plain = _open_combined(key, body[5:], _additional(epoch, room, entry, member))
    payload = plain[64:]
    try:
        Ed25519PublicKey.from_public_bytes(member).verify(plain[:64], _signed(payload, room, entry, epoch))
    except (InvalidSignature, ValueError):
        raise Failure('signature') from None
    return epoch, payload


# MARK: Direct message and key change

def pair_key(agreement: X25519PrivateKey, other: bytes, room: bytes, member: bytes, other_member: bytes,
             label: str) -> bytes:
    if len(room) != LONG or len(member) != LONG or len(other_member) != LONG or member == other_member:
        raise _malformed()
    try:
        secret = agreement.exchange(X25519PublicKey.from_public_bytes(other))
    except ValueError:
        raise _malformed() from None
    low, high = (member, other_member) if member < other_member else (other_member, member)
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None,
                info=label.encode() + room + low + high).derive(secret)


def seal_direct(plaintext: bytes, key: bytes, room: bytes, entry: bytes, writer: bytes) -> bytes:
    if len(room) != LONG or len(entry) != ENTRY or len(writer) != LONG \
            or not 1 <= len(plaintext) <= MAXIMUM_BODY - BOX_OVERHEAD:
        raise _malformed()
    return _combined(key, plaintext, room + entry + writer)


def open_direct(box: bytes, key: bytes, room: bytes, entry: bytes, writer: bytes) -> bytes:
    if len(room) != LONG or len(entry) != ENTRY or len(writer) != LONG \
            or not BOX_OVERHEAD + 1 <= len(box) <= MAXIMUM_BODY:
        raise _malformed()
    return _open_combined(key, box, room + entry + writer)


def _key_data(room: bytes, entry: bytes, admin: bytes, epoch: int) -> bytes:
    return room + entry + admin + _big(epoch)


def seal_key(room_key: bytes, key: bytes, room: bytes, entry: bytes, admin: bytes, epoch: int) -> bytes:
    if len(room_key) != LONG or len(room) != LONG or len(entry) != ENTRY or len(admin) != LONG:
        raise _malformed()
    return _combined(key, room_key, _key_data(room, entry, admin, epoch))


def open_key(box: bytes, key: bytes, room: bytes, entry: bytes, admin: bytes, epoch: int) -> bytes:
    if len(room) != LONG or len(entry) != ENTRY or len(admin) != LONG or len(box) != KEY_BOX_LENGTH:
        raise _malformed()
    return _open_combined(key, box, _key_data(room, entry, admin, epoch))


# MARK: Invite

def ticket(secret: bytes) -> str:
    if len(secret) != LONG:
        raise _malformed()
    return _hex(_derive(secret, 'coconut room ticket'))


def _welcome_key(secret: bytes) -> bytes:
    return _derive(secret, 'coconut room welcome')


def _encode_welcome(fields: dict) -> bytes:
    # Foundation's JSONEncoder writes non-ASCII text as it is and escapes the slash. The size bound counts these bytes.
    return json.dumps(fields, ensure_ascii=False, separators=(',', ':')).replace('/', '\\/').encode()


def seal_welcome(epoch: int, key: bytes, admin: bytes, name: str, room: bytes, secret: bytes) -> bytes:
    if len(room) != LONG or len(secret) != LONG or len(key) != LONG or len(admin) != LONG or not _valid_name(name):
        raise _malformed()
    fields = {'version': VERSION, 'epoch': epoch, 'key': _b64url(key), 'admin': _hex(admin), 'name': name}
    sealed = _combined(_welcome_key(secret), _encode_welcome(fields), room)
    if len(sealed) > MAXIMUM_WELCOME:
        raise _malformed()
    return sealed


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def open_welcome(sealed: bytes, room: bytes, secret: bytes) -> dict:
    if len(room) != LONG or len(secret) != LONG or len(sealed) > MAXIMUM_WELCOME:
        raise _malformed()
    plain = _open_combined(_welcome_key(secret), sealed, room)
    try:
        fields = json.loads(plain.decode(), parse_constant=_reject)
    except (ValueError, UnicodeDecodeError):
        raise _malformed() from None
    if not isinstance(fields, dict) or not _is_int(fields.get('version')):
        raise _malformed()
    if fields['version'] > VERSION:
        raise Failure('unknown_version')
    epoch = fields.get('epoch')
    if fields['version'] != VERSION or not _is_int(epoch) or not 0 <= epoch <= UINT32:
        raise _malformed()
    key, admin, name = _bytes_b64url(fields.get('key')), _bytes_hex(fields.get('admin')), fields.get('name')
    if key is None or len(key) != LONG or admin is None or len(admin) != LONG or not _valid_name(name):
        raise _malformed()
    return {'epoch': epoch, 'key': key, 'admin': admin, 'name': name}


def _reject(_):
    raise ValueError('constant')


def make_link(room: bytes, secret: bytes, expires: int, relay: str, name: str) -> str:
    if len(room) != LONG or len(secret) != LONG or not valid_relay(relay) or not _valid_name(name):
        raise _malformed()
    relay_bytes = relay.encode()
    packed = (bytes([LINK_VERSION]) + room + secret + _big(expires) + len(relay_bytes).to_bytes(2, 'big')
              + relay_bytes + name.encode())
    return LINK_PREFIX + _base32(packed)


def _invite_token(link: str, web_prefix: str) -> str | None:
    text = _trim(link)
    if text.startswith(LINK_PREFIX):
        return text[len(LINK_PREFIX):]
    if not text.startswith(web_prefix):
        return None
    token = text[len(web_prefix):]
    return token[:-1] if token.endswith('/') else token


def _trim(text: str) -> str:
    start, end = 0, len(text)
    while start < end and _is_space(text[start]):
        start += 1
    while end > start and _is_space(text[end - 1]):
        end -= 1
    return text[start:end]


def read_invite(link: str, links_host: str) -> dict:
    token = _invite_token(link, 'https://' + links_host + WEB_PATH)
    packed = _bytes_base32(token) if token is not None else None
    if not packed:
        raise _malformed()
    if packed[0] > LINK_VERSION:
        raise Failure('unknown_version')
    if packed[0] != LINK_VERSION or len(packed) < LINK_FIXED:
        raise _malformed()
    secret_start = 1 + LONG
    expires_start = secret_start + LONG
    length = int.from_bytes(packed[LINK_FIXED - 2:LINK_FIXED], 'big')
    if len(packed) < LINK_FIXED + length:
        raise _malformed()
    relay_bytes, name_bytes = packed[LINK_FIXED:LINK_FIXED + length], packed[LINK_FIXED + length:]
    try:
        relay, name = relay_bytes.decode(), name_bytes.decode()
    except UnicodeDecodeError:
        raise _malformed() from None
    # A byte order mark does not come back from a String of Swift, so such a text is refused.
    if name_bytes.startswith(b'\xef\xbb\xbf') or not valid_relay(relay) or not _valid_name(name):
        raise _malformed()
    return {'room': packed[1:secret_start], 'secret': packed[secret_start:expires_start],
            'expires': int.from_bytes(packed[expires_start:expires_start + 4], 'big'), 'relay': relay, 'name': name}


def proof(room: bytes, token: str, member: Ed25519PrivateKey) -> bytes:
    if len(room) != LONG:
        raise _malformed()
    return member.sign(b'coconut room member v1' + room + _digest(token))


# MARK: Request

def _text(value):
    if value is not None and not isinstance(value, str):
        raise _malformed()
    return value


def _data(value):
    if value is None:
        return None
    data = _bytes_b64(value)
    if data is None:
        raise _malformed()
    return data


def _uint32(value):
    if value is None:
        return None
    if not _is_int(value) or not 0 <= value <= UINT32:
        raise _malformed()
    return value


def _list(value, build):
    if value is None:
        return None
    if not isinstance(value, list):
        raise _malformed()
    return [build(item) for item in value]


def _object(item, texts=(), datas=()):
    """One element of a list: every named field is required, as a Decodable struct requires them."""
    if not isinstance(item, dict):
        raise _malformed()
    result = {}
    for name in texts:
        if not isinstance(item.get(name), str):
            raise _malformed()
        result[name] = item[name]
    for name in datas:
        data = _bytes_b64(item.get(name))
        if data is None:
            raise _malformed()
        result[name] = data
    return result


def _decode(request) -> dict:
    """Reads the request like the Decodable of the helper: a field of the wrong type fails the whole request."""
    if not isinstance(request, dict) or not isinstance(request.get('operation'), str):
        raise _malformed()
    keys = request.get('keys')
    if keys is not None:
        if not isinstance(keys, dict):
            raise _malformed()
        keys = {name: _data(value) if value is not None else _fail() for name, value in keys.items()}
    return {
        'operation': request['operation'],
        **{name: _text(request.get(name)) for name in
           ('room', 'entry', 'admin', 'name', 'relay', 'link', 'token', 'member', 'other', 'agreement', 'box')},
        **{name: _data(request.get(name)) for name in
           ('key', 'member_key', 'payload', 'secret', 'welcome', 'agreement_key', 'plaintext')},
        'epoch': _uint32(request.get('epoch')), 'expires': _uint32(request.get('expires')),
        'keys': keys,
        'entries': _list(request.get('entries'), lambda item: _object(item, ('id', 'member'), ('body',))),
        'boxes': _list(request.get('boxes'),
                       lambda item: _object(item, ('entry', 'writer', 'other', 'agreement', 'box'))),
        'members': _list(request.get('members'), lambda item: _object(item, ('member', 'agreement'))),
    }


def _fail():
    raise _malformed()


def _need(value):
    if value is None:
        raise _malformed()
    return value


def _id(text) -> bytes:
    data = _bytes_hex(_need(text))
    if data is None:
        raise _malformed()
    return data


def _room_key(key) -> bytes:
    key = _need(key)
    if len(key) != LONG:
        raise _malformed()
    return key


def _signer(key) -> Ed25519PrivateKey:
    try:
        return Ed25519PrivateKey.from_private_bytes(_need(key))
    except ValueError:
        raise _malformed() from None


def _agreement(key) -> X25519PrivateKey:
    try:
        return X25519PrivateKey.from_private_bytes(_need(key))
    except ValueError:
        raise _malformed() from None


def _url_bytes(text) -> bytes:
    data = _bytes_b64url(_need(text))
    if data is None:
        raise _malformed()
    return data


def _batch(call) -> dict:
    """A failure of one element does not stop the batch."""
    try:
        return call()
    except Failure as failure:
        return {'error': failure.code}
    except Exception:
        return {'error': 'malformed'}


def _open_one(entry: dict, room: bytes, keys: dict) -> dict:
    seen: list = []

    def call():
        epoch, payload = open_entry(entry['body'], room, _id(entry['id']), _id(entry['member']), keys, seen)
        return {'epoch': epoch, 'payload': _b64(payload)}

    try:
        return call()
    except Failure as failure:
        result = {'error': failure.code}
        if failure.code == 'unknown_epoch' and seen:
            result['epoch'] = seen[-1]
        return result
    except Exception:
        return {'error': 'malformed'}


def _operation(request: dict, links_host: str) -> dict:
    operation = request['operation']
    if operation == 'member':
        member, agreement = Ed25519PrivateKey.generate(), X25519PrivateKey.generate()
        raw = serialization.Encoding.Raw
        return {
            'member': _hex(member.public_key().public_bytes(raw, serialization.PublicFormat.Raw)),
            'member_key': _b64(member.private_bytes(raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())),
            'agreement': _b64url(agreement.public_key().public_bytes(raw, serialization.PublicFormat.Raw)),
            'agreement_key': _b64(agreement.private_bytes(raw, serialization.PrivateFormat.Raw,
                                                           serialization.NoEncryption())),
            'token': _hex(os.urandom(32)),
        }
    if operation == 'proof':
        token = _need(request['token'])
        signature = proof(_id(request['room']), token, _signer(request['member_key']))
        return {'proof': _b64(signature), 'hash': hash_token(token)}
    if operation == 'seal':
        body = seal_entry(_need(request['payload']), _id(request['room']), _id(request['entry']),
                          _need(request['epoch']), _room_key(request['key']), _signer(request['member_key']))
        return {'body': _b64(body)}
    if operation == 'open':
        room = _id(request['room'])
        keys = {}
        for epoch, key in _need(request['keys']).items():
            if not re.fullmatch(r'\+?[0-9]+', epoch) or int(epoch) > UINT32:
                raise _malformed()
            keys[int(epoch)] = _room_key(key)
        return {'entries': [_open_one(entry, room, keys) for entry in _need(request['entries'])]}
    if operation == 'seal_direct':
        room, member = _id(request['room']), _id(request['member'])
        key = pair_key(_agreement(request['agreement_key']), _url_bytes(request['agreement']), room, member,
                       _id(request['other']), DIRECT_LABEL)
        box = seal_direct(_need(request['plaintext']), key, room, _id(request['entry']), member)
        return {'box': _b64url(box)}
    if operation == 'open_direct':
        room, member = _id(request['room']), _id(request['member'])
        own = _agreement(request['agreement_key'])

        def one(box):
            def call():
                key = pair_key(own, _url_bytes(box['agreement']), room, member, _id(box['other']), DIRECT_LABEL)
                plaintext = open_direct(_url_bytes(box['box']), key, room, _id(box['entry']), _id(box['writer']))
                return {'plaintext': _b64(plaintext)}
            return _batch(call)
        return {'boxes': [one(box) for box in _need(request['boxes'])]}
    if operation == 'seal_key':
        room, entry, member = _id(request['room']), _id(request['entry']), _id(request['member'])
        own, new_key, epoch = _agreement(request['agreement_key']), _room_key(request['key']), _need(request['epoch'])

        def one(recipient):
            def call():
                key = pair_key(own, _url_bytes(recipient['agreement']), room, member, _id(recipient['member']),
                               KEY_LABEL)
                return {'box': _b64url(seal_key(new_key, key, room, entry, member, epoch))}
            return _batch(call)
        return {'boxes': [one(recipient) for recipient in _need(request['members'])]}
    if operation == 'open_key':
        room, admin = _id(request['room']), _id(request['admin'])
        key = pair_key(_agreement(request['agreement_key']), _url_bytes(request['agreement']), room,
                       _id(request['member']), admin, KEY_LABEL)
        opened = open_key(_url_bytes(request['box']), key, room, _id(request['entry']), admin, _need(request['epoch']))
        return {'key': _b64(opened)}
    if operation == 'ticket':
        value = ticket(_need(request['secret']))
        return {'ticket': value, 'hash': hash_token(value)}
    if operation == 'seal_welcome':
        sealed = seal_welcome(_need(request['epoch']), _room_key(request['key']), _id(request['admin']),
                              _need(request['name']), _id(request['room']), _need(request['secret']))
        return {'welcome': _b64(sealed)}
    if operation == 'open_welcome':
        welcome = open_welcome(_need(request['welcome']), _id(request['room']), _need(request['secret']))
        return {'epoch': welcome['epoch'], 'key': _b64(welcome['key']), 'admin': _hex(welcome['admin']),
                'name': welcome['name']}
    if operation == 'link':
        return {'link': make_link(_id(request['room']), _need(request['secret']), _need(request['expires']),
                                  _need(request['relay']), _need(request['name']))}
    if operation == 'invite':
        invite = read_invite(_need(request['link']), links_host)
        return {'room': _hex(invite['room']), 'secret': _b64(invite['secret']), 'expires': invite['expires'],
                'relay': invite['relay'], 'name': invite['name']}
    raise _malformed()


def run(request: dict, links_host: str) -> dict:
    """One call of the helper: a JSON object in, a JSON object out. It never raises. `links_host` is the host of the
    web form of an invite link (`links.host` of the company file)."""
    try:
        return _operation(_decode(request), links_host)
    except Failure as failure:
        return {'error': failure.code}
    except Exception:
        return {'error': 'malformed'}
