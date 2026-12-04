#!/usr/bin/env python3
"""Authenticated, ownership-guarded IVR form fixture for the Docker lab."""
import importlib.util
import json
import html
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = os.environ.get('FREEPBX_LAB_URL', 'http://127.0.0.1:8080').rstrip('/')
IVR_MARKER = 'WhatChanged 4H Synthetic IVR'
IVR_UPDATED = IVR_MARKER + ' Updated'
EXTENSIONS = ('79082', '79083')
EXT_MARKERS = ('WhatChanged 4H IVR Target One', 'WhatChanged 4H IVR Target Two')
spec = importlib.util.spec_from_file_location('ivr_form_base', ROOT / 'docker' / 'inbound-route-fixture.py')
FORM = importlib.util.module_from_spec(spec)
spec.loader.exec_module(FORM)


def require_lab():
    if not re.fullmatch(r'http://(?:127\.0\.0\.1|localhost):(?:8080|8081)', BASE):
        raise RuntimeError('Refusing to run outside the fixed disposable FreePBX Docker lab.')


def query(sql, params=()):
    return FORM.lab_query(sql, params)


def ivr_rows():
    return query('SELECT id,name,description FROM ivr_details WHERE name IN (%s,%s) OR description IN (%s,%s)',
                 (IVR_MARKER, IVR_UPDATED, IVR_MARKER, IVR_UPDATED))


def extension_rows(extension):
    return (query('SELECT id,description FROM devices WHERE id=%s', (extension,)),
            query('SELECT extension,name FROM users WHERE extension=%s', (extension,)))


def assert_extension(index):
    devices, users = extension_rows(EXTENSIONS[index])
    marker = EXT_MARKERS[index]
    if len(devices) != 1 or devices[0][1] != marker or len(users) != 1 or users[0][1] != marker:
        raise RuntimeError('An IVR destination extension is missing or is not owned by this fixture.')


def ivr_id():
    rows = ivr_rows()
    print('IVR ownership rows=' + str(len(rows)) + ' marker_match='
          + str(bool(rows and rows[0][1] in (IVR_MARKER, IVR_UPDATED))).lower())
    if len(rows) != 1 or rows[0][1] not in (IVR_MARKER, IVR_UPDATED):
        raise RuntimeError('The synthetic IVR is missing, ambiguous, or not owned by this fixture.')
    return str(rows[0][0])


def ensure_absent():
    if ivr_rows():
        raise RuntimeError('Owned IVR fixture already exists; run guarded cleanup before retrying.')
    for extension in EXTENSIONS:
        if any(extension_rows(extension)):
            raise RuntimeError('An IVR support-extension candidate exists; refusing to overwrite it.')
    print('Synthetic IVR and support-extension candidates are absent.')


def ownership_summary():
    owned_ivr = ivr_rows()
    ext_state = []
    for index, extension in enumerate(EXTENSIONS):
        devices, users = extension_rows(extension)
        ext_state.append((len(devices), bool(devices and devices[0][1] == EXT_MARKERS[index]),
                          len(users), bool(users and users[0][1] == EXT_MARKERS[index])))
    print('owned_ivr=' + str(len(owned_ivr) == 1 and owned_ivr[0][1] in (IVR_MARKER, IVR_UPDATED)).lower()
          + ' ivr_candidate_count=' + str(len(owned_ivr))
          + ' support_extension_ownership=' + ','.join('{}:{}:{}:{}'.format(*state) for state in ext_state))


def create_extensions(opener):
    ensure_absent()
    for extension, marker in zip(EXTENSIONS, EXT_MARKERS):
        response = FORM.submit(opener, BASE + '/admin/ajax.php?module=core&command=quickcreate', {
            'tech': 'pjsip', 'extension': extension, 'name': marker,
            'outboundcid': '', 'email': 'lab@example.invalid', 'vm': 'no', 'vmpwd': '',
        })
        if '"status":true' not in response:
            raise RuntimeError('Core did not confirm an owned IVR support extension.')
    for index in range(2):
        assert_extension(index)
    print('Created two owned extension destinations through the authenticated Core handler.')


def open_form(opener, item=None):
    path = '/admin/config.php?display=ivr&action=add' if item is None else (
        '/admin/config.php?display=ivr&action=edit&id=' + str(item))
    return FORM.open_form(opener, path)


def submit(opener, url, fields):
    FORM.submit(opener, url, fields)


