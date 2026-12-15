#!/usr/bin/env python3
"""The company that builds and hosts one deployment of Coconuts: who signs the apps and where its services are.

No script, workflow or Worker names a company. Each reads it here, from one JSON file (company.schema.json):

  1. the file that COCONUTS_COMPANY names
  2. company.json at the root of the checkout (git ignores it)
  3. ~/.config/coconuts/company.json, for every checkout of one Mac
  4. company.example.json, the example company "Acme": what a fresh clone builds with

A release must not carry the example company, so each release path asks for `--release`, which fails on 4.

Some tools read a value only from a file of their own (exact/app.json, a wrangler.toml). The committed file holds the
values of the example company, and FILES lists which. `render` puts the values of the company in their place and keeps
every other byte.

    company.py check [--release]            validate the company and each file of FILES; say where the company is from
    company.py get <name> [--variant phone] print one value of values()
    company.py github-env                   the values that a workflow needs, as lines for $GITHUB_ENV
    company.py github-masks                 one `::add-mask::` line for each value, so a log of GitHub hides it
    company.py render <file>                write a wrangler.toml of FILES as wrangler.company.toml next to it
    company.py exact -- <command...>        run a command with the files of exact/ of the company, then put them back
"""
from __future__ import annotations

from pathlib import Path
import argparse
import json
import os
import re
import signal
import subprocess
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / 'company.example.json'
SCHEMA = ROOT / 'company.schema.json'
ENVIRONMENT = 'COCONUTS_COMPANY'
# A log of GitHub hides a value of the company from this length: a shorter one would hide common words of a log.
MASK_FROM = 6
BUNDLE_ID = re.compile(r'[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+')

# The files that hold the values of the example company, and the names of values() that each holds. A value is always
# a whole quoted string of the file.
FILES = {
    'exact/app.json': ('app_json_id', 'exact_public_key'),
    # The relay of the app, which is in its grants. Exact takes only a literal there.
    'exact/app.ts': ('relay_url', 'relay_socket'),
    'links/wrangler.toml': ('links_worker', 'cloudflare_account_id', 'links_route', 'links_zone', 'phone_id', 'mac_id',
                            'apple_team_id', 'relay_worker', 'links_host', 'download_url'),
    'relay/wrangler.toml': ('relay_worker', 'cloudflare_account_id', 'pages_route', 'pages_domain', 'phone_id',
                            'app_ids', 'apple_team_id'),
    'updates/wrangler.toml': ('updates_worker', 'cloudflare_account_id'),
    'site/wrangler.toml': ('site_worker', 'cloudflare_account_id'),
    # The script that the Worker of the updates serves at /install. scripts/mac_feed.py renders it for a release.
    'updates/install.sh': ('updates_url', 'mac_id', 'apple_team_id'),
    # The host of the web form of an invite link. The source package and Coconut.app carry the rendered file.
    'tunnel/TeamLog.swift': ('links_host',),
}
# The files of FILES that the source package of an install carries with the values of the company (scripts/mac_app.py).
PACKAGED = ('tunnel/TeamLog.swift',)
RENDERED_NAME = 'wrangler.company.toml'
# The Android Firebase client file of a company. The committed one is a stand-in of the example company, with no
# project behind it. A company keeps its own next to its company file, under the same name.
FIREBASE = 'exact/google-services.json'


class CompanyError(Exception):
    """A company file that is missing or wrong, or a file of FILES that no longer holds the example values."""


def problems(value, schema: dict, where: str = 'company') -> list[str]:
    """What is wrong with `value` under the part of JSON Schema that company.schema.json uses."""
    if schema.get('type') == 'object':
        if not isinstance(value, dict):
            return [f'{where} must be an object']
        found = [f'{where}.{key} is missing' for key in schema.get('required', ()) if key not in value]
        properties = schema.get('properties', {})
        for key, item in value.items():
            if key in properties:
                found += problems(item, properties[key], f'{where}.{key}')
            elif schema.get('additionalProperties') is False:
                found.append(f'{where}.{key} is not a known key')
        return found
    if schema.get('type') == 'string':
        if not isinstance(value, str):
            return [f'{where} must be a string']
        # JSON Schema ends a pattern at the end of the text. In Python, `$` also matches before a last line break.
        if 'pattern' in schema and (not re.search(schema['pattern'], value) or value.endswith('\n')):
            return [f'{where} does not match {schema["pattern"]}: {value!r}']
    return []


