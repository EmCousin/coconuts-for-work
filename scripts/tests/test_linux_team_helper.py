"""Wire-format checks against the company log vectors in docs/team-log.md."""
import base64
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest

HELPER = Path(__file__).resolve().parents[2] / 'linux' / 'team-helper.py'
ROOM = bytes(range(0x20, 0x40)).hex()
ENTRY = bytes(range(0x40, 0x50)).hex()
MEMBER = '3f7708d5f5cc2bc633b59d2b3a2ed92e7479220c6f08ade208bebcd8580ab93b'
KEY = base64.b64encode(bytes(range(0x70, 0x90))).decode()
SECRET = base64.b64encode(bytes(range(0x20))).decode()
LINK = ('coconut://team/aeqccirdeqssmjzifevcwlbnfyxtamjsgm2dknrxha4tuoz4hu7d6aabaibqibiga4eascqlbqg'
        'q4dyqcejbgfavcylrqgi2dmob2hq7nne5eaaacvuhi5dqom5c6l3smvwgc6jomv4gc3lqnrsuk6dbnvygyzjakrswc3i')
BODY = bytes.fromhex(
    '0100000000909192939495969798999a9b3dc6466e523666ef6e740edf8ec9e63d7cb603f63968e207c181b8a81597764'
    'cc292af10ed9bd3b58b46badbf645e0b0a2bb6315ccba94c7b089151d14927bf4494f5ccec298f0d72467ae0d11cca'
    '33a42029f69407325375b2dc8da1e906baa85545c47a14ef9ab7c4a29555af5b8ffd519c73fd373')
PAYLOAD = base64.b64encode(b'{"kind":"member","rev":1,"name":"Ada"}').decode()


@unittest.skipUnless(all(importlib.util.find_spec(dep) for dep in ('cryptography', 'regex')),
                     'Linux company helper dependencies are missing')
class LinuxTeamHelperTest(unittest.TestCase):
    def call(self, operation, **fields):
        result = subprocess.run([sys.executable, str(HELPER)], input=json.dumps(dict(fields, operation=operation)),
                                text=True, capture_output=True, check=True, timeout=10)
        return json.loads(result.stdout)

    def test_opens_the_documented_entry_and_reports_tampering_and_unknown_epoch(self):
        entries = [
            dict(id=entry, member=MEMBER, body=base64.b64encode(body).decode())
            for entry, body in [
                (ENTRY, BODY),
                ('00' * 16, BODY),
                (ENTRY, BODY[:4] + b'\x01' + BODY[5:]),
            ]
        ]
        answer = self.call('open', room=ROOM, keys={'0': KEY}, entries=entries)
        self.assertEqual(answer['entries'], [
            {'epoch': 0, 'payload': PAYLOAD},
            {'error': 'seal'},
            {'error': 'unknown_epoch', 'epoch': 1},
        ])

    def test_documented_invite_link_and_ticket(self):
        fields = dict(room=ROOM, secret=SECRET, expires=1800000000, relay='https://relay.example',
                      name='Example Team')
        self.assertEqual(self.call('link', **fields), {'link': LINK})
        self.assertEqual(self.call('invite', link=LINK), fields)
        self.assertEqual(self.call('ticket', secret=SECRET), {
            'ticket': 'c1bcb375f34955ef6b9e75cc15059d55bf46a85b0e61fa98e4d7a9de16e3b5e1',
            'hash': 'f22e44d35d61359d57e918b9e46b805a3591a804b845080fd7416cdc2a612eb0',
        })

    def test_opens_the_documented_welcome(self):
        ciphertext = bytes.fromhex(
            'a0a1a2a3a4a5a6a7a8a9aaabda8922b84e01f1b512a2cf53cff6685c32a45a60612033abab0e79079016c088'
            '8927292eeeb3cc2d461f9c01fffdba1769b9351e70d02f7fb5d2111569322ca3b369c82d5c3fc250b9dac19e1'
            'b908c7bb52d8528191575c5337909dedb65a86dddba2d39407cce1a90e75318e7825291e5f0543b4085f777e'
            '121daa5157c498170b6cee22dc9d7c8f4444acd196b02877565f016aefc07ba26506462f1ae40e555299323d'
            '31f25e0ef44f5563707469473e4f402151b7e88aff20ed3')
        answer = self.call('open_welcome', room=ROOM, secret=SECRET, welcome=base64.b64encode(ciphertext).decode())
        self.assertEqual(answer, {'epoch': 0, 'key': KEY, 'admin': MEMBER, 'name': 'Example Team'})

    def test_opens_the_documented_direct_message(self):
        recipient = bytes(range(0x10, 0x30)).hex()
        ciphertext = bytes.fromhex(
            'f0f1f2f3f4f5f6f7f8f9fafb33e43c192dd25841a9fdffa40e61265aa37d51c1c7363a4803ccf485d7ae13e09a'
            '75e006914d5f3feeddd09ed30dc1ddaaa3f4e5311aac1732bf7070e95d0273c0e0b87ec0d6d1cbc438d7deee'
            '6138dba44205e6c8f8decba995e6ddd5e9ed63f1d46e5bc09457d158d768b49c27')
        answer = self.call('open_direct', room=ROOM, member=recipient,
                           agreement_key=base64.b64encode(bytes(range(0xe0, 0x100))).decode(),
                           boxes=[dict(entry=ENTRY, writer=MEMBER, other=MEMBER,
                                       agreement='3CzKMejkO72R3_fkdcyjNH60eBB9W9dlq6SuSjDDXUQ',
                                       box=base64.urlsafe_b64encode(ciphertext).decode().rstrip('='))])
        plaintext = f'{{"to":"{recipient}","text":"Hello Grace"}}'.encode()
        self.assertEqual(answer, {'boxes': [{'plaintext': base64.b64encode(plaintext).decode()}]})

    def test_seal_and_open_between_two_members(self):
        sender = self.call('member')
        recipient = self.call('member')
        encoded = self.call('seal_key', room=ROOM, entry=ENTRY, epoch=7, key=KEY, member=sender['member'],
                            agreement_key=sender['agreement_key'],
                            members=[dict(member=recipient['member'], agreement=recipient['agreement'])])
        fields = dict(room=ROOM, entry=ENTRY, member=recipient['member'], agreement_key=recipient['agreement_key'],
                      admin=sender['member'], agreement=sender['agreement'], box=encoded['boxes'][0]['box'])
        self.assertEqual(self.call('open_key', epoch=7, **fields), {'key': KEY})
        self.assertEqual(self.call('open_key', epoch=8, **fields), {'error': 'seal'})
