#!/usr/bin/env python3
"""Offline ownership/privacy checks for the Sound Languages fixture."""
import importlib.util
import os
import re
from pathlib import Path

os.environ['FREEPBX_SOUNDLANG_CODE'] = 'wc4p-1234567890'
os.environ['FREEPBX_SOUNDLANG_DESCRIPTION'] = 'WhatChanged custom language bcdefghija'
path = Path(__file__).with_name('soundlang-form-fixture.py')
spec = importlib.util.spec_from_file_location('soundlang_form_fixture', path)
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)

assert re.fullmatch(r'wc4p-[0-9]{10}', fixture.LANGUAGE)
assert fixture.UPDATED_DESCRIPTION.endswith(' Updated')

captured = {}
original_query = fixture.FORM.lab_query
fixture.FORM.lab_query = lambda sql, params=(): captured.update(sql=sql, params=params) or []
try:
    assert fixture.candidate_rows() == []
finally:
    fixture.FORM.lab_query = original_query
query = captured['sql'].lower()
assert 'cast(id as char)' in query and 'language' in query and 'description' in query
assert 'select *' not in query and 'soundlang_settings' not in query
assert captured['params'] == (fixture.LANGUAGE, fixture.DESCRIPTION, fixture.UPDATED_DESCRIPTION)

source = path.read_text()
assert 'SELECT *' not in source.upper()
assert 'saveCustomLang' in source and "'command': 'delete'" in source
assert "'files[]':" not in source and "'codec[]':" not in source
assert 'password' not in source.lower()
assert "print(language" not in source.lower() and 'print(fixture.LANGUAGE' not in source

print('Sound Languages fixture ownership and privacy checks passed.')
