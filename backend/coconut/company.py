"""The company of this deployment, for the running service: the relay of a new company and of the notifications, and
the zone of the public pages.

The service names no company. It reads the company file (docs/company.md), from the first of these places, the same
ones as scripts/company.py:

  1. the file that COCONUTS_COMPANY names
  2. company.json in the folder of the source: the install folder of a Mac (the source package carries the file of
     its deployment, scripts/mac_app.py), or the root of a checkout
  3. ~/.config/coconuts/company.json
  4. company.example.json, the example company: its hosts end in `.example`, so they reach no service

An install from before the company file has no such file until its first update, and its tunnel has a route on the
relay of its deployment. So when the company is the example, `relay_url` gives the relay of that saved route
(`<data>/tunnel/route.json`) before the relay of the example. The relay of each company that this Mac made or joined
is in its database and never comes from here.
"""
from __future__ import annotations

from functools import lru_cache
import json
import os
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
ENVIRONMENT = 'COCONUTS_COMPANY'
EXAMPLE_NAME = 'company.example.json'
# What the service reads of company.example.json, for a folder that lost the file (scripts/tests/test_company.py
# keeps the two the same).
EXAMPLE = {'relay': {'url': 'https://coconuts-relay.acme.example', 'public_pages_domain': 'pages.acme.example'}}
# An HTTPS host, or the relay of a test or a preview on this Mac (team_relay.relay_origin takes the same two).
URL = re.compile(r'https://[a-z0-9.-]+|http://127\.0\.0\.1:[0-9]{1,5}')
DOMAIN = re.compile(r'[a-z0-9-]+(\.[a-z0-9-]+)+')


def source(environ=None, root: Path = ROOT) -> Path | None:
    """The file that holds the company, or None when not even the example is there."""
    environ = os.environ if environ is None else environ
    named = environ.get(ENVIRONMENT)
    if named:
        return Path(named).expanduser()
    home = Path(environ.get('HOME') or Path.home())
    for path in (root / 'company.json', home / '.config/coconuts/company.json', root / EXAMPLE_NAME):
        if path.is_file():
            return path
    return None


def read(path: Path | None) -> tuple[dict, str | None]:
    """What the service reads of the file, and what is wrong with the file, if anything. A file that is wrong gives
    the example company: the service starts, and its hosts reach nothing."""
    if path is None:
        return EXAMPLE, None
    try:
        relay = json.loads(path.read_text(encoding='utf-8'))['relay']
        url, domain = relay['url'], relay['public_pages_domain']
        if not (isinstance(url, str) and URL.fullmatch(url) and isinstance(domain, str) and DOMAIN.fullmatch(domain)):
            raise ValueError('relay.url or relay.public_pages_domain is not an address')
    except (OSError, ValueError, KeyError, TypeError) as error:
        return EXAMPLE, f'{path} is not a company file ({error})'
    return {'relay': {'url': url, 'public_pages_domain': domain}}, None


@lru_cache(maxsize=None)
def _loaded() -> tuple[dict, Path | None, str | None]:
    path = source()
    company, problem = read(path)
    return company, path, problem


def made_up(company: dict | None = None) -> bool:
    """Whether the company is the example: its relay is a host of `.example` (scripts/company.py made_up)."""
    company = _loaded()[0] if company is None else company
    return company['relay']['url'].endswith('.example')


def saved_relay(data_dir) -> str | None:
    """The relay of the route that the tunnel of this Mac registered (scripts/tunnel.py)."""
    try:
        relay = json.loads((Path(data_dir) / 'tunnel/route.json').read_text(encoding='utf-8'))['relay']
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return relay if isinstance(relay, str) and URL.fullmatch(relay) else None


def relay_url(data_dir=None) -> str:
    """The relay of this deployment: where a new company is made, and where the notifications go."""
    company = _loaded()[0]
    if made_up(company) and data_dir is not None:
        return saved_relay(data_dir) or company['relay']['url']
    return company['relay']['url']


def pages_domain() -> str:
    """The zone of the public pages: `<company>.<domain>/<page key>`."""
    return _loaded()[0]['relay']['public_pages_domain']


def describe(data_dir=None) -> str:
    """One line for the log of the service at its start: which company, from which file, and its relay."""
    company, path, problem = _loaded()
    relay = relay_url(data_dir)
    if problem:
        start = f'{problem}, so this is the example company.'
    elif made_up(company):
        start = f'No company file: this is the example company of {EXAMPLE_NAME} (docs/company.md).'
    else:
        return f'The company file is {path}. The relay is {relay}.'
    if relay != company['relay']['url']:
        return f'{start} The relay is the one of the saved route of this Mac, {relay}.'
    return f'{start} The relay is {relay}, which reaches no service.'
