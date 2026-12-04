import importlib.util
import hashlib
import sqlite3
import sys
import tempfile
import types
import json
import os
import secrets
from pathlib import Path

# Database access is exercised in the container smoke suite. Keep these pure
# unit checks runnable on a workstation that does not have PyMySQL installed.
try:
    import pymysql  # noqa: F401
except ModuleNotFoundError:
    class FakeMySQLError(Exception):
        pass

    sys.modules['pymysql'] = types.SimpleNamespace(
        cursors=types.SimpleNamespace(DictCursor=object),
        MySQLError=FakeMySQLError,
        err=types.SimpleNamespace(OperationalError=FakeMySQLError),
    )

spec = importlib.util.spec_from_file_location('watcher', Path(__file__).with_name('watcher.py'))
watcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(watcher)
assert watcher.WATCHER_VERSION == Path(__file__).with_name('VERSION').read_text().strip()

before = {'extensions': {'keys': ['extension'], 'rows': {
    '100': {'extension': '100', 'name': 'Desk', 'secret': 'old'},
    '102': {'extension': '102', 'name': 'Old desk', 'secret': 'removed-secret'},
}}}
after = {'extensions': {'keys': ['extension'], 'rows': {
    '100': {'extension': '100', 'name': 'Reception', 'secret': 'new'},
    '101': {'extension': '101', 'name': 'Lobby', 'secret': 'lobby-secret'},
}}}
diff = watcher.database_diff(before, after)
assert diff['extensions']['added'][0]['extension'] == '101'
assert diff['extensions']['added'][0]['secret'] == '[redacted]'
assert diff['extensions']['updated'][0]['fields']['name'] == {'before': 'Desk', 'after': 'Reception'}
assert diff['extensions']['updated'][0]['fields']['secret'] == {'before': '[redacted]', 'after': '[redacted]'}
assert diff['extensions']['removed'][0]['secret'] == '[redacted]'

# Paging identifiers are keyed in the private baseline and redacted from the
# public watcher diff; only the administrator-facing description stays clear.
with tempfile.TemporaryDirectory() as temporary:
    watcher.STATE_DIR = Path(temporary)
    watcher.REDACTION_KEY = Path(temporary) / 'redaction.key'
    watcher.REDACTION_KEY_CACHE = None
    paging_before = {
        'paging_config': {'keys': ['page_group'], 'rows': {'79070': {
            'page_group': '79070', 'description': 'Old lab group', 'duplex': '0',
        }}},
        'paging_groups': {'keys': ['page_number', 'ext'], 'rows': {'79070|79071': {
            'page_number': '79070', 'ext': '79071',
        }}},
    }
    paging_after = {
        'paging_config': {'keys': ['page_group'], 'rows': {'79070': {
            'page_group': '79070', 'description': 'New lab group', 'duplex': '0',
        }}},
        'paging_groups': {'keys': ['page_number', 'ext'], 'rows': {
            '79070|79071': {'page_number': '79070', 'ext': '79071'},
            '79070|79072': {'page_number': '79070', 'ext': '79072'},
        }},
    }
    protected_before = watcher.protect_table_snapshot(paging_before)
    protected_after = watcher.protect_table_snapshot(paging_after)
    paging_diff = watcher.database_diff(protected_before, protected_after)
    encoded = json.dumps(paging_diff, sort_keys=True)
    assert '79070' not in encoded and '79071' not in encoded and '79072' not in encoded
    assert 'New lab group' in encoded and 'Old lab group' in encoded
    assert paging_diff['paging_config']['updated'][0]['fields']['description'] == {
        'before': 'Old lab group', 'after': 'New lab group',
    }
    assert watcher.redact_table_value('paging_groups', 'ext', '79071') == '[redacted]'
    non_paging = watcher.protect_table_snapshot({'other_config': {'keys': ['id'], 'rows': {
        '1': {'id': '1', 'ext': '79071', 'description': 'Other module setting'},
    }}})
    assert non_paging['other_config']['rows']['1']['ext'] == '79071'
    assert watcher.redact_table_value('other_config', 'ext', '79071') == '79071'

# PIN Set record IDs and PIN collections are HMAC-protected in the private
# baseline and fully redacted in public database/AstDB/file diffs.
with tempfile.TemporaryDirectory() as temporary:
    watcher.STATE_DIR = Path(temporary)
    watcher.REDACTION_KEY = Path(temporary) / 'redaction.key'
    watcher.REDACTION_KEY_CACHE = None
    pinset_id = str(secrets.randbelow(800000) + 100000)
    first_pins = [str(secrets.randbelow(900000000) + 100000000) for _ in range(3)]
    next_pins = [str(secrets.randbelow(900000000) + 100000000) for _ in range(2)]
    pinset_before = {'pinsets': {'keys': ['pinsets_id'], 'rows': {pinset_id: {
        'pinsets_id': pinset_id, 'description': 'Lab PIN Set',
        'passwords': '\n'.join(first_pins), 'addtocdr': '0', 'deptname': '',
    }}}}
    pinset_after = {'pinsets': {'keys': ['pinsets_id'], 'rows': {pinset_id: {
        'pinsets_id': pinset_id, 'description': 'Lab PIN Set Updated',
        'passwords': '\n'.join(next_pins), 'addtocdr': '1', 'deptname': '',
    }}}}
    protected_pinset = watcher.protect_table_snapshot(pinset_before)
    private_pinset = json.dumps(protected_pinset, sort_keys=True)
    assert pinset_id not in private_pinset
    assert all(pin not in private_pinset for pin in first_pins)
    pinset_diff = watcher.database_diff(protected_pinset, watcher.protect_table_snapshot(pinset_after))
    public_pinset = json.dumps(pinset_diff, sort_keys=True)
    assert pinset_id not in public_pinset
    assert all(pin not in public_pinset for pin in first_pins + next_pins)
    changed_fields = pinset_diff['pinsets']['updated'][0]['fields']
    assert changed_fields['passwords'] == {'before': '[redacted]', 'after': '[redacted]'}
    assert watcher.redact_table_value('pinsets', 'pinsets_id', pinset_id) == '[redacted]'

    astdb_raw = {'keys': ['key'], 'rows': {
        '/PINSETS/{}/{}'.format(pinset_id, first_pins[0]): {
            'key': '/PINSETS/{}/{}'.format(pinset_id, first_pins[0]),
            'value': pinset_id, 'family': 'PINSETS',
        },
    }}
    astdb_protected = watcher.protect_state({'tables': {}, 'astdb': astdb_raw})['astdb']
    private_astdb = json.dumps(astdb_protected, sort_keys=True)
    assert pinset_id not in private_astdb and first_pins[0] not in private_astdb
    astdb_diff = watcher.database_diff({'astdb': astdb_protected}, {'astdb': {'keys': ['key'], 'rows': {}}})
    public_astdb = json.dumps(astdb_diff, sort_keys=True)
    assert pinset_id not in public_astdb and first_pins[0] not in public_astdb
    assert astdb_diff['astdb']['removed'][0]['family'] == 'PINSETS'

