"""The layout of the app: one plain file, `layout.json`, read and checked here.

The one service of a Mac (the service of the spaces) keeps the layout of each member in the member's own folder,
`<data>/members/<member ID>/layout.json`. The member owns it, and an agent can change it with its own file tools
(skills/coconut/references/layout.md has the format). The app reads it with GET /v1/arrangement and writes it whole
with PUT /v1/arrangement, the routes of a paired phone (team_phone_files.py). Coconuts checks that it is a JSON object of
at most 16 KB; the app reads each field it knows and keeps its default for the rest. No other Mac sees the file.

The GET also answers `space`: the layouts of the space, from the space's file `layout.json` in the folder of the space
(of its own agent), and which of them the member is on. The company sets the layouts, and the only choice of a member
is `layout`, the ID of one of them (space_settings.py, the owner, 2026-12-13). The own `tabs` and `oneBar` of a member's
file of before are read by nothing. There is no layout route of the Mac's own person: the full service, which kept that
file in the folder of the Coconut agent, went on 2026-12-07, and no code reads such a file now.
"""
from __future__ import annotations

import json
import math
import os
import stat
from pathlib import Path

NAME = 'layout.json'
STARTER_LAYOUT = Path(__file__).resolve().parents[2] / 'exact/starter-layout.json'
LIMIT = 16 * 1024


def _finite(text: str) -> float:
    if not math.isfinite(value := float(text)):
        raise ValueError(text)
    return value


def read(path: Path) -> dict:
    """GET /v1/arrangement for the file at `path`: the file as an object, or null when there is none or it is no JSON
    object. Only a regular file of at most LIMIT bytes counts: a link, a folder or a pipe at `path` is an error."""
    try:
        # `open` owns the descriptor of the opener, so it closes it also when it refuses a folder.
        with open(path, 'rb', opener=lambda name, flags: os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK)) as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ValueError(path.name)
            content = stream.read(LIMIT + 1)
        if len(content) > LIMIT:
            raise ValueError(path.name)
        # NaN, Infinity and a number that overflows (1e309) would make the answer no JSON, so they refuse the file.
        value = json.loads(content.decode('utf-8'), parse_constant=_finite, parse_float=_finite)
    except FileNotFoundError:
        return {'arrangement': None}
    except (OSError, ValueError, RecursionError):
        return {'arrangement': None, 'error': f'{path.name} is not a JSON object.'}
    return {'arrangement': value if isinstance(value, dict) else None}


def checked(data: dict) -> tuple[dict, str]:
    """The object of a PUT /v1/arrangement and the text of its file, or 400."""
    from .service_base import ServiceError
    value = data.get('arrangement')
    refused = ServiceError(400, f'Send the arrangement as one JSON object of at most {LIMIT // 1024} KB.')
    if not isinstance(value, dict):
        raise refused
    try:
        # The compact text first: the indented text of a large or deep body is many times larger.
        if len(json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode()) > LIMIT:
            raise refused
        text = json.dumps(value, indent=2, ensure_ascii=False) + '\n'
    except RecursionError:
        raise refused
    if len(text.encode()) > LIMIT:
        raise refused
    return value, text
