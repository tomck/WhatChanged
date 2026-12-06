#!/usr/bin/env python3
"""Authenticated, owner-guarded Announcements coverage fixture for Docker."""
import html
import importlib.util
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = os.environ.get('FREEPBX_LAB_URL', 'http://127.0.0.1:8080').rstrip('/')
EXTENSION = '79074'
EXTENSION_NAME = 'WhatChanged 4L Internal Target'
ANNOUNCEMENT_NAME = 'WhatChanged 4L Synthetic Announcement'
ANNOUNCEMENT_UPDATED = ANNOUNCEMENT_NAME + ' Updated'
DESTINATION = 'from-did-direct,{},1'.format(EXTENSION)
COMPOSE = ROOT / 'docker' / 'docker-compose.yml'


def load_fixture(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'docker' / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


FORM = load_fixture('announcement_form_base', 'inbound-route-fixture.py')
RECORDING = load_fixture('announcement_recording_fixture', 'system-recording-form-fixture.py')


def require_lab():
    if BASE not in ('http://127.0.0.1:8080', 'http://127.0.0.1:8081',
                    'http://localhost:8080', 'http://localhost:8081') or not COMPOSE.is_file():
        raise RuntimeError('Refusing to run outside the fixed disposable FreePBX Docker lab.')


def query(sql, params=()):
    return FORM.lab_query(sql, params)


def extension_rows():
    devices = query('SELECT CAST(description AS CHAR) FROM devices WHERE id=%s', (EXTENSION,))
    users = query('SELECT CAST(name AS CHAR) FROM users WHERE extension=%s', (EXTENSION,))
    return devices, users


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
    deadline = __import__('time').time() + timeout
    while __import__('time').time() < deadline:
        if astdb_count() == 0:
            return
        __import__('time').sleep(1)
    raise RuntimeError('Owned support extension AstDB cleanup did not complete within the bounded wait.')


def cleanup_orphaned_support_astdb():
    """Remove only the fixed synthetic extension's orphaned AstDB namespaces."""
    devices, users = extension_rows()
    if devices or users or candidate_rows() or RECORDING.candidate_rows() or RECORDING.file_state('en'):
        raise RuntimeError('Refusing orphan recovery while a database or media fixture candidate exists.')
    if astdb_count() == 0:
        print('orphaned_support_astdb_removed=false')
        return
    for command in (
        'database deltree AMPUSER ' + EXTENSION,
        'database deltree DEVICE ' + EXTENSION,
        'database del CW ' + EXTENSION,
    ):
        subprocess.run(
            ['docker', 'compose', '-f', str(COMPOSE), 'exec', '-T', 'pbx',
             'asterisk', '-rx', command],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            text=True, timeout=30,
        )
    wait_astdb_clear()
    print('orphaned_support_astdb_removed=true')


def announcement_rows(recording_id=None):
    if recording_id is None:
        recording_id = str(RECORDING.owned_row()[0])
    return query(
        'SELECT CAST(announcement_id AS CHAR),CAST(description AS CHAR),'
        'CASE WHEN recording_id=%s THEN 1 ELSE 0 END,CAST(allow_skip AS CHAR),'
        'CASE WHEN post_dest=%s THEN 1 ELSE 0 END,'
        'CASE WHEN return_ivr IS NULL OR return_ivr IN (0,\'0\') THEN 1 ELSE 0 END,'
        'CASE WHEN noanswer IS NULL OR noanswer IN (0,\'0\') THEN 1 ELSE 0 END,'
        'CASE WHEN repeat_msg IS NULL OR repeat_msg=\'\' THEN 1 ELSE 0 END '
        'FROM announcement WHERE description IN (%s,%s)',
        (recording_id, DESTINATION, ANNOUNCEMENT_NAME, ANNOUNCEMENT_UPDATED),
    )


def own_announcement():
    rows = announcement_rows()
    if len(rows) != 1 or rows[0][1] not in (ANNOUNCEMENT_NAME, ANNOUNCEMENT_UPDATED):
        raise RuntimeError('Synthetic Announcement ownership could not be proved.')
    row = rows[0]
    if int(row[2]) != 1 or int(row[4]) != 1:
        raise RuntimeError('Owned Announcement media or destination does not match its synthetic fixtures.')
    if int(row[5]) != 1 or int(row[6]) != 1 or int(row[7]) != 1:
        raise RuntimeError('Owned Announcement has an unexpected untested control; refusing to continue.')
    return row


def candidate_rows():
    return query(
        'SELECT CAST(announcement_id AS CHAR),CAST(description AS CHAR) '
        'FROM announcement WHERE description IN (%s,%s)',
        (ANNOUNCEMENT_NAME, ANNOUNCEMENT_UPDATED),
    )


def assert_candidates_absent():
    devices, users = extension_rows()
    if candidate_rows() or devices or users or astdb_count():
        raise RuntimeError('An Announcement support fixture candidate is occupied; refusing to overwrite it.')
    if RECORDING.candidate_rows():
        raise RuntimeError('The owned System Recording candidate exists; guarded cleanup is required first.')


def reference_counts():
    recording_id = str(RECORDING.owned_row()[0])
    recording_refs = query('SELECT COUNT(*) FROM announcement WHERE recording_id=%s', (recording_id,))
    destination_refs = query('SELECT COUNT(*) FROM announcement WHERE post_dest=%s', (DESTINATION,))
    return int(recording_refs[0][0]), int(destination_refs[0][0])


def assert_owned_extension():
    devices, users = extension_rows()
    if len(devices) != 1 or devices[0][0] != EXTENSION_NAME:
        raise RuntimeError('Synthetic Core support extension ownership could not be proved.')
    if len(users) != 1 or users[0][0] != EXTENSION_NAME:
        raise RuntimeError('Synthetic Core support user ownership could not be proved.')


def assert_all_absent():
    devices, users = extension_rows()
    if candidate_rows() or devices or users or astdb_count():
        raise RuntimeError('Owned Announcement or Core support rows remain after cleanup.')
    if RECORDING.candidate_rows():
        raise RuntimeError('Owned System Recording row remains after cleanup.')
    if RECORDING.file_state('en'):
        raise RuntimeError('Owned synthetic media file remains after cleanup.')


def open_form(opener, announcement_id=None):
    params = {'display': 'announcement', 'view': 'form'}
    if announcement_id is not None:
        params['extdisplay'] = str(announcement_id)
    path = '/admin/config.php?' + urllib.parse.urlencode(params)
    return FORM.open_form(opener, path)


def extension_destination(parser):
    categories = parser.options.get('goto0', [])
    category = next((value for value, _label, _selected in categories
                     if value.replace(' ', '_').lower() == 'extensions'), None)
    if category is None:
        raise RuntimeError('Announcement form did not offer the Core Extensions destination category.')
    select_name = category.replace(' ', '_') + '0'
    matches = [value for value, label, _selected in parser.options.get(select_name, [])
               if EXTENSION_NAME.casefold() in label.casefold()]
    if len(matches) != 1 or matches[0] != DESTINATION:
        raise RuntimeError('Announcement form did not resolve exactly one destination to the owned Core extension.')
    return category, select_name, matches[0]


def recording_choice(parser):
    row = RECORDING.owned_row()
    recording_id = str(row[0])
    matches = [(value, label) for value, label, _selected in parser.options.get('recording_id', [])
               if value == recording_id and label == RECORDING.NAME]
    if len(matches) != 1:
        raise RuntimeError('Announcement form did not offer exactly the owned synthetic recording.')
    return recording_id


def inventory(opener, editing=False):
    current = own_announcement() if editing else None
    _url, _body, parser = open_form(opener, current[0] if current else None)
    names = sorted(set(parser.types) | set(parser.fields) | set(parser.options) | set(parser.choices))
    counts = {name: len(parser.options.get(name, parser.choices.get(name, [])))
              for name in sorted(set(parser.options) | set(parser.choices))}
    if editing:
        extension_destination(parser)
        recording_choice(parser)
    elif not any(value.replace(' ', '_').lower() == 'extensions'
                 for value, _label, _selected in parser.options.get('goto0', [])):
        raise RuntimeError('Announcement add form did not offer Core Extensions.')
    print('Announcements ' + ('edit' if editing else 'add') + '-form control names=' + ','.join(names))
    print('Announcements ' + ('edit' if editing else 'add') + '-form choice counts=' + json.dumps(counts, sort_keys=True))
    print('No option labels, identifiers, filenames, paths, destinations, or form values were printed.')


def assert_form(parser, editing=False, current=None):
    required = ('description', 'recording_id', 'allow_skip', 'return_ivr', 'noanswer', 'repeat_msg', 'goto0')
    if any(field not in parser.types and field not in parser.fields for field in required):
        raise RuntimeError('Authenticated Announcement form is missing an expected control.')
    category, select_name, destination = extension_destination(parser)
    recording_id = recording_choice(parser)
    if editing:
        if current is None or parser.fields.get('description') != current[1]:
            raise RuntimeError('Announcement edit form did not match the owned synthetic record.')
        if parser.fields.get('recording_id') != recording_id or parser.fields.get(select_name) != destination:
            raise RuntimeError('Announcement edit form no longer selects the owned recording and destination.')
        if parser.fields.get('return_ivr', '') not in ('', '0') or parser.fields.get('noanswer', '') not in ('', '0'):
            raise RuntimeError('Announcement edit form has an unexpected call-behavior setting; refusing to reuse it.')
        if parser.fields.get('repeat_msg', '') != '':
            raise RuntimeError('Announcement edit form has an unexpected replay-key setting; refusing to reuse it.')
    else:
        if parser.fields.get('description', '') or parser.fields.get('recording_id', ''):
            raise RuntimeError('Announcement add form contains a prefilled value; refusing to reuse it.')
    if set(parser.choices.get('allow_skip', [])) != {'1', ''}:
        raise RuntimeError('Announcement form did not offer the expected safe skip toggle.')
    return category, select_name, destination, recording_id


def create_extension(opener):
    devices, users = extension_rows()
    if devices or users:
        raise RuntimeError('Support extension candidate already exists; refusing to create or modify it.')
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


def submit_announcement(opener, action, description, allow_skip):
    editing = action == 'edit'
    current = own_announcement() if editing else None
    _url, _body, parser = open_form(opener, current[0] if current else None)
    category, select_name, destination, recording_id = assert_form(parser, editing=editing, current=current)
    fields = {
        'display': 'announcement', 'view': 'form', 'action': action,
        'extdisplay': current[0] if current else '',
        'announcement_id': current[0] if current else '',
        'description': description,
        'recording_id': recording_id,
        'allow_skip': '1' if allow_skip else '',
        'return_ivr': '', 'noanswer': '', 'repeat_msg': '',
        'goto0': category, select_name: destination,
    }
    FORM.submit(opener, BASE + '/admin/config.php?display=announcement', fields)
    return recording_id


def create_announcement(opener):
    if candidate_rows():
        raise RuntimeError('Announcement fixture candidate already exists; refusing to overwrite it.')
    recording_id = submit_announcement(opener, 'add', ANNOUNCEMENT_NAME, False)
    row = own_announcement()
    if row[1] != ANNOUNCEMENT_NAME or row[3] not in ('0', ''):
        raise RuntimeError('Authenticated Announcement add handler did not persist expected owned settings.')
    if int(row[2]) != 1 or int(row[4]) != 1:
        raise RuntimeError('Authenticated Announcement add handler did not preserve protected fixture bindings.')
    if not recording_id:
        raise RuntimeError('Announcement form did not bind the owned synthetic recording.')
    print('Created the owned Announcement through the authenticated handler with one owned recording and internal destination.')


def update_announcement(opener):
    row = own_announcement()
    if row[1] != ANNOUNCEMENT_NAME or row[3] not in ('0', ''):
        raise RuntimeError('Announcement update candidate does not match the expected pre-update state.')
    submit_announcement(opener, 'edit', ANNOUNCEMENT_UPDATED, True)
    updated = own_announcement()
    if updated[1] != ANNOUNCEMENT_UPDATED or updated[3] != '1':
        raise RuntimeError('Authenticated Announcement update did not persist description and safe skip toggle.')
    print('Updated the owned Announcement description and Allow Skip toggle through the authenticated form.')


def remove_announcement(opener):
    row = own_announcement()
    path = '/admin/config.php?' + urllib.parse.urlencode({
        'display': 'announcement', 'extdisplay': row[0], 'action': 'delete',
    })
    url = BASE + path
    request = urllib.request.Request(url, headers={'Referer': BASE + '/admin/config.php?display=announcement&view=form'})
    try:
        body = opener.open(request, timeout=45).read().decode('utf-8', 'replace')
    except Exception as error:
        raise RuntimeError('Authenticated Announcement delete handler failed.') from error
    if 'id="loginform"' in body or candidate_rows():
        raise RuntimeError('Authenticated Announcement delete handler did not remove the owned row.')
    recording_refs, destination_refs = reference_counts()
    if recording_refs or destination_refs:
        raise RuntimeError('Announcement cleanup left a recording or destination reference behind.')
    print('Removed the owned Announcement through its authenticated delete handler.')


def remove_extension(opener):
    assert_owned_extension()
    rows = query('SELECT COUNT(*) FROM announcement WHERE post_dest=%s', (DESTINATION,))
    if int(rows[0][0]) != 0:
        raise RuntimeError('An Announcement still references the owned destination; refusing extension cleanup.')
    FORM.submit(opener, BASE + '/admin/ajax.php', {
        'command': 'delete', 'module': 'core', 'type': 'extensions', 'extensions[]': EXTENSION,
    })
    devices, users = extension_rows()
    if devices or users:
        raise RuntimeError('Authenticated Core cleanup did not remove the owned support extension.')
    wait_astdb_clear()
    print('Removed the owned support extension through the authenticated Core handler.')


def verify_page(stage):
    expected = {
        'create': (ANNOUNCEMENT_NAME, 'Description', 'Allow caller to skip', 'No', 'Associated recording',
                   'Destination after playback', 'protected value changed'),
        'update': (ANNOUNCEMENT_UPDATED, 'Yes', 'No'),
        'remove': (ANNOUNCEMENT_UPDATED, 'Removed', 'protected value changed'),
    }
    url = BASE + '/admin/config.php?display=pendingchanges'
    request = urllib.request.Request(url, headers={'Referer': url})
    try:
        body = FORM.login().open(request, timeout=45).read().decode('utf-8', 'replace')
    except Exception as error:
        raise RuntimeError('Authenticated WhatChanged page could not be checked before Apply Config.') from error
    if 'id="loginform"' in body:
        raise RuntimeError('FreePBX session expired before Announcement page verification.')
    section = re.search(r'<section\b[^>]*>\s*<h3>Announcements</h3>.*?</section>', body, flags=re.I | re.S)
    if section is None:
        raise RuntimeError('WhatChanged Announcements section was not present.')
    visible = html.unescape(re.sub(r'<(script|style)\b[^>]*>.*?</\1\s*>|<[^>]+>', ' ', section.group(0), flags=re.I | re.S))
    visible = ' '.join(visible.split())
    if any(value not in visible for value in expected[stage]):
        raise RuntimeError('Readable Announcement evidence was missing before Apply Config.')
    forbidden = (
        DESTINATION, RECORDING.FILE_BASE, RECORDING.FILE_REFERENCE, '.wav', '/sounds/',
        'announcement_id', 'recording_id', 'post_dest',
    )
    if any(value and value.casefold() in visible.casefold() for value in forbidden):
        raise RuntimeError('WhatChanged exposed an Announcement ID, media path, raw destination, or internal field.')
    print('WhatChanged showed readable Announcement description/booleans and protected media/routing values before Apply Config.')


def state():
    devices, users = extension_rows()
    extension_owned = bool(devices and users and devices[0][0] == EXTENSION_NAME and users[0][0] == EXTENSION_NAME)
    announcement_owned = False
    try:
        own_announcement()
        announcement_owned = True
    except RuntimeError:
        pass
    recording_owned = bool(RECORDING.candidate_rows())
    file_present = RECORDING.file_state('en')
    print('owned_announcement=' + str(announcement_owned).lower()
          + ' owned_recording=' + str(recording_owned).lower()
          + ' synthetic_file=' + str(file_present).lower()
          + ' owned_support=' + str(extension_owned).lower())


def ensure_absent():
    assert_candidates_absent()
    if RECORDING.file_state('en'):
        raise RuntimeError('Synthetic System Recording file candidate already exists; refusing to overwrite it.')


def create_recording():
    if candidate_rows() or RECORDING.candidate_rows() or RECORDING.file_state('en'):
        raise RuntimeError('System Recording candidate already exists; refusing to overwrite it.')
    RECORDING.create_recording(FORM.login())


def create():
    assert_owned_extension()
    create_announcement(FORM.login())


def remove_recording():
    if candidate_rows():
        raise RuntimeError('An Announcement still exists; refusing to remove its recording dependency.')
    if query('SELECT COUNT(*) FROM announcement WHERE recording_id=%s', (str(RECORDING.owned_row()[0]),))[0][0]:
        raise RuntimeError('A remaining Announcement references the owned recording; refusing cleanup.')
    RECORDING.delete_recording(FORM.login())


def action_handlers():
    return {
        'ensure-absent': ensure_absent,
        'inventory-add': lambda: inventory(FORM.login()),
        'inventory-edit': lambda: inventory(FORM.login(), editing=True),
        'create-support': lambda: create_extension(FORM.login()),
        'create-recording': create_recording,
        'create': create,
        'update': lambda: update_announcement(FORM.login()),
        'remove': lambda: remove_announcement(FORM.login()),
        'remove-recording': remove_recording,
        'remove-support': lambda: remove_extension(FORM.login()),
        'cleanup-orphaned-support-astdb': cleanup_orphaned_support_astdb,
        'verify-create': lambda: verify_page('create'),
        'verify-update': lambda: verify_page('update'),
        'verify-remove': lambda: verify_page('remove'),
        'state': state,
        'verify-absent': assert_all_absent,
    }


def main():
    require_lab()
    if len(sys.argv) != 2:
        raise RuntimeError('Expected one Announcement fixture action.')
    action = sys.argv[1]
    handler = action_handlers().get(action)
    if handler is None:
        raise RuntimeError('Unknown Announcement fixture action.')
    handler()


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        message = str(error)
        private_values = (ANNOUNCEMENT_NAME, ANNOUNCEMENT_UPDATED, EXTENSION, EXTENSION_NAME,
                          DESTINATION, RECORDING.FILE_BASE, RECORDING.FILE_REFERENCE)
        if any(value in message for value in private_values):
            frame = __import__('traceback').extract_tb(error.__traceback__)[-2]
            message = 'Announcement fixture operation failed in ' + Path(frame.filename).name + ':' + str(frame.lineno) + ' (' + frame.name + ').'
        print(message, file=sys.stderr)
        sys.exit(1)
