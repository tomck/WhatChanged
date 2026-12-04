#!/usr/bin/env python3
"""Authenticated, ownership-guarded Core, Misc Destinations, and Misc Applications lab fixture."""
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
EXTENSION = '79131'
FEATURE_CODE = '*879131'
EXTENSION_MARKER = 'WhatChanged 4K Misc Target'
DESTINATION_MARKER = 'WhatChanged 4K Misc Destination'
DESTINATION_UPDATED = DESTINATION_MARKER + ' Updated'
APPLICATION_MARKER = 'WhatChanged 4K Misc Application'
APPLICATION_UPDATED = APPLICATION_MARKER + ' Updated'
COMPOSE = ROOT / 'docker' / 'docker-compose.yml'
IMPORT = importlib.util.spec_from_file_location('misc_form_base', ROOT / 'docker' / 'inbound-route-fixture.py')
FORM = importlib.util.module_from_spec(IMPORT)
IMPORT.loader.exec_module(FORM)


def require_lab():
    if BASE not in ('http://127.0.0.1:8080', 'http://127.0.0.1:8081',
                    'http://localhost:8080', 'http://localhost:8081') or not COMPOSE.is_file():
        raise RuntimeError('Refusing to run outside the fixed disposable FreePBX Docker lab.')


def query(sql, params=()):
    return FORM.lab_query(sql, params)


def extension_rows():
    devices = query('SELECT id,description FROM devices WHERE id=%s', (EXTENSION,))
    users = query('SELECT extension,name FROM users WHERE extension=%s', (EXTENSION,))
    return devices, users


def destination_rows():
    return query(
        'SELECT id,description,destdial FROM miscdests WHERE description IN (%s,%s)',
        (DESTINATION_MARKER, DESTINATION_UPDATED),
    )


def application_rows():
    rows = query(
        'SELECT miscapps_id,ext,description,dest FROM miscapps WHERE description IN (%s,%s) OR ext=%s',
        (APPLICATION_MARKER, APPLICATION_UPDATED, FEATURE_CODE),
    )
    return rows


def featurecode_rows():
    return query(
        'SELECT modulename,featurename,defaultcode,customcode,enabled FROM featurecodes '
        'WHERE customcode=%s OR defaultcode=%s',
        (FEATURE_CODE, FEATURE_CODE),
    )


def astdb_row_count():
    code = r'''import sqlite3,sys
extension=sys.argv[1]
connection=sqlite3.connect('file:/var/lib/asterisk/astdb.sqlite3?mode=ro',uri=True)
try:
 rows=connection.execute('SELECT COUNT(*) FROM astdb WHERE key LIKE ? OR key LIKE ? OR key LIKE ?',('/AMPUSER/'+extension+'/%','/DEVICE/'+extension+'/%','/CW/'+extension)).fetchone()
 print(int(rows[0]))
finally:
 connection.close()'''
    result = subprocess.run(
        ['docker', 'compose', '-f', str(COMPOSE), 'exec', '-T', 'custom-watcher',
         'python', '-c', code, EXTENSION],
        check=True, capture_output=True, text=True, timeout=30,
    )
    return int(result.stdout.strip())


def wait_astdb_clear(timeout=90):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if astdb_row_count() == 0:
            return
        time.sleep(1)
    raise RuntimeError('Authenticated Core cleanup left owned AstDB keys behind after waiting for completion.')


def assert_owned_extension():
    devices, users = extension_rows()
    if len(devices) != 1 or devices[0][1] != EXTENSION_MARKER:
        raise RuntimeError('Synthetic Core extension ownership could not be proved.')
    if len(users) != 1 or users[0][1] != EXTENSION_MARKER:
        raise RuntimeError('Synthetic Core user ownership could not be proved.')


def owned_destination_id():
    rows = destination_rows()
    if len(rows) != 1 or rows[0][1] not in (DESTINATION_MARKER, DESTINATION_UPDATED) or str(rows[0][2]).strip() != EXTENSION:
        raise RuntimeError('Misc Destination ownership or internal target could not be proved.')
    return str(rows[0][0])


