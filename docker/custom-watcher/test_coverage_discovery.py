import json
import os
import sqlite3
import secrets
import tempfile
from pathlib import Path
from unittest.mock import patch

import coverage_discovery as discovery


assert {'CONFERENCE', 'PINSETS'}.issubset(discovery.ASTDB_FAMILIES)


SECRET = secrets.token_hex(16)
IDENTIFIER = str(secrets.randbelow(90000000) + 10000000)


def test_privacy_and_field_level_diff():
    key = b'k' * 32
    before = {
        'database': {
            'voicemail_admin': {
                'columns': ['mailbox', 'email', 'password', 'options'],
                'rows': {
                    discovery.fingerprint(key, [IDENTIFIER]): {
                        'mailbox': discovery.fingerprint(key, IDENTIFIER),
                        'email': discovery.fingerprint(key, 'before@example.invalid'),
                        'password': discovery.fingerprint(key, SECRET),
                        'options': discovery.fingerprint(key, 'attach=yes'),
                    },
                },
            },
        },
        'astdb': {'families': {'AMPUSER': {discovery.fingerprint(key, '/AMPUSER/' + IDENTIFIER): discovery.fingerprint(key, SECRET)}}},
        'files': {'files': {'generated/voicemail.conf': discovery.fingerprint(key, SECRET)}},
        'need_reload': False,
    }
    after = json.loads(json.dumps(before))
    row_key = next(iter(after['database']['voicemail_admin']['rows']))
    row = after['database']['voicemail_admin']['rows'][row_key]
    row['email'] = discovery.fingerprint(key, 'after@example.invalid')
    row['password'] = discovery.fingerprint(key, 'changed-' + SECRET)
    report = discovery.public_report(discovery.compare(before, after))
    encoded = json.dumps(report, sort_keys=True)
    assert report['changes'] == [{
        'source': 'database', 'name': 'voicemail_admin', 'columns': ['email', 'password'],
        'added': 0, 'removed': 0, 'updated': 1,
    }]
    for private in (SECRET, IDENTIFIER, 'before@example.invalid', 'after@example.invalid'):
        assert private not in encoded
    assert 'voicemail_admin' in encoded and 'email' in encoded and 'password' in encoded


class Cursor:
    def __init__(self):
        self.sql = ''

    def execute(self, sql):
        self.sql = sql

    def fetchall(self):
        if self.sql == 'SHOW TABLES':
            return [
                {'Tables_in_asterisk': 'voicemail_admin'},
                {'Tables_in_asterisk': 'previously_unknown_config'},
                {'Tables_in_asterisk': 'cdr'},
            ]
        if self.sql.startswith('SHOW COLUMNS'):
            return [{'Field': 'mailbox'}, {'Field': 'email'}, {'Field': 'password'}]
        if self.sql.startswith('SHOW KEYS'):
            return [{'Seq_in_index': 1, 'Column_name': 'mailbox'}]
        if self.sql.startswith('SELECT *'):
            return [
                {'mailbox': str(index), 'email': 'hidden@example.invalid', 'password': SECRET}
                for index in range(discovery.TABLE_ROW_LIMIT + 1)
            ]
        raise AssertionError(self.sql)

    def fetchone(self):
        if self.sql.startswith('SHOW TABLE STATUS'):
            return {'Data_length': 1024}
        raise AssertionError(self.sql)


class Connection:
    def cursor(self):
        return Cursor()


def test_database_bounds_or_excludes_entire_oversized_tables():
    data = discovery.snapshot_database(Connection(), b'x' * 32)
    assert set(data) == {'voicemail_admin', 'previously_unknown_config', '_excluded_sources'}
    assert data['voicemail_admin']['excluded'] == 'row_limit'
    assert data['previously_unknown_config']['excluded'] == 'row_limit'
    assert data['_excluded_sources'] == ['cdr']
    assert 'rows' not in data['voicemail_admin']
    assert SECRET not in json.dumps(data)


def test_execution_outside_declared_lab_fails_closed():
    class Result:
        stdout = b'tcp://remote-host:2376'

    with patch.object(discovery, '_run', return_value=Result()):
        try:
            discovery.verify_docker_lab()
        except RuntimeError as error:
            assert 'local Unix socket' in str(error)
        else:
            raise AssertionError('remote Docker endpoint was accepted')
    try:
        discovery.capture(b'x' * 32)
    except RuntimeError as error:
        assert 'only inside' in str(error)
    else:
        raise AssertionError('host-side DB capture was accepted')


