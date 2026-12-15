"""The company of a deployment (scripts/company.py): where it comes from, and what it puts into the files of the tools."""
import copy
import json
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import company  # noqa: E402

ROOT = company.ROOT


def other():
    """A company in which each value differs from the example."""
    return {
        'publisher': 'Globex Corporation',
        'apple_team_id': 'Z9Y8X7W6V5',
        'bundle_ids': {'phone': 'org.globex.work', 'exact': 'org.globex.work.exact', 'mac': 'org.globex.work.mac'},
        'cloudflare_account_id': '1234567890abcdef1234567890abcdef',
        'relay': {'url': 'https://relay.globex.test', 'worker': 'globex-relay', 'public_pages_domain': 'globexpages.test'},
        'links': {'host': 'join.globex.test', 'zone': 'globex.test', 'worker': 'globex-links'},
        'updates': {'url': 'https://updates.globex.test', 'worker': 'globex-updates'},
        'exact_updates': {'public_key': '7yJmbOTSyKjyaqiRgxt7KQnXIMHM351qO/WrYKB1qC8='},
        'mac': {'label_prefix': 'org.globex.work.run', 'sparkle_public_key': 'mJ8dBqY1sLk0u2bq6x8WcT1mZp3n9Jr4Hq5eV7aKf0E='},
        'app_store': {'app_id': '9876543210', 'public_testflight_group': '11111111-2222-4333-8444-555555555555'},
        'site': {'url': 'https://work.globex.test', 'worker': 'globex-site', 'support_email': 'help@globex.test',
                 'iphone_url': 'https://apps.apple.com/app/id9876543210'},
    }


def server():
    """The file of a company that runs its own Macs with the apps of a publisher: the relay, and nothing else."""
    return {'relay': {'url': 'https://relay.globex.test', 'public_pages_domain': 'globexpages.test'}}


