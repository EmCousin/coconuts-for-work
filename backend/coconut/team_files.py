"""The pieces of the files of a message on the relay (docs/team-log.md, "Files").

A space has no chat of people since 2026-12-04, so no route of a person sends a file here. A phone member sends a file
in a direct chat through team_phone_files.py, which keeps the bytes on this Mac. This module keeps the checks of an
upload (checked_file) and the bytes of a file (FileContent). No Mac writes a new piece.

A piece is a `file` entry, not kept, with at most CHUNK bytes. The writer derives its entry ID from the file and the
index, so a repeat writes the same entry. The relay refuses each write of a member over 512 MiB of entries that are
not kept, also a plain message. So the Mac sends files only up to FILE_BUDGET in 90 days, and keeps the rest of the
space for messages.

The pieces of older messages stay on the relay until their 90 days end. No Mac deletes them: since 2026-12-04 the
store no longer indexes the files of the messages of the Team chat, so it cannot know which piece a message names.
"""
from __future__ import annotations

import base64
import hashlib
from typing import NamedTuple

from .team_store import MAX_FILE, MAX_FILE_NAME, MAX_SIDE, file_name, media_type, whole_number

# The most bytes of files that one member sends in one space in SPACE_SECONDS: the relay keeps an entry that is not kept
# for 90 days, and it holds 512 MiB of such entries of one member. A piece of CHUNK bytes needs a body of about 4/3 of
# that, so 320 MiB of files use about 430 MiB, and the rest stays free for the messages.
FILE_BUDGET = 320 * 1024 * 1024
SPACE_SECONDS = 90 * 86400
# A draft that no message used goes this long after its upload.
DRAFT_SECONDS = 86400
FILE_SIZE = 'A file must have between 1 byte and 4 MB.'
SPACE_FULL = ('Your space for files in this company is full. The space of a file is free again 90 days after you sent '
              'it.')
GONE_DRAFT = 'This file is no longer on this Mac. Add it again.'
GONE_FILE = 'This file is no longer in the chat.'


class FileContent(NamedTuple):
    """The answer of the download route: server.py sends the bytes, not JSON."""
    content: bytes
    name: str
    type: str


def checked_file(data: dict, file_id: str) -> tuple[dict, bytes]:
    """The item of an upload `{name, content, type?, width?, height?}` with the ID `file_id`, and its bytes. A field
    that does not fit the rules of an item answers 400, and a size over MAX_FILE answers 413."""
    from .service_base import ServiceError
    name, kind, width, height = (data.get(field) for field in ('name', 'type', 'width', 'height'))
    if not file_name(name):
        raise ServiceError(400, f'Give the file a name of 1 to {MAX_FILE_NAME} characters, without / or \\.')
    if kind is not None and not media_type(kind):
        raise ServiceError(400, 'Give a media type of at most 100 characters, for example image/png, or none.')
    if (width, height) != (None, None) and not (whole_number(width, 1, MAX_SIDE) and whole_number(height, 1, MAX_SIDE)):
        raise ServiceError(400, f'Give the width and the height of an image from 1 to {MAX_SIDE:,}, or neither.')
    content = data.get('content')
    try:
        content = base64.b64decode(content, validate=True) if isinstance(content, str) else None
    except ValueError:
        content = None
    if content is None:
        raise ServiceError(400, 'Send the file as base64.')
    if not 0 < len(content) <= MAX_FILE:
        raise ServiceError(413, FILE_SIZE)
    return {'id': file_id, 'name': name, 'type': kind, 'size': len(content),
            'hash': hashlib.sha256(content).hexdigest(), 'width': width, 'height': height}, content

