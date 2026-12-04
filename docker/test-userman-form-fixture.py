#!/usr/bin/env python3
"""Offline checks for the Userman authenticated form fixture boundaries."""
import importlib.util
from pathlib import Path


SOURCE = Path(__file__).with_name('userman-form-fixture.py')
SPEC = importlib.util.spec_from_file_location('userman_form_fixture', SOURCE)
fixture = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fixture)


body = '''
<form id="editM" action="/admin/config.php?display=userman">
 <input type="hidden" name="user" value="42">
 <input type="hidden" name="username" value="whatchanged_alpha_fixture">
 <input type="hidden" name="description" value="WhatChanged disposable User Management fixture">
 <input type="text" name="email" value="before@example.invalid">
 <input type="password" name="password" value="private-secret">
 <select name="timezone"><option value="UTC">UTC</option><option value="America/Chicago" selected>Chicago</option></select>
 <select name="ucp_settings[]" multiple><option value="7998" selected>Fixture A</option><option value="7999">Fixture B</option></select>
 <input type="radio" name="ucp_login" value="yes"><input type="radio" name="ucp_login" value="no" checked>
</form>
'''
form = fixture.parse_form(body)
assert form.seen_form
assert ('password', fixture.PASSWORD_SENTINEL) in form.controls
assert all(value != 'private-secret' for _, value in form.controls)
assert form.select_options['ucp_settings[]'] == ['7998', '7999']
assert ('ucp_settings[]', '7998') in form.controls
assert ('ucp_settings[]', '7999') not in form.controls
assert ('timezone', 'America/Chicago') in form.controls

merged = fixture.replacement_controls(
    [('email', 'before@example.invalid'), ('keep', 'opaque'), ('email', 'duplicate@example.invalid'), ('password', fixture.PASSWORD_SENTINEL)],
    {'email': 'synthetic@example.invalid'},
)
assert merged == [('email', 'synthetic@example.invalid'), ('keep', 'opaque'), ('password', fixture.PASSWORD_SENTINEL)]
assert fixture.replacement_controls([('user', '42')], {'ucp_settings[]': ['7999']}) == [
    ('user', '42'), ('ucp_settings[]', '7999')]

try:
    original = fixture.BASE_URL
    fixture.BASE_URL = 'https://pbx.example.com'
    fixture.lab_url()
    raise AssertionError('external PBX URL was accepted')
except RuntimeError:
    pass
finally:
    fixture.BASE_URL = original

try:
    fixture.validate_form_action(fixture.BASE_URL + '/admin/config.php?display=userman')
except RuntimeError:
    raise AssertionError('same-origin FreePBX form action was rejected')
try:
    fixture.validate_form_action('https://pbx.example.com/admin/config.php')
    raise AssertionError('external form action was accepted')
except RuntimeError:
    pass

try:
    fixture.replacement_controls([('password', fixture.PASSWORD_SENTINEL)], {'password': 'cleartext'})
    raise AssertionError('protected password mutation was accepted')
except AssertionError:
    raise
except Exception:
    pass

print('User Management authenticated form fixture unit checks passed.')