# Calendar coverage is limited to Local metadata rows. The serialized value,
# UUID, time zone, and any unknown payload fields are HMAC-protected even in
# the private baseline; event/cache groups are excluded at query time.
with tempfile.TemporaryDirectory() as temporary:
    watcher.STATE_DIR = Path(temporary)
    watcher.REDACTION_KEY = Path(temporary) / 'redaction.key'
    watcher.REDACTION_KEY_CACHE = None
    calendar_id = 'f3e4cafe-1234-5678-9012-abcdefabcdef'
    timezone = 'America/Chicago'
    private_url = 'https://private-calendar.invalid/feed.ics'
    credential = 'oauth-secret-synthetic'
    event_blob = 'event-subject-private'
    payload = json.dumps({
        'id': calendar_id, 'name': 'Safe Local Calendar',
        'description': 'Safe calendar description', 'type': 'local',
        'timezone': timezone, 'private_url': private_url,
        'credential': credential, 'unknown': event_blob,
    })
    raw = {'key': calendar_id, 'val': payload, 'type': 'json-arr', 'id': 'calendars'}
    protected = watcher.protect_table_snapshot({watcher.CALENDAR_TABLE: {
        'keys': ['id', 'key'], 'rows': {calendar_id: raw},
    }})
    private_calendar_json = json.dumps(protected, sort_keys=True)
    for value in (calendar_id, timezone, private_url, credential, event_blob, payload):
        assert value not in private_calendar_json
    safe_calendar = next(iter(protected[watcher.CALENDAR_TABLE]['rows'].values()))
    assert safe_calendar['__wc_name'] == 'Safe Local Calendar'
    assert safe_calendar['__wc_description'] == 'Safe calendar description'
    assert safe_calendar['__wc_type'] == 'Local'
    assert safe_calendar['id'] == 'calendars' and safe_calendar['type'] == 'json-arr'

    changed_payload = json.dumps({
        'id': calendar_id, 'name': 'Safe Local Calendar',
        'description': 'Changed calendar description', 'type': 'local',
        'timezone': timezone, 'private_url': private_url,
        'credential': credential, 'unknown': event_blob,
    })
    changed = watcher.protect_table_snapshot({watcher.CALENDAR_TABLE: {
        'keys': ['id', 'key'], 'rows': {calendar_id: dict(raw, val=changed_payload)},
    }})
    calendar_diff = watcher.database_diff(protected, changed)
    calendar_public = json.dumps(calendar_diff, sort_keys=True)
    for value in (calendar_id, timezone, private_url, credential, event_blob, payload, changed_payload):
        assert value not in calendar_public
    assert calendar_diff[watcher.CALENDAR_TABLE]['updated'][0]['fields']['__wc_description'] == {
        'before': 'Safe calendar description', 'after': 'Changed calendar description',
    }
    assert watcher.redact_table_value(watcher.CALENDAR_TABLE, 'val', payload) == '[redacted]'
    assert watcher.redact_table_value(watcher.CALENDAR_TABLE, '__wc_timezone', 'opaque') == 'protected value changed'

class CalendarCursor:
    def __init__(self):
        self.sql = ''

    def execute(self, sql):
        self.sql = sql

    def fetchall(self):
        return []

calendar_cursor = CalendarCursor()
watcher.snapshot_rows(calendar_cursor, watcher.CALENDAR_TABLE)
calendar_sql = calendar_cursor.sql.lower()
assert "where `id`='calendars'" in calendar_sql
assert "`type`='json-arr'" in calendar_sql
assert "`val` regexp '\"type\"[[:space:]]*:[[:space:]]*\"local\"'" in calendar_sql
assert 'json_extract' not in calendar_sql and 'json_valid' not in calendar_sql
assert 'calendar-raw' not in calendar_sql and 'calendar-cache' not in calendar_sql

calendar_feedback = watcher.feedback_summary({
    'observed_at': 1, 'need_reload': False,
    'database_drift': {watcher.CALENDAR_TABLE: {
        'added': [{'key': 'opaque-row-key', 'id': 'calendars', 'val': 'opaque-json',
                  '__wc_name': 'Safe Local Calendar', '__wc_description': 'Private marker description'}],
        'removed': [], 'updated': [],
    }},
    'astdb_drift': {}, 'file_drift': {}, 'coverage_limitations': [], 'voicemail_drift': [],
})
calendar_feedback_json = json.dumps(calendar_feedback, sort_keys=True)
for private in ('opaque-row-key', 'opaque-json', 'Safe Local Calendar', 'Private marker description'):
    assert private not in calendar_feedback_json
assert calendar_feedback['database'][watcher.CALENDAR_TABLE] == {
    'added': 1, 'removed': 0, 'updated': 0, 'updated_fields': [],
}

feedback_pin = str(secrets.randbelow(900000000) + 100000000)
pinset_feedback = watcher.feedback_summary({
    'observed_at': 1,
    'need_reload': True,
    'database_drift': {'pinsets': {
        'added': [{'pinsets_id': secrets.token_hex(4), 'description': 'Lab PIN Set', 'passwords': feedback_pin}],
        'removed': [],
        'updated': [{'key': '[redacted]', 'fields': {
            'passwords': {'before': '[redacted]', 'after': '[redacted]'},
            'addtocdr': {'before': '0', 'after': '1'},
        }}],
    }},
    'astdb_drift': {'added': [{'key': '[redacted]', 'value': '[redacted]', 'family': 'PINSETS'}],
                    'removed': [], 'updated': []},
    'file_drift': {},
    'coverage_limitations': [],
    'voicemail_drift': [],
})
pinset_feedback_json = json.dumps(pinset_feedback, sort_keys=True)
assert feedback_pin not in pinset_feedback_json
assert 'Lab PIN Set' not in pinset_feedback_json and 'pinsets_id' not in pinset_feedback_json
assert 'protected hmac-sha256:' not in pinset_feedback_json
assert 'pinsets' in pinset_feedback['database']
assert 'passwords' in pinset_feedback['database']['pinsets']['updated_fields']

# Custom language row IDs and language codes are protected only for the
# soundlang_customlangs source; its safe administrator description stays clear.
with tempfile.TemporaryDirectory() as temporary:
    watcher.STATE_DIR = Path(temporary)
    watcher.REDACTION_KEY = Path(temporary) / 'redaction.key'
    watcher.REDACTION_KEY_CACHE = None
    language_id = str(secrets.randbelow(800000) + 100000)
    language_code = 'wc4p-' + secrets.token_hex(5)
    language_before = {'soundlang_customlangs': {'keys': ['id'], 'rows': {language_id: {
        'id': language_id, 'language': language_code, 'description': 'Synthetic lab language',
    }}}}
    language_after = {'soundlang_customlangs': {'keys': ['id'], 'rows': {language_id: {
        'id': language_id, 'language': language_code, 'description': 'Synthetic lab language updated',
    }}}}
    language_protected = watcher.protect_table_snapshot(language_before)
    private_language = json.dumps(language_protected, sort_keys=True)
    assert language_id not in private_language and language_code not in private_language
    language_diff = watcher.database_diff(
        language_protected, watcher.protect_table_snapshot(language_after),
    )
    public_language = json.dumps(language_diff, sort_keys=True)
    assert language_id not in public_language and language_code not in public_language
    assert language_diff['soundlang_customlangs']['updated'][0]['fields']['description'] == {
        'before': 'Synthetic lab language', 'after': 'Synthetic lab language updated',
    }
    assert watcher.redact_table_value('soundlang_customlangs', 'id', language_id) == '[redacted]'
    assert watcher.redact_table_value('soundlang_customlangs', 'language', language_code) == '[redacted]'
    assert watcher.redact_table_value('soundlang_settings', 'language', language_code) == language_code
    soundlang_feedback = watcher.feedback_summary({
        'observed_at': 1, 'need_reload': False,
        'database_drift': {'soundlang_customlangs': {
            'added': [{'id': language_id, 'language': language_code, 'description': 'Synthetic lab language'}],
            'removed': [], 'updated': [{'key': '[redacted]', 'fields': {
                'description': {'before': 'Synthetic lab language', 'after': 'Synthetic lab language updated'},
            }}],
        }},
        'astdb_drift': {}, 'file_drift': {}, 'coverage_limitations': [], 'voicemail_drift': [],
    })
    soundlang_feedback_json = json.dumps(soundlang_feedback, sort_keys=True)
    assert language_id not in soundlang_feedback_json and language_code not in soundlang_feedback_json
    assert 'Synthetic lab language' not in soundlang_feedback_json
    assert 'soundlang_customlangs' in soundlang_feedback['database']
    assert soundlang_feedback['database']['soundlang_customlangs']['updated_fields'] == ['description']

