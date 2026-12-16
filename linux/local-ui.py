#!/usr/bin/env python3
"""Serve the live Exact web build to a single browser on loopback."""
import argparse
import http.client
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile
from urllib.parse import parse_qs, urlencode, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from coconut.service_base import ServiceError
from coconut.team_phones import phone_pairing

HOST, PORT = '127.0.0.1', 8970
AUTHORITY = f'{HOST}:{PORT}'
ORIGIN = f'http://{AUTHORITY}'
BODY_LIMIT = 8 * 1024 * 1024
RESPONSE_LIMIT = 32 * 1024 * 1024
REPO = re.compile(r'[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}')
PULL_QUERY = json.loads((ROOT / 'exact/github-pull-query.json').read_text())
INBOX = {'is:open assignee:@me archived:false', 'is:open is:pr review-requested:@me archived:false'}
TOP = 'is:open is:issue label:"top priority" archived:false'


def request(connection, method, path, headers, body=None):
    try:
        connection.request(method, path, body, headers)
        reply = connection.getresponse()
        data = reply.read(RESPONSE_LIMIT + 1)
        if len(data) > RESPONSE_LIMIT:
            raise ValueError('The response is too large.')
        kept = ('content-type', 'link', 'retry-after', 'x-ratelimit-remaining', 'x-ratelimit-reset')
        return reply.status, {name: reply.getheader(name) for name in kept if reply.getheader(name)}, data
    finally:
        connection.close()


def write_private(path, value):
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as file:
        temp = Path(file.name)
        try:
            json.dump(value, file)
            file.flush()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


