#!/usr/bin/env python3
"""Offline privacy and ownership checks for the Misc module fixture."""
import importlib.util
import json
from pathlib import Path

path = Path(__file__).with_name('misc-form-fixture.py')
spec = importlib.util.spec_from_file_location('misc_form_fixture', path)
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)


class Form:
    types = {'description': 'text', 'destdial': 'text', 'goto0': 'select', 'enabled': 'radio'}
    fields = {'description': fixture.APPLICATION_MARKER, 'destdial': fixture.EXTENSION}
    choices = {'enabled': ['1', '']}
    options = {
        'goto0': [('Misc_Destinations', 'Misc Destinations', True), ('Extensions', 'Extensions', False)],
        'Misc_Destinations0': [
            ('ext-miscdests,42,1', '42 - ' + fixture.DESTINATION_MARKER, True),
            ('ext-miscdests,7,1', '7 - unrelated destination', False),
        ],
        'Extensions0': [('from-did-direct,79131,1', '79131 ' + fixture.EXTENSION_MARKER, False)],
    }


summary = fixture.inventory_summary(Form())
encoded = json.dumps(summary, sort_keys=True)
for private in (fixture.EXTENSION, fixture.FEATURE_CODE, fixture.EXTENSION_MARKER,
                fixture.DESTINATION_MARKER, 'ext-miscdests,42,1', 'unrelated destination'):
    assert private.casefold() not in encoded.casefold()
assert 'goto0' in summary['fields'] and 'Misc_Destinations0' in summary['fields']
assert summary['option_counts']['enabled'] == 2
assert fixture.app_destination_choice(Form()) == 'ext-miscdests,42,1'


class AmbiguousForm(Form):
    options = dict(Form.options)
    options['Misc_Destinations0'] = Form.options['Misc_Destinations0'] + [
        ('ext-miscdests,43,1', '43 - ' + fixture.DESTINATION_MARKER + ' duplicate', False)
    ]


class MissingOwnedForm(Form):
    options = dict(Form.options)
    options['Misc_Destinations0'] = [('ext-miscdests,7,1', '7 - unrelated destination', True)]


assert fixture.app_destination_choice(AmbiguousForm()) is None
assert fixture.app_destination_choice(MissingOwnedForm()) is None
print('Misc fixture inventory and owned-destination safety checks passed.')
