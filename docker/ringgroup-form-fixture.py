#!/usr/bin/env python3
"""Authenticated, ownership-guarded Ring Groups fixture for the disposable lab."""
import html
import http.cookiejar
import importlib.util
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ROOT / 'docker' / 'docker-compose.yml'
BASE_URL = os.environ.get('FREEPBX_LAB_URL', 'http://127.0.0.1:8080').rstrip('/')
GROUP = '79060'
EXTENSION_ONE = '79061'
EXTENSION_TWO = '79062'
GROUP_MARKER = 'WhatChanged 4F Synthetic Ring Group'
GROUP_UPDATED = 'WhatChanged 4F RG Updated'
EXTENSION_ONE_MARKER = 'WhatChanged 4F Ring Member One'
EXTENSION_TWO_MARKER = 'WhatChanged 4F Ring Member Two'
IMPORT = importlib.util.spec_from_file_location('inbound_route_fixture', ROOT / 'docker' / 'inbound-route-fixture.py')
INBOUND = importlib.util.module_from_spec(IMPORT)
IMPORT.loader.exec_module(INBOUND)


def require_lab():
    if not re.fullmatch(r'http://(?:127\.0\.0\.1|localhost):(?:8080|8081)', BASE_URL):
        raise RuntimeError('Refusing a URL outside the fixed disposable FreePBX lab endpoint.')
    if not COMPOSE.is_file():
        raise RuntimeError('The disposable Docker Compose lab is unavailable.')


DB_QUERY = r'''
import json, os, sys, pymysql
query = sys.argv[1]
params = json.loads(sys.argv[2])
db = pymysql.connect(host=os.environ['DB_HOST'], port=int(os.environ.get('DB_PORT','3306')), user=os.environ['DB_USER'], password=os.environ['DB_PASSWORD'], database=os.environ.get('DB_NAME','asterisk'), connect_timeout=5)
try:
    with db.cursor() as cursor:
        cursor.execute(query, params)
        print(json.dumps(cursor.fetchall()))
finally:
    db.close()
'''
ASTDB_QUERY = r'''
import json, os, sqlite3, sys
path = os.environ['ASTDB_PATH']
keys = json.loads(sys.argv[1])
connection = sqlite3.connect('file:' + path + '?mode=ro', uri=True)
try:
    count = connection.execute('SELECT COUNT(*) FROM astdb WHERE key IN (' + ','.join('?' for _ in keys) + ')', keys).fetchone()[0]
    print(json.dumps(count))
finally:
    connection.close()
'''


def lab_query(query, params=()):
    command = [
        'docker', 'compose', '-f', str(COMPOSE), 'exec', '-T', 'custom-watcher',
        'python', '-c', DB_QUERY, query, json.dumps(params),
    ]
    result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=30)
    return json.loads(result.stdout)


def astdb_count(keys):
    command = [
        'docker', 'compose', '-f', str(COMPOSE), 'exec', '-T', 'custom-watcher',
        'python', '-c', ASTDB_QUERY, json.dumps(keys),
    ]
    result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=30)
    return json.loads(result.stdout)


def login():
    env_file = Path(os.environ.get('FREEPBX_LAB_ENV_FILE', ROOT / 'docker' / '.env.lab'))
    if not env_file.is_file():
        env_file = ROOT / '.env.lab'
    if not env_file.is_file():
        raise RuntimeError('Disposable-lab credentials are unavailable.')
    credentials = {}
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith('#') and '=' in line:
            key, value = line.split('=', 1)
            credentials[key.strip()] = value.strip().strip('"\'')
    username = credentials.get('FREEPBX_LAB_ADMIN_USER')
    password = credentials.get('FREEPBX_LAB_ADMIN_PASSWORD')
    if not username or not password:
        raise RuntimeError('Disposable-lab credentials are incomplete.')
    cookies = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookies))
    url = BASE_URL + '/admin/config.php'
    opener.open(urllib.request.Request(url, headers={'Referer': url}), timeout=30).read()
    body = urllib.parse.urlencode({'username': username, 'password': password}).encode()
    page = opener.open(urllib.request.Request(url, data=body, headers={'Referer': url}), timeout=30)
    if 'id="loginform"' in page.read().decode('utf-8', 'replace'):
        raise RuntimeError('Authentication to the disposable FreePBX lab failed.')
    return opener


