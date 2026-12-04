#!/usr/bin/env python3
"""Authenticated, ownership-guarded Time Group/Condition lab fixture."""
import importlib.util
import html
import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ROOT / 'docker' / 'docker-compose.yml'
BASE_URL = os.environ.get('FREEPBX_LAB_URL', 'http://127.0.0.1:8080').rstrip('/')
GROUP_MARKER = 'WhatChanged 4G Synthetic Time Group'
GROUP_MARKERS = (GROUP_MARKER, GROUP_MARKER + ' Updated')
CONDITION_MARKER = 'WhatChanged 4G Synthetic Time Condition'
EXTENSIONS = ('79071', '79072')
EXTENSION_MARKERS = ('WhatChanged 4G Time Target One', 'WhatChanged 4G Time Target Two')
IMPORT = importlib.util.spec_from_file_location('time_form', ROOT / 'docker' / 'inbound-route-fixture.py')
FORM = importlib.util.module_from_spec(IMPORT)
IMPORT.loader.exec_module(FORM)


def require_lab():
    if not re.fullmatch(r'http://(?:127\.0\.0\.1|localhost):(?:8080|8081)', BASE_URL):
        raise RuntimeError('Refusing a URL outside the fixed disposable FreePBX lab endpoint.')
    if not COMPOSE.is_file():
        raise RuntimeError('The disposable Docker Compose lab is unavailable.')


def query(sql, params=()):
    return FORM.lab_query(sql, params)


def group_rows():
    return query('SELECT id,description FROM timegroups_groups WHERE description IN (%s,%s)', GROUP_MARKERS)


def condition_rows():
    return query('SELECT timeconditions_id,displayname,time,truegoto,falsegoto FROM timeconditions WHERE displayname=%s', (CONDITION_MARKER,))


def ext_rows(extension):
    return (query('SELECT id,description FROM devices WHERE id=%s', (extension,)),
            query('SELECT extension,name FROM users WHERE extension=%s', (extension,)))


def assert_owned_extension(index):
    devices, users = ext_rows(EXTENSIONS[index])
    marker = EXTENSION_MARKERS[index]
    if len(devices) != 1 or devices[0][1] != marker or len(users) != 1 or users[0][1] != marker:
        raise RuntimeError('A synthetic Time Condition destination is missing or not owned by this fixture.')


def assert_owned_group():
    rows = group_rows()
    if len(rows) != 1 or rows[0][1] not in GROUP_MARKERS:
        raise RuntimeError('The synthetic Time Group is missing or not owned by this fixture.')
    return rows[0][0]


def assert_owned_condition():
    rows = condition_rows()
    if len(rows) != 1 or rows[0][1] != CONDITION_MARKER:
        raise RuntimeError('The synthetic Time Condition is missing or not owned by this fixture.')
    return rows[0][0]


def ensure_absent():
    if group_rows() or condition_rows():
        raise RuntimeError('An owned Time Group/Condition already exists; run guarded cleanup before retrying.')
    for extension in EXTENSIONS:
        if any(ext_rows(extension)):
            raise RuntimeError('A candidate support extension exists; refusing to overwrite it.')
    print('Synthetic Time Group, Time Condition, and support-extension candidates are absent.')


def ensure_configuration_absent():
    if group_rows() or condition_rows():
        raise RuntimeError('An owned Time Group/Condition already exists; run guarded cleanup before retrying.')


def ensure_condition_absent():
    if condition_rows():
        raise RuntimeError('An owned Time Condition already exists; run guarded cleanup before retrying.')
    assert_owned_group()


def create_extensions(opener):
    ensure_absent()
    for extension, marker in zip(EXTENSIONS, EXTENSION_MARKERS):
        url = BASE_URL + '/admin/ajax.php?module=core&command=quickcreate'
        response = FORM.submit(opener, url, {
            'tech': 'pjsip', 'extension': extension, 'name': marker,
            'outboundcid': '', 'email': 'lab@example.invalid', 'vm': 'no', 'vmpwd': '',
        })
        if '"status":true' not in response:
            raise RuntimeError('Core did not confirm creation of an owned Time Condition destination.')
    for index in range(2):
        assert_owned_extension(index)
    print('Created two owned synthetic extension destinations through the authenticated Core handler.')


