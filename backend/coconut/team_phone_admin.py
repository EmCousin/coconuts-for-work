"""`coconuts member`: list the phone members and their phones, and remove one phone or one member.

The command writes the store directly, so it works while the service runs or is stopped, and with the setting
`team-phones` on or off. A removal takes effect at once: the service reads the device of each request from the store
(team_phones.phone_member), so the token of a removed phone answers 401 on the next request, also after the setting
goes off and on again.

- `remove <device ID>` deletes the row of that phone in `devices`, with its push rows (team_phone_push.py). The member
  and the other phones of the member stay.
- `remove <member ID>` deletes the member: the rows of its phones in `devices` with their push rows, its unused codes in
  `pairing`, and its row in `team_phones`. Its chat stays in `team_directs`, and its name in `team_names`, as the record
  of what the agent was told. Nobody can read that chat again: a new pairing makes a new member
  (team_phones.phone_pairing).

When no phone of this Mac has the key of a removed phone any more, the command takes the key out of the list of the
relay sidecar and adds the hash of its relay token to <data>/tunnel/revoked.json (forget_peers). The sidecar starts
again and asks the relay to remove each token in that file (scripts/tunnel-sidecar.swift). The relay ends the open
sockets of that phone with `revoked` and refuses its token after it, so the app forgets the pairing and shows its
pairing screen.
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from secrets import token_hex

from .service_base import TEAM_MODE, folder_mode


# The sidecar keeps at most this many phone keys, and drops the oldest for a new one (tunnel-sidecar.swift, addClient).
RELAY_PHONES = 31


def relay_full(db, root, peer: str | None = None) -> str | None:
    """The refusal of one more phone when the sidecar would drop the key of a phone that is still paired, else None.
    The sidecar has RELAY_PHONES keys in <data>/tunnel/peers.json, and its oldest key belongs to a row of `devices`.
    `peer` is the key of the phone that pairs: a phone that pairs again keeps its place."""
    try:
        peers = json.loads((Path(root) / 'tunnel' / 'peers.json').read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(peers, list) or any(not isinstance(item, dict) for item in peers):
        return None
    if len(peers) < RELAY_PHONES or any(item.get('key') == peer for item in peers):
        return None
    oldest = min(peers, key=lambda item: str(item.get('created', '')))
    row = db.execute('SELECT d.id, COALESCE(p.name, d.name) FROM devices d LEFT JOIN team_phones p '
                     'ON p.member=d.member WHERE d.peer_key=? LIMIT 1', (oldest.get('key'),)).fetchone()
    if row is None:
        return None
    return (f'The relay of this Mac keeps {RELAY_PHONES} phones at most. One more phone would disconnect the oldest '
            f'one, the phone {row[0]} of {row[1]}. Remove it first with coconuts member remove {row[0]}.')


def phones(db) -> list[dict]:
    """The phone members of each space of this Mac, with their phones, oldest first."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='team_phones'").fetchone():
        return []
    members = []
    for space, team, member, name, created in db.execute('''SELECT p.room, r.name, p.member, p.name, p.created_at
            FROM team_phones p LEFT JOIN team_rooms r ON r.room=p.room ORDER BY p.created_at, p.member'''):
        devices = [dict(id=row[0], name=row[1], paired_at=row[2]) for row in db.execute(
            'SELECT id, name, created_at FROM devices WHERE member=? ORDER BY created_at, id', (member,))]
        members.append(dict(team=team, room=space, member=member, name=name, created_at=created, phones=devices))
    return members


def forget_push(db, where: str, value: str) -> None:
    """Delete the push rows of the devices that `where` names (team_phone_push.py), before the devices go. A Mac whose
    setting was never on has no such table."""
    tables = db.execute("SELECT name FROM sqlite_master WHERE name IN ('push_devices', 'push_routes', "
                        "'push_schedules')").fetchall()
    for (table,) in tables:
        db.execute(f'DELETE FROM {table} WHERE device_id IN (SELECT id FROM devices WHERE {where}=?)', (value,))