class LocalUI(ThreadingHTTPServer):
    def __init__(self, args):
        super().__init__((HOST, PORT), Handler)
        self.dist = args.dist.resolve()
        self.tunnel_port = args.tunnel_port
        self.repo = args.repo
        self.repo_path = '/repos/' + self.repo
        self.ticket = secrets.token_urlsafe(32)
        self.session = secrets.token_urlsafe(32)
        self.github_token = subprocess.check_output(['gh', 'auth', 'token', '--hostname', 'github.com'],
                                                    text=True, timeout=15, stderr=subprocess.DEVNULL).strip()
        status, _, data = self.github('GET', self.repo_path)
        if status != 200 or json.loads(data).get('full_name', '').lower() != self.repo.lower():
            raise ValueError('GitHub could not read the selected repository. Check gh auth status and --repo.')
        self.device = self.register(args.data_dir.resolve(), args.member, args.company)
        if args.agent_folder:
            path = args.agent_folder.resolve() / 'github.json'
            kept = json.loads(path.read_text()) if path.exists() else {}
            write_private(path, dict(kept, repository=self.repo))

    def github(self, method, path, body=None):
        token = self.github_token
        if token is None:
            return 401, {'Content-Type': 'application/json'}, b'{"message":"Restart the launcher to connect GitHub."}'
        return request(http.client.HTTPSConnection('api.github.com', timeout=25), method, path,
                       {'Authorization': f'Bearer {token}', 'Accept': 'application/vnd.github+json',
                        'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'Coconuts local',
                        'Content-Type': 'application/json'}, body)

    def phone(self, method, path, headers, body=None):
        return request(http.client.HTTPConnection(HOST, self.tunnel_port, timeout=35),
                       method, path, headers, body)

    def register(self, data, member, company):
        path = data / 'local-browser.json'
        if path.exists():
            if path.is_symlink() or path.stat().st_mode & 0o077:
                raise ValueError('The local browser identity must be private to this account.')
            device = json.loads(path.read_text())
            if (device['member'], device['company']) != (member, company):
                raise ValueError('This data folder already has a browser member. Use its original --member and --company.')
            status, _, _ = self.phone('GET', '/v1/state', self.phone_headers(device))
            if status != 200:
                raise ValueError('The browser device is no longer paired. Check the service and its tunnel port.')
            return device
        self.phone('GET', '/health', {})
        code, _, _ = phone_pairing(data, member, company, local_browser=True)
        peer = secrets.token_hex(32)
        body = json.dumps({'code': code, 'device_name': 'Coconuts browser'})
        status, _, reply = self.phone('POST', '/v1/pair', {'X-Coconut-Peer': peer, 'Content-Type': 'application/json'},
                                     body)
        if status != 200:
            raise ValueError('The local service could not pair the browser device.')
        device = dict(json.loads(reply), peer=peer, member=member, company=company)
        write_private(path, device)
        return device

    @staticmethod
    def phone_headers(device):
        return {'Authorization': 'Bearer ' + device['token'], 'X-Coconut-Peer': device['peer']}

    def github_request(self, method, url, body):
        path = url.path.removeprefix('/local/github')
        if method == 'POST' and path == '/logout' and not url.query:
            self.github_token = None
            return 204, {}, b''
        if method == 'GET' and path == '/user' and not url.query:
            status, headers, data = self.github(method, path)
            if status == 200:
                data = json.dumps({'login': json.loads(data)['login'], 'repository': self.repo}).encode()
            return status, headers, data
        if method == 'GET' and path == '/search/issues':
            query = parse_qs(url.query)
            words = query.get('q', [''])[0]
            if words.startswith(TOP + ' '):
                words = TOP
            if words in INBOX or words == TOP:
                search = urlencode(dict(q=f'{words} repo:{self.repo}', sort='updated',
                                        per_page=1 if words == TOP else 50))
                return self.github('GET', f'{path}?{search}')
        if method == 'POST' and path == '/graphql':
            value = json.loads(body or b'{}')
            variables = value.get('variables', {})
            if (value.get('query') == PULL_QUERY and
                    f"{variables.get('owner')}/{variables.get('name')}".lower() == self.repo.lower() and
                    type(variables.get('number')) is int and variables['number'] > 0):
                return self.github('POST', path, json.dumps({'query': PULL_QUERY, 'variables': variables}))
        if path.lower().startswith(self.repo_path.lower() + '/'):
            resource = path[len(self.repo_path):]
            allowed = {
                'GET': r'/(?:issues/[1-9]\d*(?:/comments)?|pulls/[1-9]\d*)',
                'PATCH': r'/issues/[1-9]\d*',
                'POST': r'/(?:issues/[1-9]\d*/comments|pulls/[1-9]\d*/reviews)',
                'PUT': r'/pulls/[1-9]\d*/merge',
            }
            if re.fullmatch(allowed.get(method, r'(?!)'), resource):
                return self.github(method, self.repo_path + resource + ('?' + url.query if url.query else ''), body)
        raise ValueError('That GitHub request is outside the selected repository.')


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(args[2].dist), **kwargs)

    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'SAMEORIGIN')
        super().end_headers()

    def reply(self, status, headers, body):
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def error(self, status, message):
        self.reply(status, {'Content-Type': 'application/json'}, json.dumps({'message': message, 'error': message}).encode())

    def authorized(self):
        value = self.headers.get('X-Coconuts-Local', '')
        return value.isascii() and secrets.compare_digest(value, self.server.session)

    def route(self):
        if self.headers.get('Host') != AUTHORITY or self.headers.get('Origin') not in (None, ORIGIN):
            return self.error(403, 'Open Coconuts from its local address.')
        url = urlsplit(self.path)
        if self.command == 'GET' and url.path == '/open':
            ticket = parse_qs(url.query).get('ticket', [''])[0]
            if not ticket.isascii() or not secrets.compare_digest(ticket, self.server.ticket):
                return self.error(403, 'Use the local URL printed by the launcher.')
            nonce = secrets.token_urlsafe(24)
            page = (f'<!doctype html><title>Opening Coconuts</title><script nonce="{nonce}">'
                    f'localStorage.setItem("exact.secret.coconut-local-session", "{self.server.session}");'
                    'location.replace("/");</script>')
            return self.reply(200, {'Content-Type': 'text/html; charset=utf-8',
                                    'Content-Security-Policy': f"default-src 'none'; script-src 'nonce-{nonce}'"},
                              page.encode())
        if url.path.startswith('/local/'):
            if not self.authorized():
                return self.error(401, 'Use the local URL printed by the launcher.')
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 <= length <= BODY_LIMIT or self.headers.get('Transfer-Encoding'):
                    return self.error(413, 'The request body is too large.')
                body = self.rfile.read(length) if length else None
                if self.command == 'GET' and url.path == '/local/session':
                    data = json.dumps({'id': self.server.device['device_id']}).encode()
                    return self.reply(200, {'Content-Type': 'application/json'}, data)
                if url.path.startswith('/local/github/'):
                    return self.reply(*self.server.github_request(self.command, url, body))
                if url.path.startswith('/local/service/v1/') and url.path != '/local/service/v1/pair':
                    headers = self.server.phone_headers(self.server.device)
                    for name in ('Content-Type', 'Accept', 'Idempotency-Key'):
                        if self.headers.get(name):
                            headers[name] = self.headers[name]
                    return self.reply(*self.server.phone(self.command, self.path.removeprefix('/local/service'), headers, body))
            except (KeyError, TypeError, ValueError) as error:
                return self.error(400, str(error))
            except (OSError, http.client.HTTPException):
                return self.error(502, 'Could not reach GitHub or the local Coconuts service.')
            return self.error(404, 'No such local route.')
        if self.command not in ('GET', 'HEAD'):
            return self.error(405, 'This path only serves the web app.')
        path = Path(self.translate_path(self.path)).resolve()
        if not path.is_relative_to(self.server.dist):
            return self.error(404, 'No such file.')
        if not path.is_file() and not (path / 'index.html').is_file():
            if '.' in path.name:
                return self.error(404, 'No such file.')
            self.path = '/shell.html'
        if self.command == 'HEAD':
            return super().do_HEAD()
        return super().do_GET()

    do_GET = do_HEAD = do_POST = do_PATCH = do_PUT = do_DELETE = route


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', required=True, type=Path)
    parser.add_argument('--dist', required=True, type=Path)
    parser.add_argument('--repo', required=True)
    parser.add_argument('--member', required=True, help='Name of the browser member, or an existing phone member ID.')
    parser.add_argument('--company', help='Name or ID of the company if the service has more than one.')
    parser.add_argument('--agent-folder', type=Path, help='Also set github.json in this agent folder.')
    parser.add_argument('--tunnel-port', type=int, default=8961)
    args = parser.parse_args()
    if not REPO.fullmatch(args.repo) or args.repo.split('/')[-1] in ('.', '..'):
        parser.error('Give --repo as owner/name.')
    if not (args.dist / 'shell.html').is_file():
        parser.error('Build the local web app first. See docs/linux.md.')
    try:
        with LocalUI(args) as server:
            print(f'{ORIGIN}/open?ticket={server.ticket}', flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError, ServiceError, subprocess.SubprocessError) as error:
        parser.exit(1, f'Coconuts local browser: {error}\n')


if __name__ == '__main__':
    main()
