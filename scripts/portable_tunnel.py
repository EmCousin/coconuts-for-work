"""The Unix relay host for the Noise tunnel in docs/relay-transport.md."""
from __future__ import annotations

import argparse
import asyncio
import base64
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import IntEnum
import fcntl
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import re
import secrets
import signal
import stat
import struct
import tempfile
import time
from urllib.parse import urlsplit

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
from noise.connection import Keypair, NoiseConnection
from noise.exceptions import NoiseHandshakeError, NoiseInvalidMessage, NoiseMaxNonceError, NoiseValueError
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from host import private_directory
from pairing import hkdf


HEX = re.compile(r'[0-9a-f]{64}')
HEADER = re.compile(r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+")
PATH = re.compile(r'/[\x21-\x7e]*')
BACKEND = re.compile(r'127\.0\.0\.1:([1-9]\d{0,4})')
FRAME = struct.Struct('!BIB')
U32 = struct.Struct('!I')
PAYLOAD = 60 * 1024
WINDOW = 1024 * 1024
ACK = 256 * 1024
BODY_LIMIT = 7 * 1024 * 1024
BUFFER_LIMIT = 32 * 1024 * 1024
REKEY_MESSAGES = 1 << 16
REKEY_SECONDS = 30 * 60
DROPPED = {'host', 'connection', 'content-length', 'transfer-encoding', 'keep-alive', 'upgrade',
           'proxy-authorization', 'proxy-authenticate', 'proxy-connection', 'te', 'trailer', 'expect',
           'x-coconut-peer'}


class Kind(IntEnum):
    REQUEST = 1
    BODY = 2
    END = 3
    RESPONSE = 4
    CANCEL = 5
    PING = 6
    PONG = 7
    REKEY = 8
    WINDOW = 9
    ERROR = 10


class ProtocolError(ValueError):
    pass


def json_bytes(value):
    return json.dumps(value, separators=(',', ':')).encode()


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def atomic(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        pending = Path(file.name)
        try:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)


def private_bytes(path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as file:
        mode = os.fstat(file.fileno()).st_mode
        if not stat.S_ISREG(mode) or mode & 0o077:
            raise PermissionError('Tunnel credentials must be private.')
        return file.read()


def read_json(path, default=None):
    try:
        return json.loads(private_bytes(path))
    except FileNotFoundError:
        return default


def relay_origin(relay):
    try:
        url = urlsplit(relay)
        port = url.port
    except ValueError:
        raise ValueError('Invalid relay origin.') from None
    if (url.hostname and not (url.path or url.query or url.fragment or url.username is not None)
            and relay == f'{url.scheme}://{url.netloc}'
            and re.fullmatch(r'[A-Za-z0-9.-]+(?::[1-9][0-9]{0,4})?', url.netloc)
            and (url.scheme == 'https' or (url.scheme == 'http' and url.hostname == '127.0.0.1' and port))):
        return url
    raise ValueError('Use an HTTPS relay origin. Plain HTTP is for a loopback test relay only.')


def identity(root):
    path = root / 'identity.key'
    try:
        return private_bytes(path)
    except FileNotFoundError:
        key = X25519PrivateKey.generate().private_bytes_raw()
        atomic(path, key)
        return key


def setup(root, relay):
    url = relay_origin(relay)
    key = X25519PrivateKey.from_private_bytes(identity(root))
    public = base64.urlsafe_b64encode(key.public_key().public_bytes_raw()).decode().rstrip('=')
    route = read_json(root / 'route.json')
    if route:
        if route['relay'] != relay or route['mac_key'] != public:
            raise ValueError('The saved route belongs to another relay or host key.')
        return route
    factory = http.client.HTTPSConnection if url.scheme == 'https' else http.client.HTTPConnection
    for _ in range(3):
        name = secrets.token_hex(32)
        with_connection = factory(url.hostname, url.port, timeout=15)
        try:
            with_connection.request('POST', '/v1/tunnels', json_bytes({'route': name}),
                                    {'Content-Type': 'application/json'})
            response = with_connection.getresponse()
            if response.status == 409:
                continue
            if response.status != 200:
                raise ValueError(f'The relay refused registration (HTTP {response.status}).')
            token = json.loads(response.read(4096))['host_token']
        finally:
            with_connection.close()
        if not isinstance(token, str) or not HEX.fullmatch(token):
            raise ValueError('The relay returned an invalid host token.')
        route = dict(relay=relay, route=name, host_token=token, mac_key=public)
        atomic(root / 'route.json', json_bytes(route))
        return route
    raise ValueError('The relay refused each new route.')


class RelaySocket(connect):
    def process_redirect(self, exc):
        # The Authorization header belongs to this relay only.
        return exc


@dataclass
class Stream:
    method: str
    path: str
    headers: dict
    body: bytearray = field(default_factory=bytearray)
    window: int = WINDOW
    ack: int = 0
    ready: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task | None = None
    refused: bool = False


@dataclass
class Channel:
    token_hash: str
    psk: bytes | None
    paired: bool
    streams: dict[int, Stream] = field(default_factory=dict)
    noise: NoiseConnection | None = None
    peer: str = ''
    sent: int = 0
    rekey_at: float = field(default_factory=time.monotonic)


class Host:
    def __init__(self, root, route, key, port):
        self.root, self.route, self.key, self.port = root, route, key, port
        self.peers = read_json(root / 'peers.json', [])
        self.channels = {}
        self.tickets = set()
        self.removed = set()
        self.send_lock = asyncio.Lock()
        self.reconnects = -1
        self.connected_since = None
        self.last_error = None

    def status(self, state):
        atomic(self.root / 'status.json', json_bytes(dict(
            state=state, relay=self.route['relay'], route=self.route['route'], pid=os.getpid(),
            channels=len(self.channels), reconnects=max(0, self.reconnects), updated=timestamp(),
            connected_since=self.connected_since, last_error=self.last_error)))

    async def control(self, **value):
        await self.socket.send(U32.pack(0) + json_bytes(value))

    async def refresh(self):
        revoked = {digest for digest in read_json(self.root / 'revoked.json', [])
                   if isinstance(digest, str) and HEX.fullmatch(digest)}
        for digest in revoked - self.removed:
            await self.control(type='remove_client', hash=digest)
        self.removed = revoked
        tickets = {}
        now = time.time()
        for path in (self.root / 'tickets').glob('*.json'):
            if not HEX.fullmatch(path.stem):
                continue
            try:
                value = read_json(path)
                if value and HEX.fullmatch(value['psk']) and value['expires'] >= now + 1:
                    tickets[path.stem] = value
                elif value and value['expires'] <= now:
                    path.unlink(missing_ok=True)
            except (KeyError, OSError, TypeError, ValueError):
                continue
        self.tickets.intersection_update(tickets)
        for digest, value in sorted(tickets.items(), key=lambda pair: pair[1]['expires']):
            if digest not in self.tickets and len(self.tickets) < 8 and (self.root / 'tickets' / f'{digest}.json').exists():
                self.tickets.add(digest)
                await self.control(type='add_ticket', hash=digest, ttl=min(600, int(value['expires'] - now)))

    async def maintenance(self):
        heartbeat = time.monotonic()
        ping_at = heartbeat
        while True:
            await asyncio.sleep(1)
            await self.refresh()
            now = time.monotonic()
            if now - self.last_received >= 45:
                raise TimeoutError('The relay did not answer.')
            if now - max(self.last_received, ping_at) >= 20:
                await self.socket.send('ping')
                ping_at = now
            if now - heartbeat >= 60:
                self.status('connected')
                heartbeat = now

    async def close_channel(self, ident, notify=False):
        channel = self.channels.pop(ident, None)
        if channel:
            for stream in channel.streams.values():
                if stream.task:
                    stream.task.cancel()
            if self.connected_since:
                self.status('connected')
        if notify:
            await self.control(type='close_channel', id=ident)

    async def event(self, payload):
        value = json.loads(payload)
        ident = value.get('id')
        if type(ident) is not int or not 0 < ident <= 0xffffffff:
            return
        if value.get('type') == 'closed':
            await self.close_channel(ident)
        if value.get('type') != 'open':
            return
        digest = value.get('hash')
        auth = value.get('auth')
        if not isinstance(digest, str) or not HEX.fullmatch(digest) or auth not in ('ticket', 'token'):
            return
        psk = None
        if auth == 'ticket':
            path = self.root / 'tickets' / f'{digest}.json'
            self.tickets.discard(digest)
            try:
                ticket = read_json(path)
                path.unlink(missing_ok=True)
                if ticket and ticket['expires'] > time.time() and HEX.fullmatch(ticket['psk']):
                    psk = bytes.fromhex(ticket['psk'])
            except (OSError, KeyError, TypeError, ValueError):
                pass
            if psk is None:
                await self.close_channel(ident, notify=True)
                return
        if len(self.channels) >= 8 or ident in self.channels:
            await self.close_channel(ident, notify=True)
            return
        self.channels[ident] = Channel(digest, psk, auth == 'token')
        self.status('connected')

    async def handshake(self, ident, channel, ciphertext):
        pattern = b'IKpsk2' if channel.psk else b'IK'
        noise = NoiseConnection.from_name(b'Noise_' + pattern + b'_25519_ChaChaPoly_SHA256')
        noise.set_as_responder()
        noise.set_keypair_from_private_bytes(Keypair.STATIC, self.key)
        if channel.psk:
            noise.set_psks(psk=channel.psk)
        noise.start_handshake()
        if noise.read_message(ciphertext):
            raise ProtocolError('Handshake application data is not supported.')
        # noiseprotocol has no public getter for the authenticated remote static key.
        peer = noise.noise_protocol.handshake_state.rs.public_bytes.hex()
        if channel.paired and not any(p['key'] == peer and p['token_hash'] == channel.token_hash
                                      for p in self.peers if p['token_hash'] not in self.removed):
            raise ProtocolError('Peer does not belong to the relay token.')
        channel.peer, channel.noise = peer, noise
        await self.socket.send(U32.pack(ident) + noise.write_message())

    async def send(self, ident, channel, kind, stream, payload=b''):
        if len(payload) > PAYLOAD:
            raise ProtocolError('Frame payload is too large.')
        async with self.send_lock:
            if self.channels.get(ident) is not channel:
                return
            noise = channel.noise
            now = time.monotonic()
            if channel.sent >= REKEY_MESSAGES or now - channel.rekey_at >= REKEY_SECONDS:
                await self.socket.send(U32.pack(ident) + noise.encrypt(FRAME.pack(Kind.REKEY, 0, 0)))
                noise.rekey_outbound_cipher()
                channel.sent, channel.rekey_at = 0, now
            await self.socket.send(U32.pack(ident) + noise.encrypt(FRAME.pack(kind, stream, 0) + payload))
            channel.sent += 1

    async def receive(self, ident, channel, ciphertext):
        data = channel.noise.decrypt(ciphertext)
        if not FRAME.size <= len(data) <= FRAME.size + PAYLOAD:
            raise ProtocolError('Invalid frame size.')
        kind, number, flags = FRAME.unpack_from(data)
        payload = data[FRAME.size:]
        if flags:
            raise ProtocolError('Unsupported frame flags.')
        if kind == Kind.REKEY and not number and not payload:
            channel.noise.rekey_inbound_cipher()
        elif kind == Kind.PING and not payload:
            await self.send(ident, channel, Kind.PONG, number)
        elif kind in (Kind.PONG, Kind.ERROR):
            return
        elif kind == Kind.REQUEST:
            if number % 2 != 1 or number in channel.streams or len(channel.streams) >= 64:
                raise ProtocolError('Invalid stream number.')
            channel.streams[number] = self.request_head(payload)
        elif kind == Kind.CANCEL and not payload:
            stream = channel.streams.pop(number, None)
            if stream and stream.task:
                stream.task.cancel()
        elif kind == Kind.WINDOW and len(payload) == U32.size:
            stream = channel.streams.get(number)
            if stream is not None:
                stream.window += U32.unpack(payload)[0]
                if stream.window > WINDOW:
                    raise ProtocolError('Invalid stream window.')
                stream.ready.set()
        elif kind in (Kind.BODY, Kind.END):
            stream = channel.streams.get(number)
            if stream is None or stream.task is not None:
                raise ProtocolError('Request body has no open stream.')
            if kind == Kind.BODY:
                await self.receive_body(ident, channel, number, stream, payload)
            elif payload:
                raise ProtocolError('END carries a body.')
            elif stream.refused:
                channel.streams.pop(number)
            else:
                stream.task = asyncio.create_task(self.forward(ident, channel, number, stream))
        else:
            raise ProtocolError('Invalid request frame.')

    @staticmethod
    def request_head(payload):
        value = json.loads(payload)
        method, path, headers = value['method'], value['path'], value.get('headers', {})
        if (method not in ('GET', 'POST', 'PUT', 'PATCH', 'DELETE') or not PATH.fullmatch(path)
                or path.startswith('//') or not isinstance(headers, dict)
                or not all(HEADER.fullmatch(name) and re.fullmatch(r'[\x20-\x7e]*', value)
                           for name, value in headers.items())):
            raise ProtocolError('Invalid backend request.')
        kept = {name.lower(): value for name, value in headers.items() if name.lower() not in DROPPED}
        return Stream(method, path, kept)

    async def receive_body(self, ident, channel, number, stream, payload):
        if stream.refused:
            return
        buffered = sum(len(s.body) for c in self.channels.values() for s in c.streams.values())
        if len(stream.body) + len(payload) > BODY_LIMIT or buffered + len(payload) > BUFFER_LIMIT:
            stream.body.clear()
            stream.refused = True
            await self.error(ident, channel, number, 'too_large')
            return
        stream.body.extend(payload)
        stream.ack += len(payload)
        if stream.ack >= ACK:
            await self.send(ident, channel, Kind.WINDOW, number, U32.pack(stream.ack))
            stream.ack = 0

    async def error(self, ident, channel, number, code):
        await self.send(ident, channel, Kind.ERROR, number, json_bytes({'code': code}))

    async def add_client(self, channel):
        token = hkdf(channel.noise.get_handshake_hash(), 'coconut relay client').hex()
        digest = hashlib.sha256(token.encode()).hexdigest()
        replace = [p for p in self.peers if p['key'] == channel.peer]
        kept = sorted((p for p in self.peers if p not in replace), key=lambda p: p['created'])
        removed = replace + kept[:-31]
        kept = kept[-31:] + [dict(key=channel.peer, token_hash=digest, created=timestamp())]
        atomic(self.root / 'peers.json', json_bytes(kept))
        self.peers = kept
        for old in removed:
            await self.control(type='remove_client', hash=old['token_hash'])
        await self.control(type='add_client', hash=digest)
        channel.paired = True

    async def forward(self, ident, channel, number, stream):
        writer = None
        try:
            pairing = stream.method == 'POST' and stream.path == '/v1/pair'
            health = stream.method == 'GET' and stream.path == '/health'
            if not channel.paired and not (pairing or health):
                await self.send(ident, channel, Kind.RESPONSE, number,
                                json_bytes({'status': 401, 'headers': {'content-type': 'application/json'}}))
                await self.send(ident, channel, Kind.BODY, number, b'{"error":"Pair this device first."}')
                await self.send(ident, channel, Kind.END, number)
                return
            async with asyncio.timeout(90):
                reader, writer = await asyncio.open_connection('127.0.0.1', self.port)
                await self.respond(ident, channel, number, stream, reader, writer, pairing)
        except (OSError, TimeoutError, ValueError, asyncio.IncompleteReadError, http.client.HTTPException):
            await self.error(ident, channel, number, 'backend_down')
        except WebSocketException:
            pass
        finally:
            if writer is not None:
                writer.close()
            if channel.streams.get(number) is stream:
                channel.streams.pop(number)

    async def respond(self, ident, channel, number, stream, reader, writer, pairing):
        fields = dict(stream.headers, host='127.0.0.1', connection='close',
                      **{'x-coconut-peer': channel.peer, 'content-length': str(len(stream.body))})
        head = [f'{stream.method} {stream.path} HTTP/1.1', *(f'{k}: {v}' for k, v in fields.items()), '', '']
        writer.write('\r\n'.join(head).encode('ascii'))
        writer.write(stream.body)
        await writer.drain()
        stream.body.clear()
        response = await reader.readuntil(b'\r\n\r\n')
        status_line, lines = response.split(b'\r\n', 1)
        status = int(status_line.split(b' ', 2)[1])
        headers = http.client.parse_headers(io.BytesIO(lines))
        # The loopback API supplies Content-Length on every response.
        remaining = int(headers['Content-Length'] or '-1')
        if not 200 <= status < 600 or remaining < 0 or headers.get('Transfer-Encoding'):
            raise ProtocolError('Invalid response from the local service.')
        if pairing and not channel.paired and status == 200:
            await self.add_client(channel)
        kept = {name.lower(): value for name, value in headers.items()
                if name.lower() not in DROPPED or name.lower() == 'content-length'}
        await self.send(ident, channel, Kind.RESPONSE, number, json_bytes({'status': status, 'headers': kept}))
        while remaining:
            if stream.window == 0:
                stream.ready.clear()
                await stream.ready.wait()
            chunk = await reader.readexactly(min(remaining, stream.window, PAYLOAD))
            remaining -= len(chunk)
            stream.window -= len(chunk)
            await self.send(ident, channel, Kind.BODY, number, chunk)
        await self.send(ident, channel, Kind.END, number)

    async def read(self):
        async for message in self.socket:
            self.last_received = time.monotonic()
            if not isinstance(message, bytes) or not 4 <= len(message) <= 65539:
                continue
            ident = U32.unpack_from(message)[0]
            payload = message[4:]
            if ident == 0:
                try:
                    await self.event(payload)
                except (KeyError, TypeError, ValueError, AttributeError):
                    continue
                continue
            channel = self.channels.get(ident)
            if not channel:
                await self.close_channel(ident, notify=True)
                continue
            try:
                if channel.noise:
                    await self.receive(ident, channel, payload)
                else:
                    await self.handshake(ident, channel, payload)
            except (NoiseHandshakeError, NoiseInvalidMessage, NoiseMaxNonceError, NoiseValueError,
                    InvalidTag, ValueError, KeyError, TypeError, AttributeError):
                await self.close_channel(ident, notify=True)

    async def run(self):
        url = relay_origin(self.route['relay'])
        scheme = 'wss' if url.scheme == 'https' else 'ws'
        address = f'{scheme}://{url.netloc}/v1/tunnels/{self.route["route"]}/host'
        delay = 1
        try:
            while True:
                self.status('connecting')
                started = time.monotonic()
                try:
                    async with RelaySocket(address, additional_headers={'Authorization': 'Bearer ' + self.route['host_token']},
                                           proxy=None, compression=None, ping_interval=None,
                                           close_timeout=2, max_size=65539) as socket:
                        self.socket = socket
                        self.reconnects += 1
                        self.tickets.clear()
                        self.removed.clear()
                        await self.refresh()
                        self.connected_since = timestamp()
                        self.last_error = None
                        self.last_received = time.monotonic()
                        self.status('connected')
                        tasks = [asyncio.create_task(self.read()), asyncio.create_task(self.maintenance())]
                        try:
                            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                            for task in done:
                                task.result()
                        finally:
                            for task in tasks:
                                task.cancel()
                            await asyncio.gather(*tasks, return_exceptions=True)
                except (OSError, WebSocketException) as error:
                    self.last_error = type(error).__name__
                finally:
                    self.connected_since = None
                    requests = [s.task for c in self.channels.values() for s in c.streams.values() if s.task]
                    for ident in list(self.channels):
                        await self.close_channel(ident)
                    await asyncio.gather(*requests, return_exceptions=True)
                self.status('offline')
                if time.monotonic() - started >= 60:
                    delay = 1
                    continue
                await asyncio.sleep(delay)
                delay = min(60, delay * 2)
        finally:
            self.status('stopped')


async def run(host):
    task = asyncio.create_task(host.run())
    loop = asyncio.get_running_loop()
    loop.add_signal_handler(signal.SIGTERM, task.cancel)
    try:
        await task
    except asyncio.CancelledError:
        pass


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('setup', 'run'))
    parser.add_argument('--data-dir', required=True, type=Path)
    parser.add_argument('--relay')
    parser.add_argument('--backend', default='127.0.0.1:8961')
    args = parser.parse_args()
    root = args.data_dir.resolve() / 'tunnel'
    try:
        for directory in (root, root / 'tickets'):
            if directory.is_symlink():
                raise ValueError('A tunnel directory cannot be a symbolic link.')
            private_directory(directory)
        if args.command == 'setup':
            if not args.relay:
                parser.error('setup requires --relay')
            with os.fdopen(os.open(root / 'setup.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600), 'wb') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                route = setup(root, args.relay)
            print(json.dumps({key: route[key] for key in ('relay', 'route', 'mac_key')}))
        else:
            backend = BACKEND.fullmatch(args.backend)
            if not backend or int(backend[1]) > 65535:
                parser.error('--backend must be 127.0.0.1:<port>')
            route = read_json(root / 'route.json')
            if not route or not HEX.fullmatch(route['route']) or not HEX.fullmatch(route['host_token']):
                raise ValueError('Run tunnel.py route to register this host.')
            key = private_bytes(root / 'identity.key')
            with os.fdopen(os.open(root / 'sidecar.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600), 'wb') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                asyncio.run(run(Host(root, route, key, int(backend[1]))))
    except (KeyError, ValueError, OSError, http.client.HTTPException) as error:
        parser.exit(1, f'tunnel-sidecar: {error}\n')


if __name__ == '__main__':
    main()
