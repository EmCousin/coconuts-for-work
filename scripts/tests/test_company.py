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
        'relay': {'url': 'https://relay.globex.example', 'worker': 'globex-relay', 'public_pages_domain': 'globexpages.example'},
        'links': {'host': 'join.globex.example', 'zone': 'globex.example', 'worker': 'globex-links'},
        'updates': {'url': 'https://updates.globex.example', 'worker': 'globex-updates'},
        'exact_updates': {'public_key': '7yJmbOTSyKjyaqiRgxt7KQnXIMHM351qO/WrYKB1qC8='},
    }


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
        self.assertEqual(self.problems(lambda value: value.pop('links')), ['company.links is missing'])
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
        self.assertEqual(links['routes'], [{'pattern': 'https://join.globex.example/*', 'zone_name': 'globex.example'}])
        self.assertEqual(links['vars'], {
            'APP_BUNDLE_ID': 'org.globex.work', 'MAC_BUNDLE_ID': 'org.globex.work.mac', 'APPLE_TEAM_ID': 'Z9Y8X7W6V5',
            'LINKS_HOST': 'join.globex.example', 'DOWNLOAD_URL': 'https://updates.globex.example/mac/download'})
        self.assertEqual(links['services'], [{'binding': 'RELAY', 'service': 'globex-relay'}])
        relay = tomllib.loads(company.render_file('relay/wrangler.toml', other()))
        self.assertEqual((relay['name'], relay['account_id']), ('globex-relay', '1234567890abcdef1234567890abcdef'))
        self.assertEqual(relay['routes'], [{'pattern': '*.globexpages.example/*', 'zone_name': 'globexpages.example'}])
        self.assertEqual({key: relay['vars'][key] for key in ('APP_BUNDLE_ID', 'APP_BUNDLE_IDS', 'APPLE_TEAM_ID', 'PUBLIC_DOMAIN')},
                         {'APP_BUNDLE_ID': 'org.globex.work', 'APP_BUNDLE_IDS': 'org.globex.work,org.globex.work.exact',
                          'APPLE_TEAM_ID': 'Z9Y8X7W6V5', 'PUBLIC_DOMAIN': 'globexpages.example'})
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
        self.file.write_text(json.dumps({**other(), 'app_store_id': '1234567890'}))
        result = self.run_tool('check', '--release')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('This commit does not read: app_store_id.', result.stdout)

    def test_a_release_without_a_company_fails_with_one_line(self):
        for arguments in (('check', '--release'), ('github-env',), ('render', 'updates/wrangler.toml')):
            result = self.run_tool(*arguments, company_file=False)
            self.assertEqual(result.returncode, 1, arguments)
            self.assertEqual(len(result.stderr.strip().splitlines()), 1, result.stderr)
            self.assertIn('No company is set', result.stderr)
        self.assertFalse((self.root / 'updates/wrangler.company.toml').exists())

    def test_github_env_names_the_signing_identity(self):
        self.assertEqual(self.run_tool('github-env').stdout.splitlines(), [
            'COMPANY_PUBLISHER=Globex Corporation', 'COMPANY_APPLE_TEAM_ID=Z9Y8X7W6V5',
            'COMPANY_DEVELOPER_ID=Developer ID Application: Globex Corporation (Z9Y8X7W6V5)'])

    def test_get_prints_one_value(self):
        self.assertEqual(self.run_tool('get', 'relay_url').stdout, 'https://relay.globex.example\n')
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
        self.assertEqual(result.stdout.strip(), "['https://relay.globex.example', 'wss://relay.globex.example']")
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
            self.assertIn('json: ${{ vars.COCONUTS_COMPANY_JSON }}', text, name)
            jobs = text[text.index('\njobs:'):]
            builds = [jobs.index(build) for build in ('exact-own-id.sh', 'company.py exact', 'mac_app.py build') if build in jobs]
            self.assertLess(jobs.index('uses: ./.github/actions/company'), min(builds), name)


if __name__ == '__main__':
    unittest.main()
