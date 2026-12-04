#!/usr/bin/env python3
"""Owner-guarded authenticated Custom Destinations fixture for the Docker lab."""
import html
import importlib.util
import json
import os
import re
import subprocess
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = os.environ.get('FREEPBX_LAB_URL', 'http://127.0.0.1:8080').rstrip('/')
TOKEN = os.environ.get('FREEPBX_CUSTOMDEST_TOKEN', '')
DESCRIPTION = 'WhatChanged 4T Custom Destination ' + TOKEN
UPDATED_DESCRIPTION = 'WhatChanged 4T Updated Custom Destination ' + TOKEN
TARGET = 'wc4t_sink_' + TOKEN + ',s,1'
TABLE = 'kvstore_FreePBX_modules_Customappsreg'

_SPEC = importlib.util.spec_from_file_location(
    'customdest_lab_shared', ROOT / 'docker' / 'inbound-route-fixture.py',
)
FORM = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(FORM)


def require_lab():
    if not re.fullmatch(r'http://(?:127\.0\.0\.1|localhost):(?:8080|8081)', BASE):
        raise RuntimeError('Refusing a URL outside the disposable FreePBX Docker lab.')
    if not re.fullmatch(r'[a-f0-9]{10}', TOKEN):
        raise RuntimeError('The synthetic Custom Destination token is invalid.')
    if not (ROOT / 'docker' / 'docker-compose.yml').is_file():
        raise RuntimeError('The repository disposable-lab Compose file is unavailable.')


def stored_destinations():
    return FORM.lab_query(
        'SELECT `key`, `val`, `type`, `id` FROM `' + TABLE + '` WHERE `id`=%s',
        ('dests',),
    )