def owned_application_id():
    rows = application_rows()
    if len(rows) != 1 or rows[0][1] != FEATURE_CODE or rows[0][2] not in (APPLICATION_MARKER, APPLICATION_UPDATED):
        raise RuntimeError('Misc Application ownership could not be proved.')
    dest_id = owned_destination_id()
    if not re.fullmatch(r'ext-miscdests,' + re.escape(dest_id) + r',[0-9]+', str(rows[0][3])):
        raise RuntimeError('Misc Application is not routed to the owned Misc Destination.')
    return str(rows[0][0])


def assert_candidates_absent():
    devices, users = extension_rows()
    if devices or users or destination_rows() or application_rows() or featurecode_rows() or astdb_row_count():
        raise RuntimeError('A synthetic Misc coverage candidate is already in use; refusing to overwrite it.')


def assert_absent():
    devices, users = extension_rows()
    if devices or users or destination_rows() or application_rows() or featurecode_rows() or astdb_row_count():
        raise RuntimeError('Owned Misc fixtures or feature-code state remained after cleanup.')


def create_extension(opener):
    assert_candidates_absent()
    response = FORM.submit(opener, BASE + '/admin/ajax.php?module=core&command=quickcreate', {
        'tech': 'pjsip', 'extension': EXTENSION, 'name': EXTENSION_MARKER,
        'outboundcid': '', 'email': '', 'vm': 'no', 'vmpwd': '',
    })
    try:
        result = json.loads(response)
    except ValueError as error:
        raise RuntimeError('Authenticated Core quick-create returned an unexpected response.') from error
    if not isinstance(result, dict) or result.get('status') is not True:
        raise RuntimeError('Authenticated Core quick-create did not confirm the owned PJSIP extension.')
    assert_owned_extension()
    print('Created the owned PJSIP extension through the authenticated Core handler.')


def remove_extension(opener):
    assert_owned_extension()
    FORM.submit(opener, BASE + '/admin/ajax.php', {
        'command': 'delete', 'module': 'core', 'type': 'extensions', 'extensions[]': EXTENSION,
    })
    devices, users = extension_rows()
    if devices or users:
        raise RuntimeError('Authenticated Core cleanup did not remove the owned extension.')
    wait_astdb_clear()
    print('Removed the owned extension through the authenticated Core handler.')


def open_form(opener, module, edit_id=None):
    if module == 'miscdests':
        params = {'display': module, 'view': 'form'}
        if edit_id is not None:
            params['extdisplay'] = str(edit_id)
    elif module == 'miscapps':
        params = {'display': module, 'action': 'add' if edit_id is None else 'edit'}
        if edit_id is not None:
            params['extdisplay'] = str(edit_id)
    else:
        raise RuntimeError('Unknown Misc module form.')
    path = '/admin/config.php?' + urllib.parse.urlencode(params)
    return FORM.open_form(opener, path)


def inventory_summary(parser):
    field_names = sorted(set(parser.types) | set(parser.fields) | set(parser.choices) | set(parser.options))
    option_fields = sorted(set(parser.options) | set(parser.choices))
    return {
        'fields': field_names,
        'option_counts': {
            name: len(parser.options.get(name, parser.choices.get(name, [])))
            for name in option_fields
        },
    }


def app_destination_choice(parser):
    category_values = [value for value, _label, _selected in parser.options.get('goto0', [])]
    category = next((value for value in category_values if value.replace(' ', '_').lower() == 'misc_destinations'), None)
    if category is None:
        return None
    select_name = category.replace(' ', '_') + '0'
    options = parser.options.get(select_name, [])
    matches = [value for value, label, _selected in options if DESTINATION_MARKER.casefold() in label.casefold()]
    return matches[0] if len(matches) == 1 else None


