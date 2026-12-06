#!/usr/bin/env python3
"""Authenticated, ownership-guarded Core inbound-route lab fixture."""
import html
import http.cookiejar
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ROOT / 'docker' / 'docker-compose.yml'
BASE_URL = os.environ.get('FREEPBX_LAB_URL', 'http://127.0.0.1:8080').rstrip('/')
EXTENSION = '79041'
RING_GROUP = '79042'
DID_OLD = '5555550142'
DID_NEW = '5555550143'
CALLER_ID = '5555550198'
EXTENSION_MARKER = 'WhatChanged 4D Route Target'
RING_GROUP_MARKER = 'WhatChanged 4D Ring Group'
ROUTE_MARKER = 'WhatChanged 4D Inbound Route'
CID_ROUTE_MARKER = 'WhatChanged 4D Caller Route'


def require_lab_url():
    if not re.fullmatch(r'http://(?:127\.0\.0\.1|localhost):[0-9]+', BASE_URL):
        raise RuntimeError('Refusing a non-local FreePBX URL.')


class Form(HTMLParser):
    def __init__(self):
        super().__init__()
        self.fields = {}
        self.options = {}
        self.choices = {}
        self.types = {}
        self.labels = {}
        self.ids = {}
        self._select = None
        self._option = None
        self._label_id = None
        self._label_text = []
        self._textarea = None
        self._textarea_text = []

    def _finish_option(self):
        if self._option is None or self._select is None:
            return
        value, pieces, selected = self._option
        self.options[self._select].append((value, ' '.join(' '.join(pieces).split()), selected))
        if selected or self._select not in self.fields:
            self.fields[self._select] = value
        self._option = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'label':
            self._label_id = attrs.get('for')
            self._label_text = []
        elif tag == 'input' and attrs.get('name'):
            name = attrs['name']
            kind = attrs.get('type', 'text').lower()
            self.types[name] = kind
            if attrs.get('id'):
                self.ids.setdefault(name, []).append(attrs['id'])
            if kind in ('radio', 'checkbox'):
                self.choices.setdefault(name, []).append(attrs.get('value', 'on'))
                if 'checked' in attrs:
                    self.fields[name] = attrs.get('value', 'on')
            elif kind not in ('submit', 'button', 'image', 'reset', 'file'):
                self.fields[name] = attrs.get('value', '')
        elif tag == 'select' and attrs.get('name'):
            self._select = attrs['name']
            self.types[self._select] = 'select'
            self.options[self._select] = []
            if attrs.get('id'):
                self.ids.setdefault(self._select, []).append(attrs['id'])
        elif tag == 'option' and self._select:
            # Some legacy FreePBX forms omit closing </option> tags. Treat the
            # next option as the end of the previous one, matching browser
            # parsing instead of silently dropping the entire select.
            self._finish_option()
            self._option = [attrs.get('value', ''), [], 'selected' in attrs]
        elif tag == 'textarea' and attrs.get('name'):
            self._textarea = attrs['name']
            self._textarea_text = []

    def handle_data(self, data):
        if self._option is not None:
            self._option[1].append(data)
        if self._label_id:
            self._label_text.append(data)
        if self._textarea:
            self._textarea_text.append(data)

    def handle_endtag(self, tag):
        if tag == 'option' and self._option is not None:
            self._finish_option()
        elif tag == 'select' and self._select:
            self._finish_option()
            self._select = None
        elif tag == 'label' and self._label_id:
            value = ' '.join(' '.join(self._label_text).split())
            if value:
                self.labels[self._label_id] = value
            self._label_id = None
            self._label_text = []
        elif tag == 'textarea' and self._textarea:
            self.fields[self._textarea] = ''.join(self._textarea_text)
            self._textarea = None
            self._textarea_text = []


def parse_form(body):
    parser = Form()
    parser.feed(body)
    return parser


def form_label(parser, name):
    if name in parser.labels:
        return parser.labels[name]
    related = [label for field, label in parser.labels.items() if field.startswith(name)]
    if related:
        return related[0]
    values = [parser.labels[item] for item in parser.ids.get(name, []) if item in parser.labels]
    values = list(dict.fromkeys(values))
    if values:
        return ' / '.join(values)
    return name


