#!/usr/bin/env python3
"""Owner-guarded authenticated metadata fixture for the disposable Calendar lab."""
import html
import importlib.util
import os
import re
import subprocess
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = os.environ.get('FREEPBX_LAB_URL', 'http://127.0.0.1:8080').rstrip('/')
TOKEN = os.environ.get('FREEPBX_CALENDAR_TOKEN', '')
NAME = 'WhatChanged 4U Local Calendar ' + TOKEN
DESCRIPTION = 'WhatChanged 4U Calendar metadata ' + TOKEN
UPDATED_DESCRIPTION = 'WhatChanged 4U Calendar metadata updated ' + TOKEN
TABLE = 'kvstore_FreePBX_modules_Calendar'

_SPEC = importlib.util.spec_from_file_location(
    'calendar_lab_shared', ROOT / 'docker' / 'inbound-route-fixture.py',
)
FORM = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(FORM)


def require_lab():
    if not re.fullmatch(r'http://(?:127\.0\.0\.1|localhost):(?:8080|8081)', BASE):
        raise RuntimeError('Refusing a URL outside the disposable FreePBX Docker lab.')
    if not re.fullmatch(r'[a-f0-9]{10}', TOKEN):
        raise RuntimeError('The synthetic Calendar token is invalid.')
    if not (ROOT / 'docker' / 'docker-compose.yml').is_file():
        raise RuntimeError('The repository disposable-lab Compose file is unavailable.')


class NamedControls(HTMLParser):
    def __init__(self):
        super().__init__()
        self.fields = set()
        self.options = {}
        self.choices = {}
        self.selected = {}
        self.select = None
        self.delete_control = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        name = attrs.get('name')
        if tag == 'select' and name:
            self.fields.add(name)
            self.options[name] = 0
            self.select = name
        elif tag == 'option' and self.select:
            self.options[self.select] += 1
            if 'selected' in attrs and 'value' in attrs:
                self.selected[self.select] = attrs['value']
        elif tag == 'input' and name:
            self.fields.add(name)
            if attrs.get('type', '').lower() in ('radio', 'checkbox'):
                self.choices[name] = self.choices.get(name, 0) + 1
        elif tag == 'textarea' and name:
            self.fields.add(name)
        if 'data-fpbx-delete' in attrs:
            self.delete_control = True

    def handle_endtag(self, tag):
        if tag == 'select':
            self.select = None


def open_form(opener, action, calendar_id=None):
    query = {'display': 'calendar', 'action': action}
    if action == 'add':
        query['type'] = 'local'
    if calendar_id is not None:
        query['id'] = calendar_id
    url = BASE + '/admin/config.php?' + urllib.parse.urlencode(query)
    request = urllib.request.Request(url, headers={'Referer': BASE + '/admin/config.php'})
    try:
        body = opener.open(request, timeout=30).read().decode('utf-8', 'replace')
    except Exception as error:
        raise RuntimeError('Authenticated Local Calendar form request failed.') from error
    if 'id="loginform"' in body:
        raise RuntimeError('FreePBX authentication expired during Calendar form access.')
    controls = NamedControls()
    controls.feed(body)
    return url, body, controls


def print_controls(title, controls):
    print(title)
    for name in sorted(controls.fields):
        print('{} options={} choices={}'.format(name, controls.options.get(name, 0), controls.choices.get(name, 0)))


def calendar_count():
    rows = FORM.lab_query('SELECT COUNT(*) FROM `' + TABLE + '` WHERE `id`=%s', ('calendars',))
    return int(rows[0][0]) if rows else 0


def matching_names(name):
    return FORM.lab_query(
        "SELECT `key` FROM `" + TABLE + "` WHERE `id`='calendars' AND `type`='json-arr' "
        "AND JSON_VALID(`val`) AND JSON_UNQUOTE(JSON_EXTRACT(`val`, '$.name'))=%s LIMIT 2",
        (name,),
    )


def owned_rows():
    return FORM.lab_query(
        "SELECT `key`, JSON_UNQUOTE(JSON_EXTRACT(`val`, '$.name')), "
        "JSON_UNQUOTE(JSON_EXTRACT(`val`, '$.description')), "
        "JSON_UNQUOTE(JSON_EXTRACT(`val`, '$.type')), "
        "JSON_UNQUOTE(JSON_EXTRACT(`val`, '$.timezone')) "
        "FROM `" + TABLE + "` WHERE `id`='calendars' AND `type`='json-arr' "
        "AND JSON_VALID(`val`) AND JSON_UNQUOTE(JSON_EXTRACT(`val`, '$.name'))=%s",
        (NAME,),
    )