assert watcher.file_diff({'a.conf': 'old'}, {'a.conf': 'new', 'b.conf': 'added'})['a.conf']['after'] == 'new'
with tempfile.TemporaryDirectory() as temporary:
    secret = secrets.token_hex(16)
    conf = Path(temporary) / 'voicemail.conf'
    conf.write_text(
        '[default]\n'
        '79021 => {},Lab display,before@example.invalid|second@example.invalid,labpager,attach=yes|delete=no|envelope=yes|imap_password={}\n'
        '79022 = {},Second display,, ,attach=no\n'
        '[other]\n'
        '79021 = {},Other context,other@example.invalid,,attach=no\n'
        'include => mailbox-include.conf\n'.format(secret, secret, secret, secret)
    )
    parsed = watcher.voicemail_snapshot(conf)
    assert set(parsed) == {'default/79021', 'default/79022', 'other/79021'}
    assert parsed['default/79021']['email'] == 'before@example.invalid,second@example.invalid'
    assert parsed['default/79021']['options']['attach'] == 'yes'
    assert parsed['other/79021']['email'] == 'other@example.invalid'
    assert 'include' not in parsed
    watcher.STATE_DIR = Path(temporary) / 'state'
    watcher.REDACTION_KEY = watcher.STATE_DIR / 'redaction.key'
    watcher.REDACTION_KEY_CACHE = None
    protected = watcher.protect_voicemail_snapshot(parsed)
    added = watcher.voicemail_diff({}, protected)
    added_json = json.dumps(added)
    default_added = [item for item in added if item['context'] == 'default' and item['mailbox'] == '79021'][0]
    assert default_added['fields']['password']['after'] == 'protected value changed'
    assert default_added['fields']['options.imap_password']['after'] == 'protected value changed'
    assert 'options' not in default_added['fields']
    assert secret not in added_json
    updated = {
        'default/79021': dict(protected['default/79021'], email='after@example.invalid'),
        'default/79022': protected['default/79022'],
        'other/79021': protected['other/79021'],
    }
    diff = watcher.voicemail_diff(protected, updated)
    assert diff[0]['mailbox'] == '79021'
    assert diff[0]['fields']['email'] == {
        'before': 'before@example.invalid,second@example.invalid',
        'after': 'after@example.invalid',
    }
    assert diff[0]['fields'] == {'email': {
        'before': 'before@example.invalid,second@example.invalid',
        'after': 'after@example.invalid',
    }}
    password_changed = dict(protected['default/79021'], password=watcher.protect_value(secret + 'changed'))
    changed = dict(protected, **{'default/79021': password_changed})
    protected_diff = watcher.voicemail_diff(protected, changed)
    serialized = json.dumps(protected_diff)
    assert protected_diff[0]['fields']['password'] == {
        'before': 'protected value changed', 'after': 'protected value changed'
    }
    assert secret not in serialized and 'imap_password' not in serialized
    changed_options = dict(protected['default/79021']['options'])
    changed_options['imap_password'] = watcher.protect_value(secret + 'changed-imap')
    changed = dict(protected, **{
        'default/79021': dict(protected['default/79021'], options=changed_options),
    })
    imap_diff = watcher.voicemail_diff(protected, changed)
    imap_json = json.dumps(imap_diff)
    assert imap_diff[0]['fields']['options.imap_password'] == {
        'before': 'protected value changed', 'after': 'protected value changed'
    }
    assert secret not in imap_json
    feedback = watcher.feedback_summary({
        'need_reload': True, 'database_drift': {}, 'astdb_drift': {}, 'file_drift': {},
        'coverage_limitations': [], 'voicemail_drift': [{
            'mailbox': '79021', 'change': 'updated',
            'fields': {'email': {'before': 'before@example.invalid', 'after': 'after@example.invalid'}},
        }],
    })
    feedback_json = json.dumps(feedback)
    assert feedback['voicemail'] == {'added': 0, 'removed': 0, 'updated': 1, 'updated_fields': ['email']}
    assert '79021' not in feedback_json and 'before@example.invalid' not in feedback_json
assert watcher.TABLE_ROW_LIMITS['sip'] > watcher.MAX_TABLE_ROWS
assert 'TC' in watcher.ASTDB_FAMILIES
assert 'CONFERENCE' in watcher.ASTDB_FAMILIES
assert 'callback' in watcher.WATCH_TABLES
assert 'announcement' in watcher.WATCH_TABLES
assert 'soundlang_customlangs' in watcher.WATCH_TABLES
assert {
    'incoming',
    'endpoint_extensions',
    'findmefollow',
    'outbound_routes', 'outbound_route_email', 'outbound_route_patterns',
    'outbound_route_sequence', 'outbound_route_trunks', 'modules',
    'fax_details',
    'recordings',
    'meetme',
    'pbxmfa_auth_via_all', 'pbxmfa_auth_via_app',
    'userman_users', 'userman_users_settings',
    'timeconditions', 'timegroups_groups', 'timegroups_details',
    'callback',
    'announcement',
}.issubset(watcher.WATCH_TABLES)
assert watcher.redact_row({'key': 'pjsip_debug', 'api_key': 'secret'}) == {
    'key': 'pjsip_debug', 'api_key': '[redacted]'
}
assert watcher.redact_row({'keyword': 'RINGTIMER', 'value': '16'})['value'] == '16'
assert watcher.redact_row({'keyword': 'API_TOKEN', 'value': 'private'})['value'] == '[redacted]'
with tempfile.TemporaryDirectory() as temporary:
    watcher.STATE_DIR = Path(temporary)
    watcher.REDACTION_KEY = Path(temporary) / 'redaction.key'
    watcher.REDACTION_KEY_CACHE = None
    sip_secret = 'synthetic-turn-secret-' + secrets.token_hex(12)
    protected_sip = watcher.protect_table_snapshot({
        'kvstore_Sipsettings': {'keys': ['key'], 'rows': {
            'turnpassword': {
                'key': 'turnpassword', 'id': 'general', 'type': 'string', 'val': sip_secret,
            },
        }},
    })
    sip_diff = watcher.database_diff(
        {'kvstore_Sipsettings': {'keys': ['key'], 'rows': {}}},
        protected_sip,
    )
    assert sip_secret not in json.dumps(protected_sip, sort_keys=True)
    assert sip_secret not in json.dumps(sip_diff, sort_keys=True)
    assert sip_diff['kvstore_Sipsettings']['added'][0]['val'] == '[redacted]'
with tempfile.TemporaryDirectory() as temporary:
    watcher.STATE_DIR = Path(temporary)
    watcher.REDACTION_KEY = Path(temporary) / 'redaction.key'
    watcher.REDACTION_KEY_CACHE = None
    route_email = 'route-notify-' + secrets.token_hex(8) + '@example.invalid'
    protected_route_email = watcher.protect_table_snapshot({
        'outbound_route_email': {'keys': ['route_id'], 'rows': {
            '42': {
                'route_id': '42', 'emailfrom': route_email, 'emailto': route_email,
                'emailsubject': 'Synthetic route subject', 'emailbody': 'Synthetic private route body',
            },
        }},
    })
    route_email_diff = watcher.database_diff(
        {'outbound_route_email': {'keys': ['route_id'], 'rows': {}}},
        protected_route_email,
    )
    encoded_route_email = json.dumps(route_email_diff, sort_keys=True)
    assert route_email not in encoded_route_email
    assert 'Synthetic route subject' not in encoded_route_email
    assert 'Synthetic private route body' not in encoded_route_email
    for field in ('emailfrom', 'emailto', 'emailsubject', 'emailbody'):
        assert route_email_diff['outbound_route_email']['added'][0][field] == '[redacted]'
with tempfile.TemporaryDirectory() as temporary:
    watcher.STATE_DIR = Path(temporary)
    watcher.REDACTION_KEY = Path(temporary) / 'redaction.key'
    watcher.REDACTION_KEY_CACHE = None
    trunk_dial = 'Local/private-' + secrets.token_hex(8) + '@from-internal/$OUTNUM$'
    protected_trunk = watcher.protect_table_snapshot({
        'trunks': {'keys': ['trunkid', 'tech', 'channelid'], 'rows': {
            '42|custom|' + trunk_dial: {
                'trunkid': '42', 'tech': 'custom', 'channelid': trunk_dial,
                'name': 'Synthetic disabled trunk', 'outcid': 'Private caller ID', 'disabled': 'on',
            },
        }},
    })
    trunk_diff = watcher.database_diff(
        {'trunks': {'keys': ['trunkid', 'tech', 'channelid'], 'rows': {}}},
        protected_trunk,
    )
    encoded_trunk = json.dumps(trunk_diff, sort_keys=True)
    assert trunk_dial not in encoded_trunk and 'Private caller ID' not in encoded_trunk
    assert trunk_diff['trunks']['added'][0]['channelid'] == '[redacted]'
    assert trunk_diff['trunks']['added'][0]['outcid'] == '[redacted]'
    assert trunk_diff['trunks']['added'][0]['name'] == 'Synthetic disabled trunk'
