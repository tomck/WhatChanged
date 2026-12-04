#!/usr/bin/env python3
"""Create/edit/remove one synthetic voicemail extension through FreePBX HTTP."""
import http.cookiejar
import html
import os
import re
import secrets
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = Path(os.environ.get('FREEPBX_LAB_ENV_FILE', ROOT / '.env.lab'))
EXTENSION = '79021'
FIXTURE_NAME = 'WhatChanged Voicemail Fixture'
FIXTURE_DISPLAY_NAME = 'WhatChanged Voicemail Display Fixture'
FIXTURE_NAMES = (FIXTURE_NAME, FIXTURE_DISPLAY_NAME)
INITIAL_EMAIL = 'voicemail-before@example.invalid'
CHANGED_EMAIL = 'voicemail-after@example.invalid'
BASE_URL = os.environ.get('FREEPBX_LAB_URL', 'http://127.0.0.1:8080').rstrip('/')


class Form(HTMLParser):
    def __init__(self):
        super().__init__()
        self.fields = {}
        self.active = False
        self.select = None
        self.select_value = None
        self.select_selected = False
        self.option_label = []
        self.select_choices = {}
        self.control_ids = {}
        self.labels = {}
        self.label_for = None
        self.label_text = []
        self.input_choices = {}
        self.current_input = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'form' and attrs.get('id') == 'frm_extensions':
            self.active = True
        if not self.active:
            return
        if tag == 'input' and attrs.get('name'):
            input_type = attrs.get('type', '').lower()
            if attrs['name'].startswith('recording_'):
                if input_type in ('radio', 'checkbox'):
                    self.control_ids.setdefault(attrs['name'], attrs['name'])
                    self.input_choices.setdefault(attrs['name'], []).append((attrs.get('value', ''), attrs.get('id', attrs['name'])))
                else:
                    self.control_ids[attrs['name']] = attrs.get('id', attrs['name'])
            if input_type not in ('checkbox', 'radio') or 'checked' in attrs:
                self.fields[attrs['name']] = attrs.get('value', '')
        elif tag == 'textarea' and attrs.get('name'):
            self.fields[attrs['name']] = ''
        elif tag == 'select' and attrs.get('name'):
            self.select = attrs['name']
            self.control_ids[attrs['name']] = attrs.get('id', attrs['name'])
            self.select_choices.setdefault(self.select, [])
        elif tag == 'option' and self.select:
            self.select_value = attrs.get('value', '')
            self.select_selected = 'selected' in attrs
            self.option_label = []
        elif tag == 'label':
            self.label_for = attrs.get('for')
            self.label_text = []

    def handle_endtag(self, tag):
        if self.active and tag == 'option' and self.select:
            label = ' '.join(part for part in self.option_label if part)
            self.select_choices[self.select].append((self.select_value or '', label))
            if self.select_selected:
                self.fields[self.select] = self.select_value or ''
            else:
                self.fields.setdefault(self.select, self.select_value or '')
            self.select_value = None
            self.select_selected = False
            self.option_label = []
        elif self.active and tag == 'label' and self.label_for:
            label = ' '.join(part for part in self.label_text if part)
            if label:
                self.labels[self.label_for] = label
            self.label_for = None
            self.label_text = []
        elif tag == 'select':
            self.select = None
        elif tag == 'form':
            self.active = False

    def handle_data(self, data):
        if self.active and self.select and self.select_value is not None:
            value = data.strip()
            if value:
                self.option_label.append(value)
        if self.active and self.label_for:
            value = data.strip()
            if value:
                self.label_text.append(value)


def load_env():
    for line in ENV_FILE.read_text().splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            key, value = line.split('=', 1)
            os.environ.setdefault(key, value.strip().strip('"\''))


def opener_for_lab():
    if not re.fullmatch(r'http://(?:127\.0\.0\.1|localhost):[0-9]{1,5}', BASE_URL):
        raise RuntimeError('refusing non-local FreePBX URL')
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    opener.open(BASE_URL + '/admin/config.php', timeout=10).read()
    credentials = urllib.parse.urlencode({
        'username': os.environ['FREEPBX_LAB_ADMIN_USER'],
        'password': os.environ['FREEPBX_LAB_ADMIN_PASSWORD'],
    }).encode()
    login = opener.open(BASE_URL + '/admin/config.php', credentials, timeout=30).read()
    if b'id="loginform"' in login:
        raise RuntimeError('authenticated login to the disposable lab failed')
    return opener