def astdb_value(condition_id):
    code = r'''import json,os,sqlite3,sys
key='/TC/'+str(sys.argv[1]); c=sqlite3.connect('file:'+os.environ['ASTDB_PATH']+'?mode=ro',uri=True)
try:
 r=c.execute('SELECT value FROM astdb WHERE key=?',(key,)).fetchone();print(json.dumps(r[0] if r else None))
finally:c.close()'''
    result = subprocess.run(['docker', 'compose', '-f', str(COMPOSE), 'exec', '-T', 'custom-watcher',
                             'python', '-c', code, str(condition_id)], check=True,
                            capture_output=True, text=True, timeout=30)
    return json.loads(result.stdout)


def group_form(opener, path='/admin/config.php?display=timegroups&view=form'):
    url, _body, parser = FORM.open_form(opener, path)
    return url, parser


def condition_form(opener, condition_id=None):
    path = '/admin/config.php?display=timeconditions&view=form'
    if condition_id is not None:
        path += '&itemid=' + str(condition_id)
    url, _body, parser = FORM.open_form(opener, path)
    return url, parser


def choose_option(parser, field, predicate):
    matches = [value for value, label, _ in parser.options.get(field, []) if predicate(value, label)]
    if len(matches) != 1:
        raise RuntimeError('The authenticated form did not offer exactly one owned value for a required field.')
    return matches[0]


def schedule_fields(parser):
    values = {
        'hour_start': '9', 'minute_start': '0', 'hour_finish': '17', 'minute_finish': '0',
        'wday_start': 'mon', 'wday_finish': 'fri', 'mday_start': '-', 'mday_finish': '-',
        'month_start': '-', 'month_finish': '-',
    }
    fields = {}
    for key, value in values.items():
        name = 'times[0][' + key + ']'
        if value not in [option[0] for option in parser.options.get(name, [])]:
            raise RuntimeError('The authenticated Time Group form did not offer the representative schedule value.')
        fields[name] = value
    return fields


def add_group(opener):
    ensure_configuration_absent()
    url, parser = group_form(opener)
    fields = {'display': 'timegroups', 'action': 'add', 'description': GROUP_MARKER}
    fields.update(schedule_fields(parser))
    FORM.submit(opener, url, fields)
    assert_owned_group()
    print('Staged an authenticated weekday 09:00–17:00 Time Group schedule and description.')


def change_group_name(opener):
    group_id = assert_owned_group()
    url, parser = group_form(opener, '/admin/config.php?display=timegroups&view=form&extdisplay=' + str(group_id))
    fields = {'display': 'timegroups', 'action': 'edit', 'extdisplay': str(group_id),
              'description': GROUP_MARKER + ' Updated'}
    for field, value in parser.fields.items():
        if field.startswith('times['):
            fields[field] = value
    # Preserve offered time entries using the browser form's field names.
    for name, options in parser.options.items():
        if name.startswith('times[') and name not in fields:
            fields[name] = parser.fields.get(name, options[0][0] if options else '')
    FORM.submit(opener, url, fields)
    rows = query('SELECT description FROM timegroups_groups WHERE id=%s', (group_id,))
    if len(rows) != 1 or rows[0][0] != GROUP_MARKER + ' Updated':
        raise RuntimeError('Authenticated Time Group description readback failed.')
    print('Staged an authenticated Time Group description change.')


def find_destinations(parser, slot):
    category = 'goto' + str(slot)
    subfield = 'Extensions' + str(slot)
    category_value = choose_option(parser, category, lambda value, label: value == 'Extensions')
    values = []
    for index in range(2):
        assert_owned_extension(index)
        marker = EXTENSION_MARKERS[index].casefold()
        values.append(choose_option(parser, subfield, lambda value, label: marker in label.casefold()))
    return category_value, subfield, values


def condition_post_fields(parser, condition_id=None):
    group_id = assert_owned_group()
    if str(group_id) not in [value for value, _label, _selected in parser.options.get('time', [])]:
        raise RuntimeError('The authenticated Time Condition form did not offer the owned Time Group.')
    fields = {
        'display': 'timeconditions', 'action': 'add' if condition_id is None else 'edit',
        'displayname': CONDITION_MARKER, 'mode': 'time-group', 'time': str(group_id),
        'timezone': 'default', 'calendar-id': '', 'calendar-group': '',
        'invert_hint': '0', 'fcc_password': '', 'tcstate_new': 'unchanged',
    }
    if condition_id is not None:
        fields['itemid'] = str(condition_id)
        fields['displayname'] = CONDITION_MARKER
    for slot, index in ((0, 0), (1, 1)):
        category, subfield, values = find_destinations(parser, slot)
        fields['goto' + str(slot)] = category
        fields[subfield] = values[index]
    return fields


