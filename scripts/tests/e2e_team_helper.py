"""A stand-in for the helper of the company log (scripts/team-helper.swift), for the end to end tests only.

The real helper is Swift with CryptoKit, so it builds only on a Mac. This one answers the same operations with the
Python standard library and no cryptography: a "sealed" body is the payload in base64. It protects nothing, and the
tests give it only to a scratch service whose relay is a stand-in in the test process (scripts/tests/e2e_support.py).
On a Mac, COCONUT_E2E_TEAM_HELPER names the real helper and the tests use it in place of this file.

It covers what one Mac does alone: make a company, write and read its own entries. It has no boxes for a second
Mac, no invite link and no socket: its watch mode says `ready` and reports nothing, so the service reads on its timer.
"""
import base64
import hashlib
import json
import secrets
import sys


def text(value: bytes) -> str:
    return base64.b64encode(value).decode()


def answer(data: dict) -> dict:
    operation = data.get('operation')
    if operation == 'member':
        return {'member': secrets.token_hex(32), 'member_key': text(secrets.token_bytes(32)),
                'agreement': base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip('='),
                'agreement_key': text(secrets.token_bytes(32)), 'token': secrets.token_hex(32)}
    if operation == 'proof':
        return {'proof': text(hashlib.sha256((data['room'] + data['member_key']).encode()).digest()),
                'hash': hashlib.sha256(data['token'].encode()).hexdigest()}
    if operation == 'seal':
        return {'body': text(json.dumps({'epoch': data['epoch'], 'payload': data['payload']}).encode())}
    if operation == 'open':
        entries = []
        for entry in data['entries']:
            try:
                entries.append(json.loads(base64.b64decode(entry['body'])))
            except ValueError:
                entries.append({'error': 'seal'})
        return {'entries': entries}
    return {'error': 'malformed'}


def main() -> None:
    first = sys.stdin.readline()
    try:
        data = json.loads(first)
    except ValueError:
        data = None
    if isinstance(data, dict) and data.get('operation') == 'watch':
        print(json.dumps({'event': 'ready'}), flush=True)
        # The watch mode ends when its input closes.
        for _ in sys.stdin:
            pass
        return
    try:
        data = json.loads(first + sys.stdin.read())
        result = answer(data)
    except (ValueError, KeyError, TypeError):
        result = {'error': 'malformed'}
    print(json.dumps(result))


if __name__ == '__main__':
    main()
