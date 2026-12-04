#!/usr/bin/env python3
"""Offline privacy and ownership-query assertions for Callback form fixture."""
import importlib.util
import json
import re
from pathlib import Path

path = Path(__file__).with_name('callback-form-fixture.py')
spec = importlib.util.spec_from_file_location('callback_form_fixture', path)
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)

class Parser:
    fields = {'action': 'add', 'itemid': '', 'description': '', 'callbacknum': '', 'sleep': '0',
              'callerid': '', 'timeout': '0', 'deptname': '', 'goto0': 'Extensions',
              'Extensions0': fixture.CALLBACK_DESTINATION}
    types = {name: 'text' for name in fields}
    options = {
        'goto0': [('Extensions', 'Extensions', True), ('Callback', 'Callbacks', False)],
        'Extensions0': [(fixture.CALLBACK_DESTINATION, '79073 ' + fixture.EXTENSION_NAME, True),
                        ('from-did-direct,100,1', '100 Office', False)],
    }
    choices = {}

captured = {}
original_open = fixture.open_form
try:
    fixture.open_form = lambda _opener, editing=False, itemid=None: ('', '', Parser())
    fixture.inventory(object())
finally:
    fixture.open_form = original_open

summary = {
    'fields': sorted(set(Parser.types) | set(Parser.fields) | set(Parser.options) | set(Parser.choices)),
    'counts': {name: len(Parser.options.get(name, Parser.choices.get(name, [])))
               for name in sorted(set(Parser.options) | set(Parser.choices))},
}
encoded = json.dumps(summary, sort_keys=True)
for private in (fixture.EXTENSION, fixture.EXTENSION_NAME, fixture.CALLBACK_NAME,
                fixture.CALLBACK_DESTINATION, 'from-did-direct,100,1'):
    assert private.casefold() not in encoded.casefold()
assert {'description', 'callbacknum', 'sleep', 'callerid', 'timeout', 'goto0', 'Extensions0'}.issubset(summary['fields'])
assert summary['counts'] == {'Extensions0': 2, 'goto0': 2}
assert fixture.extension_destination(Parser()) == ('Extensions', 'Extensions0', fixture.CALLBACK_DESTINATION)

original_query = fixture.FORM.lab_query
fixture.FORM.lab_query = lambda sql, params=(): captured.update(sql=sql, params=params) or []
try:
    assert fixture.callback_rows() == []
finally:
    fixture.FORM.lab_query = original_query
sql = captured['sql'].lower()
assert 'cast(callback_id as char)' in sql
assert re.search(r'callbacknum\s+is null|callbacknum\s*=', sql)
assert 'select callbacknum' not in sql and ',callbacknum,' not in sql
assert 'select destination' not in sql and ',destination,' not in sql
assert 'select callerid' not in sql and ',callerid,' not in sql

print('Callback fixture privacy and ownership-query checks passed.')