def form_for(opener):
    url = BASE_URL + '/admin/config.php?display=extensions&extdisplay=' + EXTENSION
    try:
        body = opener.open(url, timeout=30).read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as error:
        if error.code == 500:
            return url, {}
        raise RuntimeError('FreePBX extension form returned HTTP {}'.format(error.code))
    parser = Form()
    parser.feed(body)
    return url, parser.fields


def submit_form(opener, url, fields):
    request = urllib.request.Request(
        url,
        urllib.parse.urlencode(fields).encode(),
        headers={'Referer': url},
    )
    try:
        body = opener.open(request, timeout=60).read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as error:
        # Never print or persist the response body; it may contain form values.
        raise RuntimeError('authenticated FreePBX form returned HTTP {}'.format(error.code))
    if 'There was an error' in body or "javascript:alert('" in body:
        raise RuntimeError('authenticated FreePBX form rejected the synthetic fixture')


def ensure_fixture_owner(fields):
    if not fields:
        return False
    if fields.get('name') not in FIXTURE_NAMES:
        raise RuntimeError('refusing to modify extension 79021 because it is not this fixture')
    return True


def control_payload(control):
    """Return one allowlisted synthetic change using the form's actual values."""
    changes = {
        'vm-disabled': {'vm': 'disabled'},
        'vm-enabled': {'vm': 'enabled', 'vmpwd': str(secrets.randbelow(90000000) + 10000000)},
        'pin': {'vmpwd': str(secrets.randbelow(90000000) + 10000000)},
        'display-name': {'name': FIXTURE_DISPLAY_NAME},
        'email-single': {'email': 'voicemail-single@example.invalid'},
        'email-multiple': {'email': 'voicemail-one@example.invalid,voicemail-two@example.invalid'},
        'pager': {'pager': '5550101'},
        'attach': {'attach': 'attach=yes'},
        'saycid': {'saycid': 'saycid=yes'},
        'envelope': {'envelope': 'envelope=yes'},
        'vmdelete': {'vmdelete': 'vmdelete=yes'},
        'advanced-review': {'options': 'review=yes'},
    }
    if control not in changes:
        raise RuntimeError('unsupported synthetic voicemail control')
    return changes[control]


def create(opener):
    url, fields = form_for(opener)
    if fields.get('name') not in (None, '', FIXTURE_NAME):
        raise RuntimeError('refusing to modify extension 79021 because it is not this fixture')
    if fields.get('name') != FIXTURE_NAME:
        pin = str(secrets.randbelow(90000000) + 10000000)
        quick_create = urllib.request.Request(
            BASE_URL + '/admin/ajax.php?module=core&command=quickcreate',
            urllib.parse.urlencode({
                'tech': 'pjsip', 'extension': EXTENSION, 'name': FIXTURE_NAME,
                'outboundcid': '', 'email': 'lab@example.invalid', 'vm': 'no', 'vmpwd': '',
            }).encode(),
            headers={
                'Referer': BASE_URL + '/admin/config.php?display=extensions',
                'X-Requested-With': 'XMLHttpRequest',
                'Accept': 'application/json',
            },
        )
        body = opener.open(quick_create, timeout=60).read().decode('utf-8', 'replace')
        if '"status":true' not in body:
            raise RuntimeError('FreePBX did not create the synthetic voicemail extension')
        url, fields = form_for(opener)
    if not ensure_fixture_owner(fields):
        raise RuntimeError('synthetic voicemail extension form is unavailable')
    if 'email' not in fields or 'vm' not in fields:
        raise RuntimeError('FreePBX extension form does not expose the mailbox controls')
    fields.update({'display': 'extensions', 'action': 'edit', 'extdisplay': EXTENSION, 'extension': EXTENSION})
    fields.update({
        'vm': 'enabled', 'vmpwd': str(secrets.randbelow(90000000) + 10000000),
        'email': INITIAL_EMAIL, 'pager': '', 'attach': 'attach=no', 'saycid': 'saycid=no',
        'envelope': 'envelope=no', 'vmdelete': 'vmdelete=no', 'options': '', 'vmcontext': 'default',
    })
    submit_form(opener, url, fields)
    print('Prepared the owned synthetic voicemail extension through authenticated FreePBX forms.')


