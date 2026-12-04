#!/usr/bin/env python3
"""Authenticated, ownership-guarded System Recordings fixture for the Docker lab."""
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import traceback
import urllib.parse
import urllib.request
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = os.environ.get('FREEPBX_LAB_URL', 'http://127.0.0.1:8080').rstrip('/')
NAME = 'WhatChanged 4I Synthetic Recording'
UPDATED_NAME = NAME + ' Updated'
DESCRIPTION = 'Synthetic silent recording fixture'
UPDATED_DESCRIPTION = 'Updated synthetic silent recording fixture'
FILE_BASE = 'whatchanged-4i-silent'
FILE_REFERENCE = 'custom/' + FILE_BASE
LANGUAGE_RE = re.compile(r'^[A-Za-z0-9_-]{1,16}$')

spec = importlib.util.spec_from_file_location('system_recording_form_base', ROOT / 'docker' / 'inbound-route-fixture.py')
FORM = importlib.util.module_from_spec(spec)
spec.loader.exec_module(FORM)


def require_lab():
    if BASE not in ('http://127.0.0.1:8080', 'http://127.0.0.1:8081',
                    'http://localhost:8080', 'http://localhost:8081'):
        raise RuntimeError('Refusing to run outside the fixed disposable FreePBX Docker lab.')


def query(sql, params=()):
    return FORM.lab_query(sql, params)


def candidate_rows():
    return query(
        'SELECT id,CAST(displayname AS CHAR),CAST(description AS CHAR),CAST(filename AS CHAR),CAST(fcode AS CHAR), '
        'CASE WHEN fcode_lang=%s THEN 1 ELSE 0 END '
        'FROM recordings WHERE displayname IN (%s,%s)',
        ('en', NAME, UPDATED_NAME),
    )


def owned_row():
    rows = candidate_rows()
    if len(rows) != 1:
        raise RuntimeError('The synthetic System Recording is missing or ambiguous.')
    row = rows[0]
    if row[1] not in (NAME, UPDATED_NAME) or row[2] not in (DESCRIPTION, UPDATED_DESCRIPTION):
        raise RuntimeError('The candidate System Recording is not owned by this fixture.')
    if row[3] != FILE_REFERENCE:
        raise RuntimeError('The candidate System Recording media association is not uniquely owned by this fixture.')
    if int(row[4] or 0) != 0 or int(row[5] or 0) != 1:
        raise RuntimeError('The candidate System Recording metadata does not match this fixture.')
    return row


def ensure_absent(language):
    if candidate_rows():
        raise RuntimeError('A System Recording fixture candidate exists; run guarded cleanup first.')
    if file_state(language):
        raise RuntimeError('The synthetic System Recording file candidate already exists; refusing to overwrite it.')


def file_state(language):
    if not LANGUAGE_RE.fullmatch(language):
        raise RuntimeError('The authenticated form offered an invalid language key.')
    php = r'''require '/etc/freepbx.conf';
$language = getenv('WC_LANGUAGE');
if (!preg_match('/^[A-Za-z0-9_-]{1,16}$/', $language)) { exit(3); }
$base = FreePBX::Recordings()->getPath();
$target = $base . '/' . $language . '/custom/whatchanged-4i-silent.wav';
if (is_link($target)) { exit(4); }
echo is_file($target) ? '1' : '0';'''
    result = subprocess.run(
        ['docker', 'compose', '-f', str(ROOT / 'docker' / 'docker-compose.yml'), 'exec', '-T',
         '-e', 'WC_LANGUAGE=' + language, 'pbx', 'php', '-r', php],
        check=True, capture_output=True, text=True, timeout=30,
    )
    value = result.stdout.strip()
    if value not in ('0', '1'):
        raise RuntimeError('Could not verify the synthetic media path in the disposable lab.')
    return value == '1'


def login():
    return FORM.login()


def form_url(recording_id=None):
    if recording_id is None:
        return '/admin/config.php?display=recordings&action=add'
    return '/admin/config.php?display=recordings&action=edit&id=' + urllib.parse.quote(str(recording_id), safe='')


def authenticated_form(opener, path):
    return FORM.open_form(opener, path)