def login():
    env_file = Path(os.environ.get('FREEPBX_LAB_ENV_FILE', ROOT / 'docker' / '.env.lab'))
    if not env_file.is_file():
        env_file = ROOT / '.env.lab'
    if not env_file.is_file():
        raise RuntimeError('Missing disposable-lab credentials file.')
    credentials = {}
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        credentials[key.strip()] = value.strip().strip('"\'')
    username = credentials.get('FREEPBX_LAB_ADMIN_USER')
    password = credentials.get('FREEPBX_LAB_ADMIN_PASSWORD')
    if not username or not password:
        raise RuntimeError('Disposable-lab administrator credentials are unavailable.')
    url = BASE_URL + '/admin/config.php'
    body = urllib.parse.urlencode({'username': username, 'password': password}).encode()
    for attempt in range(3):
        cookies = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookies))
        try:
            opener.open(urllib.request.Request(url, headers={'Referer': url}), timeout=30).read()
            request = urllib.request.Request(url, data=body, headers={'Referer': url})
            page = opener.open(request, timeout=30).read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as error:
            # Authentication is read/session setup, not a configuration write;
            # retry only a transient server error from a warming web stack.
            if error.code != 500 or attempt == 2:
                raise
            __import__('time').sleep(2)
            continue
        if 'id="loginform"' in page:
            raise RuntimeError('Disposable FreePBX authentication failed.')
        return opener
    raise RuntimeError('Disposable FreePBX authentication retry boundary was exhausted.')


DB_QUERY = r'''
import json, os, sys, pymysql
query = sys.argv[1]
params = json.loads(sys.argv[2])
db = pymysql.connect(host=os.environ['DB_HOST'], port=int(os.environ.get('DB_PORT','3306')), user=os.environ['DB_USER'], password=os.environ['DB_PASSWORD'], database=os.environ.get('DB_NAME','asterisk'), connect_timeout=5)
try:
    with db.cursor() as cursor:
        cursor.execute(query, params)
        print(json.dumps(cursor.fetchall()))
finally:
    db.close()
'''


def lab_query(query, params=()):
    command = [
        'docker', 'compose', '-f', str(COMPOSE), 'exec', '-T', 'custom-watcher',
        'python', '-c', DB_QUERY, query, json.dumps(params),
    ]
    result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=30)
    return json.loads(result.stdout)


def ensure_candidates_absent():
    route_rows = lab_query(
        'SELECT extension,cidnum,description FROM incoming WHERE extension IN (%s,%s) OR cidnum=%s',
        (DID_OLD, DID_NEW, CALLER_ID),
    )
    if route_rows:
        if any(not (str(row[2]).startswith(ROUTE_MARKER) or row[2] == CID_ROUTE_MARKER) for row in route_rows):
            raise RuntimeError('A candidate DID is already used by a non-owned inbound route.')
        raise RuntimeError('Owned inbound-route fixtures already exist; run the guarded cleanup action first.')
    device_rows = lab_query('SELECT id,description FROM devices WHERE id=%s', (EXTENSION,))
    user_rows = lab_query('SELECT extension,name FROM users WHERE extension=%s', (EXTENSION,))
    group_rows = lab_query('SELECT grpnum,description FROM ringgroups WHERE grpnum=%s', (RING_GROUP,))
    if device_rows or user_rows or group_rows:
        owned = (
            len(device_rows) == 1 and device_rows[0][1] == EXTENSION_MARKER
            and len(user_rows) == 1 and user_rows[0][1] == EXTENSION_MARKER
            and len(group_rows) == 1 and group_rows[0][1] == RING_GROUP_MARKER
        )
        if owned:
            raise RuntimeError('Owned destination fixtures already exist; run the guarded cleanup action first.')
        raise RuntimeError('A candidate destination is already used by a non-owned fixture.')


def assert_owned_extension():
    devices = lab_query('SELECT description FROM devices WHERE id=%s', (EXTENSION,))
    users = lab_query('SELECT name FROM users WHERE extension=%s', (EXTENSION,))
    if len(devices) != 1 or devices[0][0] != EXTENSION_MARKER:
        raise RuntimeError('Synthetic extension ownership could not be proved.')
    if len(users) != 1 or users[0][0] != EXTENSION_MARKER:
        raise RuntimeError('Synthetic user ownership could not be proved.')


def assert_owned_group():
    rows = lab_query('SELECT description FROM ringgroups WHERE grpnum=%s', (RING_GROUP,))
    if len(rows) != 1 or rows[0][0] != RING_GROUP_MARKER:
        raise RuntimeError('Synthetic Ring Group ownership could not be proved.')


def route_row(did, cid):
    rows = lab_query(
        'SELECT extension,cidnum,description,destination FROM incoming WHERE extension=%s AND cidnum=%s',
        (did, cid),
    )
    if len(rows) > 1:
        raise RuntimeError('The candidate inbound-route key is ambiguous.')
    return rows[0] if rows else None