class Source(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root, self.home = Path(self.folder.name) / 'root', Path(self.folder.name) / 'home'
        (self.home / '.config/coconuts').mkdir(parents=True)
        self.root.mkdir()

    def source(self, environ=None):
        return company.source(environ or {}, self.root, self.home)

    def test_a_fresh_clone_has_the_example_company(self):
        self.assertEqual(self.source(), company.EXAMPLE)
        self.assertTrue(company.is_example(self.source()))

    def test_each_place_wins_over_the_next(self):
        (self.home / '.config/coconuts/company.json').write_text('{}')
        self.assertEqual(self.source(), self.home / '.config/coconuts/company.json')
        (self.root / 'company.json').write_text('{}')
        self.assertEqual(self.source(), self.root / 'company.json')
        self.assertEqual(self.source({company.ENVIRONMENT: '/somewhere/acme.json'}), Path('/somewhere/acme.json'))

    def test_a_release_refuses_the_example_company(self):
        with self.assertRaisesRegex(company.CompanyError, 'No company is set'):
            company.load(release=True, environ={company.ENVIRONMENT: str(company.EXAMPLE)})
        self.assertEqual(company.load(environ={company.ENVIRONMENT: str(company.EXAMPLE)}), company.read(company.EXAMPLE))

    def test_a_named_file_that_is_missing_fails_and_never_falls_back(self):
        with self.assertRaisesRegex(company.CompanyError, 'nothing.json'):
            company.load(environ={company.ENVIRONMENT: str(self.root / 'nothing.json')})


class Schema(unittest.TestCase):
    def problems(self, change):
        value = other()
        change(value)
        return company.problems(value, json.loads(company.SCHEMA.read_text()))

    def test_the_example_and_another_company_fit(self):
        self.assertEqual(company.read(company.EXAMPLE)['publisher'], 'Acme, Inc.')
        self.assertEqual(self.problems(lambda value: None), [])

    def test_a_wrong_file_says_what_is_wrong(self):
        self.assertEqual(self.problems(lambda value: value.pop('relay')), ['company.relay is missing'])
        self.assertEqual(self.problems(lambda value: value['links'].update(colour='red')), ['company.links.colour is not a known key'])
        self.assertIn('company.apple_team_id does not match', self.problems(lambda value: value.update(apple_team_id='short'))[0])
        self.assertIn('company.relay.url', self.problems(lambda value: value['relay'].update(url='https://relay.example/'))[0])
        self.assertEqual(self.problems(lambda value: value.update(bundle_ids='one')), ['company.bundle_ids must be an object'])
        # A quote or a backslash in a value would break out of the string that render() writes.
        self.assertTrue(self.problems(lambda value: value.update(publisher='A "quoted" name')))
        # A line break at the end would break the line of $GITHUB_ENV that carries the value.
        self.assertTrue(self.problems(lambda value: value.update(publisher='Globex Corporation\n')))
        self.assertTrue(self.problems(lambda value: value.update(apple_team_id='Z9Y8X7W6V5\n')))

    def test_a_file_that_does_not_fit_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'company.json'
            path.write_text(json.dumps({'publisher': 'Globex'}))
            with self.assertRaisesRegex(company.CompanyError, 'does not fit company.schema.json'):
                company.read(path)
            path.write_text('{')
            with self.assertRaisesRegex(company.CompanyError, 'is not JSON'):
                company.read(path)


class Render(unittest.TestCase):
    def test_the_example_company_changes_no_byte(self):
        example = company.read(company.EXAMPLE)
        for name in company.FILES:
            text = (ROOT / name).read_text()
            self.assertEqual(company.render(name, text, example), text, name)

    def test_app_json_gets_the_id_and_the_key_and_keeps_each_other_byte(self):
        text = (ROOT / 'exact/app.json').read_text()
        for variant, identifier in (('exact', 'org.globex.work.exact'), ('phone', 'org.globex.work')):
            rendered = company.render('exact/app.json', text, other(), variant)
            app = json.loads(rendered)
            self.assertEqual((app['id'], app['app']['id']), (identifier, identifier))
            self.assertEqual(app['deploy']['signing']['keys'], {'coconut': '7yJmbOTSyKjyaqiRgxt7KQnXIMHM351qO/WrYKB1qC8='})
            back = rendered.replace(identifier, 'com.acme.coconuts.exact').replace(
                '7yJmbOTSyKjyaqiRgxt7KQnXIMHM351qO/WrYKB1qC8=', 'Z1oN1Pv1LVuqqe3GAzrr1LGlzD9sX5L+F/2uLT16Qhs=')
            self.assertEqual(back, text)

    def test_each_worker_gets_the_values_of_the_company(self):
        links = tomllib.loads(company.render_file('links/wrangler.toml', other()))
        self.assertEqual(links['name'], 'globex-links')
        self.assertEqual(links['routes'], [{'pattern': 'https://join.globex.test/*', 'zone_name': 'globex.test'}])
        self.assertEqual(links['vars'], {
            'APP_BUNDLE_ID': 'org.globex.work', 'MAC_BUNDLE_ID': 'org.globex.work.mac', 'APPLE_TEAM_ID': 'Z9Y8X7W6V5',
            'LINKS_HOST': 'join.globex.test', 'DOWNLOAD_URL': 'https://updates.globex.test/mac/download'})
        self.assertEqual(links['services'], [{'binding': 'RELAY', 'service': 'globex-relay'}])
        relay = tomllib.loads(company.render_file('relay/wrangler.toml', other()))
        self.assertEqual((relay['name'], relay['account_id']), ('globex-relay', '1234567890abcdef1234567890abcdef'))
        self.assertEqual(relay['routes'], [{'pattern': '*.globexpages.test/*', 'zone_name': 'globexpages.test'}])
        self.assertEqual({key: relay['vars'][key] for key in ('APP_BUNDLE_ID', 'APP_BUNDLE_IDS', 'APPLE_TEAM_ID', 'PUBLIC_DOMAIN')},
                         {'APP_BUNDLE_ID': 'org.globex.work', 'APP_BUNDLE_IDS': 'org.globex.work,org.globex.work.exact',
                          'APPLE_TEAM_ID': 'Z9Y8X7W6V5', 'PUBLIC_DOMAIN': 'globexpages.test'})
        updates = tomllib.loads(company.render_file('updates/wrangler.toml', other()))
        self.assertEqual((updates['name'], updates['account_id']), ('globex-updates', '1234567890abcdef1234567890abcdef'))

    def test_no_value_of_the_example_company_is_left_in_what_a_tool_reads(self):
        for name in company.FILES:
            rendered = company.render_file(name, other())
            read_by_tool = '\n'.join(line for line in rendered.splitlines() if not line.lstrip().startswith(('#', '//')))
            # The fixture of the app has a company with the name Acme, which is no value of the company file.
            left = r'acme\.example' if name == 'exact/app.ts' else r'acme|a1b2c3d4e5|0{32}'
            self.assertNotRegex(read_by_tool.lower(), left, name)

    def test_a_value_that_is_not_in_files_fails_the_render(self):
        text = (ROOT / 'updates/wrangler.toml').read_text() + '\n[vars]\nMAC_BUNDLE_ID = "com.acme.coconuts.mac"\n'
        with self.assertRaisesRegex(company.CompanyError, "still holds 'com.acme.coconuts'"):
            company.render('updates/wrangler.toml', text, other())

    def test_a_file_that_lost_an_example_value_fails_the_render(self):
        text = (ROOT / 'exact/app.json').read_text().replace('com.acme.coconuts.exact', 'org.globex.work')
        with self.assertRaisesRegex(company.CompanyError, 'does not hold the example value of app_json_id'):
            company.render('exact/app.json', text, other())

    def test_a_company_may_share_a_value_with_the_example(self):
        value = other()
        value['relay']['worker'] = 'acme-coconuts-relay'
        self.assertEqual(tomllib.loads(company.render_file('relay/wrangler.toml', value))['name'], 'acme-coconuts-relay')


class Commands(unittest.TestCase):
    """The commands on a copy of the files, so a test never changes exact/app.json of the checkout."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        for name in ('scripts/company.py', 'scripts/exact-own-id.sh', 'company.example.json', 'company.schema.json', *company.FILES):
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_bytes((ROOT / name).read_bytes())
        self.file = self.root / 'globex.json'
        self.file.write_text(json.dumps(other()))
        self.app = self.root / 'exact/app.json'

    def run_tool(self, *arguments, company_file=True, **environment):
        base = {key: value for key, value in os.environ.items()
                if key not in (company.ENVIRONMENT, 'GITHUB_ACTIONS', 'COCONUT_EXACT_VARIANT', 'COCONUT_EXACT_BUNDLE_ID')}
        base['HOME'] = str(self.root / 'home')
        if company_file:
            base[company.ENVIRONMENT] = str(self.file)
        return subprocess.run([sys.executable, str(self.root / 'scripts/company.py'), *arguments], capture_output=True,
                              text=True, env={**base, **environment})

    def seen(self, **environment):
        """The id of app.json while a command runs, and the result of the tool."""
        show = [sys.executable, '-c', 'import json; print(json.load(open("exact/app.json"))["app"]["id"])']
        before = self.app.read_bytes()
        result = subprocess.run([sys.executable, str(self.root / 'scripts/company.py'), 'exact', '--', *show],
                                capture_output=True, text=True, cwd=self.root,
                                env={**os.environ, 'HOME': str(self.root / 'home'), 'GITHUB_ACTIONS': '',
                                     'COCONUT_EXACT_VARIANT': '', 'COCONUT_EXACT_BUNDLE_ID': '',
                                     company.ENVIRONMENT: str(self.file), **environment})
        self.assertEqual(self.app.read_bytes(), before, 'app.json is put back')
        return result.stdout.strip(), result

    def test_check_says_where_the_company_is_from(self):
        self.assertIn(f'The company is Globex Corporation, from {self.file}', self.run_tool('check', '--release').stdout)
        fresh = self.run_tool('check', company_file=False)
        self.assertEqual(fresh.returncode, 0, fresh.stderr)
        self.assertIn('the example of company.example.json', fresh.stdout)

    def test_a_file_may_have_a_key_of_a_later_commit(self):
        self.file.write_text(json.dumps({**other(), 'play_store_id': '1234567890'}))
        result = self.run_tool('check', '--release')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('This commit does not read: play_store_id.', result.stdout)

    def test_a_release_without_a_company_fails_with_one_line(self):
        for arguments in (('check', '--release'), ('github-env',), ('render', 'updates/wrangler.toml')):
            result = self.run_tool(*arguments, company_file=False)
            self.assertEqual(result.returncode, 1, arguments)
            self.assertEqual(len(result.stderr.strip().splitlines()), 1, result.stderr)
            self.assertIn('No company is set', result.stderr)
        self.assertFalse((self.root / 'updates/wrangler.company.toml').exists())

    def test_github_masks_hide_each_value_of_the_company_and_none_of_the_example(self):
        example = company.read(company.EXAMPLE)
        mine = json.loads(json.dumps(example))
        mine['publisher'] = 'Juno Works, Inc.'
        mine['apple_team_id'] = 'JUNO123456'
        mine['relay']['url'] = 'https://push.juno.example'
        found = company.masks(mine, example)
        for text in ('Juno Works, Inc.', 'JUNO123456', 'https://push.juno.example'):
            self.assertIn(text, found)
        # A value made from two of them, as the signing identity is, hides whole, before its parts.
        whole = company.values(mine)['developer_id']
        self.assertIn(whole, found)
        self.assertLess(found.index(whole), found.index('JUNO123456'))
        self.assertEqual(company.masks(example, example), [])
        self.assertTrue(all(len(text) >= company.MASK_FROM for text in found))
        self.assertFalse(set(found) & {str(text) for text in company._leaves(example)})

    def test_the_step_of_the_company_hides_the_values_before_it_names_one(self):
        text = (ROOT / '.github/actions/company/action.yml').read_text()
        self.assertLess(text.index('company.py" github-masks'), text.index('company.py" check --release'))
        self.assertLess(text.index('company.py" github-masks'), text.index('company.py" github-env'))

    def test_github_env_names_the_signing_identity(self):
        self.assertEqual(self.run_tool('github-env').stdout.splitlines(), [
            'COMPANY_PUBLISHER=Globex Corporation', 'COMPANY_APPLE_TEAM_ID=Z9Y8X7W6V5',
            'COMPANY_DEVELOPER_ID=Developer ID Application: Globex Corporation (Z9Y8X7W6V5)'])

    def test_get_prints_one_value(self):
        self.assertEqual(self.run_tool('get', 'relay_url').stdout, 'https://relay.globex.test\n')
        self.assertEqual(self.run_tool('get', 'app_json_id', '--variant', 'phone').stdout, 'org.globex.work\n')
        self.assertEqual(self.run_tool('get', 'nothing').returncode, 1)

    def test_render_writes_the_file_of_the_company_next_to_the_committed_one(self):
        committed = (self.root / 'links/wrangler.toml').read_bytes()
        result = self.run_tool('render', 'links/wrangler.toml')
        target = self.root / 'links/wrangler.company.toml'
        self.assertEqual(Path(result.stdout.strip()).resolve(), target.resolve())
        self.assertEqual(tomllib.loads(target.read_text())['name'], 'globex-links')
        self.assertEqual((self.root / 'links/wrangler.toml').read_bytes(), committed)
        self.assertEqual(self.run_tool('render', 'exact/app.json').returncode, 1)

    def test_exact_runs_a_command_with_the_app_of_the_company_and_puts_the_file_back(self):
        self.assertEqual(self.seen()[0], 'org.globex.work.exact')
        self.assertEqual(self.seen(COCONUT_EXACT_VARIANT='phone')[0], 'org.globex.work')
        self.assertEqual(self.seen(COCONUT_EXACT_BUNDLE_ID='com.example.mine')[0], 'com.example.mine')
        self.assertEqual(self.seen(COCONUT_EXACT_BUNDLE_ID='not an id')[1].returncode, 1)

    def test_exact_gives_the_app_the_relay_of_the_company_and_puts_the_file_back(self):
        app = self.root / 'exact/app.ts'
        before = app.read_bytes()
        show = f'import re; print(re.findall(r\'^const RELAY\\w* = "(.+)";$\', open({str(app)!r}).read(), re.M))'
        result = self.run_tool('exact', '--', sys.executable, '-c', show)
        self.assertEqual(result.stdout.strip(), "['https://relay.globex.test', 'wss://relay.globex.test']")
        self.assertEqual(app.read_bytes(), before)
        self.assertIn(b'const RELAY = "https://coconuts-relay.acme.example";', before)

    def test_exact_gives_the_status_of_the_command_and_puts_the_file_back_after_a_failure(self):
        before = self.app.read_bytes()
        result = self.run_tool('exact', '--', sys.executable, '-c', 'import sys; sys.exit(7)')
        self.assertEqual(result.returncode, 7)
        self.assertEqual(self.app.read_bytes(), before)

    def test_on_github_a_build_never_carries_the_example_company(self):
        local, result = self.seen(**{company.ENVIRONMENT: ''})
        self.assertEqual((local, result.returncode), ('com.acme.coconuts.exact', 0))
        hosted, result = self.seen(**{company.ENVIRONMENT: '', 'GITHUB_ACTIONS': 'true'})
        self.assertEqual((hosted, result.returncode), ('', 1))
        self.assertIn('No company is set', result.stderr)


class Repository(unittest.TestCase):
    def test_the_real_company_is_not_in_the_repository(self):
        ignored = subprocess.run(['git', '-C', str(ROOT), 'check-ignore', 'company.json', 'links/wrangler.company.toml'],
                                 capture_output=True, text=True).stdout.split()
        self.assertEqual(ignored, ['company.json', 'links/wrangler.company.toml'])
        tracked = subprocess.run(['git', '-C', str(ROOT), 'ls-files', 'company.json', '*wrangler.company.toml'],
                                 capture_output=True, text=True).stdout
        self.assertEqual(tracked, '')

    def test_each_release_workflow_loads_the_company_before_it_builds(self):
        for name in ('exact-testflight.yml', 'exact-updates.yml', 'exact-mac.yml', 'mac-release.yml'):
            text = (ROOT / '.github/workflows' / name).read_text()
            self.assertIn('uses: ./.github/actions/company', text, name)
            self.assertIn('json: ${{ secrets.COCONUTS_COMPANY_JSON || vars.COCONUTS_COMPANY_JSON }}', text, name)
            self.assertNotIn('json: ${{ vars.COCONUTS_COMPANY_JSON }}', text, name)
            jobs = text[text.index('\njobs:'):]
            builds = [jobs.index(build) for build in ('exact-own-id.sh', 'company.py exact', 'mac_app.py build') if build in jobs]
            self.assertLess(jobs.index('uses: ./.github/actions/company'), min(builds), name)

    def test_each_job_that_reads_a_value_of_the_company_loads_it_first(self):
        # The feed that the plan of a Mac release reads, and the app of App Store Connect, are values of the company.
        for name, reads in (('mac-release.yml', 'mac_feed.py latest-build'), ('app-store.yml', 'scripts/appstore.py "$')):
            jobs = (ROOT / '.github/workflows' / name).read_text()
            jobs = jobs[jobs.index('\njobs:'):]
            self.assertLess(jobs.index('uses: ./.github/actions/company'), jobs.index(reads), name)



def run_python(program, cwd, **environment):
    """A script of an install, as its own process with a scratch HOME."""
    return subprocess.run([sys.executable, '-c', program], cwd=cwd, capture_output=True, text=True,
                          env={'PATH': os.environ['PATH'], **environment})


class ServerAndPublisher(unittest.TestCase):
    """A company that runs its own Macs with the standard app fills in the relay only. A publisher fills in each key."""

    def write(self, value):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / 'company.json'
        path.write_text(json.dumps(value))
        return path

    def test_the_file_of_a_server_fits_and_gives_the_relay(self):
        found = company.values(company.read(self.write(server())))
        self.assertEqual(found['relay_url'], 'https://relay.globex.test')
        self.assertEqual(found['pages_domain'], 'globexpages.test')

    def test_a_server_needs_no_key_of_an_app(self):
        self.assertEqual(company.problems(server(), json.loads(company.SCHEMA.read_text())), [])
        self.assertEqual(json.loads(company.SCHEMA.read_text())['required'], ['relay'])

    def test_a_build_says_in_one_line_what_the_file_of_a_server_lacks(self):
        path = self.write(server())
        with self.assertRaisesRegex(company.CompanyError, 'describes a server only.*bundle_ids.*mac'):
            company.load(publisher=True, environ={company.ENVIRONMENT: str(path)})
        with self.assertRaisesRegex(company.CompanyError, 'no value for mac_id'):
            company.values(server())['mac_id']

    def test_the_example_and_another_company_have_each_key_of_a_publisher(self):
        self.assertEqual(company.missing_for_publisher(company.read(company.EXAMPLE)), [])
        self.assertEqual(company.missing_for_publisher(other()), [])
        self.assertIn('relay.worker', company.missing_for_publisher(server()))

    def test_the_example_company_is_known_by_its_host(self):
        self.assertTrue(company.made_up(company.read(company.EXAMPLE)))
        self.assertFalse(company.made_up(other()))
        self.assertFalse(company.made_up(server()))
        with self.assertRaisesRegex(company.CompanyError, 'example company'):
            company.refuse_example(company.read(company.EXAMPLE), 'A deploy')
        company.refuse_example(other(), 'A deploy')


class Readers(unittest.TestCase):
    """The service, host.py and the Swift code read the company without scripts/company.py. Each has the example
    company as its fallback, and the three agree with company.example.json."""

    def test_each_fallback_is_the_example_company(self):
        example = company.read(company.EXAMPLE)
        sys.path.insert(0, str(ROOT / 'backend'))
        from coconut import company as service
        import host
        self.assertEqual(service.EXAMPLE['relay'], {key: example['relay'][key] for key in ('url', 'public_pages_domain')})
        self.assertEqual(host.EXAMPLE_COMPANY, {'label_prefix': example['mac']['label_prefix'], 'relay': example['relay']['url']})
        swift = (ROOT / 'mac/Sources/CoconutKit/Company.swift').read_text()
        for value in (example['bundle_ids']['mac'], example['mac']['label_prefix'], example['relay']['url'],
                      example['site']['iphone_url']):
            self.assertIn(f'"{value}"', swift)

    def install(self, value=None):
        """A folder with the layout of an install: the scripts, the service reader and, with a value, a company file."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name) / 'install'
        for name in ('scripts/host.py', 'backend/coconut/company.py', 'company.example.json'):
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_bytes((ROOT / name).read_bytes())
        (root / 'backend/coconut/__init__.py').write_text('')
        if value is not None:
            (root / 'company.json').write_text(json.dumps(value))
        return root

    def host(self, root, **environment):
        result = run_python('import host, json; print(json.dumps([host.LOGIN_ITEM_LABEL, host.TUNNEL_LABEL, host.deployment()]))',
                            root / 'scripts', HOME=str(root.parent), **environment)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def service(self, root):
        result = run_python('from coconut import company; import json; print(json.dumps([company.relay_url("."), '
                            'company.pages_domain(), company.made_up(), company.describe(".")]))',
                            root / 'backend', HOME=str(root.parent))
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_an_install_reads_the_company_file_of_its_folder(self):
        root = self.install(other())
        self.assertEqual(self.host(root), ['org.globex.work.run.service', 'org.globex.work.run.tunnel',
                                           {'label_prefix': 'org.globex.work.run', 'relay': 'https://relay.globex.test', 'example': False}])
        relay, domain, example, line = self.service(root)
        self.assertEqual((relay, domain, example), ('https://relay.globex.test', 'globexpages.test', False))
        self.assertIn('The relay is https://relay.globex.test.', line)

    def test_an_install_without_a_file_is_the_example_company(self):
        root = self.install()
        labels = self.host(root)
        self.assertEqual(labels[0], 'com.acme.coconuts.login.service')
        self.assertTrue(labels[2]['example'])
        relay, domain, example, line = self.service(root)
        self.assertEqual((relay, domain, example), ('https://coconuts-relay.acme.example', 'pages.acme.example', True))
        self.assertIn('this is the example company', line)

    def test_a_file_that_is_wrong_gives_the_example_company_and_the_service_says_why(self):
        root = self.install()
        (root / 'company.json').write_text('{"relay": {"url": "ftp://nothing"}}')
        self.assertTrue(self.host(root)[2]['example'])
        self.assertIn('is not a company file', self.service(root)[3])

    def test_the_named_file_wins_for_the_host_script_of_an_update(self):
        # scripts/deploy.py runs the host.py of the new package while the folder has no company file yet.
        root = self.install()
        path = root.parent / 'package-company.json'
        path.write_text(json.dumps(other()))
        self.assertEqual(self.host(root, COCONUTS_COMPANY=str(path))[0], 'org.globex.work.run.service')

    def test_a_server_file_has_the_relay_and_the_labels_of_no_app(self):
        labels = self.host(self.install(server()))
        self.assertEqual(labels[2], {'label_prefix': 'com.acme.coconuts.login', 'relay': 'https://relay.globex.test', 'example': False})

    def test_the_example_company_gets_no_login_service(self):
        root = self.install()
        result = subprocess.run([sys.executable, str(root / 'scripts/host.py'), 'install-service'], capture_output=True,
                                text=True, env={'PATH': os.environ['PATH'], 'HOME': str(root.parent)})
        self.assertEqual(result.returncode, 1)
        self.assertEqual(len(result.stderr.strip().splitlines()), 1, result.stderr)
        self.assertIn('example company', result.stderr)
        self.assertFalse((root.parent / 'Library').exists())


class Install(unittest.TestCase):
    """scripts/deploy.py: which package may become the Coconuts of a Mac."""

    def setUp(self):
        import deploy
        self.deploy = deploy
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)

    def package(self, value):
        files = {} if value is None else {'company.json': json.dumps(value).encode()}
        return self.deploy.Package(files=files, hashes={}, package_id='0' * 64)

    def test_a_package_of_the_example_company_installs_only_as_a_preview(self):
        example = company.read(company.EXAMPLE)
        with self.assertRaisesRegex(self.deploy.DeployError, 'example company'):
            self.deploy.check_company(self.package(example), self.root, False)
        self.deploy.check_company(self.package(example), self.root, True)

    def test_a_package_without_a_company_file_is_refused(self):
        with self.assertRaisesRegex(self.deploy.DeployError, 'no company file'):
            self.deploy.check_company(self.package(None), self.root, False)

    def test_a_package_of_a_company_installs_and_updates_its_own_install(self):
        self.deploy.check_company(self.package(other()), self.root, False)
        (self.root / 'company.json').write_text(json.dumps(other()))
        self.deploy.check_company(self.package(other()), self.root, False)

    def test_a_package_of_another_company_never_replaces_an_install(self):
        (self.root / 'company.json').write_text(json.dumps(other()))
        third = copy.deepcopy(other())
        third['mac']['label_prefix'] = 'com.initech.work'
        with self.assertRaisesRegex(self.deploy.DeployError, 'another company'):
            self.deploy.check_company(self.package(third), self.root, False)

    def test_a_company_may_move_its_relay_with_an_update(self):
        (self.root / 'company.json').write_text(json.dumps(other()))
        moved = copy.deepcopy(other())
        moved['relay']['url'] = 'https://relay2.globex.test'
        self.deploy.check_company(self.package(moved), self.root, False)

    def test_the_company_file_is_a_path_of_the_package(self):
        for name in ('company.json', 'company.example.json', 'company.schema.json'):
            self.assertTrue(self.deploy.allowed_path(name), name)
        self.assertFalse(self.deploy.allowed_path('company.real.json'))