def inventory(opener):
    _url, _body, dest_parser = open_form(opener, 'miscdests')
    _url, _body, app_parser = open_form(opener, 'miscapps')
    dest_summary = inventory_summary(dest_parser)
    app_summary = inventory_summary(app_parser)
    print('Misc Destinations field names=' + ','.join(dest_summary['fields']))
    print('Misc Destinations choice counts=' + json.dumps(dest_summary['option_counts'], sort_keys=True))
    print('Misc Applications field names=' + ','.join(app_summary['fields']))
    print('Misc Applications choice counts=' + json.dumps(app_summary['option_counts'], sort_keys=True))


def assert_destination_form(parser, editing=False):
    required = ('description', 'destdial', 'action', 'display', 'view', 'extdisplay')
    if any(name not in parser.types and name not in parser.fields for name in required):
        raise RuntimeError('Authenticated Misc Destinations form is missing an expected field.')
    expected_name = parser.fields.get('description', '') if editing else ''
    if editing and expected_name not in (DESTINATION_MARKER, DESTINATION_UPDATED):
        raise RuntimeError('Misc Destinations edit form did not identify the owned record.')
    expected_dial = EXTENSION if editing else ''
    if parser.fields.get('description', '') != expected_name or parser.fields.get('destdial', '') != expected_dial:
        raise RuntimeError('Misc Destinations form did not contain the expected owned or blank values.')


def submit_destination(opener, stage):
    assert_owned_extension()
    current_id = None
    if stage in ('update', 'remove'):
        current_id = owned_destination_id()
    url, _body, parser = open_form(opener, 'miscdests', current_id)
    editing = current_id is not None
    assert_destination_form(parser, editing=editing)
    if stage in ('create', 'update'):
        description = DESTINATION_MARKER if stage == 'create' else DESTINATION_UPDATED
        action = 'add' if stage == 'create' else 'edit'
        post_url = BASE + '/admin/config.php?display=miscdests'
        FORM.submit(opener, post_url, {
            'display': 'miscdests', 'view': 'form', 'action': action,
            'extdisplay': '' if current_id is None else current_id,
            'description': description, 'destdial': EXTENSION,
        })
        rows = destination_rows()
        if len(rows) != 1 or rows[0][1] != description or str(rows[0][2]).strip() != EXTENSION:
            raise RuntimeError('The authenticated Misc Destinations handler did not read back the owned target.')
    elif stage == 'remove':
        delete_url = BASE + '/admin/config.php?' + urllib.parse.urlencode({
            'display': 'miscdests', 'extdisplay': current_id, 'action': 'delete',
        })
        authenticated_get(opener, delete_url)
        if destination_rows():
            raise RuntimeError('The authenticated Misc Destinations handler did not remove the owned record.')
    else:
        raise RuntimeError('Unknown Misc Destinations lifecycle stage.')
    print('Submitted the owned Misc Destinations ' + stage + ' through the authenticated form handler.')


def assert_app_form(parser, editing=False):
    required = ('description', 'ext', 'enabled', 'goto0', 'action', 'miscapp_id', 'extdisplay')
    if any(name not in parser.types and name not in parser.fields and name not in parser.choices for name in required):
        raise RuntimeError('Authenticated Misc Applications form is missing an expected field.')
    if not parser.options.get('goto0'):
        raise RuntimeError('Misc Applications form did not offer a destination category selector.')
    expected_name = parser.fields.get('description', '') if editing else ''
    if editing and expected_name not in (APPLICATION_MARKER, APPLICATION_UPDATED):
        raise RuntimeError('Misc Applications edit form did not identify the owned record.')
    expected_code = FEATURE_CODE if editing else ''
    if parser.fields.get('description', '') != expected_name or parser.fields.get('ext', '') != expected_code:
        raise RuntimeError('Misc Applications form did not contain the expected owned or blank values.')