def open_form(opener, path):
    url = BASE_URL + path
    request = urllib.request.Request(url, headers={'Referer': url})
    body = opener.open(request, timeout=30).read().decode('utf-8', 'replace')
    parser = INBOUND.parse_form(body)
    if 'id="loginform"' in body:
        raise RuntimeError('FreePBX session expired while reading the Ring Group form.')
    return url, parser


def submit(opener, url, fields):
    body = urllib.parse.urlencode(fields, doseq=True).encode()
    request = urllib.request.Request(url, data=body, headers={'Referer': url})
    try:
        page = opener.open(request, timeout=30).read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as error:
        response = error.read().decode('utf-8', 'replace')
        plain = html.unescape(re.sub(r'<[^>]+>', ' ', response))
        kind = re.search(r'(?:Fatal error|Uncaught)\s+([A-Za-z_\\][A-Za-z0-9_\\]*)', plain)
        if kind is None:
            kind = re.search(r'\b([A-Za-z_\\][A-Za-z0-9_\\]*(?:Error|Exception))\b', plain)
        location = re.search(r'\b(?:in|at)\s+([^\s<>]+\.php)(?::|\()([0-9]+)', plain)
        if kind and location:
            raise RuntimeError('Ring Groups handler PHP error {} at {}:{}.'.format(
                kind.group(1).split('\\')[-1], Path(location.group(1)).name, location.group(2),
            ))
        for pattern in (
            r'Undefined array key "[A-Za-z0-9_.-]+"',
            r'Undefined variable \$[A-Za-z0-9_]+',
            r'Call to undefined (?:function|method) [A-Za-z0-9_\\:>-]+',
            r'Argument #[0-9]+ .*? must be of type [A-Za-z0-9_\\|]+',
        ):
            safe = re.search(pattern, plain)
            if safe:
                raise RuntimeError('Ring Groups handler error: {}.'.format(safe.group(0)))
        raise RuntimeError('Ring Groups form handler returned HTTP {}.'.format(error.code))
    if 'id="loginform"' in page:
        raise RuntimeError('FreePBX authentication expired while saving Ring Groups form.')
    if 'Fatal error' in page or 'Whoops\\Exception\\ErrorException' in page:
        raise RuntimeError('The authenticated Ring Groups handler returned an application error.')
    return page


def group_rows():
    return lab_query('SELECT grpnum,description FROM ringgroups WHERE grpnum=%s', (GROUP,))


def extension_rows(extension):
    devices = lab_query('SELECT id,description FROM devices WHERE id=%s', (extension,))
    users = lab_query('SELECT extension,name FROM users WHERE extension=%s', (extension,))
    return devices, users


def extension_marker(extension):
    return EXTENSION_ONE_MARKER if extension == EXTENSION_ONE else EXTENSION_TWO_MARKER


def assert_owned_extension(extension):
    devices, users = extension_rows(extension)
    marker = extension_marker(extension)
    if len(devices) != 1 or len(users) != 1 or devices[0][1] != marker or users[0][1] != marker:
        raise RuntimeError('A synthetic Ring Group extension is missing or is not owned by this fixture.')


def assert_owned_group():
    rows = group_rows()
    if len(rows) != 1 or rows[0][1] not in (GROUP_MARKER, GROUP_UPDATED):
        raise RuntimeError('The synthetic Ring Group is missing or is not owned by this fixture.')
    return rows[0]


def candidate_astdb_keys():
    return ['/RINGGROUP/{}/changecid'.format(GROUP), '/RINGGROUP/{}/fixedcid'.format(GROUP)]


