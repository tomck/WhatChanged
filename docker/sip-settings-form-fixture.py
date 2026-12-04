#!/usr/bin/env python3
"""Safely stage one SIP Settings boolean in the disposable local lab."""
import copy
import html.parser
import http.cookiejar
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ROOT / 'docker' / 'docker-compose.yml'
BASE_URL = os.environ.get('FREEPBX_LAB_URL', 'http://127.0.0.1:8080').rstrip('/')
ENV_FILE = Path(os.environ.get('FREEPBX_LAB_ENV_FILE', ROOT / '.env.lab'))
ALLOWED_KEYS = {'allow.reload', 'pjsip_allow_reload'}
SENSITIVE_NAME = re.compile(r'(?:password|passwd|secret|token|credential)', re.I)


class Forms(html.parser.HTMLParser):
    """Collect browser-successful controls from every rendered form."""

    def __init__(self):
        html.parser.HTMLParser.__init__(self)
        self.forms = []
        self.form = None
        self.select = None
        self.options = []
        self.textarea = None
        self.text = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'form':
            self.form = {'action': attrs.get('action', ''), 'controls': []}
            self.forms.append(self.form)
            return
        if self.form is None:
            return
        if tag == 'input' and attrs.get('name') and 'disabled' not in attrs:
            kind = attrs.get('type', 'text').lower()
            if kind in ('submit', 'button', 'image', 'reset', 'file'):
                return
            if kind in ('checkbox', 'radio') and 'checked' not in attrs:
                return
            self.form['controls'].append((attrs['name'], attrs.get('value', 'on')))
        elif tag == 'select' and attrs.get('name') and 'disabled' not in attrs:
            self.select = {
                'name': attrs['name'],
                'multiple': 'multiple' in attrs,
                'selected': [],
                'first': None,
            }
            self.options = []
        elif tag == 'option' and self.select is not None:
            value = attrs.get('value', '')
            if self.select['first'] is None:
                self.select['first'] = value
            if 'selected' in attrs:
                self.select['selected'].append(value)
        elif tag == 'textarea' and attrs.get('name') and 'disabled' not in attrs:
            self.textarea = attrs['name']
            self.text = []

    def handle_data(self, data):
        if self.textarea is not None:
            self.text.append(data)

    def handle_endtag(self, tag):
        if tag == 'select' and self.select is not None:
            selected = self.select['selected']
            if not selected and not self.select['multiple'] and self.select['first'] is not None:
                selected = [self.select['first']]
            for value in selected:
                self.form['controls'].append((self.select['name'], value))
            self.select = None
            self.options = []
        elif tag == 'textarea' and self.textarea is not None:
            self.form['controls'].append((self.textarea, ''.join(self.text)))
            self.textarea = None
            self.text = []
        elif tag == 'form':
            self.form = None


def load_env():
    if not ENV_FILE.is_file():
        raise RuntimeError('disposable lab credential file is unavailable')
    for line in ENV_FILE.read_text(encoding='utf-8').splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            key, value = line.split('=', 1)
            os.environ.setdefault(key, value.strip().strip('"\''))


def require_lab():
    if not re.fullmatch(r'http://(?:127\.0\.0\.1|localhost):[0-9]{1,5}', BASE_URL):
        raise RuntimeError('refusing non-local FreePBX URL')
    if not COMPOSE.is_file():
        raise RuntimeError('repository Docker Compose file is unavailable')


def login():
    load_env()
    require_lab()
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    login_url = BASE_URL + '/admin/config.php'
    opener.open(urllib.request.Request(login_url, headers={'Referer': login_url}), timeout=30).read()
    body = urllib.parse.urlencode({
        'username': os.environ['FREEPBX_LAB_ADMIN_USER'],
        'password': os.environ['FREEPBX_LAB_ADMIN_PASSWORD'],
    }).encode()
    page = opener.open(
        urllib.request.Request(login_url, body, headers={'Referer': login_url}), timeout=30
    ).read()
    if b'id="loginform"' in page:
        raise RuntimeError('authenticated login to disposable lab failed')
    return opener


