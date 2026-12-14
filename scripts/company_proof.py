#!/usr/bin/env python3
"""Prove that a company file gives a deployment the values that an earlier commit had in its own files.

Before scripts/company.py, the files of this repository held the values of one deployment. They now hold the example
company, and a deployment brings its own file (docs/company.md). An installed app, a paired phone and a signed update
stream depend on each value, so this script compares what the company file resolves to now with what the commit
`--against` built, and fails on the first difference:

    COCONUTS_COMPANY=<file of the deployment> python3 scripts/company_proof.py --against <commit before the change>

  exact/app.json      byte for byte: the id of the Exact Mac app, and the id of the iPhone app as the old
                      scripts/exact-own-id.sh wrote it (both scripts run, with a stand-in for Exact)
  exact/app.ts        the relay that the app calls and that its grants name
  */wrangler.toml     the parsed configuration of each Worker, except the two new variables of the links Worker,
                      which must equal what its script had as text
  the links Worker    each page and the associated domains file, byte for byte, from both versions of the script
  the workflows       the bundle id and the signing identities that the old workflows named

Against a commit that has the loader already (the first step is merged), it compares what was left in the code then:

  Coconut.app         each key of the Info.plist that scripts/mac_app.py writes, the login item byte for byte, and the
                      labels, the preference domain and the notification names that the Swift sources named
  an install          the labels and the relay that host.py, tunnel.py and deploy.py named, and what the service of a
                      scratch install with the source package reads: the relay and the zone of the public pages
  what is served      updates/install.sh, the site, the listing of the App Store, the Android Firebase file

It needs git, bun and node. It writes only to a temporary folder.
"""
from __future__ import annotations

from pathlib import Path
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib

import company as companies

ROOT = companies.ROOT
WORKERS = ('links/wrangler.toml', 'relay/wrangler.toml', 'updates/wrangler.toml')
# A stand-in for Exact: it copies the app.json that a build would read.
STAND_IN = 'require("fs").copyFileSync("app.json", process.env.PROOF_OUTPUT);\n'
PAGES = r'''
import { pathToFileURL } from 'node:url';
const [script, variables, host] = process.argv.slice(2);
const worker = (await import(pathToFileURL(script))).default;
const env = JSON.parse(variables);
const alphabet = 'abcdefghijklmnopqrstuvwxyz234567';
function token(expires) {
  const relay = new TextEncoder().encode('https://relay.example'), name = new TextEncoder().encode('A & B <Space>');
  const bytes = [1, ...Array(64).fill(7), expires >>> 24, (expires >>> 16) & 255, (expires >>> 8) & 255, expires & 255,
    relay.length >> 8, relay.length & 255, ...relay, ...name];
  let bits = 0, value = 0, text = '';
  for (const byte of bytes) {
    value = (value << 8) | byte; bits += 8;
    while (bits >= 5) { text += alphabet[(value >>> (bits - 5)) & 31]; bits -= 5; }
  }
  return bits ? text + alphabet[(value << (5 - bits)) & 31] : text;
}
const paths = ['/', '/nothing', '/i/not-a-token', `/i/${token(4102444800)}`, `/i/${token(4102444800)}/`, `/i/${token(1)}`,
  '/.well-known/apple-app-site-association', '/review'];
const seen = [];
for (const path of paths) {
  const response = await worker.fetch(new Request(`https://${host}${path}`), env);
  seen.push({ path, status: response.status, headers: [...response.headers].sort(), body: await response.text() });
}
console.log(JSON.stringify(seen));
'''


class Different(Exception):
    pass


def git(*arguments: str) -> bytes:
    return subprocess.run(['git', '-C', str(ROOT), *arguments], check=True, capture_output=True).stdout


def old(ref: str, name: str) -> bytes:
    return git('show', f'{ref}:{name}')


def same(what: str, before, after) -> None:
    if before != after:
        raise Different(f'{what} differs.\n  before: {before!r}\n  now:    {after!r}')
    print(f'same  {what}')


def run_wrapper(folder: Path, environment: dict) -> bytes:
    """Run scripts/exact-own-id.sh of `folder` with the stand-in for Exact. Return the app.json that Exact would read."""
    (folder / 'exact/exact.mjs').write_text(STAND_IN)
    output = folder / 'seen.json'
    before = {path: path.read_bytes() for path in (folder / 'exact').iterdir() if path.name != 'exact.mjs'}
    subprocess.run(['sh', str(folder / 'scripts/exact-own-id.sh'), 'ios'], check=True, capture_output=True,
                   env={**os.environ, **environment, 'PROOF_OUTPUT': str(output)})
    if {path: path.read_bytes() for path in (folder / 'exact').iterdir() if path.name != 'exact.mjs'} != before:
        raise Different(f'{folder}: the script did not put the files of exact/ back.')
    return output.read_bytes()


