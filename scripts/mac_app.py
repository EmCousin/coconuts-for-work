#!/usr/bin/env python3
"""Build Coconut.app: the app, the `coconuts` tool, the relay sidecar, the team helper and the two login items.

The bundle:
  Contents/MacOS/Coconut                      the app, without a window (mac/Sources/CoconutApp)
  Contents/Helpers/coconut                    the tool that the login items run (mac/Sources/CoconutTool)
  Contents/Helpers/coconuts                   the name of the tool that a person or an agent types: a link to it
  Contents/Helpers/tunnel-sidecar             the relay sidecar (scripts/tunnel-sidecar.swift)
  Contents/Helpers/team-helper                the helper of the team log (scripts/team-helper.swift)
  Contents/Frameworks/Sparkle.framework       the updater, which reads FEED_URL
  Contents/Library/LaunchAgents/*.plist       the login item of the service (login_item())
  Contents/Resources/coconut-source.tar.gz    the source package (package()), which `coconuts update` installs
  Contents/Resources/package.json             its package ID
  Contents/Resources/deploy.py                the scripts/deploy.py that installs it
  Contents/Resources/Coconut.icns             the app icon, made from mac/icon.png (scripts/mac-icon.swift)

Each binary is universal (arm64 and x86_64). Without --identity, the bundle has an ad-hoc signature.

The bundle belongs to one company (docs/company.md): its id, its login item, its update feed and key, its relay, and
the company file in its source package all come from the company file. A clone without one builds the example
company, which only runs as a preview (`Coconut.app --preview <folder>`) and takes no signing identity.

A release signs the bundle with the Developer ID Application certificate, notarizes it with `notarytool` and an App
Store Connect API key, staples the ticket, and makes the zip archive that Sparkle downloads:

  mac_app.py build --identity <SHA-1 of the Developer ID identity>
  mac_app.py notarize --key AuthKey.p8 --key-id <id> --issuer <issuer>
  mac_app.py archive

The version is the day of the build in UTC, as 2026.12.9, like the iPhone app (.github/workflows/exact-testflight.yml).
The build number is the commit count of HEAD.
"""
from __future__ import annotations

from pathlib import Path
import argparse
import hashlib
import io
import json
import plistlib
import shutil
import subprocess
import tarfile
import tempfile
import time

import company as companies
from team import SOURCES as TEAM_HELPER_SOURCES
from tunnel import SOURCES as SIDECAR_SOURCES

ROOT = Path(__file__).resolve().parents[1]
MAC = ROOT / 'mac'
try:
    # A build of the app needs the keys of a publisher, not only the relay of a server.
    COMPANY = companies.load(publisher=True)
except companies.CompanyError as error:
    raise SystemExit(f'company: {error}') from None
VALUES = companies.values(COMPANY)
BUNDLE_ID = VALUES['mac_id']
MINIMUM_SYSTEM = '15.0'
ARCHITECTURES = ('arm64', 'x86_64')
# The update feed serves each archive as a Workers Static Asset, and Cloudflare accepts at most 25 MiB per file.
ARCHIVE_LIMIT = 25 * 1024 * 1024
# The Sparkle feed: the Worker of the updates (updates/) serves the appcast and the archives next to it.
FEED_URL = VALUES['feed_url']
# The public half of the EdDSA key in the secret SPARKLE_ED_PRIVATE_KEY. Sparkle installs only archives that it signed.
ED_PUBLIC_KEY = VALUES['sparkle_public_key']
# The source of the app icon. scripts/app-icon.py draws it.
ICON_SOURCE = MAC / 'icon.png'
# SwiftPM keeps its build and the downloaded packages here. The release takes sign_update from
# mac/.build/artifacts/sparkle/Sparkle/bin.
SCRATCH = MAC / '.build'


def run(arguments: list, **options) -> subprocess.CompletedProcess:
    return subprocess.run([str(argument) for argument in arguments], check=True, **options)