def missing_for_publisher(company: dict) -> list[str]:
    """The keys of `x-publisher` of the schema that the file does not have: what a build of the apps and a deploy of
    the services need beyond the two values of a server."""
    found = []
    for name in json.loads(SCHEMA.read_text(encoding='utf-8'))['x-publisher']:
        value = company
        for part in name.split('.'):
            value = value.get(part) if isinstance(value, dict) else None
        if value is None:
            found.append(name)
    return found


class Values(dict):
    """The values of a company. A file of a server only has no value of a publisher, and a consumer that asks for one
    gets one line that says so."""

    def __missing__(self, name):
        raise CompanyError(f'The company file has no value for {name}: it describes a server, and this needs the '
                           'keys of a publisher of the apps (docs/company.md, "Fork the app").')


def read(path: Path, publisher: bool = False) -> dict:
    """The company of one file, checked against the schema. `publisher` also asks for each key that a build of the
    apps or a deploy of the services needs."""
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except OSError as error:
        raise CompanyError(f'{path}: {error.strerror or error}') from None
    except ValueError as error:
        raise CompanyError(f'{path} is not JSON: {error}') from None
    found = problems(value, json.loads(SCHEMA.read_text(encoding='utf-8')))
    if found:
        raise CompanyError(f'{path} does not fit company.schema.json: ' + '; '.join(found))
    if publisher and missing_for_publisher(value):
        raise CompanyError(f'{path} describes a server only. A build of the apps and a deploy of the services also '
                           f'need: {", ".join(missing_for_publisher(value))} (docs/company.md, "Fork the app").')
    return value


def source(environ=None, root: Path = ROOT, home: Path | None = None) -> Path:
    """The file that holds the company: the first of the four places of the docstring."""
    environ = os.environ if environ is None else environ
    named = environ.get(ENVIRONMENT)
    if named:
        return Path(named).expanduser()
    home = Path(environ.get('HOME') or Path.home()) if home is None else home
    for path in (root / 'company.json', home / '.config/coconuts/company.json'):
        if path.is_file():
            return path
    return EXAMPLE


def is_example(path: Path) -> bool:
    return path.resolve() == EXAMPLE.resolve()


def made_up(company: dict) -> bool:
    """Whether this is the example company, wherever its file is: its relay is a host of `.example`, a name that no
    real host can have (RFC 2606). The installer, Coconut.app and the service use the same rule, so a build of the
    example company can never be taken for a deployment."""
    return (urlsplit(company['relay']['url']).hostname or '').endswith('.example')


def refuse_example(company: dict, what: str) -> None:
    """Stop a step that changes this Mac or a live service when the company is the example."""
    if made_up(company):
        raise CompanyError(f'{what} needs the company file of a deployment: this is the example company of '
                           'company.example.json. Set COCONUTS_COMPANY, or write company.json (docs/company.md).')


def installed() -> dict:
    """The company for a script of a running install (host.py, tunnel.py). It never fails: a file that cannot be read
    is named once, and the script goes on with the example company, which reaches no service of a deployment."""
    try:
        return load()
    except CompanyError as error:
        print(f'company: {error} Using the example company.', file=sys.stderr)
        return read(EXAMPLE)


def load(*, release: bool = False, publisher: bool = False, environ=None) -> dict:
    """The company of this checkout. `publisher` asks for the keys of a company that builds the apps, and `release`
    asks for them too and refuses the example company."""
    path = source(environ)
    if release and is_example(path):
        raise CompanyError(
            'No company is set: this would build the example company of company.example.json. Set COCONUTS_COMPANY to '
            'the file of this deployment, or write company.json (docs/company.md).')
    return read(path, publisher or release)


