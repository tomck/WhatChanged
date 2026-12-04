#!/usr/bin/env python3
"""Authenticated, ownership-guarded Conferences fixture for the disposable lab."""
import html
import importlib.util
import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = os.environ.get('FREEPBX_LAB_URL', 'http://127.0.0.1:8080').rstrip('/')
ROOM = '799421'
NAME = 'WhatChanged synthetic conference'
UPDATED = NAME + ' Updated'
COMPOSE = ROOT / 'docker' / 'docker-compose.yml'
IMPORT = importlib.util.spec_from_file_location('conference_form_base', ROOT / 'docker' / 'inbound-route-fixture.py')
FORM = importlib.util.module_from_spec(IMPORT)
IMPORT.loader.exec_module(FORM)


def require_lab():
    if BASE not in ('http://127.0.0.1:8080', 'http://127.0.0.1:8081',
                    'http://localhost:8080', 'http://localhost:8081') or not COMPOSE.is_file():
        raise RuntimeError('Refusing to run outside the fixed disposable FreePBX Docker lab.')


def query(sql, params=()):
    return FORM.lab_query(sql, params)


def rows():
    # Deliberately never SELECT PINs, secret options, or media associations.
    return query('SELECT CAST(exten AS CHAR),CAST(description AS CHAR),CAST(users AS CHAR) FROM meetme WHERE exten=%s', (ROOM,))


def astdb_count():
    code = r'''import sqlite3,sys
room=sys.argv[1]
c=sqlite3.connect('file:/var/lib/asterisk/astdb.sqlite3?mode=ro',uri=True)
try: print(c.execute('SELECT COUNT(*) FROM astdb WHERE key LIKE ?',('/CONFERENCE/'+room+'/%',)).fetchone()[0])
finally: c.close()'''
    result = subprocess.run(
        ['docker', 'compose', '-f', str(COMPOSE), 'exec', '-T', 'custom-watcher', 'python', '-c', code, ROOM],
        check=True, capture_output=True, text=True, timeout=30,
    )
    return int(result.stdout.strip())


def owned():
    found = rows()
    if len(found) != 1 or found[0][1] not in (NAME, UPDATED):
        raise RuntimeError('Synthetic conference ownership could not be proved.')
    return found[0]


def assert_absent():
    if rows() or astdb_count():
        raise RuntimeError('The conference candidate is occupied or owned Conference AstDB state remains.')


def open_form(opener, editing=False):
    import urllib.parse
    query_string = {'display': 'conferences', 'view': 'form'}
    if editing:
        query_string['extdisplay'] = ROOM
    return FORM.open_form(opener, '/admin/config.php?' + urllib.parse.urlencode(query_string))


def safe_media(parser):
    for key in ('joinmsg_id', 'music'):
        value = parser.fields.get(key, '')
        if value not in ('', 'inherit', '0'):
            raise RuntimeError('Conference form selected an existing media association; refusing to reuse it.')


def post(opener, action, name=None, users='2'):
    import urllib.parse
    editing = action == 'edit'
    url, _body, parser = open_form(opener, editing=editing)
    required = ('account', 'name', 'userpin', 'adminpin', 'options', 'joinmsg_id', 'music', 'users', 'language', 'timeout')
    if any(field not in parser.types and field not in parser.fields for field in required):
        raise RuntimeError('Authenticated Conferences form is missing a required field.')
    if editing:
        current = owned()
        if parser.fields.get('account') != ROOM or parser.fields.get('name') != current[1]:
            raise RuntimeError('Conference edit form did not match the owned synthetic record.')
        if parser.fields.get('userpin', '') or parser.fields.get('adminpin', ''):
            raise RuntimeError('Conference PIN fields are populated; refusing to overwrite protected values.')
        if parser.fields.get('joinmsg_id', '') not in ('', '0') or parser.fields.get('music', '') not in ('', 'inherit', '0'):
            raise RuntimeError('Conference media association is not the expected empty synthetic value.')
    else:
        if parser.fields.get('account', '') or parser.fields.get('name', ''):
            raise RuntimeError('Conference add form was not blank; refusing to overwrite a prefilled value.')
    safe_media(parser)
    fields = {
        'display': 'conferences', 'view': 'form', 'action': action,
        'extdisplay': ROOM if editing else '', 'orig_account': ROOM if editing else '',
        'account': ROOM, 'name': name if name is not None else NAME,
        'userpin': '', 'adminpin': '', 'options': '', 'joinmsg_id': '', 'music': '',
        'users': users, 'language': '', 'timeout': '21600',
    }
    # Checkboxes are intentionally left unchecked. Do not add media or PIN values.
    FORM.submit(opener, BASE + '/admin/config.php?display=conferences', fields)


def inventory(opener, editing=False):
    if editing:
        owned()
    _url, _body, parser = open_form(opener, editing=editing)
    names = sorted(set(parser.types) | set(parser.fields) | set(parser.options) | set(parser.choices))
    counts = {name: len(parser.options.get(name, parser.choices.get(name, [])))
              for name in sorted(set(parser.options) | set(parser.choices))}
    label = 'edit' if editing else 'add'
    print('Conferences ' + label + '-form field names=' + ','.join(names))
    print('Conferences ' + label + '-form option counts=' + json.dumps(counts, sort_keys=True))
    print('PIN and media values were not printed.')