def app_json(ref: str, company: dict, source: Path, scratch: Path) -> None:
    now = companies.values(company)
    same('exact/app.json, the id of the Exact Mac app (bytes)', old(ref, 'exact/app.json'),
         companies.render_file('exact/app.json', company).encode())
    before, after = scratch / 'before', scratch / 'now'
    for folder in (before, after):
        (folder / 'scripts').mkdir(parents=True)
        (folder / 'exact').mkdir()
    (before / 'scripts/exact-own-id.sh').write_bytes(old(ref, 'scripts/exact-own-id.sh'))
    (before / 'exact/app.json').write_bytes(old(ref, 'exact/app.json'))
    for name in ('scripts/exact-own-id.sh', 'scripts/company.py', 'company.example.json', 'company.schema.json',
                 *(name for name in companies.FILES if name.startswith('exact/'))):
        shutil.copy2(ROOT / name, after / name)
    clean = {key: '' for key in ('COCONUT_EXACT_BUNDLE_ID', 'COCONUT_EXACT_VARIANT', 'GITHUB_ACTIONS')}
    same('exact/app.json, the id of the iPhone app, as each exact-own-id.sh writes it (bytes)',
         run_wrapper(before, {**clean, 'COCONUT_EXACT_BUNDLE_ID': now['phone_id']}),
         run_wrapper(after, {**clean, 'COCONUT_EXACT_VARIANT': 'phone', companies.ENVIRONMENT: str(source),
                             'GITHUB_ACTIONS': 'true'}))


def app_ts(ref: str, company: dict) -> None:
    """The relay of the Exact app: the address that app.ts had as text, in its requests and in its grants. A grant
    that differs is a new binary, which takes no update of an installed app. Then the whole file: what a build of the
    company reads is the committed file with only those two addresses changed."""
    before, committed = old(ref, 'exact/app.ts').decode(), (ROOT / 'exact/app.ts').read_text()
    now = companies.render_file('exact/app.ts', company)
    relay = re.search(r'^const RELAY = "([^"]+)";$', now, re.M).group(1)
    socket = re.search(r'^const RELAY_SOCKET = "([^"]+)";$', now, re.M).group(1)
    same('exact/app.ts, the relay', re.search(r"^const RELAY = '([^']+)';$", before, re.M).group(1), relay)
    same('exact/app.ts, the address of each socket', sorted(set(re.findall(r'wss://[A-Za-z0-9.-]+', before))), [socket])
    same('exact/app.ts, the grant of the socket',
         re.search(r"`net\.fetch \$\{RELAY\}`, 'net\.websocket ([^']+)'", before).group(1), socket)
    same('exact/app.ts, the grants name the two constants', '`net.fetch ${RELAY}`, `net.websocket ${RELAY_SOCKET}`, ' in now, True)
    same('exact/app.ts, each address of the relay is one of the two constants',
         sorted(set(re.findall(r'(?:https|wss)://[A-Za-z0-9.-]+', now)) - set(re.findall(r'(?:https|wss)://[A-Za-z0-9.-]+', before))), [])
    changed = [(a, b) for a, b in zip(committed.splitlines(), now.splitlines(), strict=True) if a != b]
    same('exact/app.ts, the lines that a build of the company changes', len(changed), 2)


def workers(ref: str, company: dict) -> tuple[dict, dict]:
    """Compare the three Worker configurations. Return the variables of the links Worker, before and now."""
    now = companies.values(company)
    script = old(ref, 'links/src/worker.js').decode()
    for name in WORKERS:
        before = tomllib.loads(old(ref, name).decode())
        after = tomllib.loads(companies.render_file(name, company))
        if name == 'links/wrangler.toml':
            added = {key: after['vars'].pop(key) for key in ('LINKS_HOST', 'DOWNLOAD_URL')}
            download = re.search(r"const DOWNLOAD = '([^']+)';", script).group(1)
            host = re.search(r'looks like <code>([^/<]+)/i/', script).group(1)
            same('links Worker, the download address that its script had as text', download, added['DOWNLOAD_URL'])
            same('links Worker, the host that its script had as text', host, added['LINKS_HOST'])
            same('links Worker, the host of its route', before['routes'][0]['pattern'], f'https://{now["links_host"]}/*')
            links = (dict(before['vars']), {**after['vars'], **added})
        same(f'{name}, parsed', before, after)
    return links