def assert_owned_route(did, cid, description):
    row = route_row(did, cid)
    if row is None or row[2] != description:
        raise RuntimeError('Synthetic inbound-route ownership could not be proved.')
    return row


def open_form(opener, path):
    url = BASE_URL + path
    request = urllib.request.Request(url, headers={'Referer': BASE_URL + '/admin/config.php?display=did'})
    body = opener.open(request, timeout=30).read().decode('utf-8', 'replace')
    if 'id="loginform"' in body:
        raise RuntimeError('FreePBX session expired while reading the authenticated form.')
    return url, body, parse_form(body)


def submit(opener, url, fields):
    body = urllib.parse.urlencode(fields, doseq=True).encode()
    request = urllib.request.Request(url, data=body, headers={
        'Referer': url,
        'Content-Type': 'application/x-www-form-urlencoded',
    })
    try:
        response = opener.open(request, timeout=45)
        page = response.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as error:
        raise RuntimeError('Authenticated Core form returned HTTP {}.'.format(error.code))
    if 'id="loginform"' in page:
        raise RuntimeError('FreePBX session expired while submitting the authenticated form.')
    return page


def route_form_url(did, cid):
    extdisplay = did + '/' + cid
    return '/admin/config.php?' + urllib.parse.urlencode({
        'display': 'did', 'view': 'form', 'extdisplay': extdisplay,
    })


def destination_value(parser, category, marker):
    select = category.replace(' ', '_') + '0'
    options = parser.options.get(select, [])
    matches = [value for value, label, _ in options if marker in label]
    if len(matches) != 1:
        raise RuntimeError('The official route form did not expose exactly one owned {} destination.'.format(category))
    return matches[0]


def save_route(opener, old_key, values):
    if old_key is None:
        url, _, parser = open_form(opener, '/admin/config.php?display=did&view=form')
        fields = dict(parser.fields)
        fields.update({
            'display': 'did', 'action': 'addIncoming', 'extdisplay': '',
            'old_extension': '', 'old_cidnum': '',
        })
    else:
        old_did, old_cid = old_key
        assert_owned_route(old_did, old_cid, values.get('_owner', ROUTE_MARKER))
        url, _, parser = open_form(opener, route_form_url(old_did, old_cid))
        fields = dict(parser.fields)
        if fields.get('description') != values.get('_owner', ROUTE_MARKER):
            raise RuntimeError('Authenticated route form did not read back the owned description.')
        fields.update({
            'display': 'did', 'action': 'edtIncoming', 'extdisplay': old_did + '/' + old_cid,
            'old_extension': old_did, 'old_cidnum': old_cid,
        })
    fields.update({
        key: value for key, value in values.items()
        if not key.startswith('_') and key not in ('destination_category', 'destination_marker')
    })
    for field in ('pricid', 'privacyman', 'faxenabled', 'fanswer', 'ringing', 'reversal'):
        if field in values and str(values[field]) not in parser.choices.get(field, []):
            raise RuntimeError('The requested route toggle value is not offered by the installed form.')
    for field in ('alertinfo', 'indication_zone', 'rvolume'):
        if field in values and str(values[field]) not in [option[0] for option in parser.options.get(field, [])]:
            raise RuntimeError('The requested route selection is not offered by the installed form.')
    if 'destination_category' in values:
        category = values['destination_category']
        marker = values['destination_marker']
        fields['goto0'] = category
        fields[category.replace(' ', '_') + '0'] = destination_value(parser, category, marker)
    response = submit(opener, url, fields)
    return response


def create_extension(opener):
    url = BASE_URL + '/admin/ajax.php?module=core&command=quickcreate'
    fields = {
        'tech': 'pjsip', 'extension': EXTENSION, 'name': EXTENSION_MARKER,
        'outboundcid': '', 'email': 'lab@example.invalid', 'vm': 'no', 'vmpwd': '',
    }
    page = submit(opener, url, fields)
    if '"status":true' not in page:
        raise RuntimeError('Authenticated Core quick-create did not confirm the synthetic extension.')
    assert_owned_extension()