def values(company: dict, variant: str = 'exact') -> dict[str, str]:
    """Each value that a consumer reads, by its name. `variant` names the bundle id of exact/app.json. The file of a
    server has only the values of the relay: each other name then fails when a consumer asks for it (Values)."""
    if variant not in ('exact', 'phone'):
        raise CompanyError(f'No such variant: {variant} (exact or phone)')
    ids, relay, links = company.get('bundle_ids'), company['relay'], company.get('links')
    updates, mac, site = company.get('updates'), company.get('mac'), company.get('site')
    makers = {
        'publisher': lambda: company['publisher'],
        'apple_team_id': lambda: company['apple_team_id'],
        'developer_id': lambda: f'Developer ID Application: {company["publisher"]} ({company["apple_team_id"]})',
        'phone_id': lambda: ids['phone'],
        'exact_id': lambda: ids['exact'],
        'mac_id': lambda: ids['mac'],
        'app_json_id': lambda: ids[variant],
        # The ids that may register a route at the relay: the TestFlight build and a build with the id of app.json.
        'app_ids': lambda: f'{ids["phone"]},{ids["exact"]}',
        'cloudflare_account_id': lambda: company['cloudflare_account_id'],
        'relay_url': lambda: relay['url'],
        'relay_socket': lambda: 'wss:' + relay['url'][len('https:'):],
        'relay_worker': lambda: relay['worker'],
        'pages_domain': lambda: relay['public_pages_domain'],
        'pages_route': lambda: f'*.{relay["public_pages_domain"]}/*',
        'links_host': lambda: links['host'],
        'links_zone': lambda: links['zone'],
        'links_route': lambda: f'https://{links["host"]}/*',
        'links_worker': lambda: links['worker'],
        'updates_url': lambda: updates['url'],
        'updates_worker': lambda: updates['worker'],
        'download_url': lambda: f'{updates["url"]}/mac/download',
        'exact_public_key': lambda: company['exact_updates']['public_key'],
        # Coconut.app: the feed that Sparkle reads, the key of its archives, and the script of the one-line install.
        'feed_url': lambda: f'{updates["url"]}/mac/appcast.xml',
        'install_url': lambda: f'{updates["url"]}/install',
        'sparkle_public_key': lambda: mac['sparkle_public_key'],
        # The launchd labels of a Mac: the login items of Coconut.app, and the LaunchAgent of an install without it.
        'label_prefix': lambda: mac['label_prefix'],
        'service_label': lambda: f'{mac["label_prefix"]}.service',
        'relay_label': lambda: f'{mac["label_prefix"]}.relay',
        'tunnel_label': lambda: f'{mac["label_prefix"]}.tunnel',
        'app_store_id': lambda: company['app_store']['app_id'],
        'testflight_group': lambda: company['app_store']['public_testflight_group'],
        'review_url': lambda: f'https://{links["host"]}/review',
        'review_health_url': lambda: f'{relay["url"]}/v1/review/health',
        'site_url': lambda: site['url'],
        'site_worker': lambda: site['worker'],
        'support_email': lambda: site['support_email'],
        'iphone_url': lambda: site['iphone_url'],
    }
    found = Values()
    for name, make in makers.items():
        try:
            found[name] = make()
        except (KeyError, TypeError):
            # A key of a publisher that the file of a server does not have.
            pass
    return found


def _leaves(value) -> list[str]:
    if isinstance(value, dict):
        return [leaf for key, item in value.items() if key != '$schema' for leaf in _leaves(item)]
    return [value]


def render(name: str, text: str, company: dict, variant: str = 'exact', example: dict | None = None) -> str:
    """`text`, the committed content of the file `name` of FILES, with the values of `company` in place of the values
    of the example company. Every other byte stays. Fails when the file no longer holds an example value that FILES
    names, or when a value of the example company is left in what the tool reads."""
    example = read(EXAMPLE) if example is None else example
    old, new = values(example), values(company, variant)
    swaps = {}
    for field in FILES[name]:
        quoted = json.dumps(old[field])
        if quoted not in text:
            raise CompanyError(f'{name} does not hold the example value of {field} ({quoted}): another build has '
                               'changed the file, or an edit removed the value. Fix the file or FILES of scripts/company.py.')
        if swaps.setdefault(quoted, json.dumps(new[field])) != json.dumps(new[field]):
            raise CompanyError(f'{name}: {quoted} stands for two values of the company ({field}).')
    result = re.sub('|'.join(re.escape(quoted) for quoted in swaps), lambda match: swaps[match.group(0)], text)
    if new != old:
        # A comment may name the example company. What the tool reads may not, unless the company has that value too.
        read_by_tool = '\n'.join(line for line in result.splitlines() if not line.lstrip().startswith(('#', '//')))
        kept = set(_leaves(company)) | set(new.values())
        for leaf in sorted(set(_leaves(example)) | set(old.values())):
            if leaf not in kept and leaf in read_by_tool:
                raise CompanyError(f'{name} still holds {leaf!r} of the example company after the render. '
                                   'Add its name to FILES of scripts/company.py.')
    return result


