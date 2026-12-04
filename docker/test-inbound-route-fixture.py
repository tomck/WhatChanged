#!/usr/bin/env python3
import importlib.util
from pathlib import Path


module_path = Path(__file__).with_name('inbound-route-fixture.py')
spec = importlib.util.spec_from_file_location('inbound_route_fixture', module_path)
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)

form = fixture.parse_form('''
<form>
 <label for="description">Description</label>
 <input id="description" name="description" value="Synthetic marker">
 <label for="extension">DID Number</label>
 <input id="extension" name="extension" value="5555550142">
 <label for="cidnum">CallerID Number</label>
 <input id="cidnum" name="cidnum" value="">
 <label for="pricidw">CID Priority Route</label>
 <input name="pricid" id="pricidyes" type="radio" value="CHECKED">
 <label for="pricidyes">Yes</label>
 <input name="pricid" id="pricidno" type="radio" value="" checked>
 <label for="pricidno">No</label>
 <select id="goto0" name="goto0"><option value="Extensions" selected>Extensions</option>
 <option value="Ring_Groups">Ring Groups</option></select>
 <select id="Extensions0" name="Extensions0"><option value="from-did-direct,79041,1">79041 Synthetic marker</option>
 <option value="from-did-direct,7001,1">unrelated value</option></select>
 <select id="Ring_Groups0" name="Ring_Groups0"><option value="ext-group,79042,1">Synthetic group marker</option></select>
</form>
''')

assert form.fields['description'] == 'Synthetic marker'
assert form.fields['cidnum'] == ''
assert form.fields['pricid'] == ''
assert form.choices['pricid'] == ['CHECKED', '']
assert fixture.form_label(form, 'extension') == 'DID Number'
assert fixture.form_label(form, 'pricid') == 'CID Priority Route'
assert fixture.destination_value(form, 'Extensions', 'Synthetic marker') == 'from-did-direct,79041,1'
assert fixture.destination_value(form, 'Ring_Groups', 'Synthetic group marker') == 'ext-group,79042,1'

try:
    fixture.destination_value(form, 'Ring_Groups', 'unrelated value')
except RuntimeError:
    pass
else:
    raise AssertionError('destination fixture selected an unowned choice')

source = module_path.read_text()
assert 'for attempt in range(3)' in source
assert 'error.code != 500 or attempt == 2' in source

print('inbound route fixture parser checks passed')