assert watcher.redact_row({'key': '/AMPUSER/100/voicemail_pin', 'value': '1234'})['value'] == '[redacted]'
assert watcher.redact_row({'key': '/CONFERENCE/799421/userpin', 'value': '1234'})['value'] == '[redacted]'
assert watcher.redact_row({'key': '/CONFERENCE/799421/adminpin', 'value': 'secret'})['value'] == '[redacted]'
callback_private = {
    'callback_id': '42', 'description': 'Synthetic callback', 'callbacknum': '18005550155',
    'destination': 'from-did-direct,79053,1', 'callerid': 'Private Caller', 'deptname': 'Private Dept',
}
callback_redacted = watcher.redact_row(callback_private, 'callback')
assert callback_redacted['description'] == 'Synthetic callback'
for field in ('callback_id', 'callbacknum', 'destination', 'callerid', 'deptname'):
    assert callback_redacted[field] == '[redacted]'
callback_blank = watcher.redact_row({
    'callback_id': '42', 'callbacknum': '', 'destination': 'from-did-direct,79053,1',
    'callerid': None, 'deptname': '',
}, 'callback')
assert callback_blank == {
    'callback_id': '[redacted]', 'callbacknum': '', 'destination': '[redacted]',
    'callerid': None, 'deptname': '',
}
assert watcher.redact_row(callback_private)['callbacknum'] == '18005550155'
callback_delta = watcher.database_diff(
    {'callback': {'rows': {}}},
    {'callback': {'rows': {'42': callback_private}}},
)['callback']['added'][0]
assert callback_delta['callback_id'] == '[redacted]'
assert callback_delta['callbacknum'] == '[redacted]'
assert callback_delta['destination'] == '[redacted]'
assert callback_delta['callerid'] == '[redacted]'
assert callback_delta['description'] == 'Synthetic callback'
callback_update = watcher.database_diff(
    {'callback': {'rows': {'42': dict(callback_private, sleep='0')}}},
    {'callback': {'rows': {'42': dict(callback_private, sleep='1', callbacknum='18005550156')}}},
)['callback']['updated'][0]
assert callback_update['key'] == '[redacted]'
assert callback_update['fields']['callbacknum'] == {'before': '[redacted]', 'after': '[redacted]'}
assert callback_update['fields']['sleep'] == {'before': '0', 'after': '1'}
announcement_private = {
    'announcement_id': '73', 'description': 'Synthetic Announcement',
    'recording_id': '812', 'allow_skip': '1', 'post_dest': 'from-did-direct,79074,1', 'repeat_msg': '9',
}
announcement_redacted = watcher.redact_row(announcement_private, 'announcement')
assert announcement_redacted == {
    'announcement_id': '[redacted]', 'description': 'Synthetic Announcement',
    'recording_id': '[redacted]', 'allow_skip': '1', 'post_dest': '[redacted]', 'repeat_msg': '[redacted]',
}
announcement_blank = watcher.redact_row({
    'announcement_id': '73', 'recording_id': None, 'post_dest': '', 'repeat_msg': '',
}, 'announcement')
assert announcement_blank == {
    'announcement_id': '[redacted]', 'recording_id': None, 'post_dest': '', 'repeat_msg': '',
}
announcement_delta = watcher.database_diff(
    {'announcement': {'rows': {}}},
    {'announcement': {'rows': {'73': announcement_private}}},
)['announcement']['added'][0]
assert announcement_delta['announcement_id'] == '[redacted]'
assert announcement_delta['recording_id'] == '[redacted]'
assert announcement_delta['post_dest'] == '[redacted]'
assert announcement_delta['repeat_msg'] == '[redacted]'
assert announcement_delta['description'] == 'Synthetic Announcement'
announcement_update = watcher.database_diff(
    {'announcement': {'rows': {'73': dict(announcement_private, allow_skip='0')}}},
    {'announcement': {'rows': {'73': dict(announcement_private, allow_skip='1')}}},
)['announcement']['updated'][0]
assert announcement_update['key'] == '[redacted]'
assert announcement_update['fields']['allow_skip'] == {'before': '0', 'after': '1'}
assert watcher.redact_row({'variable': 'TURN_PASSWORD', 'data': 'private'})['data'] == '[redacted]'
assert watcher.redact_row({'username': 'alice', 'secretcode': 'private'}) == {
    'username': 'alice', 'secretcode': '[redacted]'
}
assert watcher.redact_row({'name': 'secretary', 'value': 'visible'})['value'] == 'visible'
for field in ('AMPMGRPASS', 'ASTMGRPASS', 'AMPDBPASS', 'md5_cred', 'CERTKEY', 'SSLPASS'):
    assert watcher.redact_row({field: 'private'})[field] == '[redacted]'
assert watcher.redact_row({
    'keyword': 'register', 'data': 'account:private-password@sip.example.invalid',
})['data'] == '[redacted]'
assert watcher.redact_row({
    'keyword': 'AMPMGRPASS', 'name': 'Asterisk Manager password', 'value': 'private',
})['value'] == '[redacted]'
assert watcher.redact_row({'match_pattern_pass': '18005551212'})['match_pattern_pass'] == '18005551212'
assert watcher.observation_message({'state': 'trusted'}, False, {'users': {}}, {}, {}) \
    == 'Observed configuration drift exists without a pending reload; it may already be effective or out of band.'
assert watcher.observation_message({'state': 'trusted'}, False, {}, {}, {}) \
    == 'No pending reload or observed drift.'
class KeyCursor:
    def execute(self, *_): pass
    def fetchall(self): return [{'Field': 'key'}, {'Field': 'id'}]
assert watcher.primary_key(KeyCursor(), 'kvstore_Sipsettings') == ['key']

class IncomingKeyCursor:
    def __init__(self):
        self.primary = True

    def execute(self, statement, *_):
        self.primary = statement.startswith('SHOW KEYS')

    def fetchall(self):
        if self.primary:
            return []
        return [{'Field': 'cidnum'}, {'Field': 'extension'}, {'Field': 'destination'}]

assert watcher.primary_key(IncomingKeyCursor(), 'incoming') == ['cidnum', 'extension']
assert watcher.VOLATILE_COLUMNS['sip'] == {'flags'}
assert watcher.VOLATILE_COLUMNS['modules'] == {'signature'}
assert watcher.primary_key(KeyCursor(), 'modules') == ['modulename']
assert watcher.NULL_EQUIVALENT_ZERO_COLUMNS['outbound_routes'] == {'time_group_id'}
watcher.PROBE_INTERVAL = 5
watcher.FULL_SCAN_INTERVAL = 30
watcher.MODULE_SCAN_INTERVAL = 300
assert watcher.watcher_health_metadata() == {
    'schema': 1,
    'expected_refresh_seconds': 30,
    'probe_interval_seconds': 5,
    'module_scan_interval_seconds': 300,
}