def pages(ref: str, company: dict, variables: tuple[dict, dict], scratch: Path) -> None:
    (scratch / 'pages.mjs').write_text(PAGES)
    (scratch / 'before.mjs').write_bytes(old(ref, 'links/src/worker.js'))
    shutil.copy2(ROOT / 'links/src/worker.js', scratch / 'now.mjs')
    host = companies.values(company)['links_host']
    seen = [json.loads(subprocess.run(['node', str(scratch / 'pages.mjs'), str(scratch / script), json.dumps(env), host],
                                      check=True, capture_output=True, text=True).stdout)
            for script, env in (('before.mjs', variables[0]), ('now.mjs', variables[1]))]
    for before, after in zip(*seen, strict=True):
        same(f'links Worker, {before["path"][:24]} ({before["status"]}, {len(before["body"])} bytes of body, headers)', before, after)


def workflows(ref: str, company: dict) -> None:
    now = companies.values(company)
    for name in ('exact-testflight.yml', 'exact-updates.yml'):
        text = old(ref, f'.github/workflows/{name}').decode()
        same(f'{name}, the bundle id of the TestFlight binary', re.search(r'COCONUT_EXACT_BUNDLE_ID: (\S+)', text).group(1),
             now['phone_id'])
    for name in ('exact-mac.yml', 'mac-release.yml'):
        text = old(ref, f'.github/workflows/{name}').decode()
        identity = re.search(r'awk \'/"(Developer ID Application: [^"]+)"/', text).group(1)
        same(f'{name}, the Developer ID identity', identity.replace('\\(', '(').replace('\\)', ')'), now['developer_id'])
    text = old(ref, '.github/workflows/exact-testflight.yml').decode()
    same('exact-testflight.yml, the team of the Apple Distribution identity',
         re.search(r'Apple Distribution: \.\*\\\((\w+)\\\)', text).group(1), now['apple_team_id'])


def literal(ref: str, name: str, pattern: str) -> str:
    """The one value that the file of the commit had as text."""
    found = re.findall(pattern, old(ref, name).decode(), re.M)
    if len(set(found)) != 1:
        raise Different(f'{name} of {ref} has {len(set(found))} values for {pattern!r}, not one.')
    return found[0]


def shell_values(script: str) -> list[str]:
    """What the install script would use: its feed, its bundle id and its team, as bash reads the lines that set them."""
    lines = [line for line in script.splitlines() if re.match(r'(UPDATES_URL|FEED_URL|BUNDLE_ID|TEAM_ID)=', line)]
    program = '\n'.join(['set -eu', 'unset COCONUT_FEED_URL', *lines, 'printf "%s\\n" "$FEED_URL" "$BUNDLE_ID" "$TEAM_ID"'])
    return subprocess.run(['bash', '-c', program], check=True, capture_output=True, text=True).stdout.split()