def create_group(opener):
    url = BASE_URL + '/admin/config.php?display=ringgroups'
    fields = {
        'display': 'ringgroups', 'view': 'form', 'action': 'addGRP',
        'account': RING_GROUP, 'description': RING_GROUP_MARKER,
        'strategy': 'ringallv2-prim', 'grptime': '20', 'grplist': EXTENSION,
        'goto0': 'Extensions', 'Extensions0': 'from-did-direct,{},1'.format(EXTENSION),
        'submit': 'Submit',
    }
    submit(opener, url, fields)
    assert_owned_group()


def inventory(opener):
    url, _, parser = open_form(opener, '/admin/config.php?display=did&view=form')
    expected = (
        'description', 'extension', 'cidnum', 'pricid', 'alertinfo', 'privacyman',
        'faxenabled', 'faxdetection', 'faxdetectionwait', 'faxring', 'fanswer',
        'ringing', 'reversal', 'delay_answer', 'rvolume', 'indication_zone',
    )
    labels = {
        'pricid': 'CID Priority Route',
        'faxenabled': 'Detect Faxes',
        'indication_zone': 'Indication Zone Country',
        'faxdetectionwait': 'Fax Detection Wait',
        'faxring': 'Fax Ring',
        'fanswer': 'Force Answer',
        'ringing': 'Signal RINGING',
        'reversal': 'Reject Reverse Charges',
        'delay_answer': 'Pause Before Answer',
        'rvolume': 'Ringer Volume Override',
    }
    for name in expected:
        if name in parser.fields or name in parser.options:
            print('{} ({}) — {}'.format(name, parser.types.get(name, 'control'), labels.get(name, form_label(parser, name))))
    categories = parser.options.get('goto0', [])
    offered = [label for value, label, _ in categories if value in ('Extensions', 'Ring_Groups')]
    print('Destination categories available: {}'.format(', '.join(offered)))


def verify_distinct_routes():
    rows = lab_query(
        'SELECT cidnum,description FROM incoming WHERE extension=%s', (DID_NEW,),
    )
    expected = {('', ROUTE_MARKER + ' Updated'), (CALLER_ID, CID_ROUTE_MARKER)}
    observed = {(str(row[0]), str(row[1])) for row in rows}
    if observed != expected:
        raise RuntimeError('Same-DID blank and caller-ID-specific routes were not independently preserved.')
    print('Blank-caller-ID and caller-ID-specific routes remained distinct for one DID.')


def change_route(opener, did, cid, description, values, owner):
    current = assert_owned_route(did, cid, owner)
    if not current:
        raise RuntimeError('Owned route disappeared before mutation.')
    data = dict(values)
    data['_owner'] = owner
    data.setdefault('extension', did)
    data.setdefault('cidnum', cid)
    data.setdefault('description', description)
    save_route(opener, (did, cid), data)
    new_did = data.get('extension', did)
    new_cid = data.get('cidnum', cid)
    row = assert_owned_route(new_did, new_cid, description)
    if row[2] != description:
        raise RuntimeError('Core form did not persist the requested route description.')
    print('Staged authenticated inbound-route form change.')


def create_route(opener, did, cid, description, category, target_marker):
    if route_row(did, cid) is not None:
        raise RuntimeError('Candidate inbound route already exists; refusing to overwrite it.')
    url, _, parser = open_form(opener, '/admin/config.php?display=did&view=form')
    fields = dict(parser.fields)
    fields.update({
        'display': 'did', 'action': 'addIncoming', 'extdisplay': '',
        'old_extension': '', 'old_cidnum': '', 'extension': did,
        'cidnum': cid, 'description': description,
        'pricid': '', 'privacyman': '0', 'pmmaxretries': '3', 'pmminlength': '10',
        'goto0': category,
        category.replace(' ', '_') + '0': destination_value(parser, category, target_marker),
        'submit': 'Submit',
    })
    if fields.get('pricid', '') not in parser.choices.get('pricid', []):
        fields['pricid'] = ''
    if fields.get('privacyman', '0') not in parser.choices.get('privacyman', []):
        fields['privacyman'] = parser.fields.get('privacyman', '0')
    if 'faxenabled' in fields and fields['faxenabled'] not in parser.choices.get('faxenabled', []):
        fields.pop('faxenabled')
    submit(opener, url, fields)
    assert_owned_route(did, cid, description)
    print('Staged authenticated Core inbound-route creation.')