def create_recording(opener):
    """Create the owned Core endpoint with voicemail disabled for recording tests."""
    url, fields = form_for(opener)
    if fields.get('name') not in (None, '', FIXTURE_NAME):
        raise RuntimeError('refusing to modify extension 79021 because it is not this fixture')
    created = fields.get('name') != FIXTURE_NAME
    if created:
        quick_create = urllib.request.Request(
            BASE_URL + '/admin/ajax.php?module=core&command=quickcreate',
            urllib.parse.urlencode({
                'tech': 'pjsip', 'extension': EXTENSION, 'name': FIXTURE_NAME,
                'outboundcid': '', 'email': '', 'vm': 'no', 'vmpwd': '',
            }).encode(),
            headers={
                'Referer': BASE_URL + '/admin/config.php?display=extensions',
                'X-Requested-With': 'XMLHttpRequest',
                'Accept': 'application/json',
            },
        )
        body = opener.open(quick_create, timeout=60).read().decode('utf-8', 'replace')
        if '"status":true' not in body:
            raise RuntimeError('FreePBX did not create the synthetic recording extension')
        _, fields = form_for(opener)
    if not ensure_fixture_owner(fields):
        raise RuntimeError('synthetic recording extension form is unavailable')
    if fields.get('vm') not in ('no', 'disabled', ''):
        raise RuntimeError('recording fixture unexpectedly has voicemail enabled')
    if created:
        # Let FreePBX materialize default Core/AstDB settings before the trusted
        # test baseline. Later recording changes then diff only controlled edits.
        fields.update({'display': 'extensions', 'action': 'edit', 'extdisplay': EXTENSION, 'extension': EXTENSION})
        submit_form(opener, url, fields)
        _, fields = form_for(opener)
        if fields.get('name') != FIXTURE_NAME or fields.get('vm') not in ('no', 'disabled', ''):
            raise RuntimeError('recording fixture setup form did not read back cleanly')
    print('Prepared the owned synthetic Core extension with voicemail disabled.')


def recording_label(form, name):
    control_id = form.control_ids.get(name, name)
    return form.labels.get(name, form.labels.get(control_id, name.replace('_', ' ').title()))


def recording_target(form, name, target):
    if not name.startswith('recording_'):
        raise RuntimeError('refusing a non-recording form control')
    options = form.select_choices.get(name, [])
    if not options:
        options = [(value, form.labels.get(control_id, '')) for value, control_id in form.input_choices.get(name, [])]
    synonyms = {
        'force': ('force',),
        'always': ('always', 'on', 'enable', 'enabled'),
        'yes': ('yes',),
        'never': ('never',),
        'no': ('no',),
        'dontcare': ("don't care", 'dont care', 'dontcare', 'inherit', 'default'),
        'enable': ('enable', 'enabled'),
        'disable': ('disable', 'disabled'),
        'override': ('override',),
    }
    if name == 'recording_priority' and target.startswith('priority-'):
        offered = [value for value, _ in options]
        current = form.fields.get(name, '')
        if '=' in current:
            current = current.rsplit('=', 1)[1]
        try:
            current_number = int(current)
            candidates = sorted(int(value) for value in offered if value.isdigit())
        except ValueError:
            raise RuntimeError('recording priority form value is not numeric')
        if target == 'priority-up':
            selected = next((value for value in candidates if value > current_number), None)
            if selected is None:
                selected = next((value for value in reversed(candidates) if value < current_number), None)
        elif target == 'priority-home':
            selected = 10 if 10 in candidates else (candidates[0] if candidates else None)
        else:
            raise RuntimeError('unsupported recording priority transition')
        if selected is None:
            raise RuntimeError('no offered recording priority is available')
        return str(selected)
    if target not in synonyms:
        raise RuntimeError('unsupported recording policy target')
    for value, label in options:
        normalized = label.strip().lower()
        normalized_value = value.strip().lower().rsplit('=', 1)[-1]
        if normalized in synonyms[target] or normalized_value in synonyms[target]:
            return value
    raise RuntimeError('requested recording policy is not offered by this FreePBX form')


def recording_policy_display_value(field, value):
    value = str(value or '')
    prefix = field + '='
    if value.startswith(prefix):
        value = value[len(prefix):]
    labels = {
        'force': 'Force', 'yes': 'Yes', 'dontcare': "Don't Care",
        'no': 'No', 'never': 'Never', 'disabled': 'Disabled',
        'enabled': 'Enabled', 'override': 'Override',
    }
    return labels.get(value.lower(), value)


def recording_presentation_label(field):
    return {
        'recording_in_external': 'Inbound external call recording',
        'recording_out_external': 'Outbound external call recording',
        'recording_in_internal': 'Inbound internal call recording',
        'recording_out_internal': 'Outbound internal call recording',
        'recording_ondemand': 'On-demand recording',
        'recording_priority': 'Recording priority policy',
    }.get(field, field)