def save_fields(parser, name=None, description=None, ivr=None):
    fields = {'display': 'ivr', 'action': 'save', 'id': '' if ivr is None else str(ivr),
              'name': name if name is not None else parser.fields.get('name', IVR_MARKER),
              'description': description if description is not None else parser.fields.get('description', '')}
    for key, value in parser.fields.items():
        if key not in ('display', 'action', 'id', 'name', 'description') and not key.startswith('entries['):
            fields[key] = value
    # Retain only deterministic form-offered baseline values for controls whose
    # browser semantics would otherwise clear a field on a partial POST.
    scalar = ('timeout_time', 'invalid_loops', 'timeout_loops', 'invalid_retry_recording',
              'invalid_recording', 'timeout_retry_recording', 'timeout_recording',
              'directdial', 'accept_pound_key', 'strict_dial_timeout', 'invalid_append_announce',
              'timeout_append_announce', 'invalid_ivr_ret', 'timeout_ivr_ret', 'retvm', 'rvolume')
    for key in scalar:
        if key in parser.fields:
            fields[key] = parser.fields[key]
    # Selects/radios omitted from a browser form use the first/current offered
    # selection. Media choices are explicitly kept at None/default and never
    # uploaded, played, or changed to an unowned recording.
    if ivr is None:
        for key in ('announcement', 'invalid_retry_recording', 'invalid_recording',
                    'timeout_retry_recording', 'timeout_recording'):
            options = parser.options.get(key, [])
            if options:
                safe = next((v for v, label, _ in options if label.strip().lower() in ('none', 'default')),
                            parser.fields.get(key, options[0][0]))
                fields[key] = safe
    for key in ('directdial', 'accept_pound_key', 'strict_dial_timeout', 'invalid_append_announce',
                'timeout_append_announce', 'invalid_ivr_ret', 'timeout_ivr_ret', 'retvm'):
        choices = parser.choices.get(key, [])
        if choices:
            fields[key] = parser.fields.get(key, choices[0])
    fields['entries[ext][]'] = ''
    fields['entries[goto][]'] = ''
    fields['entries[ivr_ret][DESTID]'] = ''
    return fields


def preserve_entries(fields, item):
    rows = query('SELECT selection,dest,ivr_ret FROM ivr_entries WHERE ivr_id=%s ORDER BY selection', (item,))
    fields['entries[ext][]'] = [str(row[0]) for row in rows] or ['']
    fields['entries[goto][]'] = [str(row[1]) for row in rows] or ['']
    if len(rows) > 1:
        raise RuntimeError('Fixture owns more than one IVR menu entry; refusing an ambiguous rewrite.')
    fields['entries[ivr_ret][DESTID]'] = str(rows[0][2]) if rows else ''
    return rows


def submit_create(opener, update_name=False):
    url, body, parser = open_form(opener)
    if update_name:
        raise RuntimeError('IVR name update requires an owned saved record.')
    fields = save_fields(parser, IVR_MARKER, IVR_MARKER)
    # Form has explicit None for the announcement and Default/None retry media;
    # this fixture never uploads or plays media.
    submit(opener, url, fields)
    item = ivr_id()
    print('Created the synthetic IVR through the authenticated Applications > IVR form.')
    return item


def destination_selection(parser, extension_index, field='ExtensionsDESTID'):
    assert_extension(extension_index)
    marker = EXT_MARKERS[extension_index].casefold()
    options = parser.options.get(field, [])
    matches = [value for value, label, _selected in options if marker in label.casefold()]
    if len(matches) == 1:
        return field, matches[0]
    raise RuntimeError('The authenticated IVR form did not offer exactly one owned extension destination.')


def menu_route(opener, digit='7', extension_index=0):
    item = ivr_id()
    print('Verified the owned IVR record.')
    url, _body, parser = open_form(opener, item)
    print('Opened the authenticated IVR edit form.')
    field, destination = destination_selection(parser, extension_index)
    print('Selected one destination offered by the form.')
    # The installed form renders its dynamic menu rows as entries[ext] and
    # entries[goto], with the destination selector hidden inputs paired by row.
    fields = save_fields(parser, ivr= item)
    fields['entries[ext][]'] = digit
    fields['entries[goto][]'] = destination
    fields['entries[ivr_ret][DESTID]'] = ''
    submit(opener, url, fields)
    print('Submitted the authenticated IVR menu entry.')
    rows = query('SELECT selection,dest,ivr_ret FROM ivr_entries WHERE ivr_id=%s', (item,))
    if len(rows) != 1 or str(rows[0][0]) != digit or str(rows[0][1]) != destination:
        raise RuntimeError('The IVR menu entry did not read back as the authenticated form selection.')
    print('Staged one safe IVR digit entry to an owned extension through the authenticated form.')


