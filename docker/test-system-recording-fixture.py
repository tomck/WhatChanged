#!/usr/bin/env python3
"""Offline privacy and fixture tests for authenticated System Recordings coverage."""
import importlib.util
import io
import json
import wave
from pathlib import Path

MODULE_PATH = Path(__file__).with_name('system-recording-form-fixture.py')
SPEC = importlib.util.spec_from_file_location('system_recording_form_fixture', MODULE_PATH)
FIXTURE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(FIXTURE)


class Parser:
    fields = {'name': 'Private Recording Name', 'description': 'Private description',
              'language': 'secret-language-value', 'systemrecording': 'unowned-media-name'}
    types = {'name': 'text', 'description': 'text', 'language': 'select',
             'files[]': 'file', 'systemrecording': 'select'}
    options = {'language': [('secret-language-value', 'English', True)],
               'systemrecording': [('unowned-media-name', '/private/media/path.wav', False)],
               'ttsaiengine': [('private-driver', 'Private driver label', False)]}
    choices = {'combine': ['yes', 'no']}


summary = FIXTURE.inventory_summary(Parser())
inventory_text = json.dumps(summary, sort_keys=True)
for private in ('Private Recording Name', 'Private description', 'secret-language-value',
                'unowned-media-name', '/private/media/path.wav', 'private-driver'):
    assert private not in inventory_text
assert {'name', 'description', 'files[]'}.issubset(set(summary['fields']))
assert 'systemrecording' not in summary['fields']
assert summary['option_counts'] == {'ttsaiengine': 1}

audio_bytes = FIXTURE.silent_wav()
with wave.open(io.BytesIO(audio_bytes), 'rb') as audio:
    assert audio.getnchannels() == 1
    assert audio.getsampwidth() == 2
    assert audio.getframerate() == 8000
    assert audio.getnframes() == 800
    assert audio.readframes(800) == b'\x00\x00' * 800

report = {
    'changes': [{'source': 'database', 'name': 'recordings',
                 'columns': ['id', 'displayname', 'description', 'filename'],
                 'added': 1, 'removed': 0, 'updated': 0}],
    'apply_config_pending': True,
}
encoded = json.dumps(report, sort_keys=True)
for private in (FIXTURE.NAME, FIXTURE.UPDATED_NAME, FIXTURE.FILE_BASE,
                FIXTURE.FILE_REFERENCE, '.wav', '/sounds/', '123456'):
    assert private not in encoded

captured = {}
original_query = FIXTURE.FORM.lab_query
def capture_query(sql, params=()):
    captured['sql'] = sql
    captured['params'] = params
    return []
FIXTURE.FORM.lab_query = capture_query
try:
    assert FIXTURE.candidate_rows() == []
finally:
    FIXTURE.FORM.lab_query = original_query
assert 'fcode_pass' not in captured['sql'].lower()
assert 'cast(filename as char)' in captured['sql'].lower()
assert captured['params'][0] == 'en'

print('System Recordings fixture privacy and silent-WAV checks passed.')