def ensure_candidates_absent():
    if group_rows():
        raise RuntimeError('A candidate Ring Group already exists; refusing to overwrite it.')
    for extension in (EXTENSION_ONE, EXTENSION_TWO):
        devices, users = extension_rows(extension)
        if devices or users:
            raise RuntimeError('A candidate Ring Group extension already exists; refusing to overwrite it.')
    if astdb_count(candidate_astdb_keys()):
        raise RuntimeError('A candidate Ring Group AstDB record already exists; refusing to overwrite it.')
    print('Synthetic Ring Group, extension, and AstDB candidates are absent.')


def create_extension(opener, extension):
    marker = extension_marker(extension)
    url = BASE_URL + '/admin/ajax.php?module=core&command=quickcreate'
    response = submit(opener, url, {
        'tech': 'pjsip', 'extension': extension, 'name': marker,
        'outboundcid': '', 'email': 'lab@example.invalid', 'vm': 'no', 'vmpwd': '',
    })
    if '"status":true' not in response:
        raise RuntimeError('Core did not confirm creation of an owned Ring Group extension.')
    assert_owned_extension(extension)


def remove_extension(opener, extension):
    devices, users = extension_rows(extension)
    if devices or users:
        assert_owned_extension(extension)
        submit(opener, BASE_URL + '/admin/ajax.php', {
            'command': 'delete', 'module': 'core', 'type': 'extensions',
            'extensions[]': extension,
        })
    if any(extension_rows(extension)):
        raise RuntimeError('Owned Ring Group extension remained after authenticated cleanup.')


def remove_group(opener):
    rows = group_rows()
    if rows:
        assert_owned_group()
        submit(opener, BASE_URL + '/admin/config.php?display=ringgroups', {
            'display': 'ringgroups', 'action': 'delGRP', 'account': GROUP,
        })
    if group_rows() or astdb_count(candidate_astdb_keys()):
        raise RuntimeError('Owned Ring Group table or AstDB records remained after authenticated cleanup.')


def option_by_marker(parser, field, marker):
    needle = marker.casefold()
    matches = [value for value, label, _ in parser.options.get(field, []) if needle in label.casefold()]
    if len(matches) != 1:
        raise RuntimeError('The authenticated Ring Groups form did not offer exactly one owned option.')
    return matches[0]


def destination_selector(parser):
    selector = next((field for field in parser.options if field.startswith('Extensions')), None)
    if not selector:
        raise RuntimeError('The Ring Groups form did not expose an Extensions failover selector.')
    return selector


def destination_value(parser, extension):
    assert_owned_extension(extension)
    marker = extension_marker(extension)
    return option_by_marker(parser, destination_selector(parser), marker)


def group_form(opener):
    return open_form(
        opener,
        '/admin/config.php?display=ringgroups&view=form&extdisplay=GRP-' + GROUP,
    )


def safe_form_fields(parser):
    allowed = (
        'account', 'description', 'grplist', 'strategy', 'grptime', 'grppre',
        'cwignore', 'cfignore', 'cpickup', 'needsconf', 'changecid',
        'goto0', 'ringing', 'annmsg_id', 'remotealert_id', 'toolate_id',
        'alertinfo', 'recording', 'progress', 'elsewhere', 'rvolume',
    )
    fields = {name: parser.fields[name] for name in allowed if name in parser.fields}
    fields['submit'] = 'Submit'
    selector = destination_selector(parser)
    if selector in parser.fields:
        fields[selector] = parser.fields[selector]
    return fields