def decode_payload(row):
    if str(row[2]) != 'json-arr':
        return None
    try:
        payload = json.loads(row[1] or '')
    except (TypeError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def owned_candidates():
    found = []
    for row in stored_destinations():
        payload = decode_payload(row)
        if not payload:
            continue
        description = str(payload.get('description') or '')
        target = str(payload.get('target') or '')
        if description in (DESCRIPTION, UPDATED_DESCRIPTION) or target == TARGET:
            found.append((str(row[0]), payload))
    return found


def assert_absent():
    if owned_candidates():
        raise RuntimeError('A matching synthetic Custom Destination already exists; refusing to overwrite it.')
    if generated_target_count() != 0:
        raise RuntimeError('The synthetic target already appears in generated dialplan; refusing to reuse it.')


def generated_target_count():
    script = r'''
import os,sys
needle=sys.stdin.read()
root=os.environ['WATCH_PATH']
count=0
if os.path.isdir(root):
 for name in os.listdir(root):
  if not name.endswith('.conf'):
   continue
  path=os.path.join(root,name)
  if not os.path.isfile(path) or os.path.islink(path):
   continue
  try:
   with open(path,'r',errors='replace') as source:
    count += source.read().count(needle)
  except OSError:
   raise SystemExit(2)
print(count)
'''
    result = subprocess.run(
        ['docker', 'compose', '-f', str(ROOT / 'docker' / 'docker-compose.yml'),
         'exec', '-T', 'custom-watcher', 'python', '-c', script],
        input=TARGET, capture_output=True, text=True, check=True, timeout=30,
    )
    try:
        return int(result.stdout.strip())
    except ValueError as error:
        raise RuntimeError('Could not verify the synthetic target in generated configuration.') from error


def owned_row():
    candidates = owned_candidates()
    if len(candidates) != 1:
        raise RuntimeError('Custom Destination ownership could not be proved uniquely.')
    key, payload = candidates[0]
    expected = payload.get('destid')
    if str(expected) != key or str(payload.get('target') or '') != TARGET:
        raise RuntimeError('The synthetic Custom Destination identity or target changed unexpectedly.')
    if str(payload.get('description') or '') not in (DESCRIPTION, UPDATED_DESCRIPTION):
        raise RuntimeError('The synthetic Custom Destination description is not owned by this fixture.')
    if str(payload.get('destret', '0')).lower() not in ('0', 'false', 'no', ''):
        raise RuntimeError('The owned Custom Destination unexpectedly enables return behavior.')
    return key, payload


class NamedControls(HTMLParser):
    def __init__(self):
        super().__init__()
        self.fields = set()
        self.options = {}
        self.choices = {}
        self.select = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        name = attrs.get('name')
        if tag == 'select' and name:
            self.fields.add(name)
            self.options[name] = 0
            self.select = name
        elif tag == 'option' and self.select:
            self.options[self.select] += 1
        elif tag == 'input' and name:
            self.fields.add(name)
            if attrs.get('type', '').lower() in ('radio', 'checkbox'):
                self.choices[name] = self.choices.get(name, 0) + 1
        elif tag == 'textarea' and name:
            self.fields.add(name)

    def handle_endtag(self, tag):
        if tag == 'select':
            self.select = None


def open_form(opener, destid=None):
    query = {'display': 'customdests', 'view': 'form'}
    if destid is not None:
        query['destid'] = destid
    url = BASE + '/admin/config.php?' + urllib.parse.urlencode(query)
    request = urllib.request.Request(url, headers={'Referer': url})
    try:
        body = opener.open(request, timeout=30).read().decode('utf-8', 'replace')
    except Exception as error:
        raise RuntimeError('Authenticated Custom Destination form request failed.') from error
    if 'id="loginform"' in body:
        raise RuntimeError('FreePBX authentication expired during Custom Destination form access.')
    controls = NamedControls()
    controls.feed(body)
    return url, body, controls


def inventory():
    opener = FORM.login()
    _, _, controls = open_form(opener)
    required = {'action', 'target', 'description', 'notes', 'destret', 'destid'}
    if not required.issubset(controls.fields) or controls.choices.get('destret') != 2:
        raise RuntimeError('The authenticated Custom Destination add form differs from its expected controls.')
    print('Authenticated Custom Destination add-form controls:')
    for name in sorted(controls.fields):
        print('{} options={} choices={}'.format(
            name, controls.options.get(name, 0), controls.choices.get(name, 0),
        ))


def submit(opener, url, fields):
    request = urllib.request.Request(
        url,
        data=urllib.parse.urlencode(fields).encode(),
        headers={
            'Referer': BASE + '/admin/config.php?display=customdests&view=form',
            'Content-Type': 'application/x-www-form-urlencoded',
        },
    )
    try:
        response = opener.open(request, timeout=45)
        page = response.read().decode('utf-8', 'replace')
    except Exception as error:
        raise RuntimeError('Authenticated Custom Destination handler request failed.') from error
    if 'id="loginform"' in page:
        raise RuntimeError('FreePBX authentication expired during Custom Destination handler request.')


def create():
    assert_absent()
    opener = FORM.login()
    url, _, controls = open_form(opener)
    if not {'target', 'description', 'notes', 'destret', 'action'}.issubset(controls.fields):
        raise RuntimeError('The real Custom Destination add form lacks the bounded fixture controls.')
    submit(opener, url, {
        'action': 'add', 'target': TARGET, 'description': DESCRIPTION,
        'notes': '', 'destret': '0',
    })
    owned_row()
    print('Created one owned Custom Destination through the authenticated handler.')


def update():
    destid, payload = owned_row()
    if str(payload.get('description') or '') != DESCRIPTION:
        raise RuntimeError('The owned Custom Destination is not in its expected pre-update state.')
    opener = FORM.login()
    url, body, controls = open_form(opener, destid)
    if 'WARNING: This destination is being used by other module objects' in html.unescape(body):
        raise RuntimeError('The owned Custom Destination is in use; refusing to update it.')
    if not {'target', 'description', 'notes', 'destret', 'action', 'destid'}.issubset(controls.fields):
        raise RuntimeError('The real Custom Destination edit form differs from its expected controls.')
    submit(opener, url, {
        'action': 'edit', 'destid': destid, 'target': TARGET,
        'description': UPDATED_DESCRIPTION, 'notes': '', 'destret': '0',
    })
    current_id, current = owned_row()
    if current_id != destid or str(current.get('description') or '') != UPDATED_DESCRIPTION:
        raise RuntimeError('The authenticated handler did not update the owned description as expected.')
    print('Updated only the owned Custom Destination description.')


def remove():
    destid, payload = owned_row()
    if str(payload.get('description') or '') not in (DESCRIPTION, UPDATED_DESCRIPTION):
        raise RuntimeError('The Custom Destination is not in its expected owned state for removal.')
    opener = FORM.login()
    url, body, _ = open_form(opener, destid)
    if 'WARNING: This destination is being used by other module objects' in html.unescape(body):
        raise RuntimeError('The owned Custom Destination is in use; refusing to remove it.')
    delete_url = BASE + '/admin/config.php?' + urllib.parse.urlencode({
        'display': 'customdests', 'action': 'delete', 'destid': destid,
    })
    request = urllib.request.Request(delete_url, headers={
        'Referer': BASE + '/admin/config.php?display=customdests&view=form&destid=' + urllib.parse.quote(destid),
    })
    try:
        page = opener.open(request, timeout=45).read().decode('utf-8', 'replace')
    except Exception as error:
        raise RuntimeError('Authenticated Custom Destination removal failed.') from error
    if 'id="loginform"' in page:
        raise RuntimeError('FreePBX authentication expired during Custom Destination removal.')
    if owned_candidates():
        raise RuntimeError('The owned Custom Destination remained after the real delete handler.')
    print('Removed only the owned Custom Destination through the authenticated handler.')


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
        if DESCRIPTION in visible or UPDATED_DESCRIPTION in visible or TARGET in visible:
            raise RuntimeError('Custom Destination evidence remained after fixture removal.')
        print('WhatChanged has no custom-destination drift after fixture removal.')
        return
    expected_description = DESCRIPTION if stage == 'create' else UPDATED_DESCRIPTION
    required = ['Custom Destinations', expected_description, 'Description']
    if stage in ('create', 'remove'):
        required.extend(('Dialplan target', 'protected value changed'))
    if any(value not in visible for value in required):
        raise RuntimeError('Readable protected Custom Destination page evidence is missing.')
    violations = []
    if TARGET in visible:
        violations.append('dialplan-target')
    if violations:
        raise RuntimeError('WhatChanged page privacy assertion failed: ' + ','.join(violations))
    if stage == 'update' and DESCRIPTION not in visible:
        raise RuntimeError('The Custom Destination update page omitted its readable before value.')
    if stage == 'remove' and 'Removed' not in visible:
        raise RuntimeError('WhatChanged did not identify the owned Custom Destination removal.')
    print('WhatChanged rendered the safe description with the dialplan target protected.')


def verify_feedback_privacy():
    script = r'''
import json,os,sys
token=sys.stdin.read().strip()
path='/var/lib/pendingchanges-watcher/feedback.jsonl'
if os.path.isfile(path):
 for line in open(path):
  event=json.loads(line)
  encoded=json.dumps(event,sort_keys=True)
  if token in encoded or 'WhatChanged 4T Custom Destination' in encoded or 'protected hmac-sha256:' in encoded:
   raise SystemExit(1)
print('feedback-private')
'''
    result = subprocess.run(
        ['docker', 'compose', '-f', str(ROOT / 'docker' / 'docker-compose.yml'),
         'exec', '-T', 'custom-watcher', 'python', '-c', script],
        input=TOKEN, capture_output=True, text=True, check=True, timeout=30,
    )
    if result.stdout.strip() != 'feedback-private':
        raise RuntimeError('Custom Destination feedback privacy check failed.')
    print('Custom Destination feedback contains no marker, target token, or value fingerprint.')


def verify_generated_absent():
    if generated_target_count() != 0:
        raise RuntimeError('The synthetic target remains in generated configuration after cleanup.')
    print('Synthetic Custom Destination target is absent from generated configuration.')


def main():
    require_lab()
    action = os.environ.get('FREEPBX_CUSTOMDEST_ACTION', '')
    if action == 'inventory':
        inventory()
    elif action == 'create':
        create()
    elif action == 'update':
        update()
    elif action == 'remove':
        remove()
    elif action == 'owned-state':
        print('owned=' + ('yes' if owned_candidates() else 'no'))
    elif action == 'verify-page':
        verify_page(os.environ.get('FREEPBX_CUSTOMDEST_STAGE', ''))
    elif action == 'verify-feedback':
        verify_feedback_privacy()
    elif action == 'verify-generated-absent':
        verify_generated_absent()
    elif action == 'ensure-absent':
        assert_absent()
    else:
        raise RuntimeError('Set a recognized Custom Destination fixture action.')


if __name__ == '__main__':
    main()
