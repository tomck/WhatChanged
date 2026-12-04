#!/usr/bin/env python3
"""Offline ownership/privacy checks for the Custom Destinations fixture."""
import importlib.util
import json
import os
import re
from pathlib import Path

os.environ['FREEPBX_CUSTOMDEST_TOKEN'] = 'abcdef1234'
os.environ['FREEPBX_LAB_URL'] = 'http://127.0.0.1:8080'
path = Path(__file__).with_name('customdest-form-fixture.py')
spec = importlib.util.spec_from_file_location('customdest_form_fixture', path)
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)

assert re.fullmatch(r'wc4t_sink_[a-f0-9]{10},s,1', fixture.TARGET)
assert fixture.TABLE == 'kvstore_FreePBX_modules_Customappsreg'

captured = {}
original_query = fixture.FORM.lab_query
fixture.FORM.lab_query = lambda sql, params=(): captured.update(sql=sql, params=params) or []
try:
    assert fixture.stored_destinations() == []
finally:
    fixture.FORM.lab_query = original_query
query = captured['sql'].lower()
assert 'select `key`, `val`, `type`, `id`' in query
assert 'select *' not in query
assert captured['params'] == ('dests',)

row = ('58391', json.dumps({
    'destid': '58391', 'description': fixture.DESCRIPTION,
    'target': fixture.TARGET, 'destret': '0',
}), 'json-arr', 'dests')
decoded = fixture.decode_payload(row)
assert decoded['description'] == fixture.DESCRIPTION
assert fixture.owned_candidates.__name__ == 'owned_candidates'

source = path.read_text()
upper = source.upper()
assert 'INSERT INTO' not in upper and 'DELETE FROM' not in upper
assert not re.search(r'\bUPDATE\s+`[A-Z]', upper)
assert "'action': 'add'" in source and "'action': 'edit'" in source
assert "'action': 'delete'" in source
assert r'http://(?:127\.0\.0\.1|localhost):(?:8080|8081)' in source
assert "print(fixture.TARGET" not in source and 'print(TARGET' not in source
assert "'password'" not in source.lower() and 'cookie' not in source.lower()

print('Custom Destinations fixture ownership and privacy checks passed.')