def inventory(opener):
    _, parser = open_form(opener, '/admin/config.php?display=ringgroups&view=form')
    fields = (
        'account', 'description', 'grplist', 'strategy', 'grptime', 'grppre',
        'cwignore', 'cfignore', 'cpickup', 'needsconf', 'changecid', 'fixedcid',
        'goto0', 'ringing', 'annmsg_id', 'remotealert_id', 'toolate_id', 'recording',
    )
    labels = {
        'account': 'Ring Group Number', 'description': 'Ring Group Name',
        'grplist': 'Extensions', 'strategy': 'Ring Strategy', 'grptime': 'Ring Time',
        'grppre': 'Caller ID Name Prefix', 'cwignore': 'Call Waiting',
        'cfignore': 'Call Forwarding', 'cpickup': 'Call Pickup', 'needsconf': 'Confirm Calls',
        'changecid': 'Caller ID Mode', 'fixedcid': 'Fixed Caller ID',
        'goto0': 'Fail Over Destination', 'ringing': 'Music or Ringback',
        'annmsg_id': 'Announcement', 'remotealert_id': 'Remote Announcement',
        'toolate_id': 'Too-Late Announcement', 'recording': 'Call Recording Policy',
    }
    for field in fields:
        if field in parser.fields or field in parser.options:
            print('{} ({}) — {}'.format(field, parser.types.get(field, 'control'), labels[field]))
    print('Ring strategies offered={}. Failover categories offered={}.'.format(
        len(parser.options.get('strategy', [])), len(parser.options.get('goto0', [])),
    ))
    for field, label in (('strategy', 'Ring strategy choices'), ('changecid', 'Caller ID mode choices')):
        if field in parser.options:
            values = [value for value, _, _ in parser.options[field]]
            print('{}={}.'.format(label, ', '.join(values)))
    if 'cwignore' in parser.choices:
        print('Call-waiting choices={}.'.format(', '.join(parser.choices['cwignore'])))
    if 'changecid' in parser.fields or 'changecid' in parser.options or 'changecid' in parser.choices:
        print('Caller-ID mode is form-exposed; fixed caller-ID values will not be entered.')


def add_group(opener):
    if group_rows():
        raise RuntimeError('Candidate Ring Group already exists; refusing to overwrite it.')
    for extension in (EXTENSION_ONE, EXTENSION_TWO):
        assert_owned_extension(extension)
    url, parser = open_form(opener, '/admin/config.php?display=ringgroups&view=form')
    fields = safe_form_fields(parser)
    fields.update({
        'display': 'ringgroups', 'view': 'form', 'action': 'addGRP',
        'account': GROUP, 'description': GROUP_MARKER,
        'grplist': EXTENSION_ONE, 'strategy': choose_select(parser, 'strategy', 'ringall'),
        'grptime': choose_timing(parser),
    })
    fields['goto0'] = option_by_marker(parser, 'goto0', 'Extensions')
    fields[destination_selector(parser)] = destination_value(parser, EXTENSION_ONE)
    submit(opener, url, fields)
    assert_owned_group()
    print('Staged authenticated Ring Groups creation.')


def choose_select(parser, field, preferred):
    options = [value for value, _, _ in parser.options.get(field, [])]
    current = parser.fields.get(field, '')
    if preferred in options and preferred != current:
        return preferred
    alternate = next((value for value in options if value != current), None)
    if alternate is None:
        raise RuntimeError('The installed Ring Groups form has no alternate offered value for a safe test.')
    return alternate


def choose_timing(parser):
    if 'grptime' in parser.options:
        return choose_select(parser, 'grptime', '25')
    if 'grptime' in parser.fields:
        current = str(parser.fields.get('grptime', ''))
        return '25' if current != '25' else '30'
    raise RuntimeError('The installed Ring Groups form did not expose ring time.')


def group_changes(parser, group):
    if group == 'name':
        return {'description': GROUP_UPDATED}
    if group == 'members':
        return {'grplist': '{}\n{}'.format(EXTENSION_TWO, EXTENSION_ONE)}
    if group == 'routing':
        changes = {
            'strategy': choose_select(parser, 'strategy', 'hunt'),
            'grptime': choose_timing(parser),
            'grppre': 'WhatChanged Ring:',
        }
        if 'cwignore' in parser.choices:
            current = parser.fields.get('cwignore', '')
            changes['cwignore'] = next((value for value in parser.choices['cwignore'] if value != current), current)
        return changes
    if group == 'failover':
        return {
            'goto0': option_by_marker(parser, 'goto0', 'Extensions'),
            destination_selector(parser): destination_value(parser, EXTENSION_TWO),
        }
    if group == 'callerid':
        if 'did' in parser.choices.get('changecid', []) or 'did' in [value for value, _, _ in parser.options.get('changecid', [])]:
            return {'changecid': 'did'}
        raise RuntimeError('The installed form did not offer the safe inbound-DID caller-ID mode.')
    return {}