class Rendered(unittest.TestCase):
    """What is built or served with the values of the company, outside of the files of the first tools."""

    def test_the_install_script_gets_the_feed_the_id_and_the_team(self):
        script = company.render_file('updates/install.sh', other())
        for line in ('UPDATES_URL="https://updates.globex.test"', 'BUNDLE_ID="org.globex.work.mac"', 'TEAM_ID="Z9Y8X7W6V5"'):
            self.assertIn(line + '\n', script)
        self.assertEqual(subprocess.run(['bash', '-n'], input=script, text=True).returncode, 0)

    def test_the_install_script_of_the_example_company_installs_nothing(self):
        with tempfile.TemporaryDirectory() as home:
            result = subprocess.run(['bash', str(ROOT / 'updates/install.sh')], capture_output=True, text=True,
                                    env={'PATH': '/usr/bin:/bin', 'HOME': home, 'COCONUT_APP_FOLDERS': home})
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stderr.strip(), 'Coconuts: This is the install script of the example company. Use the '
                             'install command of your company (docs/company.md).')
            self.assertEqual(os.listdir(home), [])

    def test_a_guide_gets_the_values_of_the_company_the_longest_first(self):
        text = ('curl -fsSL https://coconuts-updates.acme.example/install | bash; com.acme.coconuts.mac, '
                'com.acme.coconuts.login.service and com.acme.coconuts; team A1B2C3D4E5')
        self.assertEqual(company.render_text(text, other()),
                         'curl -fsSL https://updates.globex.test/install | bash; org.globex.work.mac, '
                         'org.globex.work.run.service and org.globex.work; team Z9Y8X7W6V5')
        self.assertEqual(company.render_text(text, company.read(company.EXAMPLE)), text)

    def test_the_guides_of_the_repository_name_the_example_install_command(self):
        example = company.values(company.read(company.EXAMPLE))
        for name in ('README.md', 'skills/coconut/references/pairing.md', 'docs/install-and-update.md'):
            self.assertIn(f'curl -fsSL {example["install_url"]} | bash', (ROOT / name).read_text(), name)

    def test_the_helper_of_the_company_log_compiles_the_host_of_the_company(self):
        with tempfile.TemporaryDirectory() as scratch:
            paths = company.sources([ROOT / 'scripts/team-helper.swift', ROOT / 'tunnel/TeamLog.swift'], Path(scratch), other())
            self.assertEqual(paths[0], ROOT / 'scripts/team-helper.swift')
            self.assertIn('static let webHost = "join.globex.test"', paths[1].read_text())
            # The file of a server without `links.host`: the helper still compiles, from the committed file.
            self.assertEqual(company.sources([ROOT / 'tunnel/TeamLog.swift'], Path(scratch), server()), [ROOT / 'tunnel/TeamLog.swift'])
            hosted = company.sources([ROOT / 'tunnel/TeamLog.swift'], Path(scratch), {**server(), 'links': {'host': 'join.globex.test'}})
            self.assertIn('static let webHost = "join.globex.test"', hosted[0].read_text())
            same = company.sources([ROOT / 'tunnel/TeamLog.swift'], Path(scratch), company.read(company.EXAMPLE))
            self.assertEqual(same[0].read_text(), (ROOT / 'tunnel/TeamLog.swift').read_text())

    def test_the_site_gets_the_values_of_the_company_and_the_two_files_of_a_deployment(self):
        import company_site
        with tempfile.TemporaryDirectory() as folder:
            config = company_site.build(Path(folder) / 'site', other())
            site = config.parent
            self.assertEqual(tomllib.loads(config.read_text())['name'], 'globex-site')
            self.assertIn('mailto:help@globex.test', (site / 'privacy.html').read_text())
            self.assertIn('https://work.globex.test/og.jpg', (site / 'index.html').read_text())
            self.assertEqual((site / '_redirects').read_text(), '/iphone https://apps.apple.com/app/id9876543210 302\n'
                             '/install https://updates.globex.test/install 302\n')
            self.assertEqual(json.loads((site / 'server.json').read_text()), {**server(), 'links': {'host': 'join.globex.test'}})
            self.assertEqual(company.read(site / 'server.json')['relay'], server()['relay'])
            for name in ('index.html', 'privacy.html', '_redirects', 'server.json', 'wrangler.toml'):
                self.assertNotIn('acme', (site / name).read_text().lower().replace('acme.workcoconut', ''), name)

    def test_the_site_of_the_example_company_is_never_deployed(self):
        result = subprocess.run([sys.executable, str(ROOT / 'scripts/company_site.py'), 'deploy', '--output',
                                 str(Path(tempfile.mkdtemp()) / 'site')], capture_output=True, text=True,
                                env={**os.environ, company.ENVIRONMENT: str(company.EXAMPLE)})
        self.assertEqual(result.returncode, 1)
        self.assertIn('example company', result.stderr)

    def test_an_android_build_needs_the_firebase_file_of_its_company(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'company.json'
            self.assertIsNone(company.firebase_file(company.read(company.EXAMPLE), ['bun', 'exact.mjs', 'android'], path))
            self.assertIsNone(company.firebase_file(other(), ['bun', 'exact.mjs', 'ios'], path))
            with self.assertRaisesRegex(company.CompanyError, 'needs the Firebase file of your company'):
                company.firebase_file(other(), ['bun', 'exact.mjs', 'android'], path)
            (Path(folder) / 'google-services.json').write_text('{"project_info": {}}')
            self.assertEqual(company.firebase_file(other(), ['bun', 'exact.mjs', 'android'], path), b'{"project_info": {}}')

    def test_the_firebase_file_of_the_repository_is_the_stand_in_of_the_example(self):
        stand_in = json.loads((ROOT / company.FIREBASE).read_text())
        example = company.read(company.EXAMPLE)
        self.assertEqual(stand_in['client'][0]['client_info']['android_client_info']['package_name'], example['bundle_ids']['exact'])
        self.assertEqual(stand_in['project_info']['project_id'], 'acme-coconuts-example')

    def test_the_listing_names_the_review_page_of_the_company(self):
        import appstore
        self.assertIn('https://join.globex.test/review', appstore.listing_text(other())['reviewNotes'])
        self.assertEqual(appstore.listing_text(company.read(company.EXAMPLE)), json.loads(appstore.LISTING.read_text()))


if __name__ == '__main__':
    unittest.main()