def verify_route_page(opener, did, cid, description, expected_field, expected_after=None, kind='updated'):
    url = BASE_URL + '/admin/config.php?display=pendingchanges'
    request = urllib.request.Request(url, headers={'Referer': url})
    page = opener.open(request, timeout=30).read().decode('utf-8', 'replace')
    if 'id="loginform"' in page:
        raise RuntimeError('FreePBX session expired while verifying WhatChanged presentation.')
    marker = '<h3>Inbound Routes</h3>'
    if marker not in page:
        raise RuntimeError('WhatChanged did not show the Inbound Routes section.')
    section = page.split(marker, 1)[1].split('</section>', 1)[0]
    readable = html.unescape(re.sub(r'<[^>]+>', ' ', section))
    if 'Inbound route: ' + description not in readable:
        raise RuntimeError('WhatChanged did not identify the synthetic inbound route by description.')
    caller_label = 'Any Caller ID' if cid == '' else 'Caller ID ' + cid
    if caller_label not in readable:
        raise RuntimeError('WhatChanged did not distinguish the route caller-ID match.')
    if expected_field.lower() not in readable.lower():
        raise RuntimeError('WhatChanged did not render the changed inbound-route field label.')
    if expected_after is not None and expected_after.lower() not in readable.lower():
        raise RuntimeError('WhatChanged did not render the expected inbound-route after value.')
    if 'Raw evidence' in section:
        raise RuntimeError('WhatChanged used an opaque raw-evidence label for the inbound route.')
    print('WhatChanged rendered the inbound route with a stable description label and readable field evidence.')


def delete_route(opener, did, cid, owner):
    assert_owned_route(did, cid, owner)
    path = '/admin/config.php?' + urllib.parse.urlencode({
        'display': 'did', 'extdisplay': did + '/' + cid,
        'action': 'delIncoming', 'didfilter': '', 'rnavsort': '',
    })
    url = BASE_URL + path
    submit(opener, url, {'display': 'did', 'extdisplay': did + '/' + cid, 'action': 'delIncoming'})
    if route_row(did, cid) is not None:
        raise RuntimeError('Authenticated Core deletion did not remove the owned route.')


def remove_group(opener):
    rows = lab_query('SELECT description FROM ringgroups WHERE grpnum=%s', (RING_GROUP,))
    if rows:
        assert_owned_group()
        url = BASE_URL + '/admin/config.php?display=ringgroups'
        submit(opener, url, {'display': 'ringgroups', 'action': 'delGRP', 'account': RING_GROUP})
        if lab_query('SELECT description FROM ringgroups WHERE grpnum=%s', (RING_GROUP,)):
            raise RuntimeError('Authenticated Core deletion did not remove the owned Ring Group.')


def remove_extension(opener):
    devices = lab_query('SELECT description FROM devices WHERE id=%s', (EXTENSION,))
    users = lab_query('SELECT name FROM users WHERE extension=%s', (EXTENSION,))
    if devices or users:
        assert_owned_extension()
        url = BASE_URL + '/admin/ajax.php'
        submit(opener, url, {
            'command': 'delete', 'module': 'core', 'type': 'extensions',
            'extensions[]': EXTENSION,
        })
        if lab_query('SELECT id FROM devices WHERE id=%s', (EXTENSION,)) or lab_query(
            'SELECT extension FROM users WHERE extension=%s', (EXTENSION,),
        ):
            raise RuntimeError('Authenticated Core deletion did not remove the owned extension.')


def cleanup(opener):
    for did, cid in (
        (DID_OLD, ''), (DID_NEW, ''), (DID_NEW, CALLER_ID),
    ):
        row = route_row(did, cid)
        if row is not None:
            owner = row[2]
            expected_owner = (
                str(owner).startswith(ROUTE_MARKER) or owner == CID_ROUTE_MARKER
            )
            if not expected_owner:
                raise RuntimeError('A candidate route is not owned by this fixture; refusing cleanup.')
            delete_route(opener, did, cid, owner)
    remove_group(opener)
    remove_extension(opener)
    # Check all fixture identifiers are absent, without returning their values.
    if lab_query(
        'SELECT extension FROM incoming WHERE extension IN (%s,%s) OR cidnum=%s',
        (DID_OLD, DID_NEW, CALLER_ID),
    ):
        raise RuntimeError('A synthetic inbound-route row remains after cleanup.')
    if lab_query('SELECT grpnum FROM ringgroups WHERE grpnum=%s', (RING_GROUP,)):
        raise RuntimeError('The synthetic Ring Group remains after cleanup.')
    if lab_query('SELECT id FROM devices WHERE id=%s', (EXTENSION,)):
        raise RuntimeError('The synthetic extension remains after cleanup.')
    print('Removed only the owned inbound-route and destination fixtures.')