def test_execution_requires_this_repository_compose_provenance():
    class Result:
        def __init__(self, stdout):
            self.stdout = stdout

    inspect = {
        'Config': {'Labels': {
            'com.docker.compose.service': 'database',
            'com.docker.compose.project': 'docker',
            'com.docker.compose.project.config_files': '/tmp/other/docker-compose.yml',
            'com.docker.compose.project.working_dir': '/tmp/other',
        }},
        'State': {'Status': 'running', 'Health': {'Status': 'healthy'}},
        'Mounts': [{'Type': 'volume', 'Name': 'docker_mariadb-data'}],
    }
    outputs = [Result(b'unix:///var/run/docker.sock'), Result(b'container-1 container-2 container-3'),
               Result(json.dumps(inspect).encode())]
    with patch.dict(os.environ, {'COMPOSE_PROJECT_NAME': 'docker'}), \
            patch.object(discovery, '_run', side_effect=outputs):
        try:
            discovery.verify_docker_lab()
        except RuntimeError as error:
            assert 'this repository Compose file' in str(error)
        else:
            raise AssertionError('a different Compose file was accepted')


def test_nginx_project_requires_matching_repository_provenance_and_volumes():
    class Result:
        def __init__(self, stdout):
            self.stdout = stdout

    def inspected(service):
        return {
            'Config': {'Labels': {
                'com.docker.compose.service': service,
                'com.docker.compose.project': 'what-changed-nginx',
                'com.docker.compose.project.config_files': str(discovery.COMPOSE_FILE),
                'com.docker.compose.project.working_dir': str(discovery.COMPOSE_FILE.parent),
            }},
            'State': {'Status': 'running', 'Health': {'Status': 'healthy'}},
            'Mounts': [{'Type': 'volume', 'Name': 'what-changed-nginx_fixture'}],
        }

    outputs = [
        Result(b'unix:///var/run/docker.sock'),
        Result(b'database-id pbx-id watcher-id'),
        Result(json.dumps(inspected('database')).encode()),
        Result(json.dumps(inspected('pbx')).encode()),
        Result(json.dumps(inspected('custom-watcher')).encode()),
    ]
    with patch.dict(os.environ, {'COMPOSE_PROJECT_NAME': 'what-changed-nginx'}), \
            patch.object(discovery, '_run', side_effect=outputs):
        discovery.verify_docker_lab()


def test_reports_identify_changed_source_and_column_only():
    key = b'z' * 32
    old_row = {'email': discovery.fingerprint(key, 'one@sample.invalid'), 'attach': discovery.fingerprint(key, 'yes')}
    new_row = {'email': discovery.fingerprint(key, 'two@sample.invalid'), 'attach': discovery.fingerprint(key, 'yes')}
    before = {'database': {'_excluded_sources': [], 'voicemail_admin': {'columns': ['mailbox', 'email', 'attach'], 'rows': {'opaque': old_row}}},
              'astdb': {'families': {}}, 'files': {'files': {}}, 'need_reload': False}
    after = {'database': {'_excluded_sources': [], 'voicemail_admin': {'columns': ['mailbox', 'email', 'attach'], 'rows': {'opaque': new_row}}},
             'astdb': {'families': {}}, 'files': {'files': {}}, 'need_reload': False}
    report = discovery.public_report(discovery.compare(before, after))
    assert report['changes'][0]['name'] == 'voicemail_admin'
    assert report['changes'][0]['columns'] == ['email']
    assert report['changes'][0]['updated'] == 1
    assert report['setting_appeared_immediately_effective'] is True