# Authenticated request breadcrumbs contain only safe metadata. Correlation is
# deliberately cautious: one account is likely, several are possible, and a
# CLI/API mutation with no web breadcrumb remains unavailable.
request_fixture = [
    {
        'event_id': 'one', 'finished_at': 101.0, 'username': 'tom',
        'operation': 'stage', 'method': 'POST', 'script': 'config.php',
        'display': 'extensions', 'module': '', 'type': 'extensions', 'action': 'edit',
        'command': '', 'handler': '', 'http_status': 200,
    },
]
attribution = watcher.request_attribution(request_fixture, 100, True)
assert attribution['confidence'] == 'likely' and attribution['actors'] == ['tom']
assert attribution['requests'][0]['display'] == 'extensions'
possible = watcher.request_attribution(request_fixture + [
    {**request_fixture[0], 'event_id': 'two', 'finished_at': 102.0, 'username': 'alice'},
], 100, True)
assert possible['confidence'] == 'possible' and possible['actors'] == ['alice', 'tom']
assert watcher.request_attribution([], 100, True)['confidence'] == 'unavailable'
assert watcher.request_attribution(request_fixture, 100, False)['confidence'] == 'none'
assert not watcher.module_request_since(request_fixture, 100)
assert watcher.module_request_since([
    {**request_fixture[0], 'finished_at': 103.0, 'display': 'modules'},
], 102)
with tempfile.TemporaryDirectory() as temporary:
    watcher.ATTRIBUTION_LOG = Path(temporary) / 'requests.jsonl'
    watcher.ATTRIBUTION_LOG.write_text('\n'.join([
        '{malformed',
        json.dumps({'schema': 1, **request_fixture[0]}),
        json.dumps({'schema': 1, **request_fixture[0], 'event_id': 'failed', 'http_status': 500}),
        json.dumps({
            'schema': 1, **request_fixture[0], 'event_id': 'background',
            'method': 'POST', 'command': 'navbarToogle',
        }),
    ]) + '\n')
    parsed = watcher.request_events()
    assert len(parsed) == 1 and parsed[0]['event_id'] == 'one'

# A cheap reload/event probe avoids repeatedly walking every table and module
# while still forcing a full observation for meaningful transitions.
watcher.FULL_SCAN_INTERVAL = 30
assert watcher.observation_due(None, 0, None, False, 0, 0)
assert watcher.observation_due(100, 105, False, True, 0, 0)
assert watcher.observation_due(100, 105, False, False, 1, 2)
assert watcher.observation_due(100, 130, False, False, 1, 1)
assert not watcher.observation_due(100, 129.9, False, False, 1, 1)

# Persisted baselines retain equality through keyed fingerprints without ever
# containing a raw secret or exposing a guessable digest in public output.
with tempfile.TemporaryDirectory() as temporary:
    watcher.STATE_DIR = Path(temporary)
    watcher.REDACTION_KEY = watcher.STATE_DIR / 'redaction.key'
    watcher.REDACTION_KEY_CACHE = None
    raw_state = {
        'scope': {'watch_tables': ['settings']},
        'tables': {
            'settings': {'keys': ['variable'], 'rows': {
                'API_TOKEN': {'variable': 'API_TOKEN', 'value': 'marker-secret-one'},
                'AMPDBPASS': {'variable': 'AMPDBPASS', 'value': 'database-secret-one'},
            }},
            'sip': {'keys': ['id', 'keyword'], 'rows': {
                '1|register': {
                    'id': '1', 'keyword': 'register',
                    'data': 'account:registration-secret@sip.example.invalid',
                },
            }},
        },
        'astdb': {'keys': ['key'], 'rows': {
            '/AMPUSER/100/voicemail_pin': {
                'key': '/AMPUSER/100/voicemail_pin', 'value': '2468',
            },
        }, 'limitations': []},
        'files': {},
    }
    protected = watcher.protect_state(raw_state)
    serialized = json.dumps(protected)
    assert 'marker-secret-one' not in serialized and '2468' not in serialized
    assert 'database-secret-one' not in serialized and 'registration-secret' not in serialized
    assert watcher.PROTECTED_VALUE_PREFIX in serialized
    assert (watcher.REDACTION_KEY.stat().st_mode & 0o777) == 0o600
    changed_state = json.loads(json.dumps(raw_state))
    changed_state['tables']['settings']['rows']['API_TOKEN']['value'] = 'marker-secret-two'
    changed = watcher.protect_state(changed_state)
    protected_diff = watcher.database_diff(protected['tables'], changed['tables'])
    public = json.dumps(protected_diff)
    assert '[redacted]' in public
    assert watcher.PROTECTED_VALUE_PREFIX not in public
    assert 'marker-secret-one' not in public and 'marker-secret-two' not in public

    # Upgrades repair a valid key created by an older watcher with permissive
    # mode instead of running indefinitely with fingerprint material exposed.
    watcher.REDACTION_KEY_CACHE = None
    watcher.REDACTION_KEY.chmod(0o644)
    assert watcher.redaction_key() == bytes.fromhex(watcher.REDACTION_KEY.read_text().strip())
    assert (watcher.REDACTION_KEY.stat().st_mode & 0o777) == 0o600

    # The observation loop must compare a protected AstDB baseline with the
    # protected current snapshot. Comparing with raw AstDB values would report
    # every unchanged AMPUSER password as redacted-to-redacted drift forever.
    same_current = watcher.protect_state(raw_state)
    same_astdb_diff, deferred = watcher.comparable_astdb(
        protected, same_current, scope_changed=False, pending_reload=False,
    )
    assert not deferred and not same_astdb_diff
    changed_astdb = json.loads(json.dumps(raw_state))
    changed_astdb['astdb']['rows']['/AMPUSER/100/voicemail_pin']['value'] = '1357'
    protected_changed_astdb = watcher.protect_state(changed_astdb)
    astdb_secret_diff, deferred = watcher.comparable_astdb(
        protected, protected_changed_astdb,
        scope_changed=False, pending_reload=False,
    )
    assert not deferred
    assert astdb_secret_diff['updated'][0]['fields']['value'] == {
        'before': '[redacted]', 'after': '[redacted]',
    }

# On process startup, unchanged state proves continuity. A witnessed pending
# flag clear or authenticated Apply can refresh the baseline; any unexplained
# changed state becomes explicitly uncertain instead of receiving false trust.
baseline_state = {'scope': {}, 'tables': {'users': {'keys': ['id'], 'rows': {}}}, 'astdb': {'keys': ['key'], 'rows': {}, 'limitations': []}, 'files': {}}
changed_state = {**baseline_state, 'files': {'generated/extensions.conf': 'new'}}
action, provenance = watcher.startup_baseline_recovery(baseline_state, baseline_state, False, None, [], 100)
assert action == 'keep' and provenance['state'] == 'trusted'
action, provenance = watcher.startup_baseline_recovery(baseline_state, changed_state, False, None, [], 100)
assert action == 'keep' and provenance['state'] == 'uncertain'
runtime = {
    'schema': 1, 'observed_at': 110, 'need_reload': True,
    'state_fingerprint': watcher.state_fingerprint(baseline_state),
    'baseline_provenance': {'state': 'trusted'},
}
action, provenance = watcher.startup_baseline_recovery(baseline_state, changed_state, False, runtime, [], 100)
assert action == 'refresh' and provenance['state'] == 'trusted'
apply_event = {'operation': 'apply', 'finished_at': 120}
action, provenance = watcher.startup_baseline_recovery(baseline_state, changed_state, False, None, [apply_event], 100)
assert action == 'refresh' and provenance['reason'] == 'successful_web_apply_observed_during_interruption'
action, provenance = watcher.startup_baseline_recovery(baseline_state, changed_state, True, None, [apply_event], 100)
assert action == 'keep' and provenance['state'] == 'uncertain'
assert watcher.observed_apply_reason(True, False, [], 100) == 'pending_reload_cleared_while_observed'
assert watcher.observed_apply_reason(False, False, [apply_event], 100) == 'successful_web_apply_observed'
assert watcher.observed_apply_reason(False, True, [apply_event], 100) is None
assert watcher.observed_apply_reason(False, False, [apply_event], 120) is None
assert watcher.observed_apply_reason(False, False, [
    {**apply_event, 'finished_at': 121, 'http_status': 500},
], 120) is None

# A transient database failure must not kill the long-running sensor. The
# supervisor retries after the probe interval; an explicit stop still exits.
retry_calls = []
def transient_then_stop():
    retry_calls.append('observe')
    if len(retry_calls) == 1:
        raise RuntimeError('transient database reset')
    raise KeyboardInterrupt()
try:
    watcher.run_resilient(
        transient_then_stop,
        lambda delay: retry_calls.append(delay),
        lambda: retry_calls.append('reported'),
    )
