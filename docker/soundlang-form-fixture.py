#!/usr/bin/env python3
"""Owner-guarded custom-language metadata lifecycle in the disposable lab."""
import importlib.util
import json
import os
import re
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE_URL = os.environ.get('FREEPBX_LAB_URL', 'http://127.0.0.1:8080').rstrip('/')
LANGUAGE = os.environ.get('FREEPBX_SOUNDLANG_CODE', '')
DESCRIPTION = os.environ.get('FREEPBX_SOUNDLANG_DESCRIPTION', '')
UPDATED_DESCRIPTION = DESCRIPTION + ' Updated'
_SPEC = importlib.util.spec_from_file_location(
    'soundlang_lab_shared', ROOT / 'docker' / 'inbound-route-fixture.py',
)
FORM = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(FORM)


def require_lab():
    if not re.fullmatch(r'http://(?:127\.0\.0\.1|localhost):(?:8080|8081)', BASE_URL):
        raise RuntimeError('Refusing a URL outside the disposable FreePBX Docker lab.')
    if not re.fullmatch(r'wc4p-[0-9]{10}', LANGUAGE):
        raise RuntimeError('The synthetic custom-language code is invalid.')
    if not re.fullmatch(r'WhatChanged custom language [a-j]{10}', DESCRIPTION):
        raise RuntimeError('The synthetic custom-language description is invalid.')
    if not (ROOT / 'docker' / 'docker-compose.yml').is_file():
        raise RuntimeError('The repository disposable-lab Compose file is unavailable.')


def candidate_rows():
    return FORM.lab_query(
        'SELECT CAST(id AS CHAR), language, description FROM soundlang_customlangs '
        'WHERE language=%s OR description IN (%s,%s)',
        (LANGUAGE, DESCRIPTION, UPDATED_DESCRIPTION),
    )


def assert_absent():
    if candidate_rows():
        raise RuntimeError('A row matching this synthetic language is already present; refusing to overwrite it.')
    print('Owned custom-language candidate is absent.')


def owned_row():
    rows = candidate_rows()
    if len(rows) != 1 or rows[0][1] != LANGUAGE or rows[0][2] not in (DESCRIPTION, UPDATED_DESCRIPTION):
        raise RuntimeError('Custom-language ownership could not be proved from the unique code and description.')
    return str(rows[0][0]), str(rows[0][1]), str(rows[0][2])


def count_query(sql, params):
    rows = FORM.lab_query(sql, params)
    if len(rows) != 1:
        raise RuntimeError('A bounded ownership guard returned an unexpected result.')
    return int(rows[0][0])


def assert_safe_unowned_state():
    if count_query(
        'SELECT COUNT(*) FROM soundlang_settings WHERE keyword=%s AND value=%s',
        ('language', LANGUAGE),
    ):
        raise RuntimeError('The synthetic code matches the active language; refusing to change global settings.')
    if count_query('SELECT COUNT(*) FROM soundlang_packages WHERE language=%s', (LANGUAGE,)):
        raise RuntimeError('The synthetic code already belongs to a sound package; refusing to overlap it.')


def assert_no_prompts():
    if count_query('SELECT COUNT(*) FROM soundlang_prompts WHERE language=%s', (LANGUAGE,)):
        raise RuntimeError('Custom-language prompt metadata exists; refusing to update or remove it.')