def version() -> str:
    """The day of the build in UTC: year, month and day without leading zeros. Sparkle orders updates by the build
    number, so two builds of one day share this version and differ in the build."""
    day = time.gmtime()
    return f'{day.tm_year}.{day.tm_mon}.{day.tm_mday}'


def build_number() -> str:
    """The number of commits on HEAD. It grows with each merge to main, as Sparkle needs. CI needs the full history."""
    return run(['git', '-C', ROOT, 'rev-list', '--count', 'HEAD'], capture_output=True, text=True).stdout.strip()


def info_plist(version: str, build: str) -> dict:
    return {
        'CFBundleDevelopmentRegion': 'en',
        'CFBundleDisplayName': 'Coconuts',
        'CFBundleExecutable': 'Coconut',
        # Finder, System Settings and the login items list show this icon.
        'CFBundleIconFile': 'Coconut',
        'CFBundleIdentifier': BUNDLE_ID,
        'CFBundleInfoDictionaryVersion': '6.0',
        'CFBundleName': 'Coconuts',
        'CFBundlePackageType': 'APPL',
        'CFBundleShortVersionString': version,
        'CFBundleVersion': build,
        'LSApplicationCategoryType': 'public.app-category.productivity',
        'LSMinimumSystemVersion': MINIMUM_SYSTEM,
        # The app has no Dock icon and no menu bar. It has one window, for the set-up. The `coconut` tool does the rest.
        'LSUIElement': True,
        'NSHighResolutionCapable': True,
        'SUFeedURL': FEED_URL,
        'SUPublicEDKey': ED_PUBLIC_KEY,
        # Check every hour, and install an update without a question. The app updates its source after the relaunch.
        # One hour is the shortest interval that Sparkle allows. A check reads the appcast, about 3 KB.
        'SUEnableAutomaticChecks': True,
        'SUAutomaticallyUpdate': True,
        # Without this key, Sparkle allows automatic installs only while automatic checks are on. Then `coconuts update`
        # with automatic updates off made Sparkle ask in a window that nobody saw. See Updater.checkForRequest.
        'SUAllowsAutomaticUpdates': True,
        'SUScheduledCheckInterval': 3600,
        # The relay that keeps a pairing code until the Mac answers it (PairingCode.swift).
        'CoconutPushRelayURL': VALUES['relay_url'],
        # The start of the launchd labels of this company (mac/Sources/CoconutKit/Company.swift). The app and its tool
        # read it here, and the id of the bundle is their preference domain.
        'CoconutLabelPrefix': VALUES['label_prefix'],
        # Where the setup window sends a person for the iPhone app.
        'CoconutPhoneAppURL': VALUES['iphone_url'],
    }


def login_item() -> tuple[str, bytes]:
    """The launch agent of the service, which the app registers with SMAppService: its file name and its content."""
    label = VALUES['service_label']
    return f'{label}.plist', plistlib.dumps({
        'Label': label,
        'BundleProgram': 'Contents/Helpers/coconut',
        'ProgramArguments': ['coconut', 'service'],
        'AssociatedBundleIdentifiers': [BUNDLE_ID],
        'RunAtLoad': True,
        'KeepAlive': True,
        'ThrottleInterval': 5,
        'ProcessType': 'Interactive',
    }, sort_keys=False)


def swift_products() -> Path:
    """Build the app and the `coconut` tool for both architectures. Return the folder of the products.

    The folder also holds Sparkle.framework. sign() signs the finished bundle, so nothing is signed here.
    """
    command = ['swift', 'build', '-c', 'release', '--package-path', MAC, '--scratch-path', SCRATCH]
    for architecture in ARCHITECTURES:
        command += ['--arch', architecture]
    run(command + ['--product', 'CoconutTool'])
    run(command + ['--product', 'CoconutApp'])
    return Path(run(command + ['--show-bin-path'], capture_output=True, text=True).stdout.strip())


