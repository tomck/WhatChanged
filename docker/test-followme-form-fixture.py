#!/usr/bin/env python3
"""Offline privacy checks for the authenticated Follow Me fixture."""
import importlib.util
import json
from pathlib import Path

path = Path(__file__).with_name('followme-form-fixture.py')
spec = importlib.util.spec_from_file_location('followme_form_fixture', path)
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)


class Form:
    types = {'account': 'text', 'ddial': 'radio', 'grplist': 'textarea', 'strategy': 'select',
             'pre_ring': 'number', 'grptime': 'number', 'needsconf': 'radio', 'changecid': 'select',
             'fixedcid': 'text', 'annmsg_id': 'select'}
    fields = {'account': '79121', 'grplist': '79121', 'fixedcid': '+15551234567',
              'annmsg_id': 'unowned-recording-id'}
    choices = {'ddial': ['', 'CHECKED'], 'needsconf': ['', 'CHECKED']}
    options = {
        'strategy': [('ringallv2-prim', 'Ring All primary first', True)],
        'changecid': [('default', 'Default', True), ('did', 'Use Dialed Number', False)],
        'ringing': [('Ring', 'Ring', True)],
        'goto0': [('Extensions', 'Extensions', True)],
        'Extensions0': [('ext-local,79121,dest', '79121 WhatChanged 4J Follow Me Target', True),
                        ('ext-local,100,dest', '100 Unowned destination', False)],
        'annmsg_id': [('721', 'Unowned recording name', True)],
    }


summary = fixture.inventory_summary(Form())
encoded = json.dumps(summary, sort_keys=True)
for private in ('79121', 'WhatChanged 4J', '+15551234567', 'unowned-recording-id',
                'Unowned recording name', 'Unowned destination'):
    assert private not in encoded
assert 'grplist' in summary['fields'] and 'changecid' in summary['fields']
assert summary['option_counts']['strategy'] == 1
assert fixture.owned_destination(Form()) == 'ext-local,79121,dest'

class AmbiguousForm(Form):
    options = dict(Form.options)
    options['Extensions0'] = Form.options['Extensions0'] + [
        ('ext-local,79121,dest2', 'WhatChanged 4J Follow Me Target duplicate', False)
    ]

assert fixture.owned_destination(AmbiguousForm()) is None
print('Follow Me fixture form-inventory and destination-safety checks passed.')
