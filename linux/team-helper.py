#!/usr/bin/env python3
"""One-shot JSON interface of the company log helper on Linux."""
import json
import sys
from pathlib import Path

from team_log import run

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import company


def main():
    try:
        request = json.load(sys.stdin)
        if not isinstance(request, dict):
            raise ValueError
        deployment = company.installed()
        links = deployment.get('links') or {}
        links_host = links.get('host') or company.read(company.EXAMPLE)['links']['host']
        answer = run(request, links_host)
    except (KeyError, TypeError, ValueError):
        answer = {'error': 'malformed'}
    json.dump(answer, sys.stdout, separators=(',', ':'))


if __name__ == '__main__':
    main()