def test_pinset_discovery_exports_only_bounded_table_and_astdb_family():
    key = secrets.token_bytes(32)
    pinset_id = str(secrets.randbelow(800000) + 100000)
    pin_value = str(secrets.randbelow(900000000) + 100000000)
    before = {
        'database': {'_excluded_sources': [], 'pinsets': {
            'columns': ['pinsets_id', 'description', 'passwords', 'addtocdr'],
            'rows': {},
        }},
        'astdb': {'families': {}},
        'files': {'files': {}},
        'need_reload': False,
    }
    after = {
        'database': {'_excluded_sources': [], 'pinsets': {
            'columns': ['pinsets_id', 'description', 'passwords', 'addtocdr'],
            'rows': {discovery.fingerprint(key, pinset_id): {
                'pinsets_id': discovery.fingerprint(key, pinset_id),
                'description': discovery.fingerprint(key, 'Lab PIN Set'),
                'passwords': discovery.fingerprint(key, pin_value),
                'addtocdr': discovery.fingerprint(key, '0'),
            }},
        }},
        'astdb': {'families': {'PINSETS': {
            discovery.fingerprint(key, ['/PINSETS/' + pinset_id, pin_value]):
                discovery.fingerprint(key, pinset_id),
        }}},
        'files': {'files': {}},
        'need_reload': True,
    }
    report = discovery.public_report(discovery.compare(before, after))
    encoded = json.dumps(report, sort_keys=True)
    for private in (pinset_id, pin_value, 'Lab PIN Set', discovery.fingerprint(key, pin_value)):
        assert private not in encoded
    assert {item.get('source') for item in report['changes']} == {'database', 'astdb'}
    assert any(item.get('name') == 'pinsets' and 'passwords' in item.get('columns', [])
               for item in report['changes'])
    assert any(item.get('family') == 'PINSETS' and item.get('added') == 1
               and item.get('key_shape') == '/PINSETS/<redacted>' for item in report['changes'])
    assert not any('path' in item for item in report['changes'])


def test_post_apply_discovery_does_not_claim_immediate_effectiveness():
    before = {
        'database': {'_excluded_sources': [], 'pinsets': {'columns': [], 'rows': {}}},
        'astdb': {'families': {}},
        'files': {'files': {}},
        'need_reload': True,
    }
    after = json.loads(json.dumps(before))
    after['astdb']['families'] = {'PINSETS': {'opaque': 'opaque'}}
    after['need_reload'] = False
    report = discovery.public_report(discovery.compare(before, after))
    assert report['apply_config_pending'] is False
    assert report['setting_appeared_immediately_effective'] is False


def test_module_xml_repository_cache_is_excluded():
    assert 'module_xml' in discovery.EXCLUDED_TABLES


def test_module_admin_blob_cache_is_excluded():
    assert 'kvblobstore' in discovery.EXCLUDED_TABLES


def test_pendingchanges_module_state_is_excluded():
    assert 'kvstore_FreePBX_modules_Pendingchanges' in discovery.EXCLUDED_TABLES


def test_soundlang_custom_language_discovery_exposes_only_fields_and_counts():
    key = secrets.token_bytes(32)
    record_id = str(secrets.randbelow(800000) + 100000)
    language_code = 'wc4p-' + secrets.token_hex(5)
    description = 'Synthetic language marker'
    before = {
        'database': {'_excluded_sources': [], 'soundlang_customlangs': {
            'columns': ['id', 'language', 'description'], 'rows': {},
        }},
        'astdb': {'families': {}}, 'files': {'files': {}}, 'need_reload': False,
    }
    after = {
        'database': {'_excluded_sources': [], 'soundlang_customlangs': {
            'columns': ['id', 'language', 'description'],
            'rows': {discovery.fingerprint(key, record_id): {
                'id': discovery.fingerprint(key, record_id),
                'language': discovery.fingerprint(key, language_code),
                'description': discovery.fingerprint(key, description),
            }},
        }},
        'astdb': {'families': {}}, 'files': {'files': {}}, 'need_reload': False,
    }
    report = discovery.public_report(discovery.compare(before, after))
    encoded = json.dumps(report, sort_keys=True)
    for private in (record_id, language_code, description, discovery.fingerprint(key, language_code)):
        assert private not in encoded
    assert len(report['changes']) == 1
    item = report['changes'][0]
    assert item['source'] == 'database' and item['name'] == 'soundlang_customlangs'
    assert item['columns'] == ['description', 'id', 'language']
    assert item['added'] == 1 and item['updated'] == 0 and item['removed'] == 0
    assert report['apply_config_pending'] is False
    assert report['setting_appeared_immediately_effective'] is True


