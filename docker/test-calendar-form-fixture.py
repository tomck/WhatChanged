#!/usr/bin/env python3
"""Offline ownership and privacy checks for the Calendar fixture."""
import importlib.util
import os
import re
import secrets
from pathlib import Path

os.environ['FREEPBX_CALENDAR_TOKEN'] = secrets.token_hex(5)
os.environ['FREEPBX_LAB_URL'] = 'http://127.0.0.1:8080'
path = Path(__file__).with_name('calendar-form-fixture.py')
spec = importlib.util.spec_from_file_location('calendar_form_fixture', path)
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)

assert fixture.TABLE == 'kvstore_FreePBX_modules_Calendar'
assert fixture.NAME.startswith('WhatChanged 4U Local Calendar ')

queries = []
original_query = fixture.FORM.lab_query
fixture.FORM.lab_query = lambda sql, params=(): queries.append((sql, params)) or []
try:
    fixture.calendar_count()
    fixture.matching_names(fixture.NAME)
    fixture.owned_rows()
    fixture.event_group_count('f3e4cafe-1234-5678-9012-abcdefabcdef')
finally:
    fixture.FORM.lab_query = original_query

assert all('select *' not in sql.lower() for sql, _ in queries)
assert 'count(*)' in queries[0][0].lower() and queries[0][1] == ('calendars',)
assert 'json_extract' in queries[1][0].lower() and queries[1][1] == (fixture.NAME,)
owned_sql = queries[2][0].lower()
assert 'json_extract' in owned_sql and "'$.name'" in owned_sql and "'$.description'" in owned_sql
assert "'$.type'" in owned_sql and "'$.timezone'" in owned_sql
assert 'event' not in owned_sql and 'password' not in owned_sql and 'credential' not in owned_sql
event_sql = queries[3][0].lower()
assert 'count(*)' in event_sql and 'calendar-raw' in event_sql and 'calendar-cache' in event_sql

source = path.read_text()
upper = source.upper()
assert 'INSERT INTO' not in upper and 'DELETE FROM' not in upper
assert not re.search(r'\bUPDATE\s+`[A-Z]', upper)
assert "'action': 'add'" in source and "'action': 'edit'" in source
assert "'action': 'delete'" in source
assert "'type': 'local'" in source
assert r'http://(?:127\.0\.0\.1|localhost):(?:8080|8081)' in source
assert 'calendar-raw' in source and 'calendar-cache' in source
assert 'print(calendar_id' not in source and 'print(timezone' not in source
assert 'CREATE EVENT' not in upper and 'calendar-event' not in upper

fixture.BASE = 'https://pbx3.example.invalid'
try:
    fixture.require_lab()
except RuntimeError as error:
    assert 'outside the disposable' in str(error)
else:
    raise AssertionError('a non-lab endpoint was accepted')

print('Local Calendar fixture ownership and privacy checks passed.')