def ajax_post(opener, command, fields):
    url = BASE + '/admin/ajax.php?module=recordings&command=' + urllib.parse.quote(command, safe='')
    body = urllib.parse.urlencode(fields, doseq=True).encode()
    request = urllib.request.Request(url, data=body, headers={
        'Referer': BASE + '/admin/config.php?display=recordings',
        'Content-Type': 'application/x-www-form-urlencoded',
    })
    try:
        page = opener.open(request, timeout=60).read().decode('utf-8', 'replace')
    except Exception as error:
        raise RuntimeError('Authenticated System Recordings handler request failed.') from error
    if 'id="loginform"' in page:
        raise RuntimeError('FreePBX session expired during the authenticated recording form request.')
    try:
        response = json.loads(page)
    except ValueError as error:
        raise RuntimeError('Authenticated System Recordings handler returned an unexpected response.') from error
    if not isinstance(response, dict) or response.get('status') is not True:
        raise RuntimeError('Authenticated System Recordings handler did not confirm the requested operation.')
    return response


def silent_wav():
    data = io.BytesIO()
    with wave.open(data, 'wb') as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(8000)
        audio.writeframes(b'\x00\x00' * 800)
    return data.getvalue()


def multipart_upload(opener, language):
    boundary = '----WhatChanged4IFormBoundary'
    payload = silent_wav()
    parts = [
        ('--' + boundary + '\r\n').encode(),
        b'Content-Disposition: form-data; name="files[]"; filename="whatchanged-4i-silent.wav"\r\n',
        b'Content-Type: audio/wav\r\n\r\n', payload, b'\r\n',
        ('--' + boundary + '--\r\n').encode(),
    ]
    body = b''.join(parts)
    url = BASE + '/admin/ajax.php?module=recordings&command=upload'
    request = urllib.request.Request(url, data=body, headers={
        'Referer': BASE + '/admin/config.php?display=recordings&action=add',
        'Content-Type': 'multipart/form-data; boundary=' + boundary,
    })
    try:
        page = opener.open(request, timeout=60).read().decode('utf-8', 'replace')
        response = json.loads(page)
    except Exception as error:
        raise RuntimeError('Authenticated synthetic audio upload failed.') from error
    if not isinstance(response, dict) or response.get('status') is not True:
        raise RuntimeError('System Recordings form did not accept the synthetic silent WAV.')
    local_name = response.get('localfilename')
    offered_name = response.get('filename')
    if (not isinstance(local_name, str) or not re.fullmatch(r'whatchanged-4i-silent-[0-9]+\.wav', local_name)
            or offered_name != FILE_BASE):
        raise RuntimeError('System Recordings upload returned an unexpected synthetic file token.')
    if not LANGUAGE_RE.fullmatch(language):
        raise RuntimeError('The authenticated form offered an invalid language key.')
    return local_name


def create_recording(opener, update=False):
    local_name = None
    final_created = False
    if update:
        row = owned_row()
        recording_id = str(row[0])
        path, _body, parser = authenticated_form(opener, form_url(recording_id))
        if parser.fields.get('name') not in (NAME, UPDATED_NAME):
            raise RuntimeError('The authenticated edit form did not read back the owned recording name.')
        if parser.fields.get('description') not in (DESCRIPTION, UPDATED_DESCRIPTION):
            raise RuntimeError('The authenticated edit form did not read back the owned description.')
        language = parser.fields.get('language', '')
        expected_name = UPDATED_NAME
        expected_description = UPDATED_DESCRIPTION
        new_id = recording_id
        playback = [row[3]]
        remove = []
    else:
        if candidate_rows():
            raise RuntimeError('A System Recording fixture candidate exists; run guarded cleanup first.')
        path, _body, parser = authenticated_form(opener, form_url())
        required = ('name', 'description', 'language', 'files[]')
        if any(field not in parser.fields and field not in parser.types for field in required):
            raise RuntimeError('The authenticated Add System Recording form is missing expected fields.')
        if parser.types.get('files[]') != 'file':
            raise RuntimeError('The official Add System Recording form does not expose its file upload control.')
        if parser.options.get('language') and not any(option[0] == parser.fields.get('language') for option in parser.options['language']):
            raise RuntimeError('The authenticated form did not offer its selected language.')
        language = parser.fields.get('language', '')
        ensure_absent(language)
        try:
            local_name = multipart_upload(opener, language)
            converted = ajax_post(opener, 'convert', {
                'module': 'recordings', 'command': 'convert', 'file': local_name,
                'name': FILE_REFERENCE, 'codec': '', 'lang': language, 'temporary': '1',
            })
        except Exception:
            if local_name is not None:
                try:
                    ajax_post(opener, 'deleterecording', {
                        'module': 'recordings', 'command': 'deleterecording',
                        'filenames': json.dumps({'temp': local_name}),
                    })
                except Exception:
                    pass
            raise
        if converted.get('name') != FILE_REFERENCE:
            raise RuntimeError('The System Recordings handler did not finalize the synthetic media file.')
        final_created = True
        expected_name = NAME
        expected_description = DESCRIPTION
        new_id = ''
        playback = [FILE_REFERENCE]
        remove = [local_name]

    if not LANGUAGE_RE.fullmatch(language):
        raise RuntimeError('The authenticated System Recordings form has no safe language selection.')
    try:
        response = ajax_post(opener, 'save', {
            'module': 'recordings', 'command': 'save', 'id': new_id,
            'playback[]': playback, 'name': expected_name, 'description': expected_description,
            'fcode': '0', 'fcode_pass': '', 'language': language,
            'remove[]': remove,
        })
    except Exception:
        if not update and final_created and not candidate_rows():
            delete_owned_file(language)
        raise
    if response.get('status') is not True:
        raise RuntimeError('System Recordings did not confirm saving the owned fixture.')
    row = owned_row()
    if row[1] != expected_name or row[2] != expected_description or row[3] != FILE_REFERENCE:
        raise RuntimeError('Authenticated System Recordings form readback did not match the submitted metadata.')
    if not file_state(language):
        raise RuntimeError('The synthetic silent WAV was not present at the form-derived recordings path.')
    print('Saved the owned System Recording through its authenticated form handler; metadata readback and synthetic media presence verified.')


