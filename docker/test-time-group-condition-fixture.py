import importlib.util
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    'time_group_condition_fixture', Path(__file__).with_name('time-group-condition-fixture.py')
)
FIXTURE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(FIXTURE)


class FormFixtureTests(unittest.TestCase):
    def test_refuses_non_lab_endpoint(self):
        original = FIXTURE.BASE_URL
        try:
            FIXTURE.BASE_URL = 'http://pbx.example.com'
            with self.assertRaisesRegex(RuntimeError, 'fixed disposable FreePBX lab endpoint'):
                FIXTURE.require_lab()
        finally:
            FIXTURE.BASE_URL = original

    def test_schedule_uses_only_values_offered_by_form(self):
        class Parser:
            options = {
                'times[0][hour_start]': [('9', '09', False)],
                'times[0][minute_start]': [('0', '00', False)],
                'times[0][hour_finish]': [('17', '17', False)],
                'times[0][minute_finish]': [('0', '00', False)],
                'times[0][wday_start]': [('mon', 'Monday', False)],
                'times[0][wday_finish]': [('fri', 'Friday', False)],
                'times[0][mday_start]': [('-', '-', False)],
                'times[0][mday_finish]': [('-', '-', False)],
                'times[0][month_start]': [('-', '-', False)],
                'times[0][month_finish]': [('-', '-', False)],
            }

        fields = FIXTURE.schedule_fields(Parser())
        self.assertEqual(fields['times[0][hour_start]'], '9')
        self.assertEqual(fields['times[0][hour_finish]'], '17')
        self.assertEqual(fields['times[0][wday_start]'], 'mon')
        self.assertEqual(fields['times[0][wday_finish]'], 'fri')
        Parser.options['times[0][hour_start]'] = [('8', '08', False)]
        with self.assertRaisesRegex(RuntimeError, 'did not offer the representative schedule'):
            FIXTURE.schedule_fields(Parser())

    def test_destination_requires_exact_owned_option(self):
        class Parser:
            options = {'goto0': [('Extensions', 'Extensions', False)],
                       'Extensions0': [('from-did-direct,79071,1', 'WhatChanged 4G Time Target One', False)]}

        self.assertEqual(FIXTURE.choose_option(Parser(), 'Extensions0', lambda value, label: 'Target One' in label),
                         'from-did-direct,79071,1')
        with self.assertRaisesRegex(RuntimeError, 'exactly one owned value'):
            FIXTURE.choose_option(Parser(), 'Extensions0', lambda value, label: 'missing' in label)


if __name__ == '__main__':
    unittest.main()
