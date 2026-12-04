#!/usr/bin/env python3
"""Authenticated, ownership-guarded Core and Follow Me fixture for the Docker lab."""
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
EXTENSION = '79121'
MARKER = 'WhatChanged 4J Follow Me Target'
COMPOSE = ROOT / 'docker' / 'docker-compose.yml'
IMPORT = importlib.util.spec_from_file_location('followme_form_base', ROOT / 'docker' / 'inbound-route-fixture.py')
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


def followme_rows():
    return query(
        'SELECT grpnum,strategy,grptime,grppre,grplist,annmsg_id,postdest,dring,needsconf,'
        'remotealert_id,toolate_id,ringing,pre_ring,calendar_enable,calendar_id,calendar_group_id,'
        'calendar_match,rvolume FROM findmefollow WHERE grpnum=%s',
        (EXTENSION,),
    )


def astdb_rows():
    code = r'''import json,sqlite3,sys
extension=sys.argv[1]
connection=sqlite3.connect('file:/var/lib/asterisk/astdb.sqlite3?mode=ro',uri=True)
try:
 rows=connection.execute('SELECT key,value FROM astdb WHERE key LIKE ? ORDER BY key',('/AMPUSER/'+extension+'/followme/%',)).fetchall()
 print(json.dumps(rows))
finally:
 connection.close()'''
    result = subprocess.run(
        ['docker', 'compose', '-f', str(COMPOSE), 'exec', '-T', 'custom-watcher',
         'python', '-c', code, EXTENSION],
        check=True, capture_output=True, text=True, timeout=30,
    )
    return json.loads(result.stdout)


def ensure_candidates_absent():
    devices, users = extension_rows()
    if devices or users or followme_rows() or astdb_rows():
        raise RuntimeError('The synthetic extension or Follow Me candidate is already in use; refusing to overwrite it.')


def assert_owned_extension():
    devices, users = extension_rows()
    if len(devices) != 1 or devices[0][1] != MARKER:
        raise RuntimeError('Synthetic Core extension ownership could not be proved.')
    if len(users) != 1 or users[0][1] != MARKER:
        raise RuntimeError('Synthetic Core user ownership could not be proved.')


def assert_absent_extension():
    devices, users = extension_rows()
    if devices or users or followme_rows() or astdb_rows():
        raise RuntimeError('Owned Follow Me extension data remained after authenticated cleanup.')


