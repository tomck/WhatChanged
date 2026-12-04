#!/usr/bin/env python3
"""Authenticated, owner-guarded Callbacks fixture for the disposable lab."""
import html
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = os.environ.get('FREEPBX_LAB_URL', 'http://127.0.0.1:8080').rstrip('/')
EXTENSION = '79073'
EXTENSION_NAME = 'WhatChanged Callback Destination'
CALLBACK_NAME = 'WhatChanged synthetic callback'
CALLBACK_UPDATED = CALLBACK_NAME + ' Updated'
CALLBACK_NUMBER = ''
CALLBACK_DESTINATION = 'from-did-direct,{},1'.format(EXTENSION)
COMPOSE = ROOT / 'docker' / 'docker-compose.yml'
IMPORT = importlib.util.spec_from_file_location('callback_form_base', ROOT / 'docker' / 'inbound-route-fixture.py')
FORM = importlib.util.module_from_spec(IMPORT)
IMPORT.loader.exec_module(FORM)


def require_lab():
    if BASE not in ('http://127.0.0.1:8080', 'http://127.0.0.1:8081',
                    'http://localhost:8080', 'http://localhost:8081') or not COMPOSE.is_file():
        raise RuntimeError('Refusing to run outside the fixed disposable FreePBX Docker lab.')


def query(sql, params=()):
    return FORM.lab_query(sql, params)


def extension_rows():
    devices = query('SELECT CAST(id AS CHAR),CAST(description AS CHAR) FROM devices WHERE id=%s', (EXTENSION,))
    users = query('SELECT CAST(extension AS CHAR),CAST(name AS CHAR) FROM users WHERE extension=%s', (EXTENSION,))
    return devices, users


def callback_rows():
    # Callback IDs and routing/number fields are used only for local ownership
    # predicates and are never printed, serialized, or written into reports.
    return query(
        'SELECT CAST(callback_id AS CHAR),CAST(description AS CHAR),CAST(sleep AS CHAR),CAST(timeout AS CHAR),'
        'CASE WHEN callbacknum IS NULL OR callbacknum=\'\' THEN 1 ELSE 0 END,'
        'CASE WHEN callerid IS NULL OR callerid=\'\' THEN 1 ELSE 0 END,'
        'CASE WHEN destination=%s THEN 1 ELSE 0 END '
        'FROM callback WHERE description IN (%s,%s)',
        (CALLBACK_DESTINATION, CALLBACK_NAME, CALLBACK_UPDATED),
    )


def callback_count():
    return int(query('SELECT COUNT(*) FROM callback WHERE destination=%s', (CALLBACK_DESTINATION,))[0][0])


def astdb_count():
    code = r'''import sqlite3,sys
extension=sys.argv[1]
c=sqlite3.connect('file:/var/lib/asterisk/astdb.sqlite3?mode=ro',uri=True)
try: print(c.execute('SELECT COUNT(*) FROM astdb WHERE key LIKE ? OR key LIKE ? OR key LIKE ?',('/AMPUSER/'+extension+'/%','/DEVICE/'+extension+'/%','/CW/'+extension)).fetchone()[0])
finally: c.close()'''
    result = subprocess.run(
        ['docker', 'compose', '-f', str(COMPOSE), 'exec', '-T', 'custom-watcher', 'python', '-c', code, EXTENSION],
        check=True, capture_output=True, text=True, timeout=30,
    )
    return int(result.stdout.strip())


def wait_astdb_clear(timeout=90):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if astdb_count() == 0:
            return
        time.sleep(1)
    raise RuntimeError('Owned support extension cleanup left AstDB keys behind after waiting for completion.')


def assert_owned_extension():
    devices, users = extension_rows()
    if len(devices) != 1 or devices[0][1] != EXTENSION_NAME:
        raise RuntimeError('Synthetic Core support extension ownership could not be proved.')
    if len(users) != 1 or users[0][1] != EXTENSION_NAME:
        raise RuntimeError('Synthetic Core support user ownership could not be proved.')


def owned_callback():
    rows = callback_rows()
    if len(rows) != 1 or rows[0][1] not in (CALLBACK_NAME, CALLBACK_UPDATED):
        raise RuntimeError('Synthetic Callback ownership could not be proved.')
    if int(rows[0][4]) != 1 or int(rows[0][5]) != 1 or int(rows[0][6]) != 1:
        raise RuntimeError('Owned Callback does not match the blank-number and owned-destination safeguards.')
    return rows[0]


def assert_candidates_absent():
    devices, users = extension_rows()
    if devices or users or callback_rows():
        raise RuntimeError('A Callback support or record candidate is already occupied; refusing to overwrite it.')


def assert_absent():
    devices, users = extension_rows()
    if devices or users or callback_rows() or callback_count() or astdb_count():
        raise RuntimeError('Owned Callback records, support extension, or AstDB keys remain after cleanup.')