def add_condition(opener):
    ensure_condition_absent()
    for index in range(2):
        assert_owned_extension(index)
    url, parser = condition_form(opener)
    fields = condition_post_fields(parser)
    FORM.submit(opener, url, fields)
    condition_id = assert_owned_condition()
    expected = (fields['Extensions0'], fields['Extensions1'])
    row = condition_rows()[0]
    if str(row[2]) != str(assert_owned_group()) or row[3] != expected[0] or row[4] != expected[1]:
        raise RuntimeError('Time Condition form readback mismatch: group=' + str(str(row[2]) == str(assert_owned_group()))
                           + ' matched=' + str(row[3] == expected[0])
                           + ' unmatched=' + str(row[4] == expected[1]) + '.')
    print('Staged an authenticated Time Condition with owned matched and unmatched destinations.')


def set_override(opener, state):
    condition_id = assert_owned_condition()
    url, parser = condition_form(opener, condition_id)
    fields = condition_post_fields(parser, condition_id)
    # Preserve the current form selections while changing only the explicit override control.
    for name in ('displayname', 'mode', 'time', 'timezone', 'calendar-id', 'calendar-group', 'invert_hint', 'fcc_password'):
        if name in parser.fields:
            fields[name] = parser.fields[name]
    for slot in (0, 1):
        category = 'goto' + str(slot)
        subfield = parser.fields.get(category, 'Extensions') + str(slot)
        if category in parser.fields:
            fields[category] = parser.fields[category]
        if subfield in parser.fields:
            fields[subfield] = parser.fields[subfield]
    fields['tcstate_new'] = state
    FORM.submit(opener, url, fields)
    return condition_id


def remove_condition(opener):
    rows = condition_rows()
    if rows:
        condition_id = assert_owned_condition()
        FORM.submit(opener, BASE_URL + '/admin/config.php?display=timeconditions', {
            'display': 'timeconditions', 'action': 'delete', 'itemid': str(condition_id),
        })
    if condition_rows():
        raise RuntimeError('Owned Time Condition remained after authenticated deletion.')
    print('Removed the owned Time Condition through its authenticated handler.')


def remove_group(opener):
    rows = group_rows()
    if rows:
        group_id = assert_owned_group()
        if condition_rows():
            raise RuntimeError('Refusing to remove a Time Group while the owned Time Condition still exists.')
        FORM.submit(opener, BASE_URL + '/admin/config.php?display=timegroups', {
            'display': 'timegroups', 'action': 'del', 'extdisplay': str(group_id),
        })
    if group_rows():
        raise RuntimeError('Owned Time Group remained after authenticated deletion.')
    if query('SELECT id FROM timegroups_details WHERE timegroupid=%s', (rows[0][0],)) if rows else []:
        raise RuntimeError('Owned Time Group schedule rows remained after authenticated deletion.')
    print('Removed the owned Time Group through its authenticated handler.')


def remove_extensions(opener):
    remove_condition(opener)
    remove_group(opener)
    for index, extension in enumerate(EXTENSIONS):
        devices, users = ext_rows(extension)
        if devices or users:
            assert_owned_extension(index)
            FORM.submit(opener, BASE_URL + '/admin/ajax.php', {
                'command': 'delete', 'module': 'core', 'type': 'extensions', 'extensions[]': extension,
            })
        if any(ext_rows(extension)):
            raise RuntimeError('Owned support extension remained after authenticated cleanup.')
    print('Removed only the two owned support extensions through the authenticated Core handler.')


def inventory(opener):
    _, groups = group_form(opener)
    _, conditions = condition_form(opener)
    print('Time Group controls: description, start/end hour and minute, weekday, month-day, and month selectors.')
    controls = ('displayname', 'time', 'goto0', 'goto1', 'timezone', 'mode', 'tcstate_new', 'fcc_password', 'invert_hint', 'calendar-id', 'calendar-group')
    print('Time Condition controls present: ' + ', '.join(field for field in controls if field in conditions.fields or field in conditions.options))
    print('Override choices are form-exposed; PIN is protected. Calendar choices are unconfigured in this lab; no calls or runtime routing are exercised.')


