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

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / 'company.example.json'
SCHEMA = ROOT / 'company.schema.json'
ENVIRONMENT = 'COCONUTS_COMPANY'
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
}
RENDERED_NAME = 'wrangler.company.toml'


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


def read(path: Path) -> dict:
    """The company of one file, checked against the schema."""
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except OSError as error:
        raise CompanyError(f'{path}: {error.strerror or error}') from None
    except ValueError as error:
        raise CompanyError(f'{path} is not JSON: {error}') from None
    found = problems(value, json.loads(SCHEMA.read_text(encoding='utf-8')))
    if found:
        raise CompanyError(f'{path} does not fit company.schema.json: ' + '; '.join(found))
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


def load(*, release: bool = False, environ=None) -> dict:
    """The company of this checkout. `release` refuses the example company."""
    path = source(environ)
    if release and is_example(path):
        raise CompanyError(
            'No company is set: this would build the example company of company.example.json. Set COCONUTS_COMPANY to '
            'the file of this deployment, or write company.json (docs/company.md).')
    return read(path)


def values(company: dict, variant: str = 'exact') -> dict[str, str]:
    """Each value that a consumer reads, by its name. `variant` names the bundle id of exact/app.json."""
    ids, relay, links, updates = company['bundle_ids'], company['relay'], company['links'], company['updates']
    if variant not in ('exact', 'phone'):
        raise CompanyError(f'No such variant: {variant} (exact or phone)')
    return {
        'publisher': company['publisher'],
        'apple_team_id': company['apple_team_id'],
        'developer_id': f'Developer ID Application: {company["publisher"]} ({company["apple_team_id"]})',
        'phone_id': ids['phone'],
        'exact_id': ids['exact'],
        'mac_id': ids['mac'],
        'app_json_id': ids[variant],
        # The ids that may register a route at the relay: the TestFlight build and a build with the id of app.json.
        'app_ids': f'{ids["phone"]},{ids["exact"]}',
        'cloudflare_account_id': company['cloudflare_account_id'],
        'relay_url': relay['url'],
        'relay_socket': 'wss:' + relay['url'][len('https:'):],
        'relay_worker': relay['worker'],
        'pages_domain': relay['public_pages_domain'],
        'pages_route': f'*.{relay["public_pages_domain"]}/*',
        'links_host': links['host'],
        'links_zone': links['zone'],
        'links_route': f'https://{links["host"]}/*',
        'links_worker': links['worker'],
        'updates_url': updates['url'],
        'updates_worker': updates['worker'],
        'download_url': f'{updates["url"]}/mac/download',
        'exact_public_key': company['exact_updates']['public_key'],
    }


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


def render_file(name: str, company: dict, variant: str = 'exact') -> str:
    return render(name, (ROOT / name).read_text(encoding='utf-8'), company, variant)


def write_wrangler(name: str, company: dict) -> Path:
    """Write the wrangler.toml `name` of FILES for the company, next to it, and return the path. Wrangler reads the
    entry point and the assets relative to its configuration file, so the copy is in the same folder."""
    if name not in FILES or not name.endswith('/wrangler.toml'):
        raise CompanyError(f'{name} is not a wrangler.toml of FILES: ' + ', '.join(n for n in FILES if n.endswith('.toml')))
    target = ROOT / name.replace('wrangler.toml', RENDERED_NAME)
    target.write_text(render_file(name, company), encoding='utf-8')
    return target


def with_app_json(command: list[str], company: dict, variant: str, own_id: str | None = None) -> int:
    """Run `command` while the files of exact/ hold the values of the company, and put the committed files back after
    it, also after a failure or a signal. Exact reads the id and the update key only from app.json, and the relay
    only as text of app.ts. `own_id` is a bundle id for a build signed by another Apple team (docs/exact.md,
    "Build for your own phone")."""
    if own_id is not None:
        if not BUNDLE_ID.fullmatch(own_id):
            raise CompanyError(f'Not a bundle id: {own_id}')
        company = {**company, 'bundle_ids': {**company['bundle_ids'], variant: own_id}}
    saved = {ROOT / name: (ROOT / name).read_bytes() for name in FILES if name.startswith('exact/')}
    texts = {path: render(path.relative_to(ROOT).as_posix(), content.decode('utf-8'), company, variant)
             for path, content in saved.items()}

    def stop(number, frame):
        raise KeyboardInterrupt

    for number in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, stop)
    try:
        for path, text in texts.items():
            path.write_bytes(text.encode('utf-8'))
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
    for name in FILES:
        for variant in ('exact', 'phone') if name.startswith('exact/') else ('exact',):
            render_file(name, company, variant)
    if is_example(path):
        return 'The company is the example of company.example.json. A release needs a company.json (docs/company.md).'
    # A file may be ahead of this commit: a later commit reads a key that this one does not know.
    unknown = sorted(set(company) - set(json.loads(SCHEMA.read_text(encoding='utf-8'))['properties']))
    note = f' This commit does not read: {", ".join(unknown)}.' if unknown else ''
    return f'The company is {company["publisher"]}, from {path}.{note}'


def main(arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n', 1)[0])
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('check').add_argument('--release', action='store_true')
    get = commands.add_parser('get')
    get.add_argument('name')
    get.add_argument('--variant', default='exact')
    get.add_argument('--release', action='store_true')
    commands.add_parser('github-env')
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