def inspect_recording(opener):
    _, fields = form_for(opener)
    if not ensure_fixture_owner(fields):
        raise RuntimeError('synthetic recording extension is missing')
    parser = Form()
    # form_for returns parsed fields; fetch once more to collect label-only metadata.
    url = BASE_URL + '/admin/config.php?display=extensions&extdisplay=' + EXTENSION
    request = urllib.request.Request(url, headers={'Referer': BASE_URL + '/admin/config.php?display=extensions'})
    body = opener.open(request, timeout=30).read().decode('utf-8', 'replace')
    parser.feed(body)
    controls = sorted(name for name in parser.control_ids if name.startswith('recording_'))
    if not controls:
        print('No recording_* controls were exposed by the owned Core extension form.')
        return
    print('Installed Core call-recording controls:')
    for name in controls:
        print('{} — {}'.format(name, recording_label(parser, name)))


def change_recording(opener):
    url, fields = form_for(opener)
    if not ensure_fixture_owner(fields):
        raise RuntimeError('synthetic recording extension is missing')
    control = os.environ.get('FREEPBX_RECORDING_CONTROL', '')
    target = os.environ.get('FREEPBX_RECORDING_TARGET', '')
    request = urllib.request.Request(url, headers={'Referer': url})
    body = opener.open(request, timeout=30).read().decode('utf-8', 'replace')
    parser = Form()
    parser.feed(body)
    if control not in parser.control_ids:
        raise RuntimeError('requested recording control is not present on the owned form')
    desired = recording_target(parser, control, target)
    if fields.get(control) == desired:
        raise RuntimeError('recording control already has the requested policy')
    fields.update({'display': 'extensions', 'action': 'edit', 'extdisplay': EXTENSION, 'extension': EXTENSION})
    fields[control] = desired
    submit_form(opener, url, fields)
    _, after = form_for(opener)
    if after.get('name') not in FIXTURE_NAMES or after.get(control) != desired:
        raise RuntimeError('authenticated recording form readback did not match the submitted policy')
    print('Staged authenticated recording-policy change for {}.'.format(recording_label(parser, control)))


def verify_recording_presentation(opener):
    control = os.environ.get('FREEPBX_RECORDING_CONTROL', '')
    target = os.environ.get('FREEPBX_RECORDING_TARGET', '')
    _, fields = form_for(opener)
    if not ensure_fixture_owner(fields) or not control.startswith('recording_'):
        raise RuntimeError('recording presentation check requires the owned synthetic extension')
    url = BASE_URL + '/admin/config.php?display=extensions&extdisplay=' + EXTENSION
    form_request = urllib.request.Request(url, headers={'Referer': BASE_URL + '/admin/config.php?display=extensions'})
    form_body = opener.open(form_request, timeout=30).read().decode('utf-8', 'replace')
    parser = Form()
    parser.feed(form_body)
    expected_value = recording_policy_display_value(control, fields.get(control, ''))
    label = recording_presentation_label(control)
    page_url = BASE_URL + '/admin/config.php?display=pendingchanges'
    page_request = urllib.request.Request(page_url, headers={'Referer': page_url})
    try:
        page = opener.open(page_request, timeout=30).read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as error:
        raise RuntimeError('WhatChanged recording evidence page returned HTTP {}'.format(error.code))
    marker = '<h3>Call-recording policies</h3>'
    if marker not in page:
        headings = re.findall(r'<h[1-3][^>]*>(.*?)</h[1-3]>', page, re.I | re.S)
        safe_headings = [html.unescape(re.sub(r'<[^>]+>', ' ', heading)).strip() for heading in headings]
        safe_headings = [heading for heading in safe_headings if heading and len(heading) < 100]
        raise RuntimeError('WhatChanged did not present a call-recording policy section; page headings: {}'.format(', '.join(safe_headings[:12]) or '(none)'))
    section = page.split(marker, 1)[1].split('</section>', 1)[0]
    readable = html.unescape(re.sub(r'<[^>]+>', ' ', section))
    if label not in readable or expected_value not in readable:
        raise RuntimeError('WhatChanged recording policy readable evidence incomplete; label_present={} value_present={}'.format(label in readable, expected_value in readable))
    if '/AMPUSER/' in page or 'Raw evidence' in section:
        raise RuntimeError('WhatChanged exposed raw or unrelated AMPUSER evidence in the recording policy view')
    print('WhatChanged displayed the recording policy label/value without raw AMPUSER paths.')


