#!/usr/bin/env python3
"""Offline safety regressions for the authenticated Paging lab fixture."""
import importlib.util
from pathlib import Path

PATH = Path(__file__).with_name('paging-form-fixture.py')
SPEC = importlib.util.spec_from_file_location('paging_fixture', PATH)
fixture = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fixture)

fixture.BASE_URL = 'http://pbx.example.invalid'
try:
    fixture.require_lab()
except RuntimeError:
    pass
else:
    raise AssertionError('fixture accepted a non-lab hostname')

fixture.BASE_URL = 'http://127.0.0.1:8080'
calls = []
fixture.query = lambda sql, params=(): calls.append((sql, params)) or []
fixture.extension_astdb_count = lambda: 0
fixture.ensure_absent()
assert all(not any(token in query.lower() for token in ('password', 'secret', 'pin', 'email')) for query, _ in calls)

fixture.query = lambda sql, params=(): [('79070', fixture.GROUP_MARKERS[0])] if 'paging_config' in sql else []
fixture.member_rows = lambda: [('79070', '79099')]
try:
    fixture.assert_owned_group()
except RuntimeError:
    pass
else:
    raise AssertionError('fixture accepted membership outside its ownership set')

source = PATH.read_text()
for forbidden in ('/admin/config.php?display=paging&action=page', 'originate', 'asterisk -rx', 'cdr', 'cel', 'recordings_list('):
    assert forbidden not in source, forbidden
assert "'default_group': '0'" in source
assert "'announcement': 'default'" in source
assert "'force_page': '0'" in source and "'duplex': '0'" in source
assert "'email': ''" in source
assert 'lab@example.invalid' not in source
assert 'for attempt in range(3)' in source
assert "'HTTP 500' not in str(error)" in source
assert "forms = [('add', False)]" in source
assert "forms.append(('edit', True))" in source
print('Paging fixture safety checks passed.')