def submit_application(opener, stage):
    assert_owned_extension()
    dest_id = owned_destination_id()
    app_id = owned_application_id() if stage in ('update', 'remove') else None
    url, _body, parser = open_form(opener, 'miscapps', app_id)
    assert_app_form(parser, editing=app_id is not None)
    choice = app_destination_choice(parser)
    if choice is None or not re.fullmatch(r'ext-miscdests,' + re.escape(dest_id) + r',[0-9]+', choice):
        raise RuntimeError('The authenticated Misc Applications form did not offer exactly the owned internal destination.')
    if stage in ('create', 'update'):
        if '1' not in parser.choices.get('enabled', []) or '' not in parser.choices.get('enabled', []):
            raise RuntimeError('Misc Applications form did not expose deterministic enabled/disabled controls.')
        description = APPLICATION_MARKER if stage == 'create' else APPLICATION_UPDATED
        action = 'add' if stage == 'create' else 'edit'
        FORM.submit(opener, BASE + '/admin/config.php?display=miscapps', {
            'display': 'miscapps', 'action': action, 'extdisplay': '' if app_id is None else app_id,
            'miscapp_id': '' if app_id is None else app_id, 'description': description,
            'ext': FEATURE_CODE, 'enabled': '1' if stage == 'create' else '',
            'goto0': 'Misc_Destinations', 'Misc_Destinations0': choice,
        })
        row_id = owned_application_id()
        row = next(item for item in application_rows() if str(item[0]) == row_id)
        if row[2] != description or str(row[3]) != choice:
            raise RuntimeError('The authenticated Misc Applications handler did not read back the owned destination.')
        codes = query(
            'SELECT enabled,defaultcode,customcode FROM featurecodes WHERE modulename=%s AND featurename=%s',
            ('miscapps', 'miscapp_' + row_id),
        )
        if len(codes) != 1:
            raise RuntimeError('Misc Applications feature-code state could not be read back.')
        expected_enabled = 1 if stage == 'create' else 0
        if int(codes[0][0]) != expected_enabled:
            raise RuntimeError('Misc Applications enable state did not match the authenticated form selection.')
    elif stage == 'remove':
        delete_url = BASE + '/admin/config.php?' + urllib.parse.urlencode({
            'display': 'miscapps', 'action': 'delete', 'extdisplay': app_id,
        })
        authenticated_get(opener, delete_url)
        if application_rows() or featurecode_rows():
            raise RuntimeError('The authenticated Misc Applications handler did not remove owned feature-code state.')
    else:
        raise RuntimeError('Unknown Misc Applications lifecycle stage.')
    print('Submitted the owned Misc Applications ' + stage + ' through the authenticated form handler.')


def authenticated_get(opener, url):
    request = urllib.request.Request(url, headers={'Referer': BASE + '/admin/config.php?display=miscapps'})
    try:
        body = opener.open(request, timeout=45).read().decode('utf-8', 'replace')
    except Exception as error:
        raise RuntimeError('Authenticated Misc deletion handler failed.') from error
    if 'id="loginform"' in body:
        raise RuntimeError('FreePBX session expired during the authenticated deletion handler.')


def verify_page(stage):
    opener = FORM.login()
    url = BASE + '/admin/config.php?display=pendingchanges'
    request = urllib.request.Request(url, headers={'Referer': url})
    try:
        body = opener.open(request, timeout=45).read().decode('utf-8', 'replace')
    except Exception as error:
        raise RuntimeError('The authenticated WhatChanged page could not be read.') from error
    if 'id="loginform"' in body:
        raise RuntimeError('FreePBX session expired before WhatChanged page verification.')
    body = re.sub(r'<(script|style)\b[^>]*>.*?</\1\s*>', ' ', body, flags=re.I | re.S)
    visible = ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', body)).split())
    checks = {
        'extension': (EXTENSION_MARKER, EXTENSION),
        'destination-create': ('Misc Destinations', DESTINATION_MARKER, 'Dial target', EXTENSION),
        'destination-update': ('Misc Destinations', DESTINATION_UPDATED, 'Description', DESTINATION_MARKER),
        'destination-remove': ('Misc Destinations', DESTINATION_MARKER, 'Removed'),
        'application-create': ('Misc Applications', APPLICATION_MARKER, 'Feature code', FEATURE_CODE, 'Destination', 'Enabled', 'Yes'),
        'application-update': ('Misc Applications', APPLICATION_UPDATED, 'Description', APPLICATION_MARKER, 'Enabled', 'No'),
        'application-remove': ('Misc Applications', APPLICATION_UPDATED, 'Removed'),
        'extension-cleanup': (EXTENSION_MARKER, 'Removed'),
    }
    required = checks[stage]
    if any(value not in visible for value in required):
        raise RuntimeError('Readable owned Misc evidence is missing from WhatChanged.')
    for forbidden in ('miscapps_id', 'destdial', 'ext-miscdests,'):
        if forbidden in visible:
            raise RuntimeError('WhatChanged exposed an internal Misc record field or secret-like control.')
    print('WhatChanged shows readable owned Misc evidence before Apply Config.')


