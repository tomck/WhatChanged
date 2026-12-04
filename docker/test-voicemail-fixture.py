#!/usr/bin/env python3
"""Focused unit checks for safe authenticated voicemail fixture payloads."""
import importlib.util
import re
from pathlib import Path


SCRIPT = Path(__file__).with_name('seed-voicemail-fixture.py')
SPEC = importlib.util.spec_from_file_location('voicemail_fixture', SCRIPT)
fixture = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fixture)


def test_official_radio_values_and_advanced_option():
    assert fixture.control_payload('attach') == {'attach': 'attach=yes'}
    assert fixture.control_payload('saycid') == {'saycid': 'saycid=yes'}
    assert fixture.control_payload('envelope') == {'envelope': 'envelope=yes'}
    assert fixture.control_payload('vmdelete') == {'vmdelete': 'vmdelete=yes'}
    assert fixture.control_payload('advanced-review') == {'options': 'review=yes'}


def test_pin_is_generated_and_never_printed():
    payload = fixture.control_payload('pin')
    assert set(payload) == {'vmpwd'}
    assert re.fullmatch(r'[0-9]{8}', payload['vmpwd'])


def test_owner_guard_accepts_fixture_variants_only():
    for name in fixture.FIXTURE_NAMES:
        assert fixture.ensure_fixture_owner({'name': name})
    try:
        fixture.ensure_fixture_owner({'name': 'Unrelated Extension'})
    except RuntimeError:
        pass
    else:
        raise AssertionError('fixture guard accepted an unrelated extension')


def test_unknown_control_fails_closed():
    try:
        fixture.control_payload('unlisted-control')
    except RuntimeError:
        pass
    else:
        raise AssertionError('fixture accepted an unlisted control')


def test_recording_policy_uses_only_offered_values_and_safe_labels():
    form = fixture.Form()
    form.feed('''<form id="frm_extensions">
      <label for="recording_in_external">Record Incoming External Calls</label>
      <select id="recording_in_external" name="recording_in_external">
        <option value="always">Always</option>
        <option value="never" selected>Never</option>
        <option value="dontcare">Don't Care</option>
      </select>
    </form>''')
    assert fixture.recording_label(form, 'recording_in_external') == 'Record Incoming External Calls'
    assert form.fields['recording_in_external'] == 'never'
    assert fixture.recording_target(form, 'recording_in_external', 'always') == 'always'
    assert fixture.recording_target(form, 'recording_in_external', 'dontcare') == 'dontcare'
    try:
        fixture.recording_target(form, 'recording_in_external', 'sometimes')
    except RuntimeError:
        pass
    else:
        raise AssertionError('fixture invented an unoffered recording policy')
    try:
        fixture.recording_target(form, 'name', 'always')
    except RuntimeError:
        pass
    else:
        raise AssertionError('fixture accepted a non-recording control')


def test_recording_radio_values_and_optional_policies():
    form = fixture.Form()
    form.feed('''<form id="frm_extensions">
      <label for="recording_in_external">Inbound External Calls</label>
      <input type="radio" id="recording_in_external_force" name="recording_in_external" value="recording_in_external=force">
      <label for="recording_in_external_force">Force</label>
      <input type="radio" id="recording_in_external_dontcare" name="recording_in_external" value="recording_in_external=dontcare" checked>
      <label for="recording_in_external_dontcare">Don't Care</label>
      <select id="recording_ondemand" name="recording_ondemand">
        <option value="disabled" selected>Disable</option><option value="enabled">Enable</option><option value="override">Override</option>
      </select>
      <label for="recording_ondemand">On Demand Recording</label>
      <select id="recording_priority" name="recording_priority">
        <option value="10" selected>10</option><option value="11">11</option>
      </select>
    </form>''')
    assert fixture.recording_label(form, 'recording_in_external') == 'Inbound External Calls'
    assert fixture.recording_target(form, 'recording_in_external', 'force') == 'recording_in_external=force'
    assert fixture.recording_policy_display_value('recording_in_external', 'recording_in_external=yes') == 'Yes'
    assert fixture.recording_target(form, 'recording_ondemand', 'enable') == 'enabled'
    assert fixture.recording_target(form, 'recording_ondemand', 'override') == 'override'
    assert fixture.recording_target(form, 'recording_priority', 'priority-up') == '11'
    assert fixture.recording_target(form, 'recording_priority', 'priority-home') == '10'


if __name__ == '__main__':
    test_official_radio_values_and_advanced_option()
    test_pin_is_generated_and_never_printed()
    test_owner_guard_accepts_fixture_variants_only()
    test_unknown_control_fails_closed()
    test_recording_policy_uses_only_offered_values_and_safe_labels()
    test_recording_radio_values_and_optional_policies()
    print('voicemail fixture unit checks passed')
