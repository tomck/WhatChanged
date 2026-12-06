#!/usr/bin/env python3
"""Authenticated, owner-guarded Paging lab fixture. Never initiates a call."""
import html
import importlib.util
import json
import os
import re
import subprocess
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GROUP = '79070'
EXTENSIONS = ('79071', '79072')
GROUP_MARKERS = ('WhatChanged 4M Paging Group', 'WhatChanged 4M Paging Updated')
EXTENSION_MARKERS = ('WhatChanged 4M Paging Member One', 'WhatChanged 4M Paging Member Two')
ASTDB_COUNT = r'''
import json, os, sqlite3, sys
path = os.environ['ASTDB_PATH']
patterns = json.loads(sys.argv[1])
db = sqlite3.connect('file:' + path + '?mode=ro', uri=True)
try:
    query = 'SELECT COUNT(*) FROM astdb WHERE ' + ' OR '.join('(key = ? OR key LIKE ?)' for _ in patterns)
    params = []
    for pattern in patterns:
        params.extend((pattern, pattern + '/%'))
    print(db.execute(query, params).fetchone()[0])
finally:
    db.close()
'''
BASE_URL = os.environ.get('FREEPBX_LAB_URL', 'http://127.0.0.1:8080').rstrip('/')
SPEC = importlib.util.spec_from_file_location('paging_lab_shared', ROOT / 'docker' / 'inbound-route-fixture.py')
SHARED = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SHARED)


def require_lab():
    if not re.fullmatch(r'http://(?:127\.0\.0\.1|localhost):(?:8080|8081)', BASE_URL):
        raise RuntimeError('Refusing a URL outside the fixed disposable FreePBX lab endpoint.')
    if not (ROOT / 'docker' / 'docker-compose.yml').is_file():
        raise RuntimeError('The disposable Docker Compose lab is unavailable.')


def query(sql, params=()):
    return SHARED.lab_query(sql, params)


def group_rows():
    return query('SELECT page_group,description FROM paging_config WHERE page_group=%s', (GROUP,))


def member_rows():
    return query('SELECT page_number,ext FROM paging_groups WHERE page_number=%s ORDER BY ext', (GROUP,))


def extension_rows(extension):
    return (
        query('SELECT description FROM devices WHERE id=%s', (extension,)),
        query('SELECT name FROM users WHERE extension=%s', (extension,)),
    )


def extension_astdb_count():
    patterns = []
    for extension in EXTENSIONS:
        for family in ('AMPUSER', 'CW', 'DEVICE'):
            patterns.append('/{}/{}'.format(family, extension))
    result = subprocess.run([
        'docker', 'compose', '-f', str(ROOT / 'docker' / 'docker-compose.yml'),
        'exec', '-T', 'custom-watcher', 'python', '-c', ASTDB_COUNT, json.dumps(patterns),
    ], check=True, capture_output=True, text=True, timeout=30)
    return int(result.stdout.strip())


def marker_index(extension):
    return EXTENSIONS.index(extension)


def assert_owned_extension(extension):
    devices, users = extension_rows(extension)
    marker = EXTENSION_MARKERS[marker_index(extension)]
    if len(devices) != 1 or devices[0][0] != marker or len(users) != 1 or users[0][0] != marker:
        raise RuntimeError('A Paging support extension is missing or is not owned by this fixture.')


def assert_owned_group():
    rows = group_rows()
    if len(rows) != 1 or rows[0][1] not in GROUP_MARKERS:
        raise RuntimeError('The Paging group is missing or is not owned by this fixture.')
    members = member_rows()
    if any(row[0] != GROUP for row in members) or any(row[1] not in EXTENSIONS for row in members):
        raise RuntimeError('Paging group membership contains an unowned destination.')
    return rows[0]


def ensure_absent():
    if group_rows() or member_rows():
        raise RuntimeError('A candidate Paging group exists; refusing to overwrite it.')
    for extension in EXTENSIONS:
        if any(extension_rows(extension)):
            raise RuntimeError('A candidate Paging support extension exists; refusing to overwrite it.')
    if extension_astdb_count():
        raise RuntimeError('A Paging support-extension AstDB candidate exists; refusing to overwrite it.')
    print('Paging group and support-extension candidates are absent.')