def verify_destinations(opener):
    assert_owned_extension()
    assert_owned_group()
    _, _, parser = open_form(opener, '/admin/config.php?display=did&view=form')
    destination_value(parser, 'Extensions', EXTENSION_MARKER)
    destination_value(parser, 'Ring_Groups', RING_GROUP_MARKER)
    print('The authenticated route form offered the two owner-verified destination types.')


def prepare(opener):
    ensure_candidates_absent()
    create_extension(opener)
    create_group(opener)
    print('Prepared the owner-verified synthetic extension and Ring Group destinations.')


def add_route(opener):
    did = os.environ.get('FREEPBX_ROUTE_DID', DID_OLD)
    cid = os.environ.get('FREEPBX_ROUTE_CID', '')
    description = os.environ.get('FREEPBX_ROUTE_DESCRIPTION', ROUTE_MARKER)
    category = os.environ.get('FREEPBX_ROUTE_DESTINATION_CATEGORY', 'Extensions')
    marker = EXTENSION_MARKER if category == 'Extensions' else RING_GROUP_MARKER
    create_route(opener, did, cid, description, category, marker)


def update_route(opener):
    did = os.environ.get('FREEPBX_ROUTE_DID', DID_OLD)
    cid = os.environ.get('FREEPBX_ROUTE_CID', '')
    owner = os.environ.get('FREEPBX_ROUTE_OWNER', ROUTE_MARKER)
    values = {}
    for field in (
        'extension', 'cidnum', 'description', 'pricid', 'privacyman',
        'faxenabled', 'alertinfo', 'indication_zone',
    ):
        key = 'FREEPBX_ROUTE_' + field.upper()
        if key in os.environ:
            values[field] = os.environ[key]
    for field in ('alertinfo', 'indication_zone'):
        label_key = 'FREEPBX_ROUTE_' + field.upper() + '_LABEL'
        if label_key in os.environ:
            _, _, parser = open_form(opener, route_form_url(did, cid))
            marker = os.environ[label_key].casefold()
            matches = [value for value, label, _ in parser.options.get(field, []) if marker in label.casefold()]
            if len(matches) != 1:
                raise RuntimeError('The installed route form did not offer exactly one matching selection.')
            values[field] = matches[0]
    category = os.environ.get('FREEPBX_ROUTE_DESTINATION_CATEGORY')
    if category:
        values['destination_category'] = category
        values['destination_marker'] = EXTENSION_MARKER if category == 'Extensions' else RING_GROUP_MARKER
    change_route(opener, did, cid, values.get('description', owner), values, owner)


def verify_page(opener):
    verify_route_page(
        opener,
        os.environ.get('FREEPBX_ROUTE_DID', DID_OLD),
        os.environ.get('FREEPBX_ROUTE_CID', ''),
        os.environ.get('FREEPBX_ROUTE_OWNER', ROUTE_MARKER),
        os.environ.get('FREEPBX_ROUTE_EXPECTED_FIELD', 'Description'),
        os.environ.get('FREEPBX_ROUTE_EXPECTED_AFTER'),
    )


def remove_route(opener):
    delete_route(
        opener,
        os.environ.get('FREEPBX_ROUTE_DID', DID_OLD),
        os.environ.get('FREEPBX_ROUTE_CID', ''),
        os.environ.get('FREEPBX_ROUTE_OWNER', ROUTE_MARKER),
    )
    print('Staged authenticated Core inbound-route removal.')


def main():
    require_lab_url()
    opener = login()
    action = os.environ.get('FREEPBX_INBOUND_ROUTE_ACTION', 'inventory')
    handlers = {
        'inventory': lambda: inventory(opener),
        'verify-destinations': lambda: verify_destinations(opener),
        'verify-distinct-routes': verify_distinct_routes,
        'prepare': lambda: prepare(opener),
        'add-route': lambda: add_route(opener),
        'change-route': lambda: update_route(opener),
        'verify-page': lambda: verify_page(opener),
        'cleanup': lambda: cleanup(opener),
        'remove-route': lambda: remove_route(opener),
    }
    handler = handlers.get(action)
    if handler is None:
        raise RuntimeError('Unknown inbound-route fixture action.')
    handler()


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        message = str(error)
        # Avoid echoing submitted values, route keys, or raw FreePBX form errors.
        if any(value in message for value in (EXTENSION, RING_GROUP, DID_OLD, DID_NEW, CALLER_ID)):
            message = 'A protected synthetic fixture identifier was involved; details were suppressed.'
        print('inbound-route fixture: {}'.format(message), file=sys.stderr)
        sys.exit(1)