def change_email(opener):
    url, fields = form_for(opener)
    if not ensure_fixture_owner(fields):
        raise RuntimeError('synthetic voicemail extension is missing')
    if 'email' not in fields or 'vm' not in fields:
        raise RuntimeError('FreePBX extension form does not expose the mailbox controls')
    fields.update({'display': 'extensions', 'action': 'edit', 'extdisplay': EXTENSION, 'extension': EXTENSION})
    fields.update({
        'email': CHANGED_EMAIL,
        'vmpwd': str(secrets.randbelow(90000000) + 10000000),
        'pager': '', 'attach': 'attach=no', 'saycid': 'saycid=no',
        'envelope': 'envelope=no', 'vmdelete': 'vmdelete=no', 'options': '', 'vmcontext': 'default',
    })
    submit_form(opener, url, fields)
    print('Staged the synthetic voicemail destination-email form change.')


def change_control(opener):
    url, fields = form_for(opener)
    if not ensure_fixture_owner(fields):
        raise RuntimeError('synthetic voicemail extension is missing')
    control = os.environ.get('FREEPBX_VOICEMAIL_CONTROL', '')
    changes = control_payload(control)
    if control == 'display-name' and 'name' not in fields:
        raise RuntimeError('Core extension display-name control is unavailable')
    if control.startswith('email-') and 'email' not in fields:
        raise RuntimeError('destination-email control is unavailable')
    if control == 'pager' and 'pager' not in fields:
        raise RuntimeError('pager control is unavailable')
    if control == 'attach' and 'attach' not in fields:
        raise RuntimeError('attach control is unavailable')
    if control == 'saycid' and 'saycid' not in fields:
        raise RuntimeError('caller-ID announcement control is unavailable')
    if control == 'envelope' and 'envelope' not in fields:
        raise RuntimeError('envelope control is unavailable')
    if control == 'vmdelete' and 'vmdelete' not in fields:
        raise RuntimeError('delete-after-email control is unavailable')
    if control == 'advanced-review' and 'options' not in fields:
        raise RuntimeError('advanced mailbox options control is unavailable')
    if control in ('vm-enabled', 'vm-disabled', 'pin') and not all(name in fields for name in ('vm', 'vmpwd')):
        raise RuntimeError('voicemail enabled or PIN controls are unavailable')
    fields.update({'display': 'extensions', 'action': 'edit', 'extdisplay': EXTENSION, 'extension': EXTENSION})
    fields.update(changes)
    submit_form(opener, url, fields)
    print('Staged the synthetic voicemail control change: {}.'.format(control))


def cleanup(opener):
    _, fields = form_for(opener)
    if not fields or fields.get('name') in (None, ''):
        print('Owned synthetic voicemail extension is already absent.')
        return
    ensure_fixture_owner(fields)
    data = urllib.parse.urlencode([
        ('command', 'delete'), ('module', 'core'), ('type', 'extensions'),
        ('extensions[]', EXTENSION),
    ]).encode()
    delete_request = urllib.request.Request(
        BASE_URL + '/admin/ajax.php',
        data,
        headers={
            'Referer': BASE_URL + '/admin/config.php?display=extensions',
            'X-Requested-With': 'XMLHttpRequest',
            'Accept': 'application/json',
        },
    )
    try:
        body = opener.open(delete_request, timeout=60).read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as error:
        raise RuntimeError('FreePBX fixture cleanup returned HTTP {}'.format(error.code))
    if '"status":true' not in body:
        raise RuntimeError('FreePBX did not remove the owned synthetic voicemail extension')
    print('Removed only the owned synthetic voicemail extension.')


def main():
    load_env()
    action = os.environ.get('FREEPBX_VOICEMAIL_ACTION', 'create')
    opener = opener_for_lab()
    if action == 'create':
        create(opener)
    elif action == 'create-recording':
        create_recording(opener)
    elif action == 'inspect-recording':
        inspect_recording(opener)
    elif action == 'change-recording':
        change_recording(opener)
    elif action == 'verify-recording-presentation':
        verify_recording_presentation(opener)
    elif action == 'change-email':
        change_email(opener)
    elif action == 'change-control':
        change_control(opener)
    elif action == 'cleanup':
        cleanup(opener)
    else:
        raise RuntimeError('unsupported voicemail fixture action')


if __name__ == '__main__':
    try:
        main()
    except (OSError, KeyError, RuntimeError, urllib.error.URLError) as error:
        print('voicemail fixture: {}'.format(error), file=__import__('sys').stderr)
        raise SystemExit(2)
