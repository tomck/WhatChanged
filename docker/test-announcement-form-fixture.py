#!/usr/bin/env python3
"""Offline privacy, ownership-query, and form-inventory assertions."""
import contextlib
import importlib.util
import io
import json
import re
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    'announcement_form_fixture', Path(__file__).with_name('announcement-form-fixture.py'))
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)


class Parser:
    types = {
        'action': 'hidden', 'extdisplay': 'hidden', 'announcement_id': 'hidden',
        'description': 'text', 'recording_id': 'select', 'allow_skip': 'radio',
        'return_ivr': 'radio', 'noanswer': 'radio', 'repeat_msg': 'select',
        'goto0': 'select', 'Extensions0': 'select',
    }
    fields = {
        'action': 'add', 'extdisplay': '', 'announcement_id': '', 'description': '',
        'recording_id': '', 'allow_skip': '', 'return_ivr': '', 'noanswer': '',
        'repeat_msg': '', 'goto0': 'Extensions', 'Extensions0': '',
    }
    options = {
        'recording_id': [('812', fixture.RECORDING.NAME, False)],
        'repeat_msg': [('', 'Disable', True), ('1', '1', False)],
        'goto0': [('Extensions', 'Extensions', True), ('Terminate Call', 'Terminate Call', False)],
        'Extensions0': [('from-did-direct,79074,1', fixture.EXTENSION_NAME, True)],
    }
    choices = {
        'allow_skip': ['1', ''], 'return_ivr': ['1', ''], 'noanswer': ['1', ''],
    }


original_open_form = fixture.open_form
original_recording_row = fixture.RECORDING.owned_row
fixture.open_form = lambda _opener, announcement_id=None: ('', '', Parser())
fixture.RECORDING.owned_row = lambda: ('812', fixture.RECORDING.NAME,
                                        fixture.RECORDING.DESCRIPTION,
                                        fixture.RECORDING.FILE_REFERENCE, '0', 1)
try:
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        fixture.inventory(object())
    inventory_text = output.getvalue()
    assert 'description' in inventory_text and 'allow_skip' in inventory_text
    assert 'recording_id' in inventory_text and 'Extensions0' in inventory_text
    for private in ('79074', 'from-did-direct', '812', 'Private recording label',
                    fixture.RECORDING.FILE_BASE, fixture.RECORDING.FILE_REFERENCE):
        assert private not in inventory_text
    assert 'option labels' in inventory_text
    assert fixture.assert_form(Parser()) == (
        'Extensions', 'Extensions0', fixture.DESTINATION, '812')

    captured = {}
    original_query = fixture.FORM.lab_query
    fixture.FORM.lab_query = lambda sql, params=(): captured.update(sql=sql, params=params) or []
    try:
        assert fixture.announcement_rows('812') == []
    finally:
        fixture.FORM.lab_query = original_query
    sql = captured['sql'].lower()
    assert 'cast(announcement_id as char)' in sql
    assert 'case when recording_id=' in sql
    assert 'case when post_dest=' in sql
    assert not re.search(r'select\s+[^;]*\brecording_id\s*,', sql)
    assert not re.search(r'select\s+[^;]*\bpost_dest\s*,', sql)
    assert 'from-did-direct' not in sql
    assert len(captured['params']) == 4
finally:
    fixture.open_form = original_open_form
    fixture.RECORDING.owned_row = original_recording_row

source = Path(fixture.__file__).read_text()
assert "'database deltree AMPUSER ' + EXTENSION" in source
assert "'database deltree DEVICE ' + EXTENSION" in source
assert "'database del CW ' + EXTENSION" in source
assert 'SELECT key' not in source and 'SELECT value' not in source

print('Announcement form fixture privacy and ownership-query checks passed.')