def verify_pages(opener):
    condition_id = assert_owned_condition()
    _, group = group_form(opener, '/admin/config.php?display=timegroups&view=form&extdisplay=' + str(assert_owned_group()))
    _, condition = condition_form(opener, condition_id)
    assert 'description' in group.fields and 'displayname' in condition.fields
    print('Authenticated edit forms read back the owned Time Group and Time Condition records.')


def verify_destinations(opener):
    for index in range(2):
        assert_owned_extension(index)
    _, parser = condition_form(opener)
    for slot in (0, 1):
        _category, _field, values = find_destinations(parser, slot)
        if len(values) != 2:
            raise RuntimeError('The authenticated Time Condition form did not offer both owned destinations.')
    print('The authenticated Time Condition form offered both owned extension destinations.')


def verify_changes_page(opener, expected_fields, expected_after=None):
    url = BASE_URL + '/admin/config.php?display=pendingchanges'
    page = opener.open(urllib.request.Request(url, headers={'Referer': url}), timeout=30).read().decode('utf-8', 'replace')
    if 'id="loginform"' in page:
        raise RuntimeError('FreePBX session expired while verifying Time Condition presentation.')
    text = html.unescape(re.sub(r'<[^>]+>', ' ', page)).lower()
    if CONDITION_MARKER.lower() in text and 'time condition' not in text:
        raise RuntimeError('WhatChanged did not identify the synthetic Time Condition readably.')
    if GROUP_MARKER.lower() in text and 'time group' not in text:
        raise RuntimeError('WhatChanged did not identify the synthetic Time Group readably.')
    fields = [field.strip().lower() for field in expected_fields.split('|') if field.strip()]
    missing = [field for field in fields if field not in text]
    if missing:
        raise RuntimeError('WhatChanged did not render expected Time Group/Condition fields: ' + ', '.join(missing))
    if expected_after and expected_after.lower() not in text:
        raise RuntimeError('WhatChanged did not render the expected readable Time Group/Condition value.')
    if '/TC/' in text or '/timegroups' in text or 'raw evidence' in text:
        raise RuntimeError('WhatChanged rendered an opaque Time Condition path or raw-evidence label.')
    print('WhatChanged rendered readable Time Group/Condition evidence before Apply Config.')


def assert_override(expected):
    condition_id = assert_owned_condition()
    actual = astdb_value(condition_id)
    if actual != expected:
        raise RuntimeError('The authenticated Time Condition override did not read back in the expected state.')
    print('Authenticated Time Condition form override readback matched the requested state.')


def main():
    require_lab()
    action = os.environ.get('FREEPBX_TIME_ACTION') or (sys.argv[1] if len(sys.argv) > 1 else '')
    opener = FORM.login()
    actions = {
        'ensure-absent': lambda: ensure_absent(),
        'prepare-extensions': lambda: create_extensions(opener),
        'inventory': lambda: inventory(opener),
        'add-group': lambda: add_group(opener),
        'change-group-name': lambda: change_group_name(opener),
        'add-condition': lambda: add_condition(opener),
        'override-temporary-matched': lambda: set_override(opener, 'true'),
        'override-reset': lambda: set_override(opener, 'auto'),
        'remove-condition': lambda: remove_condition(opener),
        'remove-group': lambda: remove_group(opener),
        'remove-extensions': lambda: remove_extensions(opener),
        'verify-pages': lambda: verify_pages(opener),
        'verify-destinations': lambda: verify_destinations(opener),
        'verify-changes-page': lambda: verify_changes_page(
            opener, os.environ.get('FREEPBX_TIME_EXPECTED_FIELDS', ''),
            os.environ.get('FREEPBX_TIME_EXPECTED_AFTER'),
        ),
        'assert-override-temporary': lambda: assert_override('true'),
        'assert-override-reset': lambda: assert_override(''),
    }
    if action not in actions:
        raise RuntimeError('Choose a supported authenticated lab fixture action.')
    actions[action]()


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        # Exception text is deliberately limited to safe fixture diagnostics;
        # never print responses, form bodies, credentials, or database values.
        print(str(error), file=sys.stderr)
        sys.exit(1)
