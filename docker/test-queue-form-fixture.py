#!/usr/bin/env python3
"""Offline parser and fail-closed checks for the Queue lab fixture."""
import importlib.util
from pathlib import Path


path = Path(__file__).with_name('queue-form-fixture.py')
spec = importlib.util.spec_from_file_location('queue_form_fixture', path)
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)

form = fixture.INBOUND.parse_form('''
<form>
 <label for="name">Queue Name</label><input id="name" name="name" value="WhatChanged Queue">
 <label for="members">Static Agents</label><textarea id="members" name="members"></textarea>
 <label for="dynmembers">Dynamic Agents</label><textarea id="dynmembers" name="dynmembers"></textarea>
 <input type="radio" name="dynmemberonly" value="yes"><label for="dyn_yes">Yes</label>
 <input type="radio" name="dynmemberonly" value="no" checked><label for="dyn_no">No</label>
 <input type="radio" name="joinempty" value="yes" checked><label for="join_yes">Yes</label>
 <input type="radio" name="joinempty" value="strict"><label for="join_strict">Strict</label>
 <input type="radio" name="leavewhenempty" value="no" checked><label for="leave_no">No</label>
 <input type="radio" name="leavewhenempty" value="strict"><label for="leave_strict">Strict</label>
 <select name="strategy"><option value="ringall" selected>Ring All<option value="leastrecent">Least Recent</select>
 <select name="goto0"><option value="Extensions" selected>Extensions</option></select>
 <select name="Extensions0"><option value="from-did-direct,79051,1">WhatChanged 4E Queue Member</option>
 <option value="from-did-direct,79052,1">WhatChanged 4E Failover Target</option>
 <option value="from-did-direct,7001,1">Unowned destination</option></select>
</form>
''')
assert form.fields['members'] == '' and form.fields['dynmembers'] == ''
assert form.fields['dynmemberonly'] == 'no'
assert fixture.option_by_marker(form, 'Extensions0', 'WhatChanged 4E Queue Member') == 'from-did-direct,79051,1'
assert fixture.option_by_marker(form, 'Extensions0', 'WhatChanged 4E Failover Target') == 'from-did-direct,79052,1'
assert fixture.changes_for_group(form, 'members')['dynmemberonly'] == 'yes'
assert 'P79051,0' in fixture.changes_for_group(form, 'members')['members']
assert fixture.changes_for_group(form, 'routing')['strategy'] == 'leastrecent'
assert len(form.options['strategy']) == 2
assert fixture.changes_for_group(form, 'caller-policy')['joinempty'] == 'strict'

old_url = fixture.BASE_URL
fixture.BASE_URL = 'https://production.invalid'
try:
    fixture.require_lab()
except RuntimeError:
    pass
else:
    raise AssertionError('fixture accepted a non-lab endpoint')
finally:
    fixture.BASE_URL = old_url

print('Queue fixture parser and fail-closed checks passed.')