def compile_helper(sources: list, output: Path, scratch: Path) -> None:
    """Compile the Swift sources of a helper into one binary for both architectures."""
    slices = []
    for architecture in ARCHITECTURES:
        binary = scratch / f'{output.name}-{architecture}'
        run(['xcrun', 'swiftc', '-parse-as-library', '-O', '-target', f'{architecture}-apple-macos{MINIMUM_SYSTEM}',
             *sources, '-o', binary])
        slices.append(binary)
    run(['lipo', '-create', *slices, '-output', output])


def assemble(output: Path, version: str, build: str) -> Path:
    app = output / 'Coconut.app'
    if app.exists():
        shutil.rmtree(app)
    contents = app / 'Contents'
    for folder in ('MacOS', 'Helpers', 'Resources', 'Library/LaunchAgents'):
        (contents / folder).mkdir(parents=True)
    with tempfile.TemporaryDirectory() as temporary:
        scratch = Path(temporary)
        built = swift_products()
        shutil.copy2(built / 'CoconutApp', contents / 'MacOS/Coconut')
        shutil.copy2(built / 'CoconutTool', contents / 'Helpers/coconut')
        # The command is `coconuts`. The file keeps the earlier name, which the login items and older guides use, and
        # the new name is a link beside it, so one binary answers to both.
        (contents / 'Helpers/coconuts').symlink_to('coconut')
        add_sparkle(built / 'Sparkle.framework', contents / 'Frameworks/Sparkle.framework')
        compile_helper(SIDECAR_SOURCES, contents / 'Helpers/tunnel-sidecar', scratch)
        # The service of a Mac without the Command Line Tools uses this helper (backend/coconut/team_helper.py).
        compile_helper(companies.sources(TEAM_HELPER_SOURCES, scratch, COMPANY), contents / 'Helpers/team-helper', scratch)
        make_icon(contents / 'Resources/Coconut.icns', scratch)
    name, agent = login_item()
    (contents / 'Library/LaunchAgents' / name).write_bytes(agent)
    bundle_source(contents / 'Resources')
    with (contents / 'Info.plist').open('wb') as handle:
        plistlib.dump(info_plist(version, build), handle)
    (contents / 'PkgInfo').write_text('APPL????')
    return app


def make_icon(output: Path, scratch: Path) -> None:
    iconset = scratch / 'Coconut.iconset'
    run(['xcrun', 'swift', ROOT / 'scripts/mac-icon.swift', ICON_SOURCE, iconset])
    run(['iconutil', '-c', 'icns', iconset, '-o', output])


def add_sparkle(framework: Path, destination: Path) -> None:
    """Copy Sparkle.framework with its symbolic links, without the XPC services.

    Only a sandboxed app needs the XPC services of Sparkle. Coconut.app is not sandboxed.
    """
    shutil.copytree(framework, destination, symlinks=True)
    shutil.rmtree(destination / 'Versions/B/XPCServices', ignore_errors=True)
    (destination / 'XPCServices').unlink(missing_ok=True)