class NamedControls(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = {}
        self._select = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        name = attrs.get('name')
        if tag == 'select' and name:
            self._select = name
            self.rows.setdefault(name, {'types': set(), 'options': 0, 'choices': 0})['types'].add('select')
        elif tag == 'option' and self._select:
            self.rows[self._select]['options'] += 1
        elif tag == 'input' and name:
            kind = attrs.get('type', 'text').lower()
            row = self.rows.setdefault(name, {'types': set(), 'options': 0, 'choices': 0})
            row['types'].add(kind)
            if kind in ('radio', 'checkbox'):
                row['choices'] += 1
        elif tag == 'textarea' and name:
            self.rows.setdefault(name, {'types': set(), 'options': 0, 'choices': 0})['types'].add('textarea')

    def handle_endtag(self, tag):
        if tag == 'select':
            self._select = None


def open_page(opener, action, item_id=None):
    query = {'display': 'soundlang', 'action': action}
    if item_id is not None:
        query['customlang'] = item_id
    url = BASE_URL + '/admin/config.php?' + urllib.parse.urlencode(query)
    request = urllib.request.Request(url, headers={'Referer': url})
    try:
        body = opener.open(request, timeout=40).read().decode('utf-8', 'replace')
    except Exception as error:
        raise RuntimeError('Authenticated Sound Languages form request failed.') from error
    if 'id="loginform"' in body:
        raise RuntimeError('FreePBX authentication expired while reading Sound Languages.')
    controls = NamedControls()
    controls.feed(body)
    return url, controls


def print_inventory(label, controls):
    print(label + ' controls:')
    for name in sorted(controls.rows):
        row = controls.rows[name]
        print('{} types={} options={} choices={}'.format(
            name, ','.join(sorted(row['types'])), row['options'], row['choices'],
        ))


def inventory():
    opener = FORM.login()
    _, add_controls = open_page(opener, 'addcustomlang')
    print_inventory('add custom-language form', add_controls)
    settings_url = BASE_URL + '/admin/config.php?display=soundlang&action=settings'
    body = opener.open(
        urllib.request.Request(settings_url, headers={'Referer': settings_url}), timeout=40,
    ).read().decode('utf-8', 'replace')
    if 'id="loginform"' in body:
        raise RuntimeError('FreePBX authentication expired while reading Sound Languages settings.')
    controls = NamedControls()
    controls.feed(body)
    print_inventory('global settings form (read-only)', controls)


def ajax_post(opener, fields):
    url = BASE_URL + '/admin/ajax.php'
    body = urllib.parse.urlencode(fields, doseq=True).encode('utf-8')
    request = urllib.request.Request(url, data=body, headers={
        'Referer': BASE_URL + '/admin/config.php?display=soundlang&action=addcustomlang',
        'Content-Type': 'application/x-www-form-urlencoded',
        'X-Requested-With': 'XMLHttpRequest',
        'Accept': 'application/json',
    })
    try:
        response = opener.open(request, timeout=45).read().decode('utf-8', 'replace')
    except Exception as error:
        raise RuntimeError('Authenticated Sound Languages handler request failed.') from error
    if 'id="loginform"' in response:
        raise RuntimeError('FreePBX authentication expired during the Sound Languages handler request.')
    try:
        payload = json.loads(response)
    except ValueError as error:
        raise RuntimeError('The Sound Languages handler returned no bounded JSON status.') from error
    if payload.get('status') is not True:
        raise RuntimeError('The Sound Languages handler did not confirm the owned operation.')


def create():
    assert_absent()
    assert_safe_unowned_state()
    opener = FORM.login()
    _, controls = open_page(opener, 'addcustomlang')
    required = {'customlang', 'description', 'language', 'files[]', 'codec[]'}
    if not required.issubset(controls.rows) or controls.rows['codec[]']['choices'] != 8:
        raise RuntimeError('The authenticated custom-language form differs from its inventoried contract.')
    # The real AJAX form handler creates only metadata and its empty language
    # directory. No file upload or codec conversion is submitted.
    ajax_post(opener, {
        'module': 'soundlang', 'command': 'saveCustomLang', 'id': '',
        'language': LANGUAGE, 'description': DESCRIPTION,
    })
    item_id, language, description = owned_row()
    if language != LANGUAGE or description != DESCRIPTION:
        raise RuntimeError('The authenticated handler did not save the owned custom-language metadata.')
    assert_safe_unowned_state()
    assert_no_prompts()
    print('Created only the owned custom-language metadata through the authenticated handler.')


def update():
    item_id, language, description = owned_row()
    if description != DESCRIPTION:
        raise RuntimeError('The custom-language row is not in its expected owned pre-update state.')
    assert_safe_unowned_state()
    assert_no_prompts()
    opener = FORM.login()
    _, controls = open_page(opener, 'showcustomlang', item_id)
    if not {'customlang', 'description', 'language'}.issubset(controls.rows):
        raise RuntimeError('The authenticated custom-language edit form differs from its safe fields.')
    ajax_post(opener, {
        'module': 'soundlang', 'command': 'saveCustomLang', 'id': item_id,
        'language': language, 'description': UPDATED_DESCRIPTION,
    })
    current_id, current_language, current_description = owned_row()
    if current_id != item_id or current_language != LANGUAGE or current_description != UPDATED_DESCRIPTION:
        raise RuntimeError('The authenticated handler did not update only the owned description.')
    assert_safe_unowned_state()
    assert_no_prompts()
    print('Updated only the owned custom-language description.')


def remove():
    item_id, language, description = owned_row()
    if description not in (DESCRIPTION, UPDATED_DESCRIPTION) or language != LANGUAGE:
        raise RuntimeError('The custom-language row is not owned by this fixture.')
    assert_safe_unowned_state()
    assert_no_prompts()
    ajax_post(FORM.login(), {
        'module': 'soundlang', 'command': 'delete', 'type': 'customlangs',
        'customlangs[]': item_id,
    })
    if candidate_rows():
        raise RuntimeError('The owned custom-language row remained after the authenticated delete handler.')
    assert_no_prompts()
    print('Removed only the owned custom-language row through the authenticated handler.')


def verify_page(stage):
    opener = FORM.login()
    url = BASE_URL + '/admin/config.php?display=pendingchanges'
    try:
        body = opener.open(urllib.request.Request(url, headers={'Referer': url}), timeout=45).read().decode('utf-8', 'replace')
    except Exception as error:
        raise RuntimeError('The authenticated WhatChanged page could not be read.') from error
    if 'id="loginform"' in body:
        raise RuntimeError('FreePBX authentication expired before custom-language page verification.')
    body = re.sub(r'<(script|style)\b[^>]*>.*?</\1\s*>', ' ', body, flags=re.I | re.S)
    heading = re.search(r'<h3\b[^>]*>\s*Custom languages\s*</h3>', body, flags=re.I)
    if stage == 'clean':
        if heading is not None:
            raise RuntimeError('The custom-language section remained after fixture removal.')
        print('WhatChanged has no custom-language drift after fixture removal.')
        return
    if heading is None:
        raise RuntimeError('Readable custom-language semantic evidence is missing.')
    section_end = body.find('</section>', heading.end())
    section = body[heading.end():section_end] if section_end >= 0 else body[heading.end():]
    card = ' '.join(__import__('html').unescape(re.sub(r'<[^>]+>', ' ', section)).split())
    expected = {
        'create': (DESCRIPTION, 'Custom language description', 'Language code', 'protected value changed'),
        'update': (UPDATED_DESCRIPTION, 'Custom language description', 'Language code', 'protected value changed'),
    }.get(stage)
    if expected is None or any(token not in card for token in expected):
        raise RuntimeError('Readable custom-language evidence did not match the staged case.')
    if LANGUAGE in card or any(token in card.lower() for token in ('soundlang_customlangs', 'customlang_id', 'generic raw evidence')):
        raise RuntimeError('The custom-language page exposed an identifier or raw table evidence.')
    if stage in ('create', 'update'):
        item_id, _, _ = owned_row()
        if item_id and re.search(r'(?<![0-9])' + re.escape(item_id) + r'(?![0-9])', card):
            raise RuntimeError('The custom-language page exposed the owned record identifier.')
    print('WhatChanged rendered the safe custom-language description with its code protected.')


def owned_state():
    rows = candidate_rows()
    if len(rows) > 1:
        raise RuntimeError('Multiple custom-language candidates exist; refusing cleanup.')
    if rows:
        owned_row()
        assert_no_prompts()
        print('owned=yes')
    else:
        print('owned=no')


def main():
    require_lab()
    action = os.environ.get('FREEPBX_SOUNDLANG_ACTION', '')
    if action == 'ensure-absent':
        assert_absent()
    elif action == 'inventory':
        inventory()
    elif action == 'create':
        create()
    elif action == 'update':
        update()
    elif action == 'remove':
        remove()
    elif action == 'verify-page':
        verify_page(os.environ.get('FREEPBX_SOUNDLANG_STAGE', ''))
    elif action == 'owned-state':
        owned_state()
    else:
        raise RuntimeError('Set a recognized Sound Languages fixture action.')


if __name__ == '__main__':
    main()