def remove(db, target: str) -> dict:
    """Remove the phone or the member that `target` names, in one transaction. Return what it deleted. Raise
    LookupError when no phone and no phone member has this ID."""
    db.execute('BEGIN IMMEDIATE')
    try:
        listed = phones(db)
        keys = {key for (key,) in db.execute('SELECT peer_key FROM devices WHERE ? IN (id, member)', (target,)) if key}
        member = next((item for item in listed if item['member'] == target), None)
        if member is not None:
            forget_push(db, 'member', target)
            deleted = {'devices': db.execute('DELETE FROM devices WHERE member=?', (target,)).rowcount,
                       'pairing': db.execute('DELETE FROM pairing WHERE member=?', (target,)).rowcount,
                       'team_phones': db.execute('DELETE FROM team_phones WHERE member=?', (target,)).rowcount}
            result = {'removed': 'member', 'member': target, 'name': member['name'], 'deleted': deleted}
        elif any(phone['id'] == target for item in listed for phone in item['phones']):
            owner = next(item for item in listed if any(phone['id'] == target for phone in item['phones']))
            forget_push(db, 'id', target)
            deleted = {'devices': db.execute('DELETE FROM devices WHERE id=?', (target,)).rowcount}
            result = {'removed': 'phone', 'device': target, 'member': owner['member'], 'name': owner['name'],
                      'deleted': deleted}
        else:
            raise LookupError('No phone and no phone member of this Mac has this ID. Run coconuts member.')
        result['peers'] = sorted(keys - {key for (key,) in db.execute('SELECT peer_key FROM devices')})
        db.execute('COMMIT')
    except BaseException:
        db.execute('ROLLBACK')
        raise
    return result


def forget_peers(root: Path, keys: list[str]) -> None:
    """Take the keys of removed phones out of <data>/tunnel/peers.json, in the format that the sidecar writes. The
    sidecar reads that file only when it starts, so the command then stops the sidecar of this data folder
    (team_phone_relay.stop_left), and the service starts it again within RESTART_SECONDS. With the service stopped,
    the next start reads the file. The file of the revoked tokens keeps each hash: sending one again changes nothing."""
    from .team_phone_relay import stop_left
    path = root / 'tunnel' / 'peers.json'
    try:
        peers = json.loads(path.read_text())
    except (OSError, ValueError):
        return
    if not isinstance(peers, list):
        return
    kept = [item for item in peers if not isinstance(item, dict) or item.get('key') not in keys]
    if len(kept) == len(peers):
        return
    try:
        revoked = json.loads(path.with_name('revoked.json').read_text())
    except (OSError, ValueError):
        revoked = []
    revoked = [h for h in revoked if isinstance(h, str)] if isinstance(revoked, list) else []
    revoked += [item['token_hash'] for item in peers if item not in kept and isinstance(item.get('token_hash'), str)]
    # The newest 64 only: the relay got each older hash at an earlier connection, and the sidecar sends the whole list
    # at each connection, inside the frame limit of the relay.
    write_private(path.with_name('revoked.json'), revoked[-64:])
    write_private(path, kept)
    stop_left(root)


def write_private(path: Path, value) -> None:
    """Write `value` as JSON to `path` in one step, readable by this user only."""
    part = path.with_name(f'.{path.name}.{token_hex(8)}')
    with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), 'w') as stream:
        json.dump(value, stream)
    os.replace(part, path)


def main(arguments: list[str]) -> int:
    """`coconuts member [--json]` and `coconuts member remove <device ID or member ID> [--json]`."""
    parser = argparse.ArgumentParser(prog='coconuts member')
    parser.add_argument('--data-dir', required=True)
    parser.add_argument('action', nargs='?', choices=['remove'])
    parser.add_argument('target', nargs='?')
    parser.add_argument('--json', action='store_true', help='Print the result as JSON.')
    args = parser.parse_args(arguments)
    if (args.action is None) != (args.target is None):
        parser.error('Give remove and one device ID or member ID, or nothing.')
    path = Path(args.data_dir).expanduser() / 'coconut.sqlite3'
    if not path.is_file():
        print(f'Coconuts has no store in {path.parent} yet. Start Coconuts once, then try again.', file=sys.stderr)
        return 1
    with closing(sqlite3.connect(path, timeout=10, isolation_level=None)) as db:
        if folder_mode(db) != TEAM_MODE:
            print('This data folder belongs to an old full Coconuts install, so it has no phones of members.', file=sys.stderr)
            return 1
        if args.action is None:
            listed = phones(db)
            if args.json:
                print(json.dumps({'members': listed}))
            for item in [] if args.json else listed:
                print(f"{item['name']} ({item['team'] or 'a company that this Mac left'}), member ID {item['member']}")
                for phone in item['phones'] or [{'id': None}]:
                    print(f"  phone {phone['id']}: {phone['name']}, paired {phone['paired_at']}" if phone['id']
                          else '  no phone')
            if not listed and not args.json:
                print('This Mac has no phone member.')
            return 0
        try:
            result = remove(db, args.target.strip().lower())
        except LookupError as error:
            print(error, file=sys.stderr)
            return 1
    forget_peers(path.parent, result.pop('peers'))
    if args.json:
        print(json.dumps(result))
    else:
        what = 'the member' if result['removed'] == 'member' else 'a phone of'
        print(f"Removed {what} {result['name']}. Deleted rows: "
              + ', '.join(f'{table} {count}' for table, count in result['deleted'].items()) + '.')
        if result['removed'] == 'member':
            print('The chat of the member stays in the store. A new pairing makes a new member.')
    return 0