def source_files() -> dict[str, bytes]:
    """The files of the source package, by their path in the repository. scripts/deploy.py allowed_path() takes each."""
    candidates = [ROOT / name for name in ('README.md', 'Start Coconut.command', 'Uninstall Coconut.command')]
    candidates += list((ROOT / 'backend/coconut').rglob('*.py'))
    candidates.append(ROOT / 'backend/coconut/prices.json')
    candidates += list((ROOT / 'scripts').glob('*.py'))
    candidates += list((ROOT / 'scripts').glob('*.swift'))
    # The tunnel sidecar compiles the shared Noise and frame code with scripts/tunnel-sidecar.swift.
    candidates += list((ROOT / 'tunnel').glob('*.swift'))
    # The kit of a page and its licenses, for the index.html of a page folder. See backend/coconut/page_index.py.
    kit = ROOT / 'kit'
    candidates += [path for path in kit.iterdir() if path.suffix in ('.js', '.css', '.txt')]
    candidates += list((ROOT / 'docs').rglob('*.md'))
    # The copy of mote that the runner starts (backend/coconut/runner/mote.py, scripts/vendor_mote.py).
    mote = ROOT / 'vendor/mote'
    candidates += [path for path in mote.rglob('*') if path.suffix in ('.py', '.md')] + [mote / 'LICENSE', mote / 'VERSION']
    # The skills that the agents read from the install folder.
    # The guides are .md files. A guide can name one .html template that the agent reads (a dashboard page). Nothing serves it.
    candidates += [path for path in (ROOT / 'skills').rglob('*') if path.suffix in ('.md', '.html')]
    candidates.append(ROOT / 'exact/starter-layout.json')
    # The loader of the company file (scripts/company.py) reads these two.
    candidates += [ROOT / 'company.example.json', ROOT / 'company.schema.json']
    files = {}
    for path in sorted(candidates):
        relative = path.relative_to(ROOT)
        if any(part.startswith('.') or part == '__pycache__' for part in relative.parts):
            continue
        if any(parent.is_symlink() for parent in [path, *path.parents] if parent != ROOT and ROOT in parent.parents):
            raise SystemExit('The source package cannot contain symbolic links.')
        if not path.is_file():
            raise SystemExit('A required source file is missing.')
        files[relative.as_posix()] = path.read_bytes()
    # The company of this build: the service and the scripts of the install read it (backend/coconut/company.py), and
    # scripts/deploy.py refuses a package of the example company outside of a preview.
    files['company.json'] = (json.dumps(COMPANY, indent=2) + '\n').encode()
    for name in files:
        # A guide names the hosts and the ids of the example company. The install gets the ones of its own.
        if name.endswith('.md') and not name.startswith('vendor/'):
            files[name] = companies.render_text(files[name].decode('utf-8'), COMPANY).encode('utf-8')
    for name in companies.PACKAGED:
        files[name] = companies.render(name, files[name].decode('utf-8'), COMPANY).encode('utf-8')
    return files