def test_customappsreg_discovery_exposes_only_bounded_source_fields_and_counts():
    key = secrets.token_bytes(32)
    record_id = str(secrets.randbelow(800000) + 100000)
    marker = 'WhatChanged 4T Custom Destination ' + secrets.token_hex(5)
    target = 'wc4t_sink_' + secrets.token_hex(5) + ',s,1'

    def state(rows, pending):
        return {
            'database': {'_excluded_sources': [], 'kvstore_FreePBX_modules_Customappsreg': {
                'columns': ['key', 'val', 'type', 'id'], 'rows': rows,
            }},
            'astdb': {'families': {}}, 'files': {'files': {}},
            'need_reload': pending,
        }

    row_key = discovery.fingerprint(key, ('dests', record_id))
    row = {
        'key': discovery.fingerprint(key, record_id),
        'val': discovery.fingerprint(key, json.dumps({
            'destid': record_id, 'description': marker, 'target': target,
        }, sort_keys=True)),
        'type': discovery.fingerprint(key, 'json-arr'),
        'id': discovery.fingerprint(key, 'dests'),
    }
    before = state({}, False)
    added = state({row_key: row}, True)
    report = discovery.public_report(discovery.compare(before, added))
    encoded = json.dumps(report, sort_keys=True)
    for private in (record_id, marker, target, row_key, row['key'], row['val'], row['id']):
        assert private not in encoded
    assert report['apply_config_pending'] is True
    assert len(report['changes']) == 1
    item = report['changes'][0]
    assert item['source'] == 'database'
    assert item['name'] == 'kvstore_FreePBX_modules_Customappsreg'
    assert item['columns'] == ['id', 'key', 'type', 'val']
    assert (item['added'], item['updated'], item['removed']) == (1, 0, 0)

    removed = state({}, True)
    report = discovery.public_report(discovery.compare(added, removed))
    assert report['changes'][0]['name'] == 'kvstore_FreePBX_modules_Customappsreg'
    assert (report['changes'][0]['added'], report['changes'][0]['updated'], report['changes'][0]['removed']) == (0, 0, 1)
    assert record_id not in json.dumps(report, sort_keys=True)
    assert marker not in json.dumps(report, sort_keys=True)
    assert target not in json.dumps(report, sort_keys=True)


def test_calendar_discovery_exports_only_source_fields_and_counts():
    key = secrets.token_bytes(32)
    calendar_id = 'f3e4cafe-1234-5678-9012-abcdefabcdef'
    name = 'WhatChanged 4U Local Calendar ' + secrets.token_hex(5)
    url = 'https://private-calendar.invalid/' + secrets.token_hex(8) + '.ics'
    credential = 'oauth-secret-' + secrets.token_hex(8)

    def state(rows, pending):
        return {
            'database': {'_excluded_sources': [], 'kvstore_FreePBX_modules_Calendar': {
                'columns': ['key', 'val', 'type', 'id'], 'rows': rows,
            }},
            'astdb': {'families': {}}, 'files': {'files': {}}, 'need_reload': pending,
        }

    row_key = discovery.fingerprint(key, ('calendars', calendar_id))
    row = {
        'key': discovery.fingerprint(key, calendar_id),
        'val': discovery.fingerprint(key, json.dumps({
            'id': calendar_id, 'name': name, 'type': 'local',
            'url': url, 'credential': credential,
        }, sort_keys=True)),
        'type': discovery.fingerprint(key, 'json-arr'),
        'id': discovery.fingerprint(key, 'calendars'),
    }
    before = state({}, False)
    created = state({row_key: row}, False)
    report = discovery.public_report(discovery.compare(before, created))
    encoded = json.dumps(report, sort_keys=True)
    for private in (calendar_id, name, url, credential, row_key, row['key'], row['val'], row['id']):
        assert private not in encoded
    assert report['apply_config_pending'] is False
    assert report['setting_appeared_immediately_effective'] is True
    assert report['changes'] == [{
        'source': 'database', 'name': 'kvstore_FreePBX_modules_Calendar',
        'columns': ['id', 'key', 'type', 'val'], 'added': 1, 'removed': 0, 'updated': 0,
    }]

    updated_row = dict(row, val=discovery.fingerprint(key, json.dumps({
        'id': calendar_id, 'name': name, 'description': 'safe updated text',
        'type': 'local', 'url': url, 'credential': credential,
    }, sort_keys=True)))
    updated = state({row_key: updated_row}, False)
    report = discovery.public_report(discovery.compare(created, updated))
    encoded = json.dumps(report, sort_keys=True)
    for private in (calendar_id, name, url, credential, 'safe updated text', updated_row['val']):
        assert private not in encoded
    assert report['changes'][0]['name'] == 'kvstore_FreePBX_modules_Calendar'
    assert report['changes'][0]['columns'] == ['val']
    assert (report['changes'][0]['added'], report['changes'][0]['updated'], report['changes'][0]['removed']) == (0, 1, 0)

    removed = state({}, False)
    report = discovery.public_report(discovery.compare(updated, removed))
    encoded = json.dumps(report, sort_keys=True)
    for private in (calendar_id, name, url, credential, row_key):
        assert private not in encoded
    assert report['changes'][0]['name'] == 'kvstore_FreePBX_modules_Calendar'
    assert (report['changes'][0]['added'], report['changes'][0]['updated'], report['changes'][0]['removed']) == (0, 0, 1)

    class CalendarIndexCursor:
        def execute(self, sql):
            assert sql == 'SHOW KEYS FROM `kvstore_FreePBX_modules_Calendar`'

        def fetchall(self):
            return [
                {'Key_name': 'keyindex', 'Non_unique': 1, 'Seq_in_index': 1, 'Column_name': 'key'},
                {'Key_name': 'uniqueindex', 'Non_unique': 0, 'Seq_in_index': 2, 'Column_name': 'id'},
                {'Key_name': 'uniqueindex', 'Non_unique': 0, 'Seq_in_index': 1, 'Column_name': 'key'},
            ]

    stable_columns = discovery.calendar_unique_key_fields(CalendarIndexCursor(), 'kvstore_FreePBX_modules_Calendar')
    assert stable_columns == ['key', 'id']
    assert discovery.calendar_unique_key_fields(CalendarIndexCursor(), 'unrelated_table') == []


