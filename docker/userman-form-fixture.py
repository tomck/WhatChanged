#!/usr/bin/env python3
"""Submit allowlisted Userman form changes to the disposable local lab only."""
import http.cookiejar
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = Path(os.environ.get('FREEPBX_LAB_ENV_FILE', ROOT / '.env.lab'))
BASE_URL = os.environ.get('FREEPBX_LAB_URL', 'http://127.0.0.1:8080').rstrip('/')
USERNAME = 'whatchanged_alpha_fixture'
OWNER = 'WhatChanged disposable User Management fixture'
PASSWORD_SENTINEL = '******'
CORE_FIXTURES = {
    '7998': 'WhatChanged UCP Assignment Fixture A',
    '7999': 'WhatChanged UCP Assignment Fixture B',
}


class UserForm(HTMLParser):
    """Collect controls from editM without exposing their values."""

    def __init__(self):
        super().__init__()
        self.active = False
        self.seen_form = False
        self.action = None
        self.controls = []
        self.select_name = None
        self.select_multiple = False
        self.select_has_selected = False
        self.select_first_value = None
        self.select_options = {}
        self.option_selected = False
        self.textarea_name = None
        self.textarea_text = []
        self.labels = {}
        self.label_for = None
        self.label_text = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'form':
            self.active = attrs.get('id') == 'editM'
            if self.active:
                self.seen_form = True
                self.action = attrs.get('action')
            return
        if not self.active:
            return
        if tag == 'input' and attrs.get('name'):
            typ = attrs.get('type', 'text').lower()
            if typ not in ('radio', 'checkbox') or 'checked' in attrs:
                value = PASSWORD_SENTINEL if typ == 'password' else attrs.get('value', '')
                self.controls.append((attrs['name'], value))
        elif tag == 'select' and attrs.get('name'):
            self.select_name = attrs['name']
            self.select_multiple = 'multiple' in attrs
            self.select_has_selected = False
            self.select_first_value = None
            self.select_options.setdefault(self.select_name, [])
        elif tag == 'option' and self.select_name:
            self.option_selected = 'selected' in attrs
            value = attrs.get('value', '')
            self.select_options[self.select_name].append(value)
            if self.select_first_value is None:
                self.select_first_value = value
            if self.option_selected:
                self.select_has_selected = True
                self.controls.append((self.select_name, value))
        elif tag == 'textarea' and attrs.get('name'):
            self.textarea_name = attrs['name']
            self.textarea_text = []
        elif tag == 'label':
            self.label_for = attrs.get('for')
            self.label_text = []

    def handle_data(self, data):
        if self.active and self.textarea_name:
            self.textarea_text.append(data)
        if self.active and self.label_for:
            self.label_text.append(data.strip())

    def handle_endtag(self, tag):
        if tag == 'option':
            self.option_selected = False
        elif tag == 'select':
            if not self.select_multiple and not self.select_has_selected and self.select_first_value is not None:
                self.controls.append((self.select_name, self.select_first_value))
            self.select_name = None
            self.select_multiple = False
            self.select_has_selected = False
            self.select_first_value = None
        elif tag == 'textarea' and self.textarea_name:
            self.controls.append((self.textarea_name, ''.join(self.textarea_text)))
            self.textarea_name = None
            self.textarea_text = []
        elif tag == 'label' and self.label_for:
            label = ' '.join(part for part in self.label_text if part)
            if label:
                self.labels[self.label_for] = label
            self.label_for = None
            self.label_text = []
        elif tag == 'form':
            self.active = False


class CoreExtensionForm(HTMLParser):
    def __init__(self):
        super().__init__()
        self.active = False
        self.fields = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'form':
            self.active = attrs.get('id') == 'frm_extensions'
        elif self.active and tag == 'input' and attrs.get('name'):
            self.fields[attrs['name']] = attrs.get('value', '')

    def handle_endtag(self, tag):
        if tag == 'form':
            self.active = False


def load_env():
    if not ENV_FILE.is_file():
        raise RuntimeError('disposable lab credential file is unavailable')
    for line in ENV_FILE.read_text(encoding='utf-8').splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            key, value = line.split('=', 1)
            os.environ.setdefault(key, value.strip().strip('"\''))


def lab_url():
    if not re.fullmatch(r'http://(?:127\.0\.0\.1|localhost):[0-9]{1,5}', BASE_URL):
        raise RuntimeError('refusing non-local FreePBX URL')
    return BASE_URL


def validate_form_action(action):
    parsed = urllib.parse.urlparse(action)
    expected = urllib.parse.urlparse(lab_url())
    if parsed.scheme != expected.scheme or parsed.netloc != expected.netloc or parsed.path != '/admin/config.php':
        raise RuntimeError('refusing a User Management form action outside the disposable lab')
    return action