def create_extension(opener):
    ensure_candidates_absent()
    response = FORM.submit(opener, BASE + '/admin/ajax.php?module=core&command=quickcreate', {
        'tech': 'pjsip', 'extension': EXTENSION, 'name': MARKER,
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
    assert_absent_extension()
    print('Removed the owned extension and its Follow Me state through the authenticated Core handler.')


def open_followme_form(opener):
    assert_owned_extension()
    path = '/admin/config.php?display=findmefollow&view=form&extdisplay=GRP-' + EXTENSION
    return FORM.open_form(opener, path)


def inventory_summary(parser):
    names = sorted(set(parser.types) | set(parser.fields) | set(parser.options) | set(parser.choices))
    safe_names = [name for name in names if name not in ('fixedcid', 'extdisplay')]
    safe_selects = ('strategy', 'ringing', 'changecid', 'goto0', 'Extensions0',
                    'needsconf', 'ddial', 'annmsg_id', 'remotealert_id', 'toolate_id')
    counts = {name: len(parser.options.get(name, parser.choices.get(name, [])))
              for name in safe_selects if name in parser.options or name in parser.choices}
    return {'fields': safe_names, 'option_counts': counts}


def offered_values(parser, field):
    return [value for value, _label, _selected in parser.options.get(field, [])]


def owned_destination(parser):
    categories = offered_values(parser, 'goto0')
    destination_options = parser.options.get('Extensions0', [])
    if 'Extensions' not in categories:
        return None
    matches = [value for value, label, _selected in destination_options if MARKER.casefold() in label.casefold()]
    return matches[0] if len(matches) == 1 else None


def assert_safe_form(parser):
    required = ('account', 'ddial', 'grplist', 'strategy', 'pre_ring', 'grptime', 'needsconf', 'changecid')
    if any(field not in parser.types and field not in parser.fields and field not in parser.choices for field in required):
        raise RuntimeError('The authenticated Follow Me form is missing an expected field.')
    if parser.fields.get('grplist', '') not in ('', EXTENSION, EXTENSION + '\n'):
        raise RuntimeError('The Follow Me form contains a list that is not owned by this fixture.')
    for field in ('annmsg_id', 'remotealert_id', 'toolate_id', 'fixedcid', 'dring', 'grppre'):
        if parser.fields.get(field, '') not in ('', '0'):
            raise RuntimeError('The owned Follow Me form contains a non-empty untested media or Caller ID value.')
    if parser.fields.get('ringing', 'Ring') not in ('', 'Ring'):
        raise RuntimeError('The owned Follow Me form selected an unowned music or ringback value.')


def inventory(opener):
    _url, _body, parser = open_followme_form(opener)
    summary = inventory_summary(parser)
    print('Follow Me form field names=' + ','.join(summary['fields']))
    print('Safe control option counts=' + json.dumps(summary['option_counts'], sort_keys=True))
    print('Owned extension offered for no-answer destination=' + str(owned_destination(parser) is not None).lower())
    print('Unowned recording, music, external-number, calendar, and media option values were not emitted or selected.')


def submit_followme(opener, stage):
    _url, _body, parser = open_followme_form(opener)
    assert_safe_form(parser)
    strategies = offered_values(parser, 'strategy')
    cid_modes = offered_values(parser, 'changecid')
    ringing = offered_values(parser, 'ringing')
    needsconf = parser.choices.get('needsconf', [])
    ddial = parser.choices.get('ddial', [])
    if 'ringallv2-prim' not in strategies or 'hunt' not in strategies:
        raise RuntimeError('The authenticated form did not offer both deterministic Follow Me strategies.')
    if 'default' not in cid_modes or 'did' not in cid_modes:
        raise RuntimeError('The authenticated form did not offer safe default and dialed-number Caller ID modes.')
    if 'Ring' not in ringing or '' not in needsconf or 'CHECKED' not in ddial:
        raise RuntimeError('The authenticated form did not offer unambiguous ring, confirmation, or enable choices.')

    if stage == 'create':
        settings = {
            'ddial': 'CHECKED', 'strategy': 'ringallv2-prim', 'pre_ring': '3', 'grptime': '20',
            'grplist': EXTENSION, 'needsconf': '', 'changecid': 'default',
        }
    elif stage == 'update':
        settings = {
            'ddial': 'CHECKED', 'strategy': 'hunt', 'pre_ring': '5', 'grptime': '30',
            'grplist': EXTENSION, 'needsconf': '', 'changecid': 'did',
        }
    elif stage == 'disable':
        settings = {
            'ddial': '', 'strategy': 'hunt', 'pre_ring': '5', 'grptime': '30',
            'grplist': EXTENSION, 'needsconf': '', 'changecid': 'default',
        }
    else:
        raise RuntimeError('Unknown Follow Me lifecycle stage.')

    url = _url
    fields = {
        'display': 'findmefollow', 'action': 'edtGRP', 'view': 'form',
        'extdisplay': 'GRP-' + EXTENSION, 'account': EXTENSION,
        'ddial': settings['ddial'], 'strategy': settings['strategy'],
        'pre_ring': settings['pre_ring'], 'grptime': settings['grptime'],
        'grplist': settings['grplist'], 'needsconf': settings['needsconf'],
        'changecid': settings['changecid'], 'fixedcid': '',
        'annmsg_id': '', 'remotealert_id': '', 'toolate_id': '',
        'ringing': 'Ring', 'dring': '', 'grppre': '', 'rvolume': '',
        'calendar_enable': '0', 'calendar_id': '', 'calendar_group_id': '', 'calendar_match': 'yes',
    }
    no_answer = owned_destination(parser)
    if no_answer is not None:
        fields['goto0'] = 'Extensions'
        fields['Extensions0'] = no_answer
    FORM.submit(opener, url, fields)
    assert_followme_state(stage)
    print('Submitted the owned Follow Me ' + stage + ' change through the authenticated form handler.')


def assert_followme_state(stage):
    assert_owned_extension()
    rows = followme_rows()
    if len(rows) != 1:
        raise RuntimeError('The authenticated Follow Me form did not leave one owned settings row.')
    row = rows[0]
    expected_strategy, expected_prering, expected_grptime = {
        'create': ('ringallv2-prim', '3', '20'),
        'update': ('hunt', '5', '30'),
        'disable': ('hunt', '5', '30'),
    }[stage]
    if str(row[0]) != EXTENSION or str(row[1]) != expected_strategy or str(row[2]) != expected_grptime:
        raise RuntimeError('Follow Me settings did not match the authenticated form selections.')
    if str(row[4]).strip() != EXTENSION or str(row[8] or '') != '':
        raise RuntimeError('The Follow Me list or confirmation state did not match the owned extension selection.')
    if row[5] not in ('', None) or row[9] not in ('', None) or row[10] not in ('', None):
        raise RuntimeError('The Follow Me form selected unowned recording media.')
    expected_destination = 'did' if stage == 'update' else 'default'
    values = {str(key).split('/followme/', 1)[1]: str(value) for key, value in astdb_rows()}
    expected_enabled = 'DIRECT' if stage == 'disable' else 'EXTENSION'
    if values.get('changecid') != expected_destination or values.get('ddial') != expected_enabled:
        failed = []
        if values.get('changecid') != expected_destination:
            failed.append('caller-id mode')
        if values.get('ddial') != expected_enabled:
            failed.append('enable state')
        raise RuntimeError('Follow Me AstDB readback disagreed with the selected ' + ' and '.join(failed) + '.')
    if values.get('grplist') != EXTENSION or values.get('strategy') != expected_strategy:
        failed = []
        if values.get('grplist') != EXTENSION:
            failed.append('follow list')
        if values.get('strategy') != expected_strategy:
            failed.append('ring strategy')
        raise RuntimeError('Follow Me AstDB readback disagreed with the selected ' + ' and '.join(failed) + '.')
    if str(row[12]) != expected_prering:
        raise RuntimeError('Follow Me initial delay did not match the form selection.')


def verify_page(stage):
    opener = FORM.login()
    url = BASE + '/admin/config.php?display=pendingchanges'
    required = {
        'extension': (MARKER, EXTENSION),
        'create': ('Follow Me for Extension ' + EXTENSION, 'Follow Me enabled', 'Yes', 'Ring All, primary first',
                   '3 seconds', '20 seconds', 'Extension ' + EXTENSION),
        'update': ('Follow Me for Extension ' + EXTENSION, 'Ring strategy', 'Hunt', '3 seconds', '5 seconds',
                   '20 seconds', '30 seconds', 'Use dialed number'),
        'disable': ('Follow Me for Extension ' + EXTENSION, 'Follow Me enabled', 'Yes', 'No',
                    'Use dialed number', 'Default'),
        'cleanup': ('Follow Me for Extension ' + EXTENSION, 'Follow Me enabled', 'No', 'Hunt'),
    }[stage]

    # The watcher status and the framework fallback can become readable a
    # fraction apart after a completed observation. Poll the actual page for
    # the same exact labels instead of accepting weaker evidence or treating
    # one early render as final.
    missing = list(required)
    visible = ''
    for _attempt in range(30):
        request = urllib.request.Request(url, headers={'Referer': url})
        try:
            body = opener.open(request, timeout=45).read().decode('utf-8', 'replace')
        except Exception as error:
            raise RuntimeError('The authenticated WhatChanged page could not be read.') from error
        if 'id="loginform"' in body:
            raise RuntimeError('FreePBX session expired before WhatChanged page verification.')
        visible = ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', body)).split())
        missing = [value for value in required if value not in visible]
        if not missing:
            break
        time.sleep(1)
    if missing:
        raise RuntimeError(
            'Readable Follow Me or owned extension evidence is missing from WhatChanged: '
            + ', '.join(missing)
        )
    for forbidden in ('/followme/', 'fixedcid', 'annmsg_id', 'remotealert_id', 'toolate_id'):
        if forbidden in visible:
            raise RuntimeError('WhatChanged exposed an internal Follow Me key or untested media control.')
    print('WhatChanged shows readable owned Follow Me evidence before Apply Config.')


def state():
    devices, users = extension_rows()
    extension_owned = bool(devices and users and devices[0][1] == MARKER and users[0][1] == MARKER)
    rows = followme_rows()
    if rows:
        assert_owned_extension()
        row = rows[0]
        if str(row[0]) != EXTENSION or str(row[4]).strip() not in ('', EXTENSION):
            raise RuntimeError('A Follow Me row at the candidate is not owned by this fixture.')
        astdb_rows()
    elif astdb_rows():
        raise RuntimeError('An orphan Follow Me AstDB key exists for the candidate extension.')
    if (devices or users) and not extension_owned:
        raise RuntimeError('The candidate extension is not owned by this fixture.')
    print('owned_extension=' + str(extension_owned).lower() + ' owned_followme=' + str(bool(rows)).lower())


def main():
    require_lab()
    actions = ('state', 'create-extension', 'remove-extension', 'inspect', 'create', 'update', 'disable',
               'verify-extension', 'verify-create', 'verify-update', 'verify-disable', 'verify-cleanup')
    if len(sys.argv) != 2 or sys.argv[1] not in actions:
        raise RuntimeError('Usage: followme-form-fixture.py state|create-extension|remove-extension|inspect|create|update|disable|verify-*')
    action = sys.argv[1]
    if action == 'state':
        state()
        return
    if action.startswith('verify-'):
        verify_page(action[len('verify-'):])
        return
    opener = FORM.login()
    if action == 'create-extension':
        create_extension(opener)
    elif action == 'remove-extension':
        remove_extension(opener)
    elif action == 'inspect':
        assert_owned_extension()
        inventory(opener)
    else:
        submit_followme(opener, action)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        message = str(error)
        if EXTENSION in message or MARKER in message:
            message = 'Follow Me fixture operation failed with a protected synthetic identifier.'
        print(message, file=sys.stderr)
        sys.exit(1)