def test_astdb_reads_only_named_families_and_anonymizes_keys():
    with tempfile.TemporaryDirectory() as temporary:
        old_path = discovery.ASTDB_PATH
        path = Path(temporary) / 'astdb.sqlite3'
        connection = sqlite3.connect(path)
        connection.execute('CREATE TABLE astdb (key TEXT, value TEXT)')
        connection.executemany('INSERT INTO astdb VALUES (?, ?)', [
            ('/AMPUSER/70012345/email', 'private@example.invalid'),
            ('/QPENALTY/70012345/dynmemberonly', 'yes'),
            ('/RINGGROUP/70012345/changecid', 'did'),
            ('/TC/70012345', 'true'),
            ('/CALLTRACE/70012345', SECRET),
        ])
        connection.commit()
        connection.close()
        discovery.ASTDB_PATH = path
        try:
            snapshot = discovery.snapshot_astdb(b'a' * 32)
        finally:
            discovery.ASTDB_PATH = old_path
    assert set(snapshot['families']) == {'AMPUSER', 'QPENALTY', 'RINGGROUP', 'TC'}
    assert '70012345' not in json.dumps(snapshot)
    assert SECRET not in json.dumps(snapshot)
    assert 'private@example.invalid' not in json.dumps(snapshot)


def test_case_name_and_module_selection_are_strict():
    for invalid in ('../pbx3', 'pbx3', 'PBX3', 'x;rm', ''):
        try:
            discovery.case_paths(invalid)
        except ValueError:
            pass
        else:
            raise AssertionError('unsafe case name accepted: {!r}'.format(invalid))
    for invalid in ('../etc', 'voicemail;id', 'CORE'):
        try:
            discovery.safe_module_name(invalid)
        except ValueError:
            pass
        else:
            raise AssertionError('unsafe module name accepted: {!r}'.format(invalid))


if __name__ == '__main__':
    test_privacy_and_field_level_diff()
    test_database_bounds_or_excludes_entire_oversized_tables()
    test_execution_outside_declared_lab_fails_closed()
    test_execution_requires_this_repository_compose_provenance()
    test_nginx_project_requires_matching_repository_provenance_and_volumes()
    test_reports_identify_changed_source_and_column_only()
    test_pinset_discovery_exports_only_bounded_table_and_astdb_family()
    test_post_apply_discovery_does_not_claim_immediate_effectiveness()
    test_module_xml_repository_cache_is_excluded()
    test_module_admin_blob_cache_is_excluded()
    test_pendingchanges_module_state_is_excluded()
    test_soundlang_custom_language_discovery_exposes_only_fields_and_counts()
    test_customappsreg_discovery_exposes_only_bounded_source_fields_and_counts()
    test_calendar_discovery_exports_only_source_fields_and_counts()
    test_astdb_reads_only_named_families_and_anonymizes_keys()
    test_case_name_and_module_selection_are_strict()
    print('coverage discovery unit checks passed')
