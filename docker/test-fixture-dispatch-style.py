#!/usr/bin/env python3
"""Reject unwieldy command-dispatch ladders in Docker fixture entry points."""
import ast
from pathlib import Path

MAX_MAIN_BRANCHES = 5
DOCKER_DIR = Path(__file__).resolve().parent


def branch_count(node):
    count = 0
    while isinstance(node, ast.If):
        count += 1
        if len(node.orelse) != 1 or not isinstance(node.orelse[0], ast.If):
            break
        node = node.orelse[0]
    return count


def long_dispatches(path):
    tree = ast.parse(path.read_text(), filename=str(path))
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef) or node.name != 'main':
            continue
        for statement in node.body:
            if isinstance(statement, ast.If):
                count = branch_count(statement)
                if count > MAX_MAIN_BRANCHES:
                    yield count


failures = []
for fixture in sorted(DOCKER_DIR.glob('*fixture*.py')):
    if fixture.name.startswith('test-'):
        continue
    for branches in long_dispatches(fixture):
        failures.append('{} has a {}-branch main() dispatcher'.format(fixture.name, branches))

if failures:
    raise AssertionError('; '.join(failures))

print('Fixture main() dispatchers stay below the {}-branch limit.'.format(MAX_MAIN_BRANCHES + 1))