def package(destination: Path) -> dict:
    """Write the source package that scripts/deploy.py receive installs. Return its package ID and size."""
    files = source_files()
    hashes = {name: hashlib.sha256(content).hexdigest() for name, content in files.items()}
    package_id = hashlib.sha256(json.dumps(hashes, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    manifest = json.dumps(dict(version=1, files=hashes), sort_keys=True).encode()
    if destination.is_symlink():
        raise SystemExit('The package file must not be a symbolic link.')
    with tarfile.open(destination, 'w:gz', format=tarfile.USTAR_FORMAT) as archive:
        for name, data in [('deployment.json', manifest), *files.items()]:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o700 if name.endswith('.command') else 0o600
            archive.addfile(info, io.BytesIO(data))
    destination.chmod(0o600)
    return dict(package_id=package_id, file_count=len(files), bytes=destination.stat().st_size)


def bundle_source(resources: Path) -> str:
    """Add the source package, its ID and its installer. Return the package ID."""
    metadata = package(resources / 'coconut-source.tar.gz')
    (resources / 'package.json').write_text(json.dumps({'package_id': metadata['package_id']}) + '\n')
    shutil.copy2(ROOT / 'scripts/deploy.py', resources / 'deploy.py')
    return metadata['package_id']


def sign(app: Path, identity: str) -> None:
    """Sign the inner code first, then the app, with the hardened runtime that notarization requires.

    An ad-hoc signature has no Team ID. The library validation of the hardened runtime then refuses to load
    Sparkle.framework, so an ad-hoc build for tests has no hardened runtime.
    """
    if identity == '-':
        options = ['--force', '--sign', identity, '--timestamp=none']
    else:
        options = ['--force', '--options', 'runtime', '--sign', identity, '--timestamp']
    sparkle = app / 'Contents/Frameworks/Sparkle.framework'
    for code in [sparkle / 'Versions/B/Autoupdate', sparkle / 'Versions/B/Updater.app', sparkle,
                 *sorted(code for code in (app / 'Contents/Helpers').iterdir() if not code.is_symlink())]:
        run(['codesign', *options, code])
    run(['codesign', *options, app])
    run(['codesign', '--verify', '--deep', '--strict', app])


def archive(app: Path, destination: Path, limit: int | None = None) -> Path:
    """Zip the app with ditto, which keeps the signature, the stapled ticket and the symbolic links.

    With a limit, a larger archive stops the release.
    """
    destination.unlink(missing_ok=True)
    run(['ditto', '-c', '-k', '--sequesterRsrc', '--keepParent', app, destination])
    if limit is not None and (size := destination.stat().st_size) > limit:
        raise SystemExit(f'{destination.name} has {size / 1048576:.1f} MiB. The update feed accepts at most '
                         f'{limit / 1048576:.0f} MiB for each file.')
    return destination


def archive_name(app: Path) -> str:
    """Coconut-<version>-<build>.zip."""
    with (app / 'Contents/Info.plist').open('rb') as handle:
        info = plistlib.load(handle)
    return f"Coconut-{info['CFBundleShortVersionString']}-{info['CFBundleVersion']}.zip"


def notarize(app: Path, key: Path, key_id: str, issuer: str) -> None:
    """Send the app to the notary service, wait for the result, and staple the ticket to the app.

    The notary service needs an archive. This one is temporary: the stapled app gets a new archive afterwards.
    """
    with tempfile.TemporaryDirectory() as temporary:
        upload = archive(app, Path(temporary) / 'Coconut.zip')
        credentials = ['--key', key, '--key-id', key_id, '--issuer', issuer]
        result = subprocess.run(['xcrun', 'notarytool', 'submit', str(upload), *map(str, credentials), '--wait',
                                 '--timeout', '30m', '--output-format', 'json'], capture_output=True, text=True)
        try:
            submission = json.loads(result.stdout)
        except ValueError:
            raise SystemExit('notarytool did not submit Coconut.app: ' + (result.stderr or result.stdout).strip()) from None
        if submission.get('status') != 'Accepted':
            # The log names each file that the notary service refused, and why.
            log = subprocess.run(['xcrun', 'notarytool', 'log', submission.get('id', ''), *map(str, credentials)],
                                 capture_output=True, text=True)
            raise SystemExit(f"The notary service did not accept Coconut.app: {submission.get('status')} "
                             f"{submission.get('message', '')}\n{log.stdout}{log.stderr}")
    run(['xcrun', 'stapler', 'staple', app])
    run(['xcrun', 'stapler', 'validate', app])
    run(['spctl', '--assess', '--type', 'execute', '--verbose=2', app])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=['build', 'notarize', 'archive'])
    parser.add_argument('--output', type=Path, default=ROOT / 'build/mac', help='The folder of Coconut.app.')
    parser.add_argument('--version', help='build: CFBundleShortVersionString. Defaults to the day of the build in UTC, as 2026.12.9.')
    parser.add_argument('--build', help='build: CFBundleVersion. Defaults to the commit count of HEAD.')
    parser.add_argument('--identity', default='-', help='build: a codesign identity. Defaults to an ad-hoc signature.')
    parser.add_argument('--key', type=Path, help='notarize: the App Store Connect API key file (.p8).')
    parser.add_argument('--key-id', help='notarize: the ID of the API key.')
    parser.add_argument('--issuer', help='notarize: the issuer ID of the API key.')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    output = args.output.resolve()
    if args.command == 'build':
        if args.identity != '-':
            try:
                companies.refuse_example(COMPANY, 'A signed Coconut.app')
            except companies.CompanyError as error:
                raise SystemExit(str(error)) from None
        app = assemble(output, args.version or version(), args.build or build_number())
        sign(app, args.identity)
        print(app)
    elif args.command == 'notarize':
        if not (args.key and args.key_id and args.issuer):
            parser.error('notarize needs --key, --key-id and --issuer.')
        notarize(output / 'Coconut.app', args.key, args.key_id, args.issuer)
        print('Notarized and stapled ' + str(output / 'Coconut.app'))
    else:
        app = output / 'Coconut.app'
        print(archive(app, output / archive_name(app), ARCHIVE_LIMIT))


if __name__ == '__main__':
    main()