def record_for_owner(allowed_descriptions):
    rows = owned_rows()
    if len(rows) != 1:
        raise RuntimeError('Local Calendar ownership could not be proved uniquely.')
    calendar_id, name, description, kind, timezone = rows[0]
    if str(name) != NAME or str(kind) != 'local' or str(description) not in allowed_descriptions:
        raise RuntimeError('The Local Calendar metadata no longer matches this fixture owner.')
    if not re.fullmatch(r'[A-Fa-f0-9-]{36}', str(calendar_id)):
        raise RuntimeError('The owned Local Calendar key is not a UUID-shaped identifier.')
    return str(calendar_id), str(timezone or '')


def event_group_count(calendar_id):
    # Count only rows tied to this owned UUID; never select event/cache values.
    rows = FORM.lab_query(
        'SELECT COUNT(*) FROM `' + TABLE + '` WHERE `key`=%s AND `id` IN '
        "('calendar-raw','calendar-cache','calendar-cache_valid_notbefore',"
        "'calendar-cache_valid_notafter','calendar-sync')",
        (calendar_id,),
    )
    return int(rows[0][0]) if rows else 0


def submit(opener, url, fields):
    request = urllib.request.Request(
        url,
        data=urllib.parse.urlencode(fields).encode(),
        headers={
            'Referer': url,
            'Content-Type': 'application/x-www-form-urlencoded',
        },
    )
    try:
        response = opener.open(request, timeout=45)
        body = response.read().decode('utf-8', 'replace')
    except Exception as error:
        raise RuntimeError('Authenticated Local Calendar handler request failed.') from error
    if 'id="loginform"' in body:
        raise RuntimeError('FreePBX authentication expired during Calendar handler request.')


def inventory():
    opener = FORM.login()
    _, _, controls = open_form(opener, 'add')
    required = {'action', 'type', 'id', 'name', 'description', 'timezone'}
    if not required.issubset(controls.fields) or controls.choices:
        raise RuntimeError('The authenticated Local Calendar add form differs from its expected controls.')
    if not controls.selected.get('timezone'):
        raise RuntimeError('The Local Calendar add form did not expose a selected timezone.')
    print_controls('Authenticated Local Calendar add-form controls:', controls)
    print('calendar_metadata_rows={}'.format(calendar_count()))


def assert_absent():
    if matching_names(NAME) or matching_names(UPDATED_DESCRIPTION):
        raise RuntimeError('A matching synthetic Calendar name already exists; refusing to reuse it.')
    if calendar_count() != 0:
        raise RuntimeError('The disposable lab contains a preexisting calendar; refusing to alter shared/default calendars.')


def create():
    assert_absent()
    opener = FORM.login()
    url, _, controls = open_form(opener, 'add')
    timezone = controls.selected.get('timezone')
    if not timezone or not {'name', 'description', 'type', 'timezone', 'action', 'id'}.issubset(controls.fields):
        raise RuntimeError('The real Local Calendar form lacks the bounded metadata contract.')
    submit(opener, url, {
        'action': 'add', 'type': 'local', 'id': '', 'name': NAME,
        'description': DESCRIPTION, 'timezone': timezone,
    })
    record_for_owner((DESCRIPTION,))
    calendar_id, _ = record_for_owner((DESCRIPTION,))
    if event_group_count(calendar_id):
        raise RuntimeError('The new Local Calendar unexpectedly has event/cache state; refusing to continue.')
    print('Created one owned Local Calendar through the authenticated handler.')


def update():
    calendar_id, timezone = record_for_owner((DESCRIPTION,))
    opener = FORM.login()
    url, body, controls = open_form(opener, 'edit', calendar_id)
    if 'id="localcalform"' not in body or not controls.delete_control:
        raise RuntimeError('The authenticated Local Calendar edit/delete form did not match the installed form contract.')
    required = {'action', 'type', 'id', 'name', 'description', 'timezone'}
    if not required.issubset(controls.fields):
        raise RuntimeError('The Local Calendar edit form differs from its add-form controls.')
    print_controls('Authenticated owned Local Calendar edit-form controls:', controls)
    if event_group_count(calendar_id):
        raise RuntimeError('The owned Local Calendar unexpectedly has event/cache state; refusing to update it.')
    submit(opener, url, {
        'action': 'edit', 'type': 'local', 'id': calendar_id,
        'name': NAME, 'description': UPDATED_DESCRIPTION, 'timezone': timezone,
    })
    record_for_owner((UPDATED_DESCRIPTION,))
    print('Updated only the owned Local Calendar description.')