except KeyboardInterrupt:
    pass
assert retry_calls == [
    'observe', 'reported', max(watcher.PROBE_INTERVAL, 1.0), 'observe',
]

with tempfile.TemporaryDirectory() as temporary:
    content = (b'what-changed-streaming-digest' * 100000)
    large_file = Path(temporary) / 'large-module-file.bin'
    large_file.write_bytes(content)
    assert watcher.content_digest(large_file) == hashlib.sha256(content).hexdigest()
    original_root = watcher.ROOT
    watcher.ROOT = Path(temporary)
    assert watcher.digest_files({'module/core': 'cached-tree'}) == {'module/core': 'cached-tree'}
    watcher.ROOT = original_root

# Fax Configuration stores the concurrent receive limit as an ordinary,
# readable key/value record rather than in the generic FreePBX settings table.
fax_before = {'fax_details': {'keys': ['key'], 'rows': {
    'concurrentfax': {'key': 'concurrentfax', 'value': '1'},
}}}
fax_after = {'fax_details': {'keys': ['key'], 'rows': {
    'concurrentfax': {'key': 'concurrentfax', 'value': '5'},
}}}
fax_update = watcher.database_diff(fax_before, fax_after)['fax_details']['updated'][0]
assert fax_update['key'] == 'concurrentfax'
assert fax_update['fields'] == {'value': {'before': '1', 'after': '5'}}

# System Recordings are configuration rows. The audio content itself is not
# copied into evidence, but create/update/delete metadata must be observable.
recordings_before = {'recordings': {'keys': ['id'], 'rows': {
    '4': {'id': 4, 'displayname': 'Greeting', 'filename': 'greeting', 'description': 'Day greeting'},
}}}
recordings_after = {'recordings': {'keys': ['id'], 'rows': {
    '4': {'id': 4, 'displayname': 'Greeting', 'filename': 'greeting', 'description': 'Night greeting'},
}}}
recording_update = watcher.database_diff(recordings_before, recordings_after)['recordings']['updated'][0]
assert recording_update['identity']['displayname'] == 'Greeting'
assert recording_update['fields'] == {
    'description': {'before': 'Day greeting', 'after': 'Night greeting'},
}

# MFA coverage is deliberately limited to durable configuration state. App
# secrets remain redacted, and OTP/session/device runtime tables are excluded.
mfa_before = {'pbxmfa_auth_via_app': {'keys': ['id'], 'rows': {
    '3': {'id': 3, 'username': 'alice', 'secretcode': 'private', 'isUserHasConfiguredApp': 1},
}}}
mfa_after = {'pbxmfa_auth_via_app': {'keys': ['id'], 'rows': {
    '3': {'id': 3, 'username': 'alice', 'secretcode': '', 'isUserHasConfiguredApp': 0},
}}}
mfa_update = watcher.database_diff(mfa_before, mfa_after)['pbxmfa_auth_via_app']['updated'][0]
assert mfa_update['identity']['username'] == 'alice'
assert mfa_update['fields']['secretcode'] == {'before': '[redacted]', 'after': '[redacted]'}
assert mfa_update['fields']['isUserHasConfiguredApp'] == {'before': 1, 'after': 0}

# Module activation changes must be named and readable while signature-cache
# churn remains outside the pending configuration evidence.
modules_before = {'modules': {'keys': ['modulename'], 'rows': {
    'parkpro': {'id': 120, 'modulename': 'parkpro', 'version': '17.0.1.4', 'enabled': 1},
}}}
modules_after = {'modules': {'keys': ['modulename'], 'rows': {
    'parkpro': {'id': 120, 'modulename': 'parkpro', 'version': '17.0.1.4', 'enabled': 0},
}}}
module_update = watcher.database_diff(modules_before, modules_after)['modules']['updated'][0]
assert module_update['key'] == 'parkpro'
assert module_update['fields'] == {'enabled': {'before': 1, 'after': 0}}
legacy_modules = {'modules': {'keys': ['modulename'], 'rows': {
    'parkpro': modules_before['modules']['rows']['parkpro'],
    'pendingchanges': {'modulename': 'pendingchanges', 'version': '17.0.0.6', 'enabled': 1},
}}}
filtered_modules = watcher.without_module_owned_rows(legacy_modules)
assert set(filtered_modules['modules']['rows']) == {'parkpro'}
assert not watcher.database_diff(
    filtered_modules,
    watcher.without_module_owned_rows({'modules': {'keys': ['modulename'], 'rows': {
        'parkpro': modules_before['modules']['rows']['parkpro'],
        'pendingchanges': {'modulename': 'pendingchanges', 'version': '17.0.0.7', 'enabled': 1},
    }}}),
)

# User Management UCP assignments live in a separate per-user settings table.
# Preserve the useful assignment values, name the affected user/module/setting,
# and never let a joined username create duplicate drift by itself.
userman_before = {'userman_users_settings': {'keys': ['uid', 'module', 'key'], 'rows': {
    '8|ucp|Settings|assigned': {
        'uid': 8, 'username': 'tom', 'module': 'ucp|Settings',
        'key': 'assigned', 'val': '["7001"]', 'type': 'json-arr',
    },
}}}
userman_after = {'userman_users_settings': {'keys': ['uid', 'module', 'key'], 'rows': {
    '8|ucp|Settings|assigned': {
        'uid': 8, 'username': 'tom', 'module': 'ucp|Settings',
        'key': 'assigned', 'val': '["7001","41625"]', 'type': 'json-arr',
    },
}}}
userman_update = watcher.database_diff(userman_before, userman_after)['userman_users_settings']['updated'][0]
assert userman_update['identity'] == {
    'username': 'tom', 'uid': 8, 'module': 'ucp|Settings', 'key': 'assigned',
}
assert userman_update['fields'] == {'val': {'before': '["7001"]', 'after': '["7001","41625"]'}}
renamed_only = {'userman_users_settings': {'keys': ['uid', 'module', 'key'], 'rows': {
    '8|ucp|Settings|assigned': {**userman_before['userman_users_settings']['rows']['8|ucp|Settings|assigned'], 'username': 'renamed'},
}}}
assert not watcher.database_diff(userman_before, renamed_only)
assert watcher.redact_row({'module': 'example', 'key': 'api_token', 'val': 'private'})['val'] == '[redacted]'

profile_before = {'userman_users': {'keys': ['id'], 'rows': {
    '8': {'id': 8, 'username': 'tom', 'timezone': '', 'email': 'old@example.invalid'},
}}}
profile_after = {'userman_users': {'keys': ['id'], 'rows': {
    '8': {'id': 8, 'username': 'tom', 'timezone': 'America/Chicago', 'email': 'new@example.invalid'},
}}}
profile_update = watcher.database_diff(profile_before, profile_after)['userman_users']['updated'][0]
assert profile_update['identity']['username'] == 'tom'
assert profile_update['fields'] == {
    'email': {'before': 'old@example.invalid', 'after': 'new@example.invalid'},
    'timezone': {'before': '', 'after': 'America/Chicago'},
}
endpoint_token = {'ext': '7999', 'dpma_token_seq': 'private-endpoint-token'}
assert watcher.sensitive_field('dpma_token_seq', endpoint_token)
assert watcher.redact_row(endpoint_token)['dpma_token_seq'] == '[redacted]'
class NaturalKeyCursor:
    def __init__(self): self.calls = 0
    def execute(self, *_): self.calls += 1
    def fetchall(self):
        return [] if self.calls == 1 else [{'Field': 'trunkid'}, {'Field': 'name'}]
assert watcher.primary_key(NaturalKeyCursor(), 'trunks') == ['trunkid']

class ProbeCursor:
    def __init__(self, error_code=None): self.error_code = error_code
    def execute(self, *_):
        if self.error_code is not None:
            raise watcher.pymysql.err.OperationalError(self.error_code, 'test-only')

