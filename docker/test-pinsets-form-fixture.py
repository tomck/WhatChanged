#!/usr/bin/env python3
"""Offline ownership and secret-handling checks for the PIN Sets fixture."""
import importlib.util
import inspect
import re
from pathlib import Path

path = Path(__file__).with_name('pinsets-form-fixture.py')
spec = importlib.util.spec_from_file_location('pinsets_form_fixture', path)
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)

first = fixture.pin_collection(3)
second = fixture.pin_collection(2)
assert len(first.splitlines()) == 3
assert len(second.splitlines()) == 2
assert len(set(first.splitlines())) == 3
assert all(re.fullmatch(r'[0-9]{9}', value) for value in first.splitlines() + second.splitlines())

captured = {}
original_query = fixture.FORM.lab_query
fixture.FORM.lab_query = lambda sql, params=(): captured.update(sql=sql, params=params) or []
try:
    assert fixture.candidate_rows() == []
finally:
    fixture.FORM.lab_query = original_query
sql = captured['sql'].lower()
assert 'cast(pinsets_id as char)' in sql
assert 'description' in sql and 'addtocdr' in sql
assert 'passwords' not in sql
assert len(captured['params']) == 2

source = path.read_text()
assert 'SELECT *' not in source.upper()
assert 'print(password' not in source.lower()
assert 'passwords' in source
assert 'secrets.randbelow' in source
assert 'FREEPBX_PINSETS_ACTION' in source

print('PIN Sets fixture ownership and ephemeral-secret checks passed.')