def opener_for_lab():
    base = lab_url()
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    opener.addheaders = [('Referer', base + '/admin/config.php?display=userman')]
    opener.open(base + '/admin/config.php', timeout=10).read()
    credentials = urllib.parse.urlencode({
        'username': os.environ['FREEPBX_LAB_ADMIN_USER'],
        'password': os.environ['FREEPBX_LAB_ADMIN_PASSWORD'],
    }).encode()
    login = opener.open(base + '/admin/config.php', credentials, timeout=30).read()
    if b'id="loginform"' in login:
        raise RuntimeError('authenticated login to disposable lab failed')
    return opener


def fetch(opener, url):
    request = urllib.request.Request(
        url, headers={'Referer': lab_url() + '/admin/config.php?display=userman'})
    try:
        with opener.open(request, timeout=30) as response:
            return response.status, response.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as error:
        raise RuntimeError('authenticated User Management form returned HTTP {}'.format(error.code))


def parse_form(body):
    parser = UserForm()
    parser.feed(body)
    if not parser.seen_form:
        raise RuntimeError('owned User Management edit form is unavailable')
    return parser


def user_form(opener, user_id):
    if not re.fullmatch(r'[0-9]+', user_id):
        raise RuntimeError('fixture User Management identifier is invalid')
    url = lab_url() + '/admin/config.php?display=userman&action=showuser&user=' + user_id
    _, body = fetch(opener, url)
    parser = parse_form(body)
    controls = list(parser.controls)
    hidden = dict((name, value) for name, value in controls if name in ('user', 'username', 'description'))
    if hidden.get('username') != USERNAME or hidden.get('description') != OWNER:
        raise RuntimeError('refusing to submit a User Management account not owned by this fixture')
    if hidden.get('user') not in (None, user_id):
        raise RuntimeError('User Management form does not match the owned fixture')
    if parser.action:
        action = validate_form_action(urllib.parse.urljoin(url, parser.action))
    else:
        action = validate_form_action(url)
    return action, controls, parser


def post_form(opener, url, controls):
    # Keep the form's repeated names and masks in memory only; never log the body.
    body = urllib.parse.urlencode(controls, doseq=True).encode()
    request = urllib.request.Request(
        url, body,
        headers={
            'Referer': lab_url() + '/admin/config.php?display=userman',
            'Content-Type': 'application/x-www-form-urlencoded',
        })
    try:
        with opener.open(request, timeout=60) as response:
            response.read()
    except urllib.error.HTTPError as error:
        raise RuntimeError('authenticated User Management submission returned HTTP {}'.format(error.code))


def core_extension_form(opener, extension):
    url = lab_url() + '/admin/config.php?display=extensions&extdisplay=' + extension
    request = urllib.request.Request(url, headers={'Referer': lab_url() + '/admin/config.php?display=extensions'})
    try:
        with opener.open(request, timeout=30) as response:
            body = response.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as error:
        raise RuntimeError('authenticated Core extension form returned HTTP {}'.format(error.code))
    parser = CoreExtensionForm()
    parser.feed(body)
    return parser.fields


def create_extensions(opener):
    users_url = lab_url() + '/admin/config.php?display=extensions'
    existing = {extension: core_extension_form(opener, extension) for extension in CORE_FIXTURES}
    if any(fields.get('name') for fields in existing.values()):
        raise RuntimeError('reserved synthetic extension is already occupied; refusing to modify it')
    for extension, name in CORE_FIXTURES.items():
        request = urllib.request.Request(
            lab_url() + '/admin/ajax.php?module=core&command=quickcreate',
            urllib.parse.urlencode({
                'tech': 'pjsip', 'extension': extension, 'name': name,
                'outboundcid': '', 'email': '', 'vm': 'no', 'vmpwd': '',
            }).encode(),
            headers={
                'Referer': users_url,
                'X-Requested-With': 'XMLHttpRequest',
                'Accept': 'application/json',
                'Content-Type': 'application/x-www-form-urlencoded',
            })
        try:
            with opener.open(request, timeout=60) as response:
                result = response.read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as error:
            raise RuntimeError('synthetic Core extension creation returned HTTP {}'.format(error.code))
        if '"status":true' not in result:
            raise RuntimeError('FreePBX did not create the synthetic extension fixture')
        if core_extension_form(opener, extension).get('name') != name:
            raise RuntimeError('synthetic Core extension ownership could not be verified')
    print('Prepared two owned synthetic Core extensions for the UCP form.')


def cleanup_extensions(opener):
    for extension, expected_name in CORE_FIXTURES.items():
        fields = core_extension_form(opener, extension)
        current_name = fields.get('name', '')
        if not current_name:
            continue
        if current_name != expected_name:
            raise RuntimeError('refusing to remove a Core extension not owned by this fixture')
        data = urllib.parse.urlencode([
            ('command', 'delete'), ('module', 'core'), ('type', 'extensions'),
            ('extensions[]', extension),
        ]).encode()
        request = urllib.request.Request(
            lab_url() + '/admin/ajax.php', data,
            headers={
                'Referer': lab_url() + '/admin/config.php?display=extensions',
                'X-Requested-With': 'XMLHttpRequest',
                'Accept': 'application/json',
                'Content-Type': 'application/x-www-form-urlencoded',
            })
        try:
            with opener.open(request, timeout=60) as response:
                result = response.read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as error:
            raise RuntimeError('synthetic Core extension cleanup returned HTTP {}'.format(error.code))
        if '"status":true' not in result:
            raise RuntimeError('FreePBX did not remove the owned synthetic extension')
    print('Removed only owned synthetic Core extension fixtures.')


