#!/usr/bin/env python3
"""The next build number of the iPhone app in App Store Connect, for exact-testflight.yml, and the API token that
scripts/appstore.py uses.

  testflight.py next-build --key AuthKey.p8 --key-id KEY --issuer ISSUER

The script uses only the standard library and the openssl command.
"""
from __future__ import annotations

from pathlib import Path
import argparse
import base64
import json
import subprocess
import sys
import time
import urllib.parse
import urllib.request

import company as companies

# The iPhone app of the company in App Store Connect (`app_store.app_id` of the company file, docs/company.md). The
# example company has no app, so a call for it finds nothing.
APP_ID = companies.values(companies.load()).get('app_store_id', '')
API = 'https://api.appstoreconnect.apple.com/v1'


def base64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode()


def der_to_raw(signature: bytes) -> bytes:
    """Change an ECDSA signature from DER (openssl) to r || s (JWT ES256)."""
    def integer(data: bytes, offset: int) -> tuple[bytes, int]:
        if data[offset] != 0x02:
            raise ValueError('The signature is not DER.')
        length = data[offset + 1]
        value = data[offset + 2:offset + 2 + length]
        return value.lstrip(b'\0').rjust(32, b'\0'), offset + 2 + length

    if signature[0] != 0x30:
        raise ValueError('The signature is not DER.')
    offset = 3 if signature[1] & 0x80 else 2
    r, offset = integer(signature, offset)
    s, _ = integer(signature, offset)
    if len(r) != 32 or len(s) != 32:
        raise ValueError('The signature is not a P-256 signature.')
    return r + s


def token(key: Path, key_id: str, issuer: str, now: int | None = None) -> str:
    """A JSON Web Token for the App Store Connect API. It expires after 19 minutes. Apple accepts at most 20, and refuses
    a token signed for exactly 20 when the clock of the runner is a second ahead of Apple's."""
    now = int(time.time()) if now is None else now
    header = base64url(json.dumps({'alg': 'ES256', 'kid': key_id, 'typ': 'JWT'}).encode())
    claims = base64url(json.dumps({'iss': issuer, 'iat': now, 'exp': now + 19 * 60, 'aud': 'appstoreconnect-v1'}).encode())
    message = f'{header}.{claims}'
    signature = subprocess.run(['openssl', 'dgst', '-sha256', '-sign', str(key)], input=message.encode(),
                               capture_output=True, check=True).stdout
    return f'{message}.{base64url(der_to_raw(signature))}'


def get(path: str, bearer: str) -> dict:
    request = urllib.request.Request(API + path, headers={'Authorization': 'Bearer ' + bearer})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


def build_numbers(bearer: str) -> list[int]:
    """The build numbers of every build of the app in App Store Connect, also of the expired builds."""
    query = urllib.parse.urlencode({'filter[app]': APP_ID, 'fields[builds]': 'version', 'limit': 200})
    path = '/builds?' + query
    numbers = []
    while path:
        document = get(path, bearer)
        numbers.extend(int(build['attributes']['version']) for build in document.get('data', [])
                       if str(build['attributes'].get('version', '')).isdigit())
        following = document.get('links', {}).get('next')
        path = following.removeprefix(API) if following else ''
    return numbers


def next_build(bearer: str) -> int:
    return max(build_numbers(bearer), default=0) + 1


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    command = commands.add_parser('next-build')
    command.add_argument('--key', type=Path, required=True)
    command.add_argument('--key-id', required=True)
    command.add_argument('--issuer', required=True)
    args = parser.parse_args()
    try:
        # The example company has no app in App Store Connect.
        companies.refuse_example(companies.load(publisher=True), 'App Store Connect')
    except companies.CompanyError as error:
        sys.exit(f'company: {error}')
    print(next_build(token(args.key, args.key_id, args.issuer)))


if __name__ == '__main__':
    sys.exit(main())