def save_group(opener, changes):
    current = assert_owned_group()
    url, parser = group_form(opener)
    if parser.fields.get('description') != current[1]:
        raise RuntimeError('Authenticated Ring Groups form did not read back the owned group marker.')
    fields = safe_form_fields(parser)
    fields.update({
        'display': 'ringgroups', 'view': 'form', 'action': 'edtGRP',
        'extdisplay': 'GRP-' + GROUP, 'account': GROUP,
    })
    fields.update(changes)
    for field in ('strategy', 'grptime', 'goto0', 'ringing', 'annmsg_id', 'remotealert_id', 'toolate_id'):
        if field in changes and field in parser.options:
            if str(changes[field]) not in [value for value, _, _ in parser.options[field]]:
                raise RuntimeError('The requested Ring Groups selection was not offered by the edit form.')
    for field in ('changecid', 'cwignore', 'cfignore', 'cpickup', 'needsconf', 'progress', 'elsewhere'):
        if field in changes and field in parser.choices and str(changes[field]) not in parser.choices[field]:
            raise RuntimeError('The requested Ring Groups toggle was not offered by the edit form.')
    if 'grplist' in changes:
        for extension in (EXTENSION_ONE, EXTENSION_TWO):
            assert_owned_extension(extension)
        members = [line.strip() for line in str(changes['grplist']).splitlines() if line.strip()]
        if members != [EXTENSION_TWO, EXTENSION_ONE]:
            raise RuntimeError('The requested Ring Group member list was outside the owned fixture set.')
    if 'goto0' in changes:
        fields[destination_selector(parser)] = destination_value(parser, EXTENSION_TWO)
    submit(opener, url, fields)
    updated = assert_owned_group()
    expected_description = changes.get('description', current[1])
    if updated[1] != expected_description:
        raise RuntimeError('Authenticated Ring Groups form did not preserve the owner marker.')
    print('Staged authenticated Ring Groups form change.')


def verify_member_readback(opener):
    assert_owned_group()
    _, parser = group_form(opener)
    members = [line.strip() for line in parser.fields.get('grplist', '').splitlines() if line.strip()]
    if members != [EXTENSION_TWO, EXTENSION_ONE]:
        raise RuntimeError('Authenticated Ring Groups form did not read back the owned extension order.')
    print('Authenticated Ring Groups form read back the owned extension order.')


def verify_caller_id_readback(opener, expected):
    assert_owned_group()
    _, parser = group_form(opener)
    actual = str(parser.fields.get('changecid', 'default'))
    if actual != expected or actual not in ('default', 'did', 'forcedid', 'fixed', 'extern'):
        raise RuntimeError('Authenticated Ring Groups form Caller ID mode readback did not match the staged safe option.')
    print('Authenticated Ring Groups form read back Caller ID mode: {}.'.format(actual))


def verify_group_page(opener, expected_fields, expected_after=None):
    url = BASE_URL + '/admin/config.php?display=pendingchanges'
    request = urllib.request.Request(url, headers={'Referer': url})
    page = opener.open(request, timeout=30).read().decode('utf-8', 'replace')
    if 'id="loginform"' in page:
        raise RuntimeError('FreePBX session expired while verifying Ring Groups presentation.')
    text = html.unescape(re.sub(r'<[^>]+>', ' ', page))
    expected_name = expected_after if expected_after and expected_after.startswith(GROUP_MARKER) else GROUP_UPDATED
    if expected_name.lower() not in text.lower() and GROUP_MARKER.lower() not in text.lower():
        raise RuntimeError('WhatChanged did not identify the synthetic Ring Group by name.')
    fields = [field.strip().lower() for field in expected_fields.split('|') if field.strip()]
    missing = [field for field in fields if field not in text.lower()]
    if missing:
        raise RuntimeError('WhatChanged did not render these Ring Groups labels: {}.'.format(', '.join(missing)))
    if expected_after and expected_after.lower() not in text.lower():
        mode_values = ('Default', 'Use Dialed Number', 'Force Dialed Number', 'Fixed CID Value', 'Outside Calls Fixed CID Value')
        mode_hits = [value for value in mode_values if value.lower() in text.lower()]
        raise RuntimeError('WhatChanged did not render the expected Ring Groups after value; caller-ID mode labels present={}.'.format(
            ', '.join(mode_hits) if mode_hits else 'none',
        ))
    if '/RINGGROUP/' in text or 'Raw evidence' in text:
        raise RuntimeError('WhatChanged exposed an opaque Ring Groups AstDB path or raw-evidence label.')
    print('WhatChanged rendered the Ring Group by its stable name with readable settings.')


