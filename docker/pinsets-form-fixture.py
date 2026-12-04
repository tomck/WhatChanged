#!/usr/bin/env python3
"""Owner-guarded PIN Sets lifecycle for the disposable FreePBX lab."""
import html
import importlib.util
import os
import re
import secrets
import json
import subprocess
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE_URL = os.environ.get('FREEPBX_LAB_URL', 'http://127.0.0.1:8080').rstrip('/')
DESCRIPTION = 'WhatChanged 4O PIN Set'
UPDATED_DESCRIPTION = 'WhatChanged 4O PIN Set Updated'
DESCRIPTIONS = (DESCRIPTION, UPDATED_DESCRIPTION)

_SPEC = importlib.util.spec_from_file_location('pinsets_lab_shared', ROOT / 'docker' / 'inbound-route-fixture.py')
FORM = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(FORM)


def require_lab():
    if not re.fullmatch(r'http://(?:127\.0\.0\.1|localhost):(?:8080|8081)', BASE_URL):
        raise RuntimeError('Refusing a URL outside the disposable FreePBX Docker lab.')
    if not (ROOT / 'docker' / 'docker-compose.yml').is_file():
        raise RuntimeError('The repository disposable-lab Compose file is unavailable.')


def pin_collection(count):
    """Generate a unique PIN collection in memory and never return it to the CLI."""
    values = set()
    while len(values) < count:
        values.add(str(secrets.randbelow(900000000) + 100000000))
    return '\n'.join(values)


def candidate_rows():
    return FORM.lab_query(
        'SELECT CAST(pinsets_id AS CHAR), description, addtocdr FROM pinsets '
        'WHERE description IN (%s,%s)', DESCRIPTIONS,
    )


def assert_absent():
    if candidate_rows():
        raise RuntimeError('A PIN Set with this fixture description already exists; refusing to overwrite it.')
    print('Owned PIN Set candidate is absent.')


def owned_row():
    rows = candidate_rows()
    if len(rows) != 1 or rows[0][1] not in DESCRIPTIONS:
        raise RuntimeError('PIN Set ownership could not be proved from the unique description.')
    # The identifier stays in process memory for authenticated handler actions.
    return str(rows[0][0]), str(rows[0][1]), str(rows[0][2] if rows[0][2] is not None else '')


def assert_no_usage(item_id):
    rows = FORM.lab_query(
        'SELECT COUNT(*) FROM pinset_usage WHERE pinsets_id=%s', (item_id,),
    )
    if len(rows) != 1 or int(rows[0][0]) != 0:
        raise RuntimeError('The owned PIN Set has a dependency; refusing to alter or remove it.')


def generated_state_count(item_id):
    script = r'''
import json,os,sqlite3,sys
item_id=sys.argv[1]
path=os.environ['ASTDB_PATH']
db=sqlite3.connect('file:'+path+'?mode=ro',uri=True)
try:
 print(db.execute('SELECT COUNT(*) FROM astdb WHERE key LIKE ?',('/PINSETS/'+item_id+'/%',)).fetchone()[0])
finally: db.close()
'''
    command = [
        'docker', 'compose', '-f', str(ROOT / 'docker' / 'docker-compose.yml'),
        'exec', '-T', 'custom-watcher', 'python', '-c', script, item_id,
    ]
    result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=30)
    return int(result.stdout.strip())


def generated_file_exists(item_id):
    script = "import os,sys; print(int(os.path.isfile(os.path.join(os.environ['WATCH_PATH'],'pinset_'+sys.argv[1]))))"
    command = [
        'docker', 'compose', '-f', str(ROOT / 'docker' / 'docker-compose.yml'),
        'exec', '-T', 'custom-watcher', 'python', '-c', script, item_id,
    ]
    result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=30)
    return result.stdout.strip() == '1'


class NamedControls(HTMLParser):
    def __init__(self):
        super().__init__()
        self.fields = set()
        self.options = {}
        self.choices = {}
        self._select = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        name = attrs.get('name')
        if tag == 'select' and name:
            self.fields.add(name)
            self.options[name] = 0
            self._select = name
        elif tag == 'option' and self._select:
            self.options[self._select] += 1
        elif tag == 'input' and name:
            self.fields.add(name)
            if attrs.get('type', '').lower() in ('radio', 'checkbox'):
                self.choices[name] = self.choices.get(name, 0) + 1
        elif tag == 'textarea' and name:
            self.fields.add(name)

    def handle_endtag(self, tag):
        if tag == 'select':
            self._select = None