assert watcher.probe_unlisted_table(ProbeCursor(), 'incoming') == 'readable'
assert watcher.probe_unlisted_table(ProbeCursor(1146), 'optional_table') == 'absent'
# A limited account receives 1142 for both absent and existing-but-ungranted
# tables. Never turn that ambiguous database response into a false claim.
assert watcher.probe_unlisted_table(ProbeCursor(1142), 'optional_table') == 'ambiguous'
visibility_limits = watcher.table_visibility_limitations(
    {'optional_table', 'incoming'}, {'incoming'})
assert visibility_limits[0]['reason'] == 'table_visibility_regressed'
assert visibility_limits[0]['tables'] == ['incoming']
assert visibility_limits[1]['reason'] == 'optional_table_visibility_unknown'
assert visibility_limits[1]['tables'] == ['optional_table']
assert visibility_limits[1]['remedy'].endswith('/pendingchanges/bin/install-watcher')

old_scope = {'users': {'rows': {'1': {'name': 'Before'}}}}
expanded_scope = {
    'users': {'rows': {'1': {'name': 'After'}}},
    'outbound_routes': {'rows': {'7': {'name': 'Existing route'}}},
}
before_scope, after_scope, deferred = watcher.comparable_tables(
    old_scope, expanded_scope, scope_changed=True, pending_reload=True)
assert set(before_scope) == {'users'} and set(after_scope) == {'users'}
assert deferred == ['outbound_routes']
assert watcher.database_diff(before_scope, after_scope)['users']['updated']

# A genuinely dropped table remains visible as removals; a table hidden only
# by a lost grant is excluded and reported through its coverage limitation.
dropped_before = {'incoming': {'rows': {'route': {'extension': '15551212'}}}}
before_scope, after_scope, deferred = watcher.comparable_tables(
    dropped_before, {}, scope_changed=True, pending_reload=True,
    newly_readable=set(), unreadable=set(), removed_from_configuration=set())
assert 'incoming' in watcher.database_diff(before_scope, after_scope)
before_scope, after_scope, deferred = watcher.comparable_tables(
    dropped_before, {}, scope_changed=False, pending_reload=False,
    newly_readable=set(), unreadable={'incoming'}, removed_from_configuration=set())
assert not watcher.database_diff(before_scope, after_scope)

base_scope = {'watch_tables': ['incoming'], 'readable_tables': ['incoming']}
expanded_scope = {'watch_tables': ['incoming'], 'readable_tables': ['incoming', 'users']}
contract_scope = {'watch_tables': ['incoming'], 'readable_tables': []}
assert watcher.clean_scope_refresh_allowed(base_scope, expanded_scope)
assert not watcher.clean_scope_refresh_allowed(base_scope, contract_scope)
assert not watcher.clean_scope_refresh_allowed(
    base_scope, {'watch_tables': ['incoming', 'users'], 'readable_tables': []})
assert watcher.clean_scope_refresh_allowed(
    base_scope, {'watch_tables': ['users'], 'readable_tables': []})
legacy_scope = {'watch_tables': ['incoming']}
assert not watcher.clean_scope_refresh_allowed(
    legacy_scope, contract_scope, {'incoming'})

prior_state = {
    'scope': {'voicemail_semantic_parser': 1},
    'tables': {'users': {'rows': {'100': {'name': 'Before'}}}},
    'astdb': {'rows': {}},
    'files': {'generated/voicemail.conf': 'same-digest'},
    'voicemail': {'100': {'email': 'legacy@example.invalid'}},
}
upgraded_state = {
    'scope': {'voicemail_semantic_parser': 2},
    'tables': prior_state['tables'],
    'astdb': prior_state['astdb'],
    'files': prior_state['files'],
    'voicemail': {'default/100': {'email': 'legacy@example.invalid'}},
}
assert watcher.previous_scope_state_matches(prior_state, upgraded_state)
module_metadata_prior = {
    'scope': {},
    'tables': {'modules': {'keys': ['modulename'], 'rows': {
        'core': {'modulename': 'core', 'version': '17.0.0', 'enabled': 1},
    }}},
    'files': {'module/core': 'same-digest'},
}
module_metadata_upgrade = {
    'scope': {'module_metadata_scope': 'display_name_v1'},
    'tables': {'modules': {'keys': ['modulename'], 'rows': {
        'core': {
            'modulename': 'core', 'version': '17.0.0', 'enabled': 1,
            '__wc_name': 'Core',
        },
    }}},
    'files': {'module/core': 'same-digest'},
}
assert watcher.previous_scope_state_matches(module_metadata_prior, module_metadata_upgrade)
module_metadata_changed = json.loads(json.dumps(module_metadata_upgrade))
module_metadata_changed['tables']['modules']['rows']['core']['enabled'] = 0
assert not watcher.previous_scope_state_matches(module_metadata_prior, module_metadata_changed)
changed_prior_source = dict(upgraded_state, files={'generated/voicemail.conf': 'changed-digest'})
assert not watcher.previous_scope_state_matches(prior_state, changed_prior_source)
same_parser_changed_semantics = dict(upgraded_state)
same_parser_changed_semantics['scope'] = {'voicemail_semantic_parser': 1}
assert not watcher.previous_scope_state_matches(prior_state, same_parser_changed_semantics)

# When a visibility regression prevents a clean scope refresh, newly readable
# tables stay deferred instead of appearing as administrator-created records.
before_scope, after_scope, deferred = watcher.comparable_tables(
    {'incoming': {'rows': {}}},
    {'incoming': {'rows': {}}, 'endpoint_extensions': {'rows': {'100': {'ext': '100'}}}},
    scope_changed=True,
    pending_reload=False,
    newly_readable={'endpoint_extensions'},
    coverage_regressed=True,
)
assert set(before_scope) == {'incoming'} and set(after_scope) == {'incoming'}
assert deferred == ['endpoint_extensions']

# The historic `sip` table remains fully explainable: an update names the
# peer option and its before/after value, while sensitive values stay private.
sip_before = {'sip': {'keys': ['id', 'keyword'], 'rows': {
    '7001|callerid': {'id': '7001', 'keyword': 'callerid', 'data': 'Desk <7001>'},
    '7001|secret': {'id': '7001', 'keyword': 'secret', 'data': 'private'},
}}}
sip_after = {'sip': {'keys': ['id', 'keyword'], 'rows': {
    '7001|callerid': {'id': '7001', 'keyword': 'callerid', 'data': 'Lobby <7001>'},
    '7001|secret': {'id': '7001', 'keyword': 'secret', 'data': 'changed-private'},
}}}
sip_diff = watcher.database_diff(sip_before, sip_after)['sip']['updated']
sip_changes = {entry['key']: entry['fields']['data'] for entry in sip_diff}
assert sip_changes['7001|callerid'] == {'before': 'Desk <7001>', 'after': 'Lobby <7001>'}
assert sip_changes['7001|secret'] == {'before': '[redacted]', 'after': '[redacted]'}

# A configured FreePBX database socket takes precedence over TCP while the
# configured port remains available for normal host connections.
original_socket = watcher.DB_SOCKET
connection_environment = {
    'DB_HOST': 'localhost', 'DB_USER': 'watcher',
    'DB_PASSWORD': 'test-only', 'DB_NAME': 'asterisk',
}
original_environment = {key: os.environ.get(key) for key in connection_environment}
os.environ.update(connection_environment)
watcher.DB_SOCKET = '/run/mariadb/custom.sock'
socket_parameters = watcher.database_connection_parameters()
assert socket_parameters['unix_socket'] == '/run/mariadb/custom.sock'
assert socket_parameters['port'] == watcher.DB_PORT
watcher.DB_SOCKET = None
assert 'unix_socket' not in watcher.database_connection_parameters()
watcher.DB_SOCKET = original_socket
for key, value in original_environment.items():
    if value is None:
        os.environ.pop(key, None)
    else:
        os.environ[key] = value