def update_controls(opener, field, value):
    item = ivr_id()
    url, _body, parser = open_form(opener, item)
    allowed = {
        'timeout_time': ('8', '10'), 'invalid_loops': ('2', '3'), 'timeout_loops': ('2', '3'),
        'directdial': ('', 'ext-local'), 'accept_pound_key': ('0', '1'),
        'strict_dial_timeout': ('0', '1', '2'), 'invalid_append_announce': ('', 'on'),
        'timeout_append_announce': ('', 'on'), 'invalid_ivr_ret': ('', 'on'),
        'timeout_ivr_ret': ('', 'on'), 'retvm': ('', 'on'),
    }
    if field not in allowed or value not in allowed[field]:
        raise RuntimeError('The requested IVR setting is outside the explicitly safe form inventory.')
    offered = parser.choices.get(field, []) if field in parser.choices else [v for v, _l, _s in parser.options.get(field, [])]
    if field in ('timeout_time', 'invalid_loops', 'timeout_loops'):
        if field not in parser.fields or not value.isdigit() or not 0 <= int(value) <= 10:
            raise RuntimeError('The authenticated numeric IVR field did not offer the bounded value.')
    elif value not in offered:
        raise RuntimeError('The requested IVR value was not offered by the authenticated form.')
    fields = save_fields(parser, ivr=item)
    fields[field] = value
    # Preserve existing entry through the handler if present. Current test only
    # has one owned entry and the page's matching selector is taken from form.
    preserve_entries(fields, item)
    submit(opener, url, fields)
    current = query('SELECT ' + field + ' FROM ivr_details WHERE id=%s', (item,))
    if len(current) != 1 or str(current[0][0]) != value:
        raise RuntimeError('Authenticated IVR setting readback did not match the selected control value.')
    print('Staged one authenticated IVR control change using an offered value.')


def route_destinations(opener):
    item = ivr_id()
    url, _body, parser = open_form(opener, item)
    invalid_field, invalid_dest = destination_selection(parser, 1, 'Extensionsinvalid')
    timeout_field, timeout_dest = destination_selection(parser, 1, 'Extensionstimeout')
    fields = save_fields(parser, ivr=item)
    preserve_entries(fields, item)
    for category in ('gotoinvalid', 'gototimeout'):
        if 'Extensions' not in [v for v, _l, _s in parser.options.get(category, [])]:
            raise RuntimeError('The IVR form did not offer the Core Extensions destination category.')
        fields[category] = 'Extensions'
    fields[invalid_field] = invalid_dest
    fields[timeout_field] = timeout_dest
    fields['invalid_destination'] = invalid_dest
    fields['timeout_destination'] = timeout_dest
    rows = query('SELECT id FROM ivr_details WHERE id=%s', (item,))
    submit(opener, url, fields)
    current = query('SELECT invalid_destination,timeout_destination FROM ivr_details WHERE id=%s',
                    (rows[0][0],))
    if len(current) != 1 or current[0][0] != invalid_dest or current[0][1] != timeout_dest:
        raise RuntimeError('IVR destinations did not match the authenticated form selections.')
    print('Staged two owned IVR destinations through the authenticated form.')


def verify_page(opener, expected):
    import urllib.request
    import urllib.error
    url = BASE + '/admin/config.php?display=pendingchanges'
    request = urllib.request.Request(url, headers={'Referer': url})
    try:
        body = opener.open(request, timeout=45).read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as error:
        print('WhatChanged page returned HTTP status ' + str(error.code) + '.', file=sys.stderr)
        raise RuntimeError('WhatChanged page request failed.')
    print('Loaded the authenticated WhatChanged pending-changes page.')
    text = re.sub(r'<[^>]+>', ' ', body)
    text = ' '.join(html.unescape(text).split())
    expected = ' '.join(expected).split('|')
    lowered = text.casefold()
    if any(value.casefold() not in lowered for value in expected):
        missing = [str(index) for index, value in enumerate(expected) if value.casefold() not in lowered]
        print('IVR page missing expected positions: ' + ','.join(missing)
              + '; semantic_section=' + str('IVR configuration' in text).lower()
              + ' synthetic_identity=' + str('WhatChanged 4H Synthetic IVR' in text).lower()
              + ' digit_timeout=' + str('Digit timeout' in text).lower()
              + ' invalid_retries=' + str('Invalid retries' in text).lower()
              + ' timeout_retries=' + str('Timeout retries' in text).lower(), file=sys.stderr)
        raise RuntimeError('The authenticated WhatChanged page omitted expected IVR evidence positions: '
                           + ','.join(missing))
    print('WhatChanged displayed the expected readable IVR fields and owned destinations.')


def rename(opener):
    item = ivr_id()
    url, _body, parser = open_form(opener, item)
    fields = save_fields(parser, IVR_UPDATED, IVR_UPDATED, item)
    preserve_entries(fields, item)
    submit(opener, url, fields)
    if ivr_rows()[0][1] != IVR_UPDATED or ivr_rows()[0][2] != IVR_UPDATED:
        raise RuntimeError('Authenticated IVR name/description readback failed.')
    print('Staged an authenticated IVR name and description change.')