def delete_recording(opener):
    row = owned_row()
    recording_id = str(row[0])
    path, _body, parser = authenticated_form(opener, form_url(recording_id))
    if parser.fields.get('name') != row[1] or parser.fields.get('description') != row[2]:
        raise RuntimeError('The authenticated edit form no longer matches the owned System Recording.')
    language = parser.fields.get('language', '')
    if not LANGUAGE_RE.fullmatch(language):
        raise RuntimeError('The authenticated edit form has no safe media language selection.')
    shared = query('SELECT COUNT(*) FROM recordings WHERE filename LIKE %s', ('%' + FILE_BASE + '%',))
    if len(shared) != 1 or int(shared[0][0]) != 1:
        raise RuntimeError('The owned audio association is shared or ambiguous; refusing file cleanup.')
    url = BASE + '/admin/config.php?display=recordings&action=delete&id=' + urllib.parse.quote(recording_id, safe='')
    request = urllib.request.Request(url, headers={'Referer': BASE + '/admin/config.php?display=recordings'})
    try:
        page = opener.open(request, timeout=60).read().decode('utf-8', 'replace')
    except Exception as error:
        raise RuntimeError('Authenticated System Recordings delete handler failed.') from error
    if 'id="loginform"' in page or candidate_rows():
        raise RuntimeError('The authenticated delete handler did not remove the owned System Recording.')
    delete_owned_file(language)
    if file_state(language):
        raise RuntimeError('The owned synthetic silent WAV remains after guarded cleanup.')
    print('Removed the owned System Recording through its authenticated handler and removed only its unreferenced synthetic WAV.')


def verify_page(mode):
    expected = {
        'create': (NAME, DESCRIPTION),
        'update': (UPDATED_NAME, UPDATED_DESCRIPTION),
        'remove': (UPDATED_NAME, UPDATED_DESCRIPTION),
    }
    if mode not in expected:
        raise RuntimeError('Unknown System Recordings page verification stage.')
    opener = login()
    url = BASE + '/admin/config.php?display=pendingchanges'
    request = urllib.request.Request(url, headers={'Referer': url})
    try:
        body = opener.open(request, timeout=60).read().decode('utf-8', 'replace')
    except Exception as error:
        raise RuntimeError('The authenticated WhatChanged page could not be read.') from error
    if 'id="loginform"' in body:
        raise RuntimeError('FreePBX session expired before WhatChanged page verification.')
    visible = re.sub(r'<[^>]+>', ' ', body)
    visible = ' '.join(__import__('html').unescape(visible).split())
    name, description = expected[mode]
    if name not in visible or description not in visible:
        raise RuntimeError('Readable System Recording identity and metadata are not present in WhatChanged.')
    for private in (FILE_BASE, FILE_REFERENCE, '.wav', '/sounds/', '987654'):
        if private in visible:
            raise RuntimeError('WhatChanged exposed a protected System Recording file value.')
    if mode in ('create', 'remove') and (
        'Associated audio' not in visible or 'protected value changed' not in visible
    ):
        raise RuntimeError('WhatChanged did not describe the recording media association safely.')
    print('WhatChanged shows readable System Recording metadata and protects media filenames before Apply Config.')