def create_extension(opener, extension):
    marker = EXTENSION_MARKERS[marker_index(extension)]
    url = BASE_URL + '/admin/ajax.php?module=core&command=quickcreate'
    body = {
        'tech': 'pjsip', 'extension': extension, 'name': marker,
        # The fixture creates two users in one lifecycle. A shared placeholder
        # email can violate User Management uniqueness checks, while email is
        # unrelated to Paging coverage.
        'outboundcid': '', 'email': '', 'vm': 'no', 'vmpwd': '',
    }
    for attempt in range(3):
        try:
            response = SHARED.submit(opener, url, body)
        except RuntimeError as error:
            # A just-restarted FreePBX web stack can return one transient 500
            # while Core finishes warming. Retry only when no candidate rows
            # were written; never resubmit across ambiguous partial state.
            devices, users = extension_rows(extension)
            if devices or users:
                assert_owned_extension(extension)
                return
            if 'HTTP 500' not in str(error) or attempt == 2:
                raise
            print('Paging Core quick-create returned a transient HTTP 500 for member {} (retry {}/2).'.format(
                marker_index(extension) + 1, attempt + 1), file=__import__('sys').stderr)
            time.sleep(2)
            continue
        if '"status":true' not in response:
            raise RuntimeError('Core did not confirm creation of an owned Paging support extension.')
        assert_owned_extension(extension)
        return
    raise RuntimeError('Core quick-create retry boundary was exhausted.')


def remove_extensions(opener):
    for extension in EXTENSIONS:
        devices, users = extension_rows(extension)
        if devices or users:
            assert_owned_extension(extension)
            SHARED.submit(opener, BASE_URL + '/admin/ajax.php', {
                'command': 'delete', 'module': 'core', 'type': 'extensions',
                'extensions[]': extension,
            })
        if any(extension_rows(extension)):
            raise RuntimeError('Owned Paging support extension remained after authenticated cleanup.')


def open_form(opener, edit=False):
    suffix = '&extdisplay=' + GROUP if edit else ''
    url = BASE_URL + '/admin/config.php?display=paging&view=form' + suffix
    body = opener.open(__import__('urllib.request').request.Request(url, headers={'Referer': url}), timeout=30).read().decode('utf-8', 'replace')
    if 'id="loginform"' in body:
        raise RuntimeError('FreePBX authentication expired while reading Paging form.')
    return url, SHARED.parse_form(body)


def inventory(opener):
    forms = [('add', False)]
    if group_rows():
        assert_owned_group()
        forms.append(('edit', True))
    for name, edit in forms:
        _, form = open_form(opener, edit)
        print(name + ' form controls:')
        for field in sorted(form.types):
            print('{} options={} choices={}'.format(field, len(form.options.get(field, [])), len(form.choices.get(field, []))))


def find_option_by_marker(form, field, marker):
    matches = [value for value, label, _ in form.options.get(field, []) if marker.casefold() in label.casefold()]
    if len(matches) != 1:
        raise RuntimeError('The authenticated Paging member selector did not offer exactly one owned extension.')
    return matches[0]


def create_or_update(opener, description, member_order):
    edit = bool(group_rows())
    if edit:
        assert_owned_group()
    url, form = open_form(opener, edit)
    for extension in member_order:
        assert_owned_extension(extension)
    member_values = [find_option_by_marker(form, 'pagelist[]', EXTENSION_MARKERS[marker_index(ext)]) for ext in member_order]
    fields = {
        'display': 'paging', 'view': 'form', 'action': 'submit',
        'pagegrp': GROUP if edit else '', 'pagenbr': GROUP,
        'description': description, 'pagelist[]': member_values,
        # Keep runtime/audio/global controls at documented form defaults.
        'force_page': '0', 'duplex': '0', 'default_group': '0',
        'announcement': 'default', 'volume': '0', 'Submit': 'Submit',
    }
    SHARED.submit(opener, url, fields)
    rows = group_rows()
    if len(rows) != 1 or rows[0][1] != description:
        raise RuntimeError('Authenticated Paging form did not preserve the owned group description.')
    expected = set(member_order)
    actual = {row[1] for row in member_rows()}
    if actual != expected:
        raise RuntimeError('Authenticated Paging form did not preserve owned group membership.')
    print('Staged authenticated Paging group form change.')


def remove_group(opener):
    rows = group_rows()
    if rows:
        assert_owned_group()
        url = BASE_URL + '/admin/config.php?display=paging'
        SHARED.submit(opener, url, {'display': 'paging', 'action': 'delete', 'extdisplay': GROUP})
    if group_rows() or member_rows():
        raise RuntimeError('Owned Paging group or membership rows remained after authenticated cleanup.')


def owned_state():
    rows = group_rows()
    if rows:
        assert_owned_group()
    extension_count = 0
    for extension in EXTENSIONS:
        devices, users = extension_rows(extension)
        if devices or users:
            assert_owned_extension(extension)
            extension_count += 1
    print('owned_group={} owned_extensions={}'.format('yes' if rows else 'no', extension_count))