# The values that a guide names in its text: the README, docs/ and the skills hold the ones of the example company.
TEXT_VALUES = ('updates_url', 'relay_url', 'site_url', 'iphone_url', 'links_host', 'pages_domain', 'support_email',
               'mac_id', 'exact_id', 'phone_id', 'service_label', 'relay_label', 'tunnel_label', 'apple_team_id')


def render_text(text: str, company: dict, example: dict | None = None) -> str:
    """A guide with the values of the company in place of the ones of the example company, the longest first. The
    source package of an install carries its guides like this, so the agent of a Mac reads the install command, the
    labels and the hosts of its own deployment."""
    old, new = values(read(EXAMPLE) if example is None else example), values(company)
    swaps = {old[name]: new[name] for name in TEXT_VALUES if name in new}
    pattern = '|'.join(re.escape(value) for value in sorted(swaps, key=len, reverse=True))
    return re.sub(pattern, lambda match: swaps[match.group(0)], text)


def render_file(name: str, company: dict, variant: str = 'exact') -> str:
    return render(name, (ROOT / name).read_text(encoding='utf-8'), company, variant)


def sources(paths: list, scratch: Path, company: dict) -> list:
    """The Swift sources of a helper for the company: a file of FILES is a rendered copy in `scratch`, and each other
    path stays. A file that no longer holds the example values stays too: the source package of an install carries
    it rendered (PACKAGED)."""
    example, found = read(EXAMPLE), []
    for path in map(Path, paths):
        try:
            name = path.resolve().relative_to(ROOT).as_posix()
        except ValueError:
            name = ''
        text = path.read_text(encoding='utf-8') if name in FILES else ''
        # The file of a server may lack a value of the file (`links.host`): the committed file then stays as it is.
        if (name in FILES and all(field in values(company) for field in FILES[name])
                and all(json.dumps(values(example)[field]) in text for field in FILES[name])):
            copy = Path(scratch) / 'company' / name
            copy.parent.mkdir(parents=True, exist_ok=True)
            copy.write_text(render(name, text, company, example=example), encoding='utf-8')
            path = copy
        found.append(path)
    return found


def write_wrangler(name: str, company: dict) -> Path:
    """Write the wrangler.toml `name` of FILES for the company, next to it, and return the path. Wrangler reads the
    entry point and the assets relative to its configuration file, so the copy is in the same folder."""
    if name not in FILES or not name.endswith('/wrangler.toml'):
        raise CompanyError(f'{name} is not a wrangler.toml of FILES: ' + ', '.join(n for n in FILES if n.endswith('.toml')))
    target = ROOT / name.replace('wrangler.toml', RENDERED_NAME)
    target.write_text(render_file(name, company), encoding='utf-8')
    return target


def firebase_file(company: dict, command: list[str], beside: Path) -> bytes | None:
    """The Android Firebase file of the company for a build: `google-services.json` next to its company file. None for
    the example company, which builds with the committed stand-in. An Android build of another company without the
    file fails: it would carry a file that names no project, and its phones would get no notification."""
    if made_up(company):
        return None
    path = Path(beside).parent / 'google-services.json'
    if path.is_file():
        return path.read_bytes()
    if 'android' in command:
        raise CompanyError(f'An Android build needs the Firebase file of your company at {path} (google-services.json '
                           'of your Firebase project, docs/company.md).')
    return None


def with_app_json(command: list[str], company: dict, variant: str, own_id: str | None = None,
                  company_file: Path | None = None) -> int:
    """Run `command` while the files of exact/ hold the values of the company, and put the committed files back after
    it, also after a failure or a signal. Exact reads the id and the update key only from app.json, and the relay
    only as text of app.ts. `own_id` is a bundle id for a build signed by another Apple team (docs/exact.md,
    "Build for your own phone")."""
    if own_id is not None:
        if not BUNDLE_ID.fullmatch(own_id):
            raise CompanyError(f'Not a bundle id: {own_id}')
        company = {**company, 'bundle_ids': {**company['bundle_ids'], variant: own_id}}
    saved = {ROOT / name: (ROOT / name).read_bytes() for name in FILES if name.startswith('exact/')}
    texts = {path: render(path.relative_to(ROOT).as_posix(), content.decode('utf-8'), company, variant).encode('utf-8')
             for path, content in saved.items()}
    firebase = firebase_file(company, command, source() if company_file is None else company_file)
    if firebase is not None:
        saved[ROOT / FIREBASE] = (ROOT / FIREBASE).read_bytes()
        texts[ROOT / FIREBASE] = firebase

    def stop(number, frame):
        raise KeyboardInterrupt

    for number in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, stop)
    try:
        for path, text in texts.items():
            path.write_bytes(text)
        return subprocess.run(command).returncode
    except KeyboardInterrupt:
        return 130
    finally:
        for path, content in saved.items():
            path.write_bytes(content)


