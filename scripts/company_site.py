#!/usr/bin/env python3
"""Build and deploy the public site of a deployment (site/) with the values of its company file.

The files of site/ hold the example company (company.example.json): the address of the site, the mail address of the
privacy page, where /iphone goes, and the account and the name of the Worker. This script writes a copy of the folder
with the values of the company (docs/company.md) and adds two things that only a deployment has:

  /install       a redirect to the install script of its updates, so `curl -fsSL <site>/install | bash` is its one-line
                 install of Coconut.app
  /server.json   the values of a server (`relay.url`, `relay.public_pages_domain`, `links.host`): what the company
                 file of a company holds that runs its own Macs with the apps of this publisher

    company_site.py build [--output <folder>]    write the site of the company, by default into build/site
    company_site.py deploy [--output <folder>]   build, then `wrangler deploy` that folder. It refuses the example company.

qr.svg is a picture of the address of /iphone of one site. A company with another site draws its own.
"""
from __future__ import annotations

from pathlib import Path
import argparse
import json
import shutil
import subprocess
import sys

import company as companies

ROOT = companies.ROOT
SITE = ROOT / 'site'
# The text files, and the values of the example company that they hold, by their name in company.values().
TEXT = {
    'index.html': ('site_url',),
    'privacy.html': ('support_email',),
    '_redirects': ('iphone_url',),
}
# The Wrangler version of the relay (relay/package.json).
WRANGLER = 'wrangler@4.130.0'


def render(name: str, text: str, company: dict, example: dict | None = None) -> str:
    """The text of a file of TEXT with the values of the company. It fails when the file lost an example value."""
    old = companies.values(companies.read(companies.EXAMPLE) if example is None else example)
    new = companies.values(company)
    for field in TEXT[name]:
        if old[field] not in text:
            raise companies.CompanyError(f'site/{name} does not hold the example value of {field} ({old[field]}).')
        text = text.replace(old[field], new[field])
    return text


def server_file(company: dict) -> str:
    """What a company with its own Macs and the apps of this publisher puts in its company file."""
    relay = company['relay']
    return json.dumps({'relay': {'url': relay['url'], 'public_pages_domain': relay['public_pages_domain']},
                       'links': {'host': company['links']['host']}}, indent=2) + '\n'


def build(output: Path, company: dict) -> Path:
    """Write the site of the company into `output`, which this replaces. Return the Wrangler file in it."""
    if output.exists():
        shutil.rmtree(output)
    shutil.copytree(SITE, output)
    for name in TEXT:
        (output / name).write_text(render(name, (SITE / name).read_text(encoding='utf-8'), company), encoding='utf-8')
    with (output / '_redirects').open('a', encoding='utf-8') as redirects:
        redirects.write(f'/install {companies.values(company)["install_url"]} 302\n')
    (output / 'server.json').write_text(server_file(company), encoding='utf-8')
    config = output / 'wrangler.toml'
    config.write_text(companies.render_file('site/wrangler.toml', company), encoding='utf-8')
    return config


def main(arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n', 1)[0])
    parser.add_argument('command', choices=['build', 'deploy'])
    parser.add_argument('--output', type=Path, default=ROOT / 'build/site')
    options = parser.parse_args(arguments)
    try:
        company = companies.load(publisher=True)
        if options.command == 'deploy':
            companies.refuse_example(company, 'A deploy of the site')
        config = build(options.output.resolve(), company)
    except companies.CompanyError as error:
        print(f'company: {error}', file=sys.stderr)
        return 1
    print(config.parent)
    if options.command == 'deploy':
        return subprocess.run(['npx', '--yes', WRANGLER, 'deploy', '--config', str(config)]).returncode
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