def verify_page(opener, expected_names):
    url = BASE_URL + '/admin/config.php?display=pendingchanges'
    body = opener.open(urllib.request.Request(url, headers={'Referer': url}), timeout=30).read().decode('utf-8', 'replace')
    if 'id="loginform"' in body:
        raise RuntimeError('FreePBX session expired while verifying WhatChanged Paging evidence.')
    cards = re.findall(r'<section class="pendingchanges-card"[^>]*>(.*?)</section>', body, re.S)
    paging_cards = [card for card in cards if 'Paging Config' in card or 'Paging Groups' in card]
    if not paging_cards:
        raise RuntimeError('WhatChanged did not render a Paging evidence section.')
    card_markup = '\n'.join(paging_cards)
    text = html.unescape(re.sub(r'<[^>]+>', ' ', card_markup))
    if any(name not in text for name in expected_names):
        raise RuntimeError('WhatChanged did not render the expected Paging name or fields.')
    if any(value in card_markup for value in (GROUP,) + EXTENSIONS):
        raise RuntimeError('WhatChanged exposed a Paging group or member identifier.')
    if 'Paging group number' in text or 'Member destination' in text or 'Raw evidence' in text:
        raise RuntimeError('WhatChanged exposed raw Paging identifier labels or generic evidence.')
    if 'protected value changed' not in text:
        raise RuntimeError('WhatChanged did not identify protected Paging membership changes.')
    print('WhatChanged rendered readable Paging evidence with identifiers protected.')


def verify_extension_page(opener):
    url = BASE_URL + '/admin/config.php?display=pendingchanges'
    body = opener.open(urllib.request.Request(url, headers={'Referer': url}), timeout=30).read().decode('utf-8', 'replace')
    cards = re.findall(r'<section class="pendingchanges-card"[^>]*>(.*?)</section>', body, re.S)
    extension_cards = [card for card in cards if '<h3>Extensions</h3>' in card]
    if not extension_cards:
        raise RuntimeError('WhatChanged did not render Core extension evidence.')
    markup = '\n'.join(extension_cards)
    text = html.unescape(re.sub(r'<[^>]+>', ' ', markup))
    if GROUP in markup:
        raise RuntimeError('WhatChanged exposed the Paging group identifier in Core extension evidence.')
    for label in EXTENSIONS + EXTENSION_MARKERS:
        if label not in text:
            raise RuntimeError('WhatChanged did not retain readable owned Core extension evidence.')
    for label in ('Extensions', 'Extension and endpoint evidence'):
        if label not in text:
            raise RuntimeError('WhatChanged did not render the owned Core extension identity.')
    print('WhatChanged rendered readable Core extension identity evidence.')


def prepare_extensions(opener):
    ensure_absent()
    for extension in EXTENSIONS:
        create_extension(opener, extension)
    print('Created only the two owned PJSIP destinations required for membership ordering.')


def verify_extensions():
    for extension in EXTENSIONS:
        assert_owned_extension(extension)
    print('Owned Paging support extensions verified.')


def create(opener):
    if group_rows():
        raise RuntimeError('Paging create refused because the candidate group is already occupied.')
    if member_rows():
        raise RuntimeError('Paging create refused because candidate membership rows exist.')
    create_or_update(opener, 'WhatChanged 4M Paging Group', [EXTENSIONS[0]])


def verify_owned():
    assert_owned_group()
    print('Owned Paging group and membership verified.')


def verify_page_from_environment(opener):
    expected = [item for item in os.environ.get('FREEPBX_PAGING_EXPECTED_TEXT', '').split('|') if item]
    verify_page(opener, expected)


def remove_owned_group(opener):
    remove_group(opener)
    print('Owned Paging group removed through the authenticated handler.')


def remove_owned_extensions(opener):
    remove_extensions(opener)
    print('Owned Paging support extensions removed through Core.')


def main():
    require_lab()
    action = os.environ.get('FREEPBX_PAGING_ACTION', 'inventory')
    try:
        opener = SHARED.login()
    except urllib.error.HTTPError as error:
        raise RuntimeError('Paging authentication returned HTTP {} after its bounded retry.'.format(error.code))
    handlers = {
        'inventory': lambda: inventory(opener),
        'ensure-absent': ensure_absent,
        'prepare-extensions': lambda: prepare_extensions(opener),
        'verify-extensions': verify_extensions,
        'create': lambda: create(opener),
        'update': lambda: create_or_update(opener, 'WhatChanged 4M Paging Updated', list(EXTENSIONS)),
        'verify-owned': verify_owned,
        'owned-state': owned_state,
        'verify-page': lambda: verify_page_from_environment(opener),
        'verify-extension-page': lambda: verify_extension_page(opener),
        'remove-group': lambda: remove_owned_group(opener),
        'remove-extensions': lambda: remove_owned_extensions(opener),
    }
    handler = handlers.get(action)
    if handler is None:
        raise RuntimeError('Unknown Paging fixture action.')
    handler()


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        action = os.environ.get('FREEPBX_PAGING_ACTION', 'inventory')
        print('Paging fixture action {}: {}'.format(action, error), file=__import__('sys').stderr)
        raise SystemExit(1)