def check(release: bool) -> str:
    """Validate the example, the company and each file of FILES. Return one line that says where the company is from."""
    example = read(EXAMPLE)
    for name in FILES:
        render(name, (ROOT / name).read_text(encoding='utf-8'), example, example=example)
    path = source()
    company = load(release=release)
    if missing_for_publisher(company):
        # The file of a company that uses the standard app: no file of FILES is built from it.
        return (f'The company file {path} describes a server: its relay is {company["relay"]["url"]}. It has no key '
                'of a publisher, so it builds no app and deploys no Worker (docs/company.md).')
    for name in FILES:
        for variant in ('exact', 'phone') if name.startswith('exact/') else ('exact',):
            render_file(name, company, variant)
    if is_example(path):
        return 'The company is the example of company.example.json. A release needs a company.json (docs/company.md).'
    # A file may be ahead of this commit: a later commit reads a key that this one does not know.
    unknown = sorted(set(company) - set(json.loads(SCHEMA.read_text(encoding='utf-8'))['properties']))
    note = f' This commit does not read: {", ".join(unknown)}.' if unknown else ''
    return f'The company is {company["publisher"]}, from {path}.{note}'


def masks(company: dict, example: dict) -> list[str]:
    """The values of the company that a public log must not show: every text of the file and every value made from
    one. A value that the example company has too says nothing about this company, and a short one would hide common
    words of a log, so neither is in the list. The longest come first, so a value hides before a part of it does."""
    def texts(found: dict) -> set[str]:
        return {str(text) for text in [*_leaves(found), *values(found).values(), *values(found, 'phone').values()]
                if isinstance(text, str)}
    known = texts(example)
    return sorted((text for text in texts(company) if len(text) >= MASK_FROM and text not in known and '\n' not in text),
                  key=lambda text: (-len(text), text))


def main(arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n', 1)[0])
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('check').add_argument('--release', action='store_true')
    get = commands.add_parser('get')
    get.add_argument('name')
    get.add_argument('--variant', default='exact')
    get.add_argument('--release', action='store_true')
    commands.add_parser('github-env')
    commands.add_parser('github-masks')
    rendering = commands.add_parser('render')
    rendering.add_argument('file')
    exact = commands.add_parser('exact')
    exact.add_argument('rest', nargs=argparse.REMAINDER)
    options = parser.parse_args(arguments)
    try:
        if options.command == 'check':
            print(check(options.release))
        elif options.command == 'get':
            found = values(load(release=options.release), options.variant)
            if options.name not in found:
                raise CompanyError(f'No such value: {options.name}. The values: ' + ', '.join(found))
            print(found[options.name])
        elif options.command == 'github-env':
            found = values(load(release=True))
            for name in ('publisher', 'apple_team_id', 'developer_id'):
                print(f'COMPANY_{name.upper()}={found[name]}')
        elif options.command == 'github-masks':
            for text in masks(load(release=True), read(EXAMPLE)):
                print(f'::add-mask::{text}')
        elif options.command == 'render':
            # Wrangler deploys what this prints, so it never renders the example company.
            print(write_wrangler(options.file, load(release=True)))
        else:
            command = options.rest[1:] if options.rest[:1] == ['--'] else options.rest
            if not command:
                raise CompanyError('company.py exact -- <command...>')
            # On GitHub a build is a release: it never carries the example company.
            company = load(release=os.environ.get('GITHUB_ACTIONS') == 'true')
            return with_app_json(command, company, os.environ.get('COCONUT_EXACT_VARIANT') or 'exact',
                                 os.environ.get('COCONUT_EXACT_BUNDLE_ID') or None)
    except CompanyError as error:
        print(f'company: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