def open_form(opener, item_id=None):
    path = '/admin/config.php?display=pinsets&view=form'
    if item_id is not None:
        path += '&itemid=' + urllib.parse.quote(item_id, safe='')
    url = BASE_URL + path
    request = urllib.request.Request(url, headers={'Referer': url})
    try:
        body = opener.open(request, timeout=30).read().decode('utf-8', 'replace')
    except Exception as error:
        raise RuntimeError('Authenticated PIN Sets form request failed.') from error
    if 'id="loginform"' in body:
        raise RuntimeError('FreePBX authentication expired while reading the PIN Sets form.')
    controls = NamedControls()
    controls.feed(body)
    return url, controls


def inventory():
    opener = FORM.login()
    for label, item_id in (('add', None), ('edit', owned_row()[0] if candidate_rows() else None)):
        if label == 'edit' and item_id is None:
            continue
        _, controls = open_form(opener, item_id)
        print(label + ' form controls:')
        for name in sorted(controls.fields):
            print('{} options={} choices={}'.format(
                name, controls.options.get(name, 0), controls.choices.get(name, 0),
            ))


def submit(opener, url, fields):
    body = urllib.parse.urlencode(fields, doseq=True).encode()
    request = urllib.request.Request(url, data=body, headers={
        'Referer': url,
        'Content-Type': 'application/x-www-form-urlencoded',
    })
    try:
        response = opener.open(request, timeout=45)
        page = response.read().decode('utf-8', 'replace')
    except Exception as error:
        raise RuntimeError('Authenticated PIN Sets handler request failed.') from error
    if 'id="loginform"' in page:
        raise RuntimeError('FreePBX authentication expired during the PIN Sets handler request.')


def create():
    assert_absent()
    opener = FORM.login()
    url, controls = open_form(opener)
    required = {'display', 'view', 'action', 'account', 'description', 'addtocdr', 'passwords'}
    if not required.issubset(controls.fields) or controls.choices.get('addtocdr') != 2:
        raise RuntimeError('The authenticated PIN Sets add form differs from the expected safe controls.')
    # PINs are generated for this request only and never written to fixture files or output.
    submit(opener, url, {
        'display': 'pinsets', 'view': 'form', 'action': 'add', 'account': '',
        'description': DESCRIPTION, 'addtocdr': '0', 'passwords': pin_collection(3),
    })
    item_id, description, addtocdr = owned_row()
    if description != DESCRIPTION or addtocdr != '0':
        raise RuntimeError('The authenticated PIN Sets create handler did not save the owned safe settings.')
    assert_no_usage(item_id)
    print('Created the owned PIN Set through the authenticated handler.')


def update():
    item_id, description, _ = owned_row()
    if description != DESCRIPTION:
        raise RuntimeError('The PIN Set is not in its expected owned pre-update state.')
    assert_no_usage(item_id)
    opener = FORM.login()
    url, controls = open_form(opener, item_id)
    required = {'display', 'view', 'action', 'account', 'description', 'addtocdr', 'passwords'}
    if not required.issubset(controls.fields) or controls.choices.get('addtocdr') != 2:
        raise RuntimeError('The authenticated PIN Sets edit form differs from the expected safe controls.')
    submit(opener, url, {
        'display': 'pinsets', 'view': 'form', 'action': 'edit', 'account': item_id,
        'description': UPDATED_DESCRIPTION, 'addtocdr': '1', 'passwords': pin_collection(2),
    })
    current_id, description, addtocdr = owned_row()
    if current_id != item_id or description != UPDATED_DESCRIPTION or addtocdr != '1':
        raise RuntimeError('The authenticated PIN Sets update handler did not save the owned safe settings.')
    assert_no_usage(item_id)
    print('Updated only the owned PIN Set description, protected collection, and Add PIN to CDR setting.')


def remove():
    item_id, description, _ = owned_row()
    if description not in DESCRIPTIONS:
        raise RuntimeError('The PIN Set is not owned by this fixture.')
    assert_no_usage(item_id)
    opener = FORM.login()
    url = BASE_URL + '/admin/config.php?' + urllib.parse.urlencode({
        'display': 'pinsets', 'action': 'delete', 'itemid': item_id,
    })
    request = urllib.request.Request(url, headers={
        'Referer': BASE_URL + '/admin/config.php?display=pinsets&view=form',
    })
    try:
        response = opener.open(request, timeout=45)
        page = response.read().decode('utf-8', 'replace')
    except Exception as error:
        raise RuntimeError('Authenticated PIN Sets removal request failed.') from error
    if 'id="loginform"' in page:
        raise RuntimeError('FreePBX authentication expired during PIN Sets removal.')
    if candidate_rows():
        raise RuntimeError('The owned PIN Set remained after the authenticated removal handler.')
    if generated_state_count(item_id) or generated_file_exists(item_id):
        raise RuntimeError('Owned PIN Set AstDB or generated-file state remained after handler cleanup.')
    print('Removed only the owned PIN Set through the authenticated handler.')


