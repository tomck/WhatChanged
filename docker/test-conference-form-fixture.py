#!/usr/bin/env python3
"""Offline privacy assertions for the authenticated Conference fixture."""
import importlib.util
import json
from pathlib import Path

path = Path(__file__).with_name('conference-form-fixture.py')
spec = importlib.util.spec_from_file_location('conference_form_fixture', path)
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)

class Parser:
    fields = {'account': '', 'name': '', 'userpin': '', 'adminpin': '', 'options': '',
              'joinmsg_id': '', 'music': '', 'users': '0', 'language': '', 'timeout': '21600'}
    types = {name: 'text' for name in fields}
    options = {'joinmsg_id': [('', 'None', True)], 'music': [('', 'No music', True), ('inherit', 'Inherit', False)]}
    choices = {'opt_MH': ['yes', 'no'], 'opt_I': ['yes', 'no']}

class Capture:
    pass

original_open = fixture.open_form
try:
    fixture.open_form = lambda _opener, editing=False: ('', '', Parser())
    fixture.inventory(object())
finally:
    fixture.open_form = original_open

summary = {
    'fields': sorted(set(Parser.types) | set(Parser.fields) | set(Parser.options) | set(Parser.choices)),
    'option_counts': {name: len(Parser.options.get(name, Parser.choices.get(name, [])) )
                      for name in sorted(set(Parser.options) | set(Parser.choices))},
}
encoded = json.dumps(summary, sort_keys=True)
for private in (fixture.ROOM, fixture.NAME, '3141', '271828', 'private@example.invalid', 'unowned-media'):
    assert private not in encoded
assert {'account', 'name', 'userpin', 'adminpin', 'users', 'timeout'}.issubset(summary['fields'])

captured = {}
original_query = fixture.FORM.lab_query
fixture.FORM.lab_query = lambda sql, params=(): captured.update(sql=sql, params=params) or []
try:
    assert fixture.rows() == []
finally:
    fixture.FORM.lab_query = original_query
assert 'userpin' not in captured['sql'].lower()
assert 'adminpin' not in captured['sql'].lower()
assert 'cast(exten as char)' in captured['sql'].lower()

print('Conference fixture privacy and ownership-query checks passed.')