def state():
    devices, users = extension_rows()
    extension_owned = bool(devices and users and devices[0][1] == EXTENSION_MARKER and users[0][1] == EXTENSION_MARKER)
    destinations = destination_rows()
    dest_owned = bool(len(destinations) == 1 and destinations[0][1] in (DESTINATION_MARKER, DESTINATION_UPDATED)
                       and str(destinations[0][2]).strip() == EXTENSION)
    applications = application_rows()
    featurecodes = featurecode_rows()
    app_owned = False
    if applications:
        try:
            owned_application_id()
            app_owned = True
        except RuntimeError:
            raise RuntimeError('A candidate Misc Application is not safely owned by this fixture.')
    elif featurecodes:
        raise RuntimeError('An orphan feature-code record exists at the owned candidate.')
    if bool(destinations) != dest_owned or bool(devices or users) != extension_owned:
        raise RuntimeError('A candidate Misc fixture is not safely owned by this run.')
    if not extension_owned and astdb_row_count():
        raise RuntimeError('Owned extension AstDB keys remain after the Core record was removed.')
    print('owned_extension=' + str(extension_owned).lower()
          + ' owned_destination=' + str(dest_owned).lower()
          + ' owned_application=' + str(app_owned).lower())


def main():
    require_lab()
    actions = ('state', 'ensure-absent', 'inventory', 'create-extension', 'remove-extension',
               'create-destination', 'update-destination', 'remove-destination',
               'create-application', 'update-application', 'remove-application',
               'verify-extension', 'verify-destination-create', 'verify-destination-update',
               'verify-destination-remove', 'verify-application-create', 'verify-application-update',
               'verify-application-remove', 'verify-extension-cleanup')
    if len(sys.argv) != 2 or sys.argv[1] not in actions:
        raise RuntimeError('Usage: misc-form-fixture.py state|ensure-absent|inventory|create-extension|...')
    action = sys.argv[1]
    if action == 'state':
        state()
    elif action == 'ensure-absent':
        assert_candidates_absent()
        print('All synthetic Misc candidates are absent.')
    elif action.startswith('verify-'):
        verify_page(action[len('verify-'):])
    else:
        opener = FORM.login()
        if action == 'inventory':
            assert_owned_extension()
            inventory(opener)
        elif action == 'create-extension':
            create_extension(opener)
        elif action == 'remove-extension':
            remove_extension(opener)
        elif action.endswith('-destination'):
            stage = action.split('-', 1)[0]
            submit_destination(opener, stage)
        elif action.endswith('-application'):
            stage = action.split('-', 1)[0]
            submit_application(opener, stage)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        message = str(error)
        if any(value in message for value in (EXTENSION, FEATURE_CODE, EXTENSION_MARKER,
                DESTINATION_MARKER, DESTINATION_UPDATED, APPLICATION_MARKER, APPLICATION_UPDATED)):
            message = 'Misc fixture operation failed with a protected synthetic identifier.'
        print(message, file=sys.stderr)
        sys.exit(1)