def open_form(opener, editing=False, itemid=None):
    params = {'display': 'callback', 'view': 'form'}
    if editing:
        params['itemid'] = str(itemid)
    path = '/admin/config.php?' + urllib.parse.urlencode(params)
    return FORM.open_form(opener, path)


def extension_destination(parser):
    categories = parser.options.get('goto0', [])
    category = next((value for value, _label, _selected in categories
                     if value.replace(' ', '_').lower() == 'extensions'), None)
    if category is None:
        raise RuntimeError('Callback form did not offer the Core Extensions destination category.')
    select_name = category.replace(' ', '_') + '0'
    choices = parser.options.get(select_name, [])
    matches = [value for value, label, _selected in choices if EXTENSION_NAME.casefold() in label.casefold()]
    if len(matches) != 1 or matches[0] != CALLBACK_DESTINATION:
        raise RuntimeError('Callback form did not resolve exactly one destination to the owned Core extension.')
    return category, select_name, matches[0]


def inventory(opener, editing=False):
    item = owned_callback() if editing else None
    _url, _body, parser = open_form(opener, editing=editing, itemid=item[0] if item else None)
    fields = sorted(set(parser.types) | set(parser.fields) | set(parser.options) | set(parser.choices))
    counts = {name: len(parser.options.get(name, parser.choices.get(name, [])))
              for name in sorted(set(parser.options) | set(parser.choices))}
    if editing:
        extension_destination(parser)
    elif not any(value.replace(' ', '_').lower() == 'extensions'
                 for value, _label, _selected in parser.options.get('goto0', [])):
        raise RuntimeError('Callback add form did not offer the Core Extensions destination category.')
    label = 'edit' if editing else 'add'
    print('Callbacks ' + label + '-form field names=' + ','.join(fields))
    print('Callbacks ' + label + '-form choice counts=' + json.dumps(counts, sort_keys=True))
    print('Callback number, destination, caller ID, and field values were not printed.')


def assert_form(parser, editing=False, current=None):
    required = ('action', 'itemid', 'description', 'callbacknum', 'sleep', 'callerid', 'timeout', 'deptname')
    if any(field not in parser.types and field not in parser.fields for field in required):
        raise RuntimeError('Authenticated Callback form is missing an expected control.')
    category, select_name, destination = extension_destination(parser)
    if editing:
        if current is None or parser.fields.get('description') != current[1]:
            raise RuntimeError('Callback edit form did not match the owned synthetic record.')
        if parser.fields.get('callbacknum', '') != '' or parser.fields.get('callerid', '') != '':
            raise RuntimeError('Callback number or Caller ID is populated; refusing to inspect or reuse it.')
        if parser.fields.get(select_name) != destination:
            raise RuntimeError('Callback edit form destination no longer selects the owned support extension.')
    else:
        if parser.fields.get('description', '') or parser.fields.get('callbacknum', ''):
            raise RuntimeError('Callback add form is not blank; refusing a prefilled value.')
    return category, select_name, destination


def create_support_extension(opener):
    assert_candidates_absent()
    response = FORM.submit(opener, BASE + '/admin/ajax.php?module=core&command=quickcreate', {
        'tech': 'pjsip', 'extension': EXTENSION, 'name': EXTENSION_NAME,
        'outboundcid': '', 'email': '', 'vm': 'no', 'vmpwd': '',
    })
    try:
        result = json.loads(response)
    except ValueError as error:
        raise RuntimeError('Authenticated Core quick-create returned an unexpected response.') from error
    if not isinstance(result, dict) or result.get('status') is not True:
        raise RuntimeError('Authenticated Core quick-create did not confirm the owned support extension.')
    assert_owned_extension()
    print('Created the owned PJSIP support extension through the authenticated Core handler.')


def submit_callback(opener, action, description, sleep):
    editing = action == 'edit'
    current = owned_callback() if editing else None
    url, _body, parser = open_form(opener, editing=editing, itemid=current[0] if current else None)
    category, select_name, destination = assert_form(parser, editing=editing, current=current)
    fields = {
        'display': 'callback', 'action': action,
        'itemid': current[0] if current else '',
        'description': description,
        'callbacknum': '',
        'sleep': str(sleep),
        'callerid': '',
        'timeout': parser.fields.get('timeout', '0') if editing else '0',
        'deptname': '',
        'goto0': category,
        select_name: destination,
    }
    FORM.submit(opener, BASE + '/admin/config.php?display=callback', fields)
    return destination


def remove_callback(opener):
    row = owned_callback()
    if callback_count() != 1:
        raise RuntimeError('Callback destination is referenced by another row; refusing support cleanup.')
    path = '/admin/config.php?' + urllib.parse.urlencode({
        'display': 'callback', 'action': 'delete', 'itemid': row[0],
    })
    url = BASE + path
    request = urllib.request.Request(url, headers={'Referer': BASE + '/admin/config.php?display=callback&view=form'})
    try:
        body = opener.open(request, timeout=45).read().decode('utf-8', 'replace')
    except Exception as error:
        raise RuntimeError('Authenticated Callback delete handler failed.') from error
    if 'id="loginform"' in body or callback_rows():
        raise RuntimeError('Authenticated Callback delete handler left the owned row or expired the session.')
    print('Removed the owned Callback through its authenticated handler.')


