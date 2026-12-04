#!/usr/bin/env python3
"""Offline safety tests for the authenticated Ring Groups lab fixture."""
import importlib.util
import os
import unittest
from pathlib import Path


SPEC = importlib.util.spec_from_file_location('ringgroup_fixture', Path(__file__).with_name('ringgroup-form-fixture.py'))
FIXTURE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(FIXTURE)


class FormParser:
    def __init__(self):
        self.fields = {'description': FIXTURE.GROUP_MARKER, 'strategy': 'ringall', 'grptime': '20', 'cwignore': 'no', 'Extensions0': '79061'}
        self.options = {
            'strategy': [('ringall', 'Ring All', None), ('hunt', 'Hunt', None)],
            'grptime': [('20', '20 seconds', None), ('25', '25 seconds', None)],
            'goto0': [('Extensions', 'Extensions', None)],
            'Extensions0': [('79061', FIXTURE.EXTENSION_ONE_MARKER, None), ('79062', FIXTURE.EXTENSION_TWO_MARKER, None)],
        }
        self.choices = {'cwignore': ['no', 'yes'], 'changecid': ['default', 'did']}


class RingGroupFixtureTests(unittest.TestCase):
    def test_refuses_non_lab_host_before_network(self):
        previous = FIXTURE.BASE_URL
        try:
            FIXTURE.BASE_URL = 'http://pbx.example:8080'
            with self.assertRaisesRegex(RuntimeError, 'outside the fixed disposable'):
                FIXTURE.require_lab()
        finally:
            FIXTURE.BASE_URL = previous

    def test_owner_names_fit_ringgroups_description_column(self):
        self.assertLessEqual(len(FIXTURE.GROUP_MARKER), 35)
        self.assertLessEqual(len(FIXTURE.GROUP_UPDATED), 35)

    def test_member_and_failover_changes_use_only_owned_extension_options(self):
        parser = FormParser()
        self.assertEqual(
            FIXTURE.group_changes(parser, 'members')['grplist'],
            '{}\n{}'.format(FIXTURE.EXTENSION_TWO, FIXTURE.EXTENSION_ONE),
        )
        original = FIXTURE.assert_owned_extension
        FIXTURE.assert_owned_extension = lambda extension: None
        try:
            failover = FIXTURE.group_changes(parser, 'failover')
        finally:
            FIXTURE.assert_owned_extension = original
        self.assertEqual(failover['goto0'], 'Extensions')
        self.assertEqual(failover['Extensions0'], FIXTURE.EXTENSION_TWO)

    def test_safe_controls_require_values_offered_by_form(self):
        parser = FormParser()
        self.assertEqual(FIXTURE.group_changes(parser, 'routing'), {
            'strategy': 'hunt', 'grptime': '25', 'grppre': 'WhatChanged Ring:', 'cwignore': 'yes',
        })
        self.assertEqual(FIXTURE.group_changes(parser, 'callerid'), {'changecid': 'did'})

    def test_form_posts_are_allowlisted_and_never_copy_fixed_caller_id(self):
        parser = FormParser()
        parser.fields['fixedcid'] = 'NEVER-SEND-FIXED-CALLER-ID'
        parser.fields['unexpected_secret'] = 'NEVER-SEND-UNKNOWN-FIELD'
        fields = FIXTURE.safe_form_fields(parser)
        self.assertNotIn('fixedcid', fields)
        self.assertNotIn('unexpected_secret', fields)
        self.assertEqual(fields['Extensions0'], '79061')
        self.assertEqual(fields['submit'], 'Submit')

    def test_form_values_are_not_directly_printed(self):
        fixture_source = Path(__file__).with_name('ringgroup-form-fixture.py').read_text()
        for forbidden in ("print(fields)", "print(body)", "print(parser.fields)", "print(parser.options)"):
            self.assertNotIn(forbidden, fixture_source)


if __name__ == '__main__':
    unittest.main()
