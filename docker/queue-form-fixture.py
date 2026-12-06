#!/usr/bin/env python3
"""Authenticated, ownership-guarded Core Queue fixture for the disposable lab."""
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
QUEUE = '79050'
EXTENSION = '79051'
FAILOVER_EXTENSION = '79052'
QUEUE_MARKER = 'WhatChanged 4E Synthetic Queue'
EXTENSION_MARKER = 'WhatChanged 4E Queue Member'
FAILOVER_MARKER = 'WhatChanged 4E Failover Target'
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


def lab_query(query, params=()):
    command = [
        'docker', 'compose', '-f', str(COMPOSE), 'exec', '-T', 'custom-watcher',
        'python', '-c', DB_QUERY, query, json.dumps(params),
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
    request = urllib.request.Request(url, data=body, headers={'Referer': url})
    page = opener.open(request, timeout=30).read().decode('utf-8', 'replace')
    if 'id="loginform"' in page:
        raise RuntimeError('Authentication to the disposable FreePBX lab failed.')
    return opener


def open_form(opener, path):
    url = BASE_URL + path
    request = urllib.request.Request(url, headers={'Referer': url})
    body = opener.open(request, timeout=30).read().decode('utf-8', 'replace')
    parser = INBOUND.parse_form(body)
    if 'id="loginform"' in body:
        raise RuntimeError('FreePBX session expired while reading the Queue form.')
    return url, parser


def submit(opener, url, fields):
    body = urllib.parse.urlencode(fields, doseq=True).encode()
    request = urllib.request.Request(url, data=body, headers={'Referer': url})
    try:
        page = opener.open(request, timeout=30).read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as error:
        response = error.read().decode('utf-8', 'replace')
        kind = re.search(r'(?:Fatal error|Uncaught)\s+([A-Za-z_\\][A-Za-z0-9_\\]*)', response)
        location = re.search(r' in ([^\s<>]+):(\d+)', response)
        if kind and location:
            raise RuntimeError('Queue handler PHP error {} at {}:{}.'.format(
                kind.group(1).split('\\')[-1], Path(location.group(1)).name, location.group(2),
            ))
        plain = html.unescape(re.sub(r'<[^>]+>', ' ', response))
        safe_messages = (
            r'Undefined array key "[A-Za-z0-9_.-]+"',
            r'Call to undefined (?:function|method) [A-Za-z0-9_\\:>-]+',
            r'Cannot access offset of type [A-Za-z]+ on [A-Za-z]+',
            r'Argument #[0-9]+ .*? must be of type [A-Za-z0-9_\\|]+',
        )
        for pattern in safe_messages:
            match = re.search(pattern, plain)
            if match:
                raise RuntimeError('Queue handler error: {}.'.format(match.group(0)))
        raise RuntimeError('Queue form handler returned HTTP {}.'.format(error.code))
    if 'id="loginform"' in page:
        raise RuntimeError('FreePBX authentication expired while saving the Queue form.')
    if 'Fatal error' in page or 'Whoops\\Exception\\ErrorException' in page:
        raise RuntimeError('The authenticated Queue form handler returned an application error.')
    return page


def queue_row():
    return lab_query('SELECT extension,descr FROM queues_config WHERE extension=%s', (QUEUE,))


def extension_rows(extension):
    devices = lab_query('SELECT id,description FROM devices WHERE id=%s', (extension,))
    users = lab_query('SELECT extension,name FROM users WHERE extension=%s', (extension,))
    return devices, users


def assert_owned_extension(extension=EXTENSION, marker=EXTENSION_MARKER):
    devices, users = extension_rows(extension)
    if len(devices) != 1 or len(users) != 1 or devices[0][1] != marker or users[0][1] != marker:
        raise RuntimeError('The synthetic Queue member is missing or is not owned by this fixture.')


def assert_owned_queue():
    rows = queue_row()
    if len(rows) != 1 or rows[0][1] not in (QUEUE_MARKER, QUEUE_MARKER + ' Updated'):
        raise RuntimeError('The synthetic Queue is missing or is not owned by this fixture.')
    return rows[0]


def ensure_candidates_absent():
    if queue_row():
        raise RuntimeError('A candidate Queue already exists; refusing to overwrite it.')
    detail_rows = lab_query('SELECT COUNT(*) FROM queues_details WHERE id=%s', (QUEUE,))[0][0]
    if detail_rows:
        raise RuntimeError('Orphan Queue detail records exist for the candidate; refusing to proceed.')
    for extension in (EXTENSION, FAILOVER_EXTENSION):
        devices, users = extension_rows(extension)
        if devices or users:
            raise RuntimeError('A candidate Queue destination already exists; refusing to overwrite it.')
    tables = {row[0] for row in lab_query(
        'SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name=%s',
        ('queues_members',),
    )}
    print('Synthetic Queue and member candidates are absent; queues_members table present={}.'.format(bool(tables)))


def remove_extension(opener):
    for extension, marker in ((EXTENSION, EXTENSION_MARKER), (FAILOVER_EXTENSION, FAILOVER_MARKER)):
        devices, users = extension_rows(extension)
        if devices or users:
            assert_owned_extension(extension, marker)
            url = BASE_URL + '/admin/ajax.php'
            submit(opener, url, {
                'command': 'delete', 'module': 'core', 'type': 'extensions',
                'extensions[]': extension,
            })
        devices, users = extension_rows(extension)
        if devices or users:
            raise RuntimeError('Owned synthetic Queue destination remained after authenticated cleanup.')


def remove_queue(opener):
    rows = queue_row()
    if rows:
        assert_owned_queue()
        url = BASE_URL + '/admin/config.php?display=queues'
        submit(opener, url, {'display': 'queues', 'action': 'delete', 'account': QUEUE})
    if queue_row() or lab_query('SELECT COUNT(*) FROM queues_details WHERE id=%s', (QUEUE,))[0][0]:
        raise RuntimeError('Owned synthetic Queue records remained after authenticated cleanup.')


def option_by_marker(parser, field, marker):
    marker = marker.casefold()
    options = parser.options.get(field, [])
    matches = [value for value, label, _ in options if marker in label.casefold()]
    if len(matches) != 1:
        raise RuntimeError('The authenticated Queue form did not offer exactly one matching option.')
    return matches[0]


def extension_destination(parser, marker=EXTENSION_MARKER):
    select = next((key for key in parser.options if key.startswith('Extensions')), None)
    if not select:
        raise RuntimeError('The authenticated Queue form did not expose an Extensions destination selector.')
    return option_by_marker(parser, select, marker)


def inventory(opener):
    _, parser = open_form(opener, '/admin/config.php?display=queues&view=form')
    fields = (
        'account', 'name', 'members', 'dynmembers', 'dynmemberonly', 'strategy',
        'timeout', 'retry', 'wrapuptime', 'maxlen', 'weight', 'joinempty',
        'leavewhenempty', 'announcefreq', 'announceposition', 'goto0',
    )
    labels = {
        'account': 'Queue Number', 'name': 'Queue Name', 'members': 'Static Agents',
        'dynmembers': 'Dynamic Agents', 'dynmemberonly': 'Restrict Dynamic Agents',
        'strategy': 'Ring Strategy', 'timeout': 'Agent Timeout', 'retry': 'Retry',
        'wrapuptime': 'Wrap-Up-Time', 'maxlen': 'Max Callers', 'weight': 'Queue Weight',
        'joinempty': 'Join Empty', 'leavewhenempty': 'Leave Empty',
        'announcefreq': 'Wait Announcement Frequency', 'announceposition': 'Announce Position',
        'goto0': 'Fail Over Destination',
    }
    for name in fields:
        if name in parser.fields or name in parser.options:
            print('{} ({}) — {}'.format(name, parser.types.get(name, 'control'), labels[name]))
    categories = [label for value, label, _ in parser.options.get('goto0', []) if value]
    print('Destination categories offered: {}'.format(len(categories)))
    print('Static and dynamic agent text fields exposed={}.'.format(
        'members' in parser.fields and 'dynmembers' in parser.fields,
    ))


def create_extension(opener, extension=EXTENSION, marker=EXTENSION_MARKER):
    url = BASE_URL + '/admin/ajax.php?module=core&command=quickcreate'
    response = submit(opener, url, {
        'tech': 'pjsip', 'extension': extension, 'name': marker,
        'outboundcid': '', 'email': 'lab@example.invalid', 'vm': 'no', 'vmpwd': '',
    })
    if '"status":true' not in response:
        raise RuntimeError('Authenticated Core quick-create did not confirm the synthetic Queue member.')
    assert_owned_extension(extension, marker)


def verify_form_choices(opener):
    assert_owned_extension()
    assert_owned_extension(FAILOVER_EXTENSION, FAILOVER_MARKER)
    _, parser = open_form(opener, '/admin/config.php?display=queues&view=form')
    extension_destination(parser)
    extension_destination(parser, FAILOVER_MARKER)
    print('The authenticated Queue form offered both owner-verified extension destinations.')


def queue_form(opener):
    return open_form(opener, '/admin/config.php?display=queues&view=form&extdisplay=' + QUEUE)


def create_queue(opener):
    if queue_row():
        raise RuntimeError('Candidate Queue already exists; refusing to overwrite it.')
    assert_owned_extension()
    assert_owned_extension(FAILOVER_EXTENSION, FAILOVER_MARKER)
    url, parser = open_form(opener, '/admin/config.php?display=queues&view=form')
    fields = dict(parser.fields)
    fields.pop('goto0', None)
    for value, _, _ in parser.options.get('goto0', []):
        fields.pop(value.replace(' ', '_') + '0', None)
    fields.pop('password', None)
    fields.update({
        'display': 'queues', 'view': 'form', 'extdisplay': '', 'action': 'add',
        'account': QUEUE, 'name': QUEUE_MARKER, 'members': '', 'dynmembers': '',
    })
    fields.setdefault('dynmemberonly', 'no')
    fields['goto0'] = option_by_marker(parser, 'goto0', 'Extensions')
    select = next((key for key in parser.options if key.startswith('Extensions')), None)
    if not select:
        raise RuntimeError('The Queue form did not offer a failover destination selector.')
    fields[select] = extension_destination(parser)
    submit(opener, url, fields)
    assert_owned_queue()
    print('Staged authenticated Core Queue creation.')


def changes_for_group(parser, group):
    if group == 'members':
        current = parser.fields.get('members', '')
        member_line = 'P{},0'.format(EXTENSION)
        if member_line not in current.splitlines():
            return {'members': (current + ('\n' if current else '') + member_line), 'dynmemberonly': 'yes'}
        return {'members': current, 'dynmemberonly': 'yes'}
    if group == 'routing':
        requested = {}
        strategy_options = [value for value, _, _ in parser.options.get('strategy', [])]
        if 'leastrecent' in strategy_options:
            requested['strategy'] = 'leastrecent'
        for field, preferred in (('timeout', '20'), ('retry', '10'), ('wrapuptime', '10')):
            options = [value for value, _, _ in parser.options.get(field, [])]
            current = parser.fields.get(field, '')
            choice = preferred if preferred in options and preferred != current else next(
                (value for value in options if value != current), None,
            )
            if choice is not None:
                requested[field] = choice
        if 'maxlen' in parser.fields:
            requested['maxlen'] = '3' if parser.fields.get('maxlen') != '3' else '4'
        if 'weight' in parser.fields:
            requested['weight'] = '2' if parser.fields.get('weight') != '2' else '3'
        return requested
    if group == 'caller-policy':
        requested = {}
        for field, value in (('joinempty', 'strict'), ('leavewhenempty', 'strict'),
                             ('announceposition', 'yes')):
            if value in parser.choices.get(field, []):
                requested[field] = value
        for field in ('announcefreq',):
            options = [value for value, _, _ in parser.options.get(field, [])]
            current = parser.fields.get(field, '')
            choice = next((value for value in options if value not in ('', '0', current)), None)
            if choice is not None:
                requested[field] = choice
        return requested
    return {}


def save_queue(opener, changes):
    row = assert_owned_queue()
    url, parser = queue_form(opener)
    if parser.fields.get('name') != row[1]:
        raise RuntimeError('Authenticated Queue edit form did not read back the owned marker.')
    fields = dict(parser.fields)
    fields.update({
        'display': 'queues', 'view': 'form', 'extdisplay': QUEUE,
        'action': 'edit', 'account': QUEUE,
    })
    fields.pop('password', None)
    fields.update(changes)
    for field in ('strategy', 'timeout', 'retry', 'wrapuptime', 'announcefreq'):
        if field in changes and field in parser.options:
            if str(changes[field]) not in [option[0] for option in parser.options[field]]:
                raise RuntimeError('The requested Queue selection is not offered by the edit form.')
    for field in ('joinempty', 'leavewhenempty', 'announceposition', 'dynmemberonly'):
        if field in changes and str(changes[field]) not in parser.choices.get(field, []):
            raise RuntimeError('The requested Queue policy is not offered by the edit form.')
    if 'members' in changes:
        assert_owned_extension()
        if 'P{},0'.format(EXTENSION) not in str(changes['members']).splitlines():
            raise RuntimeError('Static Queue member list was not limited to the owned extension.')
    if 'goto0' in changes:
        category = changes['goto0']
        category_value = option_by_marker(parser, 'goto0', category)
        select = category.replace(' ', '_') + '0'
        fields['goto0'] = category_value
        requested_destination = changes.get(select)
        allowed_destinations = {
            extension_destination(parser),
            extension_destination(parser, FAILOVER_MARKER),
        }
        if requested_destination not in allowed_destinations:
            raise RuntimeError('The requested Queue failover target is not an owned fixture destination.')
        fields[select] = requested_destination
    submit(opener, url, fields)
    updated = assert_owned_queue()
    if updated[1] != changes.get('name', row[1]):
        raise RuntimeError('Authenticated Queue form did not preserve the owner marker.')
    print('Staged authenticated Core Queue form change.')


def verify_member_readback(opener):
    assert_owned_queue()
    assert_owned_extension()
    _, parser = queue_form(opener)
    if 'P{},0'.format(EXTENSION) not in parser.fields.get('members', '').splitlines():
        raise RuntimeError('Authenticated Queue form did not read back the owned static member.')
    if parser.fields.get('dynmemberonly') != 'yes':
        raise RuntimeError('Authenticated Queue form did not read back the selected dynamic-member policy.')
    print('Authenticated form read back the static member and dynamic-member policy.')


def verify_queue_page(opener, expected_field, expected_after=None):
    url = BASE_URL + '/admin/config.php?display=pendingchanges'
    request = urllib.request.Request(url, headers={'Referer': url})
    page = opener.open(request, timeout=30).read().decode('utf-8', 'replace')
    if 'id="loginform"' in page:
        raise RuntimeError('FreePBX session expired while verifying Queue presentation.')
    text = html.unescape(re.sub(r'<[^>]+>', ' ', page))
    if expected_after and expected_after.startswith(QUEUE_MARKER):
        if expected_after.lower() not in text.lower():
            raise RuntimeError('WhatChanged did not identify the synthetic Queue by its name.')
    elif not re.search(r'Queue number [^ ]+', text):
        raise RuntimeError('WhatChanged did not identify the Queue with a stable queue-number label.')
    expected_fields = [field.strip().lower() for field in expected_field.split('|') if field.strip()]
    if not all(field in text.lower() for field in expected_fields):
        raise RuntimeError('WhatChanged did not render the Queue field label readably.')
    if expected_after and expected_after.lower() not in text.lower():
        raise RuntimeError('WhatChanged did not render the expected Queue after value.')
    if 'Raw evidence' in text:
        raise RuntimeError('WhatChanged used an opaque raw-evidence label for Queue changes.')
    print('WhatChanged rendered the Queue by its stable name and readable field evidence.')


def prepare_extensions(opener):
    ensure_candidates_absent()
    create_extension(opener)
    create_extension(opener, FAILOVER_EXTENSION, FAILOVER_MARKER)
    print('Prepared the owner-verified synthetic Queue member and failover target.')


def change_queue(opener):
    group = os.environ.get('FREEPBX_QUEUE_GROUP', '')
    _, parser = queue_form(opener)
    if group == 'failover':
        changes = {'goto0': 'Extensions'}
        select = next((key for key in parser.options if key.startswith('Extensions')), None)
        if not select:
            raise RuntimeError('The Queue edit form did not offer an Extensions failover selector.')
        changes[select] = extension_destination(parser, FAILOVER_MARKER)
    else:
        changes = changes_for_group(parser, group)
        if group == 'name':
            changes = {'name': QUEUE_MARKER + ' Updated'}
    if not changes:
        raise RuntimeError('The installed Queue form did not offer safe values for this control group.')
    save_queue(opener, changes)
    if group == 'members':
        verify_member_readback(opener)


def verify_page(opener):
    verify_queue_page(
        opener,
        os.environ.get('FREEPBX_QUEUE_EXPECTED_FIELD', 'Queue Name'),
        os.environ.get('FREEPBX_QUEUE_EXPECTED_AFTER'),
    )


def remove_owned_queue(opener):
    remove_queue(opener)
    print('Removed only the owned synthetic Queue through the authenticated handler.')


def remove_owned_extension(opener):
    remove_extension(opener)
    print('Removed only the owned synthetic Queue member through the authenticated handler.')


def cleanup(opener):
    remove_queue(opener)
    remove_extension(opener)
    ensure_candidates_absent()
    print('Owned Queue and member fixtures are absent.')


def main():
    require_lab()
    opener = login()
    action = os.environ.get('FREEPBX_QUEUE_ACTION', 'inventory')
    handlers = {
        'inventory': lambda: inventory(opener),
        'ensure-absent': ensure_candidates_absent,
        'prepare-extension': lambda: prepare_extensions(opener),
        'verify-destination': lambda: verify_form_choices(opener),
        'add-queue': lambda: create_queue(opener),
        'change-queue': lambda: change_queue(opener),
        'verify-page': lambda: verify_page(opener),
        'remove-queue': lambda: remove_owned_queue(opener),
        'remove-extension': lambda: remove_owned_extension(opener),
        'cleanup': lambda: cleanup(opener),
    }
    handler = handlers.get(action)
    if handler is None:
        raise RuntimeError('Unknown Queue fixture action.')
    handler()


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        message = str(error)
        if any(value in message for value in (QUEUE, EXTENSION, FAILOVER_EXTENSION, QUEUE_MARKER, EXTENSION_MARKER, FAILOVER_MARKER)):
            message = 'A protected synthetic Queue fixture was involved; details were suppressed.'
        print('Queue fixture: {}'.format(message), file=sys.stderr)
        sys.exit(1)
