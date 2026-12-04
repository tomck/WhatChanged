#!/usr/bin/env python3
"""Offline checks for IVR fixture form-selection safety."""
import importlib.util
from pathlib import Path

path = Path(__file__).with_name('ivr-form-fixture.py')
spec = importlib.util.spec_from_file_location('ivr_fixture', path)
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)

fixture.require_lab()
assert fixture.IVR_MARKER.startswith('WhatChanged 4H')
try:
    fixture.destination_selection(type('P', (), {'options': {'ExtensionsDESTID': [('x', 'unowned', False)]}})(), 0)
except Exception:
    pass
else:
    raise AssertionError('fixture must refuse a destination not marked as owned')

print('IVR form fixture safety checks passed')