def apply_change(opener, user_id, change):
    url, controls, parser = user_form(opener, user_id)
    allow = {
        'profile': {
            'email': 'alpha@example.invalid', 'timezone': 'America/Chicago',
            'fname': 'WhatChanged', 'lname': 'Fixture', 'displayname': 'WhatChanged Alpha Fixture',
        },
        'profile-update': {
            'email': 'alpha-updated@example.invalid', 'timezone': 'UTC',
            'fname': 'Synthetic', 'lname': 'User', 'displayname': 'Synthetic Alpha User',
        },
        'ucp-one': {'ucp_settings[]': ['7999']},
        'ucp-multiple': {'ucp_settings[]': ['7998', '7999']},
        'ucp-login-disabled': {'ucp_login': 'false'},
        'ucp-login-enabled': {'ucp_login': 'true'},
    }
    if change not in allow:
        raise RuntimeError('unsupported synthetic User Management change')
    required = allow[change]
    present = set(name for name, _ in controls) | set(parser.select_options)
    for name in required:
        if name not in present:
            raise RuntimeError('required User Management form control is unavailable')
    if change.startswith('ucp-') and change not in ('ucp-login-disabled', 'ucp-login-enabled'):
        select_options = set(parser.select_options.get('ucp_settings[]', []))
        if not set(required['ucp_settings[]']).issubset(select_options):
            raise RuntimeError('synthetic extension assignment options are unavailable')
    post_form(opener, url, replacement_controls(controls, required))
    print('Submitted the authenticated synthetic User Management change: {}.'.format(change))


def replacement_controls(controls, required):
    """Replace allowlisted values while preserving other form controls in memory."""
    if any('password' in name.lower() or 'secret' in name.lower() or 'token' in name.lower() for name in required):
        raise RuntimeError('protected User Management controls cannot be changed by this fixture')
    result = []
    seen = set()
    for name, value in controls:
        if name in required:
            if name not in seen:
                new_value = required[name]
                result.extend((name, item) for item in (new_value if isinstance(new_value, list) else [new_value]))
                seen.add(name)
            continue
        result.append((name, value))
    for name, new_value in required.items():
        if name not in seen:
            result.extend((name, item) for item in (new_value if isinstance(new_value, list) else [new_value]))
    return result


def inspect(opener, user_id):
    _, _, parser = user_form(opener, user_id)
    labels = ' '.join(parser.labels.values()).lower()
    fields = set(name for name, _ in parser.controls) | set(parser.select_options)
    print('owned_user_form=available')
    print('profile_fields=' + ','.join(sorted(fields.intersection({'email', 'timezone', 'fname', 'lname', 'displayname'}))))
    print('ucp_assignment_control=' + str('ucp_settings[]' in fields))
    print('ucp_login_control=' + str('ucp_login' in fields))
    print('generic_enabled_control=' + str(any(x in fields for x in ('enabled', 'active', 'status', 'disabled'))))
    print('extension_assignment_options=' + str(len(parser.select_options.get('ucp_settings[]', []))))


def verify_change(opener, user_id, expected):
    _, controls, _ = user_form(opener, user_id)
    values = {}
    for name, value in controls:
        values.setdefault(name, []).append(value)
    expectations = {
        'profile': {
            'email': ['alpha@example.invalid'], 'timezone': ['America/Chicago'],
            'fname': ['WhatChanged'], 'lname': ['Fixture'],
            'displayname': ['WhatChanged Alpha Fixture'],
        },
        'ucp-one': {'ucp_settings[]': ['7999']},
        'ucp-multiple': {'ucp_settings[]': ['7998', '7999']},
        'ucp-login-disabled': {'ucp_login': ['false']},
        'ucp-login-enabled': {'ucp_login': ['true']},
    }
    if expected not in expectations:
        raise RuntimeError('unsupported User Management readback check')
    for name, expected_values in expectations[expected].items():
        if values.get(name) != expected_values:
            raise RuntimeError('authenticated User Management readback did not match the synthetic change')
    print('Authenticated User Management readback matched the synthetic {} change.'.format(expected))


def main():
    load_env()
    opener = opener_for_lab()
    action = os.environ.get('FREEPBX_USERMAN_FORM_ACTION', 'inspect')
    user_id = os.environ.get('FREEPBX_LAB_USER_ID', '')
    if action.startswith('verify-'):
        verify_change(opener, user_id, action[len('verify-'):])
    elif action == 'create-extensions':
        create_extensions(opener)
    elif action == 'cleanup-extensions':
        cleanup_extensions(opener)
    elif action == 'inspect':
        inspect(opener, user_id)
    else:
        apply_change(opener, user_id, action)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('User Management fixture failed: {}'.format(error), file=__import__('sys').stderr)
        raise SystemExit(1)