def fetch_form(opener):
    url = BASE_URL + '/admin/config.php?display=sipsettings'
    request = urllib.request.Request(url, headers={'Referer': url})
    try:
        body = opener.open(request, timeout=30).read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as error:
        raise RuntimeError('authenticated SIP Settings form returned HTTP {}'.format(error.code))
    parser = Forms()
    parser.feed(body)
    matches = [form for form in parser.forms if any(name == 'allow_reload' for name, _ in form['controls'])]
    if len(matches) != 1:
        raise RuntimeError('expected exactly one SIP Settings form containing allow_reload')
    return url, matches[0]


DB_QUERY = r'''
import json, os, pymysql
db=pymysql.connect(host=os.environ['DB_HOST'],port=int(os.environ.get('DB_PORT','3306')),user=os.environ['DB_USER'],password=os.environ['DB_PASSWORD'],database=os.environ.get('DB_NAME','asterisk'),connect_timeout=5)
try:
    with db.cursor() as cursor:
        cursor.execute("SELECT `key`,`id`,`type`,`val` FROM kvstore_Sipsettings ORDER BY `key`,`id`")
        print(json.dumps(cursor.fetchall()))
finally:
    db.close()
'''


def kvstore_rows():
    result = subprocess.run(
        ['docker', 'compose', '-f', str(COMPOSE), 'exec', '-T', 'custom-watcher',
         'python', '-c', DB_QUERY],
        check=True, capture_output=True, text=True, timeout=30,
    )
    return dict(((str(key), str(row_id)), (row_type, value))
                for key, row_id, row_type, value in json.loads(result.stdout))


def changed_keys(before, after):
    keys = set(before) | set(after)
    return {key[0] for key in keys if before.get(key) != after.get(key)}


def controls_with_target(controls, target):
    output = []
    found = 0
    for name, value in controls:
        if name == 'allow_reload':
            output.append((name, target))
            found += 1
        else:
            output.append((name, value))
    if found != 1:
        raise RuntimeError('SIP Settings form did not contain exactly one allow_reload control')
    return output


def ensure_secret_controls_empty(controls):
    populated = [name for name, value in controls if SENSITIVE_NAME.search(name) and value]
    if populated:
        raise RuntimeError(
            'refusing SIP Settings submission because secret-bearing controls are populated: '
            + ', '.join(sorted(set(populated))))


def post(opener, page_url, action, controls):
    # An empty HTML form action submits back to the current document, including
    # its query string. Dropping `?display=sipsettings` reaches config.php but
    # does not dispatch the SIP Settings handler.
    target = urllib.parse.urljoin(page_url, action) if action else page_url
    parsed = urllib.parse.urlparse(target)
    expected = urllib.parse.urlparse(BASE_URL)
    if parsed.scheme != expected.scheme or parsed.netloc != expected.netloc or parsed.path != '/admin/config.php':
        raise RuntimeError('refusing SIP Settings form action outside the disposable lab')
    request = urllib.request.Request(
        target,
        urllib.parse.urlencode(controls, doseq=True).encode(),
        headers={
            'Referer': page_url,
            'Content-Type': 'application/x-www-form-urlencoded',
        },
    )
    try:
        opener.open(request, timeout=60).read()
    except urllib.error.HTTPError as error:
        raise RuntimeError('authenticated SIP Settings submission returned HTTP {}'.format(error.code))


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ('yes', 'no'):
        raise SystemExit('usage: sip-settings-form-fixture.py yes|no')
    target = sys.argv[1]
    opener = login()
    page_url, form = fetch_form(opener)
    original_controls = list(form['controls'])
    ensure_secret_controls_empty(original_controls)
    before = kvstore_rows()
    post(opener, page_url, form['action'], controls_with_target(original_controls, target))
    after = kvstore_rows()
    changed = changed_keys(before, after)
    unexpected = changed - ALLOWED_KEYS
    if unexpected:
        # Restore the exact browser controls held in memory before failing.
        post(opener, page_url, form['action'], original_controls)
        restored = kvstore_rows()
        if restored != before:
            raise RuntimeError('unexpected SIP Settings mutation could not be restored exactly')
        raise RuntimeError('refusing SIP Settings fixture: unrelated fields would change')
    values = [value for (key, _), (_, value) in after.items() if key == 'allow.reload']
    if values != [target]:
        raise RuntimeError('SIP Settings handler did not persist the requested allow_reload value')
    print('Staged disposable PJSIP Allow Transports Reload safely')


if __name__ == '__main__':
    try:
        main()
    except (KeyError, OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1)