def prepare_extensions(opener):
    ensure_candidates_absent()
    create_extension(opener, EXTENSION_ONE)
    create_extension(opener, EXTENSION_TWO)
    print('Prepared two owner-verified synthetic Ring Group extensions.')


def verify_destinations(opener):
    for extension in (EXTENSION_ONE, EXTENSION_TWO):
        assert_owned_extension(extension)
    _, parser = open_form(opener, '/admin/config.php?display=ringgroups&view=form')
    destination_value(parser, EXTENSION_ONE)
    destination_value(parser, EXTENSION_TWO)
    print('The authenticated form offered both owned extension destinations.')


def change_group(opener):
    _, parser = group_form(opener)
    group = os.environ.get('FREEPBX_RINGGROUP_GROUP', '')
    changes = group_changes(parser, group)
    if not changes:
        raise RuntimeError('No safe values were available for the requested Ring Groups field group.')
    save_group(opener, changes)
    if group == 'members':
        verify_member_readback(opener)
    elif group == 'callerid':
        verify_caller_id_readback(opener, changes['changecid'])


def verify_page(opener):
    verify_group_page(
        opener,
        os.environ.get('FREEPBX_RINGGROUP_EXPECTED_FIELDS', 'Ring Group Name'),
        os.environ.get('FREEPBX_RINGGROUP_EXPECTED_AFTER'),
    )


def remove_owned_group(opener):
    remove_group(opener)
    print('Removed only the owned Ring Group through the authenticated handler.')


def remove_owned_extensions(opener):
    for extension in (EXTENSION_ONE, EXTENSION_TWO):
        remove_extension(opener, extension)
    print('Removed only the two owned Ring Group extensions through the authenticated handler.')


def cleanup(opener):
    remove_group(opener)
    for extension in (EXTENSION_ONE, EXTENSION_TWO):
        remove_extension(opener, extension)
    ensure_candidates_absent()
    print('Owned Ring Group, extension, and AstDB fixtures are absent.')


def main():
    require_lab()
    opener = login()
    action = os.environ.get('FREEPBX_RINGGROUP_ACTION', 'inventory')
    handlers = {
        'inventory': lambda: inventory(opener),
        'ensure-absent': ensure_candidates_absent,
        'prepare-extensions': lambda: prepare_extensions(opener),
        'verify-destinations': lambda: verify_destinations(opener),
        'add-group': lambda: add_group(opener),
        'change-group': lambda: change_group(opener),
        'verify-page': lambda: verify_page(opener),
        'remove-group': lambda: remove_owned_group(opener),
        'remove-extensions': lambda: remove_owned_extensions(opener),
        'cleanup': lambda: cleanup(opener),
    }
    handler = handlers.get(action)
    if handler is None:
        raise RuntimeError('Unknown Ring Groups fixture action.')
    handler()


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        message = str(error)
        protected = (GROUP, EXTENSION_ONE, EXTENSION_TWO, GROUP_MARKER, GROUP_UPDATED,
                     EXTENSION_ONE_MARKER, EXTENSION_TWO_MARKER, 'lab@example.invalid')
        if any(value in message for value in protected):
            message = 'A protected synthetic Ring Group fixture was involved; details were suppressed.'
        print('Ring Groups fixture: {}'.format(message), file=sys.stderr)
        sys.exit(1)