def mac(ref: str, company: dict) -> None:
    """Coconut.app: the Info.plist that scripts/mac_app.py writes, its login item, and what the Swift sources named."""
    import mac_app
    now, info = companies.values(company), mac_app.info_plist('1', '1')
    app = 'scripts/mac_app.py'
    same('Coconut.app, CFBundleIdentifier', literal(ref, app, r"^BUNDLE_ID = '([^']+)'"), info['CFBundleIdentifier'])
    same('Coconut.app, SUFeedURL', literal(ref, app, r"^FEED_URL = '([^']+)'"), info['SUFeedURL'])
    same('Coconut.app, SUPublicEDKey', literal(ref, app, r"^ED_PUBLIC_KEY = '([^']+)'"), info['SUPublicEDKey'])
    same('Coconut.app, CoconutPushRelayURL', literal(ref, app, r"'CoconutPushRelayURL': '([^']+)'"), info['CoconutPushRelayURL'])
    # The whole Info.plist: the function of the commit, run with its own three values, against the one of now.
    source = old(ref, app).decode()
    scope: dict = {}
    exec(re.search(r'^(BUNDLE_ID = .*?)^# The source of the app icon', source, re.M | re.S).group(1)
         + re.search(r'^def info_plist\(.*?(?=^def )', source, re.M | re.S).group(0), scope)
    before = scope['info_plist']('1', '1')
    same('Coconut.app, each key of Info.plist that the commit wrote', before, {key: info[key] for key in before})
    same('Coconut.app, the keys of Info.plist that are new', sorted(set(info) - set(before)), ['CoconutLabelPrefix', 'CoconutPhoneAppURL'])
    same('CoconutApp, where the setup window sends a person for the iPhone app',
         literal(ref, 'mac/Sources/CoconutApp/SetupModel.swift', r'static let iPhoneApp = "([^"]+)"'), info['CoconutPhoneAppURL'])
    listed = git('ls-tree', '--name-only', ref, 'mac/LaunchAgents/').decode().split()
    name, content = mac_app.login_item()
    same('Coconut.app, the file name of its login item', [Path(path).name for path in listed], [name])
    same('Coconut.app, its login item (bytes)', old(ref, listed[0]), content)
    kit = 'mac/Sources/CoconutKit/'
    same('CoconutKit, the label of the service', literal(ref, kit + 'Agents.swift', r'case service = "([^"]+)"'), now['service_label'])
    same('CoconutKit, the labels of an install without the app',
         literal(ref, kit + 'Agents.swift', r'static let labels = \[(.+)\]'), f'"local.coconut.agent", "{now["tunnel_label"]}"')
    same('CoconutKit, the preference domain', literal(ref, kit + 'Install.swift', r'preferencesDomain = "([^"]+)"'), now['mac_id'])
    for word, suffix in (('settingsChanged', 'settingsChanged'), ('checkRequested', 'checkForUpdates')):
        same(f'CoconutKit, the notification {word}',
             literal(ref, kit + 'UpdatePreferences.swift', rf'static let {word} = "([^"]+)"'), f'{now["mac_id"]}.{suffix}')
    # What the Swift code reads at run time is the Info.plist above: the id of the bundle and CoconutLabelPrefix.
    same('CoconutKit, the label prefix in Info.plist gives the label of the service',
         info['CoconutLabelPrefix'] + '.service', now['service_label'])


def service(ref: str, company: dict, source: Path, scratch: Path) -> None:
    """The scripts and the service of an install: labels, relay, zone of the public pages, and the source package."""
    import mac_app
    now = companies.values(company)
    same('host.py, the login item of the service', literal(ref, 'scripts/host.py', r'^LOGIN_ITEM_LABEL = "([^"]+)"'), now['service_label'])
    same('host.py, the LaunchAgent of the tunnel', literal(ref, 'scripts/host.py', r'^TUNNEL_LABEL = "([^"]+)"'), now['tunnel_label'])
    same('deploy.py, the login item that it starts', literal(ref, 'scripts/deploy.py', r"^APP_SERVICE_LABEL = '([^']+)'"), now['service_label'])
    same('tunnel.py, its LaunchAgent', literal(ref, 'scripts/tunnel.py', r"^LABEL = '([^']+)'"), now['tunnel_label'])
    same('tunnel.py, the login item of the sidecar', literal(ref, 'scripts/tunnel.py', r"^APP_LABEL = '([^']+)'"), now['relay_label'])
    same('tunnel.py, the relay', literal(ref, 'scripts/tunnel.py', r"^RELAY_URL = '([^']+)'"), now['relay_url'])
    same('review_desk.py, the relay of the desk', literal(ref, 'scripts/review_desk.py', r"'broker': '([^']+)'"), now['relay_url'])
    same('appstore.py, the health of the review desk', literal(ref, 'scripts/appstore.py', r"^REVIEW_HEALTH = '([^']+)'"), now['review_health_url'])
    same('testflight.py, the app of App Store Connect', literal(ref, 'scripts/testflight.py', r"^APP_ID = '([^']+)'"), now['app_store_id'])
    same('appstore.py, the public TestFlight group', literal(ref, 'scripts/appstore.py', r"^PUBLIC_GROUP = '([^']+)'"), now['testflight_group'])
    same('TeamLog.swift, the host of an invite link', literal(ref, 'tunnel/TeamLog.swift', r'static let webHost = "([^"]+)"'), now['links_host'])
    same('TeamLog.swift, the start of an invite link', literal(ref, 'tunnel/TeamLog.swift', r'static let webPrefix = "([^"]+)"'),
         f'https://{now["links_host"]}/i/')
    # The source package of an install, and what the scripts and the service of that install read from it. Each runs
    # as its own process in a scratch folder with a scratch HOME, as on a Mac: no variable names the company file.
    files = mac_app.source_files()
    same('the source package, its company file', json.loads(files['company.json']), company)
    same('the source package, TeamLog.swift names the host of the company',
         re.findall(r'static let webHost = "([^"]+)"', files['tunnel/TeamLog.swift'].decode()), [now['links_host']])
    install, home = scratch / 'install', scratch / 'home'
    for name in ('company.json', 'company.example.json', 'company.schema.json', 'scripts/host.py', 'scripts/company.py',
                 'backend/coconut/company.py'):
        (install / name).parent.mkdir(parents=True, exist_ok=True)
        (install / name).write_bytes(files[name])
    (install / 'backend/coconut/__init__.py').write_text('')
    home.mkdir()
    environment = {'HOME': str(home), 'PATH': os.environ['PATH']}
    seen = json.loads(subprocess.run(
        [sys.executable, '-c', 'import host, json; print(json.dumps([host.LOGIN_ITEM_LABEL, host.TUNNEL_LABEL, '
         'host.deployment()["relay"], host.deployment()["example"]]))'],
        cwd=install / 'scripts', env=environment, check=True, capture_output=True, text=True).stdout)
    same('an install, what its host.py reads', seen, [now['service_label'], now['tunnel_label'], now['relay_url'], False])
    seen = json.loads(subprocess.run(
        [sys.executable, '-c', 'from coconut import company; import json; '
         'print(json.dumps([company.relay_url("."), company.pages_domain(), company.made_up()]))'],
        cwd=install / 'backend', env=environment, check=True, capture_output=True, text=True).stdout)
    same('an install, the relay of a new company and of the notifications',
         [literal(ref, 'backend/coconut/push_relay.py', r"^RELAY_URL = '([^']+)'"),
          literal(ref, 'backend/coconut/public_pages.py', r"^DOMAIN = '([^']+)'"), False], seen)