# Module monitoring uses only stable release markers. Module Admin state is
# already captured from the modules table and FreePBX's signature verifier is
# responsible for exhaustive per-file integrity checks. Large node_modules
# trees must therefore have no effect on WhatChanged's scan cost or result.
with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)
    module = root / 'core'
    module.mkdir()
    (module / 'module.xml').write_text('<version>1.0</version>')
    (module / 'module.sig').write_text('signature-one')
    (module / 'node_modules').mkdir()
    ignored = module / 'node_modules' / 'large.js'
    ignored.write_text('one')
    watcher.ROOT = root / 'asterisk'
    watcher.MODULE_ROOT = root
    watcher.CONTENT_HASH_CACHE.clear()
    first = watcher.digest_files()['module/core']
    ignored.write_text('two')
    watcher.CONTENT_HASH_CACHE.clear()
    assert watcher.digest_files()['module/core'] == first
    (module / 'module.xml').write_text('<version>1.1</version>')
    watcher.CONTENT_HASH_CACHE.clear()
    assert watcher.digest_files()['module/core'] != first
    fixture = root / 'whatchangedlab'
    fixture.mkdir()
    (fixture / 'module.xml').write_text(
        '<module><rawname>whatchangedlab</rawname>'
        '<name>WhatChanged Docker Module Fixture</name></module>'
    )
    assert watcher.module_display_name('whatchangedlab') == 'WhatChanged Docker Module Fixture'
    assert watcher.module_display_name('../outside') == ''

# Immediate FreePBX state is deliberately bounded to named AstDB families.
# A recording preference is visible, while an unrelated application family is
# absent and a sensitive value remains redacted in the public diff.
with tempfile.TemporaryDirectory() as temporary:
    astdb_path = Path(temporary) / 'astdb.sqlite3'
    connection = sqlite3.connect(astdb_path)
    connection.execute('CREATE TABLE astdb(key TEXT, value TEXT, PRIMARY KEY(key))')
    connection.executemany('INSERT INTO astdb VALUES (?, ?)', [
        ('/AMPUSER/100/recording/in/external', 'always'),
        ('/AMPUSER/100/voicemail_pin', '1234'),
        ('/QPENALTY/600/dynmemberonly', 'yes'),
        ('/RINGGROUP/79060/changecid', 'did'),
        ('/RINGGROUP/79060/fixedcid', '5558675309'),
        ('/unrelated/application', 'do-not-watch'),
    ])
    connection.commit()
    connection.close()
    watcher.ASTDB_PATH = astdb_path
    watcher.ASTDB_FAMILIES = ('AMPUSER', 'QPENALTY', 'RINGGROUP')
    watcher.ASTDB_MAX_ROWS = 10
    astdb_before = watcher.astdb_snapshot()
    assert set(astdb_before['rows']) == {
        '/AMPUSER/100/recording/in/external', '/AMPUSER/100/voicemail_pin',
        '/QPENALTY/600/dynmemberonly', '/RINGGROUP/79060/changecid',
        '/RINGGROUP/79060/fixedcid',
    }
    connection = sqlite3.connect(astdb_path)
    connection.execute(
        "UPDATE astdb SET value = 'never' WHERE key = '/AMPUSER/100/recording/in/external'"
    )
    connection.commit()
    connection.close()
    astdb_changes = watcher.astdb_diff(astdb_before, watcher.astdb_snapshot())['updated']
    assert astdb_changes[0]['key'] == '/AMPUSER/100/recording/in/external'
    assert astdb_changes[0]['fields']['value'] == {'before': 'always', 'after': 'never'}
    astdb_private = watcher.database_diff({'astdb': astdb_before}, {'astdb': watcher.astdb_snapshot()})
    assert watcher.redact_row({'key': '/AMPUSER/100/voicemail_pin', 'value': '1234'})['value'] == '[redacted]'

# Private-alpha feedback is a bounded local event ledger of types/counts only.
# It must never contain an extension, an AstDB key/value, or a file/module name.
with tempfile.TemporaryDirectory() as temporary:
    watcher.FEEDBACK = Path(temporary) / 'feedback.jsonl'
    watcher.FEEDBACK_MAX_EVENTS = 2
    observation = {
        'observed_at': 1, 'need_reload': True,
        'database_drift': {'users': {'added': [{'extension': '7001'}], 'removed': [], 'updated': [
            {'key': '7001', 'fields': {'name': {'before': 'Old', 'after': 'New'}}},
        ]}},
        'astdb_drift': {'added': [{'key': '/AMPUSER/7001/recording', 'value': 'in'}], 'removed': [], 'updated': []},
        'file_drift': {'generated/voicemail.conf': {'before': 'a', 'after': 'b'}},
        'coverage_limitations': [{'reason': 'row_limit', 'table': 'sip'}],
    }
    signature = watcher.append_feedback(observation, None)
    assert watcher.append_feedback(observation, signature) == signature
    events = watcher.FEEDBACK.read_text().splitlines()
    assert len(events) == 1
    assert '7001' not in events[0] and 'voicemail.conf' not in events[0] and 'recording' not in events[0]
    event = __import__('json').loads(events[0])
    assert event['database']['users']['added'] == 1 and event['database']['users']['updated_fields'] == ['name']
    assert event['astdb']['added'] == 1 and event['files']['generated_count'] == 1
# Customappsreg stores whole destination objects in FreePBX KVStore. Its row
# key/ID and raw target/free text must be HMAC-protected before baseline
# persistence, while only the safe description and return toggle stay readable.
with tempfile.TemporaryDirectory() as temporary:
    watcher.STATE_DIR = Path(temporary)
    watcher.REDACTION_KEY = Path(temporary) / 'redaction.key'
    watcher.REDACTION_KEY_CACHE = None
    table = watcher.CUSTOMAPPSREG_TABLE
    record_id = '58391'
    raw_target = 'wc4t_sink_abcdef1234,s,1'
    raw_notes = 'private synthetic note'

    def customdest_snapshot(description, target=raw_target):
        payload = json.dumps({
            'destid': record_id,
            'description': description,
            'target': target,
            'notes': raw_notes,
            'destret': '0',
            'dest': '',
        }, sort_keys=True)
        return {table: {'keys': ['id', 'key'], 'rows': {'dests|' + record_id: {
            'id': 'dests', 'key': record_id, 'val': payload, 'type': 'json-arr',
        }}}}

    desc_before = 'Synthetic Custom Destination'
    desc_after = 'Synthetic Custom Destination Updated'
    before = watcher.protect_table_snapshot(customdest_snapshot(desc_before))
    after = watcher.protect_table_snapshot(customdest_snapshot(desc_after))
    private_json = json.dumps(before, sort_keys=True)
    for private in (record_id, raw_target, raw_notes):
        assert private not in private_json
    safe_row = next(iter(before[table]['rows'].values()))
    assert safe_row['__wc_description'] == desc_before
    assert safe_row['__wc_return'] == 'No'
    assert safe_row['__wc_target'].startswith(watcher.PROTECTED_VALUE_PREFIX)
    changed = watcher.database_diff(before, after)[table]['updated'][0]
    assert changed['fields'] == {
        '__wc_description': {'before': desc_before, 'after': desc_after},
    }

    changed_target = watcher.protect_table_snapshot(
        customdest_snapshot(desc_after, 'wc4t_other_abcdef1234,s,1'),
    )
    target_diff = watcher.database_diff(after, changed_target)[table]['updated'][0]['fields']
    assert target_diff['__wc_target'] == {
        'before': 'protected value changed', 'after': 'protected value changed',
    }
    assert 'wc4t_other_abcdef1234,s,1' not in json.dumps(target_diff)
    added = watcher.database_diff({}, before)[table]['added'][0]
    assert added['key'] == '[redacted]' and added['id'] == '[redacted]'
    assert added['__wc_description'] == desc_before
    assert added['__wc_target'] == 'protected value changed'

    class Cursor(object):
        def __init__(self, rows):
            self.rows = rows
        def execute(self, _query):
            return None
        def fetchall(self):
            return self.rows

    allocator = {'id': 'noid', 'key': 'currentid', 'val': '58392', 'type': None}
    dest_row = {'id': 'dests', 'key': record_id, 'val': '{}', 'type': 'json-arr'}
    captured = watcher.snapshot_rows(Cursor([allocator, dest_row]), table)
    assert len(captured) == 1 and captured[0]['id'] == 'dests'

print('watcher unit checks passed')