def remove(opener):
    rows = ivr_rows()
    if rows:
        item = ivr_id()
        submit(opener, BASE + '/admin/config.php?display=ivr',
               {'display': 'ivr', 'action': 'delete', 'id': item})
    else:
        # Recovery for an interrupted authenticated save that left an entry
        # after the owned parent was removed: its destination extensions did
        # not exist before this fixture and are verified by their markers.
        candidates = query(
            'SELECT ivr_id FROM ivr_entries WHERE selection=%s AND dest IN (%s,%s)',
            ('7', 'from-did-direct,' + EXTENSIONS[0] + ',1', 'from-did-direct,' + EXTENSIONS[1] + ',1'),
        )
        if candidates:
            ids = sorted(set(str(row[0]) for row in candidates))
            if len(ids) != 1:
                raise RuntimeError('The owned IVR entry recovery candidate is ambiguous.')
            item = ids[0]
            parent = query('SELECT id,name,description FROM ivr_details WHERE id=%s', (item,))
            if parent:
                raise RuntimeError('The IVR entry recovery candidate has an unrelated parent record.')
            # This exact digit/destination pair was staged by this fixture
            # immediately before parent cleanup; the fixed destination IDs
            # were confirmed absent before their authenticated creation.
            url, _body, _parser = open_form(opener)
            submit(opener, url, {'display': 'ivr', 'action': 'delete', 'id': item})
            if query('SELECT ivr_id FROM ivr_entries WHERE ivr_id=%s', (item,)):
                raise RuntimeError('Owned IVR entry remained after authenticated recovery deletion.')
    if ivr_rows():
        raise RuntimeError('Owned IVR remained after authenticated deletion.')
    print('Removed the synthetic IVR through the authenticated IVR handler.')


def remove_extensions(opener):
    # Use the Core module's authenticated delete AJAX handler. The candidate
    # records are guarded by both devices and users marker fields first.
    for extension, marker in zip(EXTENSIONS, EXT_MARKERS):
        devices, users = extension_rows(extension)
        if not devices and not users:
            continue
        if len(devices) != 1 or devices[0][1] != marker or len(users) != 1 or users[0][1] != marker:
            raise RuntimeError('Refusing to remove a non-owned IVR support extension.')
        FORM.submit(opener, BASE + '/admin/ajax.php', {
            'command': 'delete', 'module': 'core', 'type': 'extensions', 'extensions[]': extension,
        })
        if any(extension_rows(extension)):
            raise RuntimeError('Owned IVR support extension remained after authenticated Core deletion.')
    print('Removed the two owned support extensions through the authenticated Core handler.')


def inventory(opener):
    url, _body, parser = open_form(opener)
    # Emit form structure only: field names and option counts, never values,
    # labels, submitted bodies, cookies, existing IDs, or destination choices.
    names = sorted(parser.fields.keys() | parser.options.keys() | parser.choices.keys())
    print('IVR add-form field names: ' + ','.join(names))
    print('Safe controls exposed: ' + ','.join(k for k in names if k in {
        'name', 'description', 'announcement', 'directdial', 'accept_pound_key',
        'strict_dial_timeout', 'timeout_time', 'invalid_loops', 'timeout_loops',
        'invalid_retry_recording', 'invalid_recording', 'timeout_retry_recording',
        'timeout_recording', 'invalid_append_announce', 'timeout_append_announce',
        'invalid_ivr_ret', 'timeout_ivr_ret', 'retvm'}))


def main():
    require_lab()
    if len(sys.argv) < 2:
        raise RuntimeError('Specify a fixture action.')
    action = sys.argv[1]
    if action in ('ensure-absent', 'inventory'):
        if action == 'ensure-absent':
            ensure_absent()
            return
    opener = FORM.login()
    if action == 'inventory':
        inventory(opener)
    elif action == 'prepare-extensions':
        create_extensions(opener)
    elif action == 'create-ivr':
        submit_create(opener)
    elif action == 'menu-route':
        print('Starting owned IVR menu-entry submission.')
        menu_route(opener)
    elif action == 'rename':
        rename(opener)
    elif action.startswith('control:'):
        _, field, value = action.split(':', 2)
        update_controls(opener, field, value)
    elif action == 'route-destinations':
        route_destinations(opener)
    elif action == 'verify-page':
        verify_page(opener, sys.argv[2:])
    elif action == 'remove-ivr':
        remove(opener)
    elif action == 'remove-extensions':
        remove_extensions(opener)
    elif action == 'ensure-absent-after':
        ensure_absent()
    elif action == 'ownership-summary':
        ownership_summary()
    else:
        raise RuntimeError('Unknown IVR fixture action.')


if __name__ == '__main__':
    try:
        main()
    except Exception:
        # No exception strings from HTTP/database payloads: they can contain
        # identifiers or form values. Keep failure output deliberately coarse.
        print('IVR fixture stopped safely; no response or record data was emitted.', file=sys.stderr)
        sys.exit(1)