def delete_owned_file(language):
    references = query('SELECT COUNT(*) FROM recordings WHERE filename LIKE %s', ('%' + FILE_BASE + '%',))
    if len(references) != 1 or int(references[0][0]) != 0:
        raise RuntimeError('The synthetic audio file remains referenced; refusing to unlink it.')
    php = r'''require '/etc/freepbx.conf';
$language = getenv('WC_LANGUAGE');
if (!preg_match('/^[A-Za-z0-9_-]{1,16}$/', $language)) { exit(3); }
$base = realpath(FreePBX::Recordings()->getPath());
$target = FreePBX::Recordings()->getPath() . '/' . $language . '/custom/whatchanged-4i-silent.wav';
if (is_link($target)) { exit(4); }
if (!file_exists($target)) { echo 'absent'; exit(0); }
$real = realpath($target);
if (!$base || !$real || strpos($real, $base . DIRECTORY_SEPARATOR) !== 0 || basename($real) !== 'whatchanged-4i-silent.wav') { exit(5); }
if (!is_file($real) || !unlink($real)) { exit(6); }
echo 'removed';'''
    result = subprocess.run(
        ['docker', 'compose', '-f', str(ROOT / 'docker' / 'docker-compose.yml'), 'exec', '-T',
         '-e', 'WC_LANGUAGE=' + language, 'pbx', 'php', '-r', php],
        check=True, capture_output=True, text=True, timeout=30,
    )
    if result.stdout.strip() not in ('removed', 'absent'):
        raise RuntimeError('Could not safely remove the owned synthetic media file.')


def inventory():
    opener = login()
    _url, _body, parser = authenticated_form(opener, form_url())
    summary = inventory_summary(parser)
    if 'files[]' not in parser.types or parser.types.get('files[]') != 'file':
        raise RuntimeError('Authenticated System Recordings form inventory did not find expected upload fields.')
    print('Add form field names=' + ','.join(summary['fields']))
    print('Non-media select option counts=' + json.dumps(summary['option_counts'], sort_keys=True))
    print('The form requires at least one media file; no existing recording choice was selected or inspected.')


def inventory_summary(parser):
    names = sorted(set(parser.types) | set(parser.fields) | set(parser.options) | set(parser.choices))
    safe_names = [name for name in names if name not in ('id', 'playback', 'systemrecording')]
    option_counts = {name: len(options) for name, options in sorted(parser.options.items())
                     if name not in ('language', 'systemrecording')}
    return {'fields': safe_names, 'option_counts': option_counts}


def assert_owned_state():
    rows = candidate_rows()
    if rows:
        owned_row()
        print('owned_recording=true synthetic_file=' + str(file_state('en')).lower())
    else:
        print('owned_recording=false')


def main():
    require_lab()
    valid_actions = ('inspect', 'create', 'update', 'delete', 'state',
                     'verify-create', 'verify-update', 'verify-remove')
    if len(sys.argv) != 2 or sys.argv[1] not in valid_actions:
        raise RuntimeError('Usage: system-recording-form-fixture.py inspect|create|update|delete|state|verify-create|verify-update|verify-remove')
    action = sys.argv[1]
    if action == 'inspect':
        inventory()
        return
    if action.startswith('verify-'):
        verify_page(action[len('verify-'):])
        return
    opener = login()
    if action in ('create', 'update'):
        create_recording(opener, update=action == 'update')
    elif action == 'delete':
        delete_recording(opener)
    else:
        rows = candidate_rows()
        if rows:
            row = owned_row()
            _path, _body, parser = authenticated_form(opener, form_url(row[0]))
            language = parser.fields.get('language', '')
            print('owned_recording=true synthetic_file=' + str(file_state(language)).lower())
        else:
            print('owned_recording=false')


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        # Keep diagnostics bounded and prevent accidental form or media values
        # from reaching the terminal.
        message = str(error)
        if FILE_BASE in message or NAME in message or UPDATED_NAME in message:
            frame = traceback.extract_tb(error.__traceback__)[-2]
            message = 'System Recording fixture operation failed in ' + Path(frame.filename).name + ':' + str(frame.lineno) + ' (' + frame.name + ').'
        print(message, file=sys.stderr)
        sys.exit(1)