def served(ref: str, company: dict, source: Path, scratch: Path) -> None:
    """What the Workers serve and what goes to App Store Connect: the install script, the site, the listing."""
    import appstore
    import company_site as sites
    now = companies.values(company)
    before, after = old(ref, 'updates/install.sh').decode(), companies.render_file('updates/install.sh', company)
    same('install.sh as served, its feed, bundle id and team', shell_values(before), shell_values(after))
    removed = [line for line in before.splitlines() if line not in after.splitlines()]
    # The lines that differ are text: the usage line, the line of the feed, and two lines that named the signer.
    same('install.sh as served, the count of lines of the commit that changed', len(removed), 4)
    same('install.sh as served, each changed line named the feed or the signer',
         [line for line in removed if not re.search(r'curl -fsSL|^FEED_URL=|signed by', line)], [])
    same('the listing of the App Store', json.loads(old(ref, 'app-store/listing.json')), appstore.listing_text(company))
    config = sites.build(scratch / 'site', company)
    for name in ('index.html', 'privacy.html'):
        same(f'site/{name} (bytes)', old(ref, f'site/{name}'), (config.parent / name).read_bytes())
    same('site/_redirects, with the new line of /install',
         old(ref, 'site/_redirects').decode() + f'/install {now["install_url"]} 302\n', (config.parent / '_redirects').read_text())
    same('site/wrangler.toml, parsed', tomllib.loads(old(ref, 'site/wrangler.toml').decode()), tomllib.loads(config.read_text()))
    firebase = source.parent / 'google-services.json'
    if not firebase.is_file():
        raise Different(f'{firebase} is missing: the Android Firebase file of the deployment, which the commit had as '
                        f'exact/google-services.json (git show {ref}:exact/google-services.json > {firebase}).')
    same('the Android Firebase file that a build reads (bytes)', old(ref, 'exact/google-services.json'),
         companies.firebase_file(company, ['android'], source))


def rest(ref: str, company: dict, source: Path, scratch: Path) -> None:
    mac(ref, company)
    service(ref, company, source, scratch)
    served(ref, company, source, scratch)


def main(arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n', 1)[0])
    parser.add_argument('--against', required=True, help='the commit whose files held the values of the deployment')
    options = parser.parse_args(arguments)
    try:
        company, source = companies.load(release=True), companies.source().resolve()
        with tempfile.TemporaryDirectory() as scratch:
            # A commit with the loader is past the first step: its files of the tools hold the example company
            # already, and what is left to compare is Coconut.app, the service, the installer and the site.
            if subprocess.run(['git', '-C', str(ROOT), 'cat-file', '-e', f'{options.against}:scripts/company.py'],
                              capture_output=True).returncode == 0:
                rest(options.against, company, source, Path(scratch))
            else:
                app_json(options.against, company, source, Path(scratch))
                app_ts(options.against, company)
                variables = workers(options.against, company)
                pages(options.against, company, variables, Path(scratch))
                workflows(options.against, company)
    except (Different, companies.CompanyError) as error:
        print(f'DIFFERENT  {error}', file=sys.stderr)
        return 1
    print(f'\nThe company file gives each value that {options.against} had.')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