def verify_applied_state(expected):
    item_id, _, _ = owned_row()
    database_count = generated_state_count(item_id)
    file_present = generated_file_exists(item_id)
    if expected == 'present' and (database_count < 1 or file_present):
        raise RuntimeError('PIN Sets Apply Config AstDB state did not match the observed module behavior.')
    if expected == 'absent' and (database_count or file_present):
        raise RuntimeError('PIN Sets removal left owned AstDB or module-file state.')
    if expected == 'present':
        print('Owned PIN Set AstDB state is present; no module-specific file was observed.')
    else:
        print('Owned PIN Set AstDB and module-specific file state are absent.')


def verify_page(stage):
    opener = FORM.login()
    url = BASE_URL + '/admin/config.php?display=pendingchanges'
    request = urllib.request.Request(url, headers={'Referer': url})
    try:
        body = opener.open(request, timeout=45).read().decode('utf-8', 'replace')
    except Exception as error:
        raise RuntimeError('The authenticated WhatChanged page could not be read.') from error
    if 'id="loginform"' in body:
        raise RuntimeError('FreePBX authentication expired before PIN Sets page verification.')
    body = re.sub(r'<(script|style)\b[^>]*>.*?</\1\s*>', ' ', body, flags=re.I | re.S)
    visible = ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', body)).split())
    heading = re.search(r'<h3\b[^>]*>\s*PIN Sets\s*</h3>', body, flags=re.I)
    if heading is None:
        raise RuntimeError('Readable PIN Sets semantic evidence is missing.')
    section_end = body.find('</section>', heading.end())
    section = body[heading.end():section_end] if section_end >= 0 else body[heading.end():]
    card = ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', section)).split())
    if not card:
        raise RuntimeError('Readable PIN Sets semantic evidence is missing.')
    expected = {
        'create': (DESCRIPTION, 'PIN Set description', 'Add PIN to CDR', 'No',
                   'PIN collection', 'protected value changed'),
        'update': (DESCRIPTION, UPDATED_DESCRIPTION, 'Add PIN to CDR', 'Yes',
                   'PIN collection', 'protected value changed'),
        'remove': (UPDATED_DESCRIPTION, 'Removed'),
    }.get(stage)
    missing = [token for token in expected or () if token not in card]
    if expected is None or missing:
        labels = []
        for token in missing:
            if token in DESCRIPTIONS:
                labels.append('safe description')
            elif token in ('No', 'Yes'):
                labels.append('safe boolean value')
            else:
                labels.append(token)
        raise RuntimeError('Readable PIN Sets semantic evidence was incomplete: ' + ', '.join(labels))
    if any(token in card.lower() for token in ('pinsets_id', 'passwords', 'generic raw evidence')):
        raise RuntimeError('PIN Sets page exposed a record key or raw internal field name.')
    if re.search(r'(?<!\d)\d{8,}(?!\d)', card):
        raise RuntimeError('PIN Sets page exposed an unredacted PIN-like value.')
    if stage in ('create', 'update'):
        item_id, _, _ = owned_row()
        if item_id and item_id in card:
            raise RuntimeError('PIN Sets page exposed the owned record identifier.')
    print('WhatChanged rendered safe PIN Sets semantics with identifiers and PINs protected.')


def owned_state():
    rows = candidate_rows()
    if len(rows) > 1:
        raise RuntimeError('Multiple PIN Set candidates exist; refusing cleanup.')
    if rows:
        owned_row()
        assert_no_usage(str(rows[0][0]))
        print('owned=yes')
    else:
        print('owned=no')


def main():
    require_lab()
    action = os.environ.get('FREEPBX_PINSETS_ACTION', '')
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
        verify_page(os.environ.get('FREEPBX_PINSETS_STAGE', ''))
    elif action == 'verify-applied-state':
        verify_applied_state(os.environ.get('FREEPBX_PINSETS_EXPECTED', ''))
    elif action == 'owned-state':
        owned_state()
    else:
        raise RuntimeError('Set a recognized PIN Sets fixture action.')


if __name__ == '__main__':
    main()