def verify_page(opener, expected_name, expected_users):
    url = BASE + '/admin/config.php?display=pendingchanges'
    request = urllib.request.Request(url, headers={'Referer': url})
    body = opener.open(request, timeout=45).read().decode('utf-8', 'replace')
    if 'id="loginform"' in body:
        raise RuntimeError('FreePBX session expired before WhatChanged presentation verification.')
    visible = ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', body)).split())
    record = owned()
    if record[1] != expected_name or record[2] != expected_users:
        raise RuntimeError('Conference watcher state does not match the requested semantic page assertion.')
    if expected_name not in visible or 'Conferences' not in visible or 'Maximum participants' not in visible:
        raise RuntimeError('WhatChanged did not render readable conference settings before Apply Config.')
    if expected_users not in visible:
        raise RuntimeError('WhatChanged did not render the expected participant-limit value.')
    section = re.search(r'<section\b[^>]*>\s*<h3>Conferences</h3>.*?</section>', body, flags=re.I | re.S)
    if section is None:
        raise RuntimeError('WhatChanged conference section was not present in the page markup.')
    semantic = section.group(0)
    leaks = [label for label, value in (
        ('record_number', ROOM), ('user_pin_marker', '3141'),
        ('admin_pin_marker', '271828'), ('raw_astdb_path', '/CONFERENCE/'),
    ) if value in semantic]
    if leaks:
        raise RuntimeError('Conference page privacy check failed: ' + ','.join(leaks))
    print('WhatChanged rendered readable conference settings before Apply Config; PIN fields remain redacted.')


def verify_removed_page(opener):
    url = BASE + '/admin/config.php?display=pendingchanges'
    request = urllib.request.Request(url, headers={'Referer': url})
    body = opener.open(request, timeout=45).read().decode('utf-8', 'replace')
    visible = ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', body)).split())
    if UPDATED not in visible or 'Conferences' not in visible or 'Removed' not in visible:
        raise RuntimeError('WhatChanged did not render the readable conference removal before Apply Config.')
    section = re.search(r'<section\b[^>]*>\s*<h3>Conferences</h3>.*?</section>', body, flags=re.I | re.S)
    if section is None:
        raise RuntimeError('WhatChanged conference section was not present on the removal page.')
    semantic = section.group(0)
    leaks = [label for label, value in (
        ('record_number', ROOM), ('user_pin_marker', '3141'),
        ('admin_pin_marker', '271828'), ('raw_astdb_path', '/CONFERENCE/'),
    ) if value in semantic]
    if leaks:
        raise RuntimeError('Conference removal page privacy check failed: ' + ','.join(leaks))
    print('WhatChanged rendered the conference removal before Apply Config; PIN fields remain protected.')


def main():
    require_lab()
    if len(sys.argv) != 2:
        raise RuntimeError('Expected one action.')
    action = sys.argv[1]
    if action == 'ensure-absent':
        assert_absent()
    elif action == 'inventory':
        inventory(FORM.login())
    elif action == 'inventory-edit':
        inventory(FORM.login(), editing=True)
    elif action == 'create':
        assert_absent()
        post(FORM.login(), 'add', NAME, '2')
        if len(rows()) != 1 or rows()[0][1:] != [NAME, '2']:
            raise RuntimeError('Authenticated conference add handler did not create the expected owned record.')
        print('Created the owned synthetic conference through the authenticated form.')
    elif action == 'update':
        owned()
        post(FORM.login(), 'edit', UPDATED, '3')
        if len(rows()) != 1 or rows()[0][1:] != [UPDATED, '3']:
            raise RuntimeError('Authenticated conference edit handler did not update the owned metadata/policy.')
        print('Updated the owned synthetic conference name and participant limit.')
    elif action == 'verify-create':
        verify_page(FORM.login(), NAME, '2')
    elif action == 'verify-update':
        verify_page(FORM.login(), UPDATED, '3')
    elif action == 'verify-remove':
        if rows():
            raise RuntimeError('Conference removal has not completed before presentation verification.')
        verify_removed_page(FORM.login())
    elif action == 'remove':
        import urllib.parse
        owned()
        opener = FORM.login()
        url = BASE + '/admin/config.php?' + urllib.parse.urlencode({'display': 'conferences'})
        FORM.submit(opener, url, {'display': 'conferences', 'action': 'delete', 'extdisplay': ROOM})
        if rows():
            raise RuntimeError('Authenticated Conferences delete handler left the owned record behind.')
        print('Removed the owned synthetic conference through the authenticated form handler.')
    elif action == 'state':
        found = rows()
        is_owned = len(found) == 1 and found[0][1] in (NAME, UPDATED)
        print('owned_conference=' + str(is_owned).lower())
    elif action == 'verify-absent':
        assert_absent()
    else:
        raise RuntimeError('Unknown conference fixture action.')


if __name__ == '__main__':
    main()