def remove():
    calendar_id, _ = record_for_owner((DESCRIPTION, UPDATED_DESCRIPTION))
    opener = FORM.login()
    _, body, controls = open_form(opener, 'edit', calendar_id)
    if 'id="localcalform"' not in body or not controls.delete_control:
        raise RuntimeError('The owned Local Calendar does not expose its supported delete control.')
    if event_group_count(calendar_id):
        raise RuntimeError('The owned Local Calendar has event/cache state; refusing a delete that could remove it.')
    delete_url = BASE + '/admin/config.php?' + urllib.parse.urlencode({
        'display': 'calendar', 'id': calendar_id, 'action': 'delete',
    })
    request = urllib.request.Request(delete_url, headers={'Referer': BASE + '/admin/config.php?display=calendar&action=edit'})
    try:
        response = opener.open(request, timeout=45)
        page = response.read().decode('utf-8', 'replace')
    except Exception as error:
        raise RuntimeError('Authenticated Local Calendar removal failed.') from error
    if 'id="loginform"' in page or owned_rows():
        raise RuntimeError('The owned Local Calendar remained after the real delete handler.')
    print('Removed only the owned Local Calendar through the authenticated handler.')


def verify_page(stage):
    opener = FORM.login()
    url = BASE + '/admin/config.php?display=pendingchanges'
    try:
        body = opener.open(urllib.request.Request(url, headers={'Referer': url}), timeout=45).read().decode('utf-8', 'replace')
    except Exception as error:
        raise RuntimeError('The authenticated WhatChanged page could not be read.') from error
    if 'id="loginform"' in body:
        raise RuntimeError('FreePBX authentication expired before WhatChanged page verification.')
    body = re.sub(r'<(script|style)\b[^>]*>.*?</\1\s*>', ' ', body, flags=re.I | re.S)
    visible = ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', body)).split())
    if stage == 'clean':
        if NAME in visible or DESCRIPTION in visible or UPDATED_DESCRIPTION in visible:
            raise RuntimeError('Local Calendar semantic evidence remained after owner removal.')
        print('WhatChanged has no Local Calendar drift after owner removal.')
        return
    calendar_id, timezone = record_for_owner((DESCRIPTION, UPDATED_DESCRIPTION))
    expected_description = DESCRIPTION if stage == 'create' else UPDATED_DESCRIPTION
    required = ('Local Calendars', NAME, expected_description, 'Calendar name', 'Calendar description')
    if any(value not in visible for value in required):
        raise RuntimeError('Readable protected Local Calendar evidence is missing.')
    if 'Local' not in visible or 'protected value changed' not in visible:
        raise RuntimeError('The safe local-calendar type was not presented.')
    if stage == 'update' and DESCRIPTION in visible:
        raise RuntimeError('The immediate Local Calendar update page unexpectedly retained the previous description.')
    card = re.search(
        r'<section\b[^>]*>\s*<h3>\s*Local Calendars\s*</h3>(.*?)</section>',
        body, flags=re.I | re.S,
    )
    card_visible = ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', card.group(1))).split()) if card else ''
    leaks = []
    if calendar_id in visible or calendar_id in card_visible:
        leaks.append('owned_identifier')
    if timezone and timezone in card_visible:
        leaks.append('calendar_time_zone')
    if leaks:
        raise RuntimeError('WhatChanged page privacy assertion failed: ' + ','.join(leaks))
    print('WhatChanged rendered safe Local Calendar metadata with opaque fields protected.')


def verify_feedback_privacy():
    script = """
import json,os,sys
token=sys.stdin.read().strip()
path='/var/lib/pendingchanges-watcher/feedback.jsonl'
if os.path.isfile(path):
 for line in open(path):
  event=json.loads(line); encoded=json.dumps(event,sort_keys=True)
  if token in encoded or 'WhatChanged 4U Local Calendar' in encoded or 'protected hmac-sha256:' in encoded:
   raise SystemExit(1)
print('feedback-private')
"""
    result = subprocess.run(
        ['docker', 'compose', '-f', str(ROOT / 'docker' / 'docker-compose.yml'),
         'exec', '-T', 'custom-watcher', 'python', '-c', script],
        input=TOKEN, capture_output=True, text=True, check=True, timeout=30,
    )
    if result.stdout.strip() != 'feedback-private':
        raise RuntimeError('Calendar feedback privacy check failed.')
    print('Calendar feedback contains no marker, value fingerprint, or identifier.')


def main():
    require_lab()
    action = os.environ.get('FREEPBX_CALENDAR_ACTION', '')
    if action == 'inventory':
        inventory()
    elif action == 'create':
        create()
    elif action == 'update':
        update()
    elif action == 'remove':
        remove()
    elif action == 'owned-state':
        print('owned=' + ('yes' if owned_rows() else 'no'))
    elif action == 'verify-page':
        verify_page(os.environ.get('FREEPBX_CALENDAR_STAGE', ''))
    elif action == 'verify-feedback':
        verify_feedback_privacy()
    elif action == 'ensure-absent':
        assert_absent()
    else:
        raise RuntimeError('Set a recognized Local Calendar fixture action.')


if __name__ == '__main__':
    main()