def remove_support_extension(opener):
    assert_owned_extension()
    if callback_count():
        raise RuntimeError('A Callback still references the synthetic support extension; refusing its cleanup.')
    FORM.submit(opener, BASE + '/admin/ajax.php', {
        'command': 'delete', 'module': 'core', 'type': 'extensions', 'extensions[]': EXTENSION,
    })
    devices, users = extension_rows()
    if devices or users:
        raise RuntimeError('Authenticated Core cleanup did not remove the owned support extension.')
    wait_astdb_clear()
    print('Removed the owned support extension through the authenticated Core handler.')


def verify_page(stage):
    opener = FORM.login()
    url = BASE + '/admin/config.php?display=pendingchanges'
    request = urllib.request.Request(url, headers={'Referer': url})
    body = opener.open(request, timeout=45).read().decode('utf-8', 'replace')
    if 'id="loginform"' in body:
        raise RuntimeError('FreePBX session expired before WhatChanged Callback page verification.')
    section = re.search(r'<section\b[^>]*>\s*<h3>Callbacks</h3>.*?</section>', body, flags=re.I | re.S)
    if section is None:
        raise RuntimeError('WhatChanged Callbacks section was not present.')
    semantic = ' '.join(html.unescape(re.sub(r'<(script|style)\b[^>]*>.*?</\1\s*>|<[^>]+>', ' ', section.group(0), flags=re.I | re.S)).split())
    checks = {
        'create': (CALLBACK_NAME, 'Description', 'Delay before callback', 'Callback timeout', 'protected value changed'),
        'update': (CALLBACK_UPDATED, 'Delay before callback', '0', '1'),
        'remove': (CALLBACK_UPDATED, 'Removed'),
    }
    if any(value not in semantic for value in checks[stage]):
        raise RuntimeError('Readable Callback semantic evidence was missing before Apply Config.')
    # Readable labels such as "Destination after callback" are safe; the raw
    # destination, database identifiers, and internal field names are not.
    forbidden = (CALLBACK_DESTINATION, 'callback_id', 'callbacknum', 'callerid')
    for value in forbidden:
        if value and value.lower() in semantic.lower():
            raise RuntimeError('WhatChanged exposed a Callback record field or routing identifier.')
    if '555010' in semantic or '1800' in semantic:
        raise RuntimeError('WhatChanged exposed a callback number.')
    print('WhatChanged rendered readable, identifier-protected Callback evidence before Apply Config.')


def main():
    require_lab()
    if len(sys.argv) != 2:
        raise RuntimeError('Expected one Callback fixture action.')
    action = sys.argv[1]
    if action == 'ensure-absent':
        assert_candidates_absent()
        if callback_count() or astdb_count():
            raise RuntimeError('Callback candidate or support AstDB state is already in use.')
    elif action == 'inventory-add':
        inventory(FORM.login())
    elif action == 'inventory-edit':
        inventory(FORM.login(), editing=True)
    elif action == 'create-support':
        create_support_extension(FORM.login())
    elif action == 'create':
        assert_owned_extension()
        if callback_rows():
            raise RuntimeError('An owned Callback record already exists; refusing to overwrite it.')
        submit_callback(FORM.login(), 'add', CALLBACK_NAME, '0')
        row = owned_callback()
        if row[1] != CALLBACK_NAME or row[2] != '0':
            raise RuntimeError('Authenticated Callback add handler did not persist the expected owned metadata.')
        print('Created the owned Callback with blank number and caller ID, owned internal destination, and zero delay.')
    elif action == 'update':
        current = owned_callback()
        submit_callback(FORM.login(), 'edit', CALLBACK_UPDATED, '1')
        row = owned_callback()
        if row[1] != CALLBACK_UPDATED or row[2] != '1':
            raise RuntimeError('Authenticated Callback edit handler did not persist the safe description/delay update.')
        print('Updated the owned Callback description and delay using the authenticated form.')
    elif action == 'remove':
        remove_callback(FORM.login())
    elif action == 'remove-support':
        remove_support_extension(FORM.login())
    elif action == 'verify-create':
        verify_page('create')
    elif action == 'verify-update':
        verify_page('update')
    elif action == 'verify-remove':
        verify_page('remove')
    elif action == 'state':
        devices, users = extension_rows()
        extension_owned = bool(devices and users and devices[0][1] == EXTENSION_NAME and users[0][1] == EXTENSION_NAME)
        callback_owned = False
        try:
            owned_callback()
            callback_owned = True
        except RuntimeError:
            pass
        print('owned_support=' + str(extension_owned).lower() + ' owned_callback=' + str(callback_owned).lower())
    elif action == 'verify-absent':
        assert_absent()
    else:
        raise RuntimeError('Unknown Callback fixture action.')


if __name__ == '__main__':
    main()
