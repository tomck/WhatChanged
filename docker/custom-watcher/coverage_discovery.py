#!/usr/bin/env python3
"""Privacy-safe, Docker-lab-only FreePBX coverage discovery.

The host CLI persists only keyed fingerprints and aggregate reports. Capture
reads happen inside the fixed Compose watcher service and never persist raw
configuration values.
"""
import argparse
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import stat
import subprocess
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
COMPOSE_FILE = ROOT / 'docker' / 'docker-compose.yml'
STATE_ROOT = ROOT / 'docker' / 'coverage-discovery-state'
CASE_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$')
# Discovery must be able to reveal a configuration source the production
# allowlist does not know about yet.  Scan every bounded table in the disposable
# lab except sources that are inherently runtime, call-history, or authentication
# state. Values and row identities are HMACed before leaving the container.
EXCLUDED_TABLES = frozenset((
    'admin',
    'freepbx_log',
    # FreePBX rewrites opaque serialized cache blobs during Module Admin
    # operations. Canonical activation/version state is in `modules`, while
    # stable release markers are covered separately by the watcher.
    'kvblobstore',
    # The observer's own update-check and diagnostic preferences are not PBX
    # configuration and must never appear as discovered administrator drift.
    'kvstore_FreePBX_modules_Pendingchanges',
    # FreePBX refreshes its repository metadata cache during reloads; its
    # timestamp is not configured PIN Sets state or an administrator setting.
    'module_xml',
    'notifications',
    'ucp_sessions',
    'userman_call_activity_groups',
    'userman_call_activity_users',
    'userman_password_reminder',
))
EXCLUDED_TABLE_PREFIXES = ('cdr', 'cel', 'queue_log')
TABLE_ROW_LIMIT = 5000
TABLE_BYTES_LIMIT = 32 * 1024 * 1024
ASTDB_FAMILIES = frozenset((
    'AMPUSER', 'DEVICE', 'CF', 'CFB', 'CFU', 'CFNA', 'DND', 'CW', 'FOLLOWME', 'BLKVM', 'QPENALTY', 'RINGGROUP',
    'CONFERENCE', 'TC', 'PINSETS',
))
ASTDB_ROW_LIMIT = 10000
FILE_LIMIT = 1000
FILE_BYTES_LIMIT = 8 * 1024 * 1024
FILE_TOTAL_BYTES_LIMIT = 32 * 1024 * 1024
GENERATED_ROOT = Path('/etc/asterisk')
MODULE_ROOT = Path('/var/www/html/admin/modules')
ASTDB_PATH = Path('/var/lib/asterisk/astdb.sqlite3')


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')


def fingerprint(key, value):
    return hmac.new(key, canonical(value), hashlib.sha256).hexdigest()


def case_paths(case_name, root=STATE_ROOT):
    if not CASE_RE.fullmatch(case_name) or case_name in ('.', '..') or case_name.lower() in {'pbx3', 'mdcpbx'}:
        raise ValueError('case name must contain 1–64 letters, digits, dots, underscores, or hyphens')
    base = root / case_name
    if base.resolve().parent != root.resolve():
        raise ValueError('case path escapes the local discovery state directory')
    return base


def safe_module_name(name):
    if not name or not re.fullmatch(r'[a-z][a-z0-9_-]{0,63}', name):
        raise ValueError('module name must be a lowercase FreePBX module identifier')
    return name


def _row_key(row, key_fields, key):
    identity = [row.get(field) for field in key_fields] if key_fields else row
    return fingerprint(key, identity)


def calendar_unique_key_fields(cursor, table):
    """Return only the installed Calendar KVStore row identity fields."""
    if table != 'kvstore_FreePBX_modules_Calendar':
        return []
    cursor.execute("SHOW KEYS FROM `{}`".format(table))
    indexes = cursor.fetchall()
    unique_indexes = {}
    for index in indexes:
        non_unique = index.get('Non_unique', 1) if isinstance(index, dict) else index[1]
        if int(non_unique) != 0:
            continue
        name = str(index.get('Key_name') if isinstance(index, dict) else index[2])
        sequence = int(index.get('Seq_in_index') if isinstance(index, dict) else index[3])
        column_name = str(index.get('Column_name') if isinstance(index, dict) else index[4])
        unique_indexes.setdefault(name, []).append((sequence, column_name))
    candidates = [fields for fields in unique_indexes.values() if fields]
    if not candidates:
        return []
    candidates.sort(key=lambda fields: (len(fields), fields[0][0]))
    return [field for _, field in sorted(candidates[0])]


def snapshot_database(connection, key):
    """Capture bounded non-runtime lab tables; reject over-limit tables whole."""
    cursor = connection.cursor()
    cursor.execute('SHOW TABLES')
    available = {str(next(iter(row.values())) if isinstance(row, dict) else row[0]) for row in cursor.fetchall()}
    excluded = {
        table for table in available
        if table in EXCLUDED_TABLES or table.lower().startswith(EXCLUDED_TABLE_PREFIXES)
    }
    result = {'_excluded_sources': sorted(excluded)}
    for table in sorted(available.difference(excluded)):
        if not re.fullmatch(r'[A-Za-z0-9_]+', table):
            continue
        cursor.execute("SHOW TABLE STATUS LIKE '{}'".format(table.replace("'", "''")))
        status_row = cursor.fetchone()
        if status_row:
            data_bytes = int((status_row.get('Data_length', 0) if isinstance(status_row, dict) else status_row[6]) or 0)
            if data_bytes > TABLE_BYTES_LIMIT:
                result[table] = {'excluded': 'table_bytes_limit', 'bytes': data_bytes}
                continue
        cursor.execute('SHOW COLUMNS FROM `{}`'.format(table))
        columns = [str(row.get('Field') if isinstance(row, dict) else row[0]) for row in cursor.fetchall()]
        cursor.execute("SHOW KEYS FROM `{}` WHERE Key_name = 'PRIMARY'".format(table))
        primary = list(cursor.fetchall())
        primary.sort(key=lambda row: int(row.get('Seq_in_index', 0) if isinstance(row, dict) else row[3]))
        key_fields = [str(row.get('Column_name') if isinstance(row, dict) else row[4]) for row in primary]
        # Calendar's KVStore table has no declared PRIMARY KEY, but its
        # installed schema defines a unique (key,id) index. Use that stable
        # identity so a metadata update is reported as an update to `val`,
        # while the row key remains an ephemeral HMAC.
        if not key_fields and table == 'kvstore_FreePBX_modules_Calendar':
            key_fields = calendar_unique_key_fields(cursor, table)
        if len(columns) > 128:
            result[table] = {'columns': columns, 'excluded': 'column_limit'}
            continue
        cursor.execute('SELECT * FROM `{}` LIMIT {}'.format(table, TABLE_ROW_LIMIT + 1))
        rows = cursor.fetchall()
        if len(rows) > TABLE_ROW_LIMIT:
            result[table] = {'columns': columns, 'excluded': 'row_limit'}
            continue
        safe_rows = {}
        for raw in rows:
            row = dict(raw) if isinstance(raw, dict) else dict(zip(columns, raw))
            normalized = {str(name): str(value) if value is not None else None for name, value in row.items()}
            safe_rows[_row_key(normalized, key_fields, key)] = {
                name: fingerprint(key, value) for name, value in normalized.items()
            }
        result[table] = {'columns': columns, 'key_columns': key_fields, 'rows': safe_rows}
    return result


def snapshot_astdb(key):
    if not ASTDB_PATH.is_file():
        return {'excluded': 'astdb_unavailable', 'families': {}}
    connection = sqlite3.connect('file:{}?mode=ro'.format(ASTDB_PATH), uri=True)
    try:
        clauses = ' OR '.join('key LIKE ?' for _ in ASTDB_FAMILIES)
        rows = connection.execute(
            'SELECT key, value FROM astdb WHERE {} ORDER BY key LIMIT ?'.format(clauses),
            tuple('/{}/%'.format(family) for family in sorted(ASTDB_FAMILIES)) + (ASTDB_ROW_LIMIT + 1,),
        ).fetchall()
    except sqlite3.Error:
        return {'excluded': 'astdb_read_error', 'families': {}}
    finally:
        connection.close()
    if len(rows) > ASTDB_ROW_LIMIT:
        return {'excluded': 'row_limit', 'families': {}}
    families = {}
    for ast_key, value in rows:
        parts = str(ast_key).strip('/').split('/')
        if not parts or parts[0] not in ASTDB_FAMILIES:
            continue
        family = parts[0]
        bucket = families.setdefault(family, {})
        bucket[fingerprint(key, parts)] = fingerprint(key, value)
    return {'families': families}


def snapshot_files(key, module_name=None):
    files = {}
    limits = {'generated': 0, 'module': 0}
    total_bytes = [0]

    def collect(root, prefix, allowed):
        if not root.is_dir():
            return
        for path in sorted(root.rglob('*')):
            if len(files) >= FILE_LIMIT or total_bytes[0] >= FILE_TOTAL_BYTES_LIMIT:
                limits[prefix] += 1
                break
            if path.is_symlink() or not path.is_file() or path.suffix.lower() not in allowed:
                continue
            try:
                size = path.stat().st_size
                if size > FILE_BYTES_LIMIT:
                    limits[prefix] += 1
                    continue
                if total_bytes[0] + size > FILE_TOTAL_BYTES_LIMIT:
                    limits[prefix] += 1
                    continue
                relative = path.relative_to(root).as_posix()
                content = path.read_bytes()
            except OSError:
                limits[prefix] += 1
                continue
            files[prefix + '/' + relative] = hmac.new(key, content, hashlib.sha256).hexdigest()
            total_bytes[0] += size

    collect(GENERATED_ROOT, 'generated', {'.conf'})
    if module_name:
        name = safe_module_name(module_name)
        module = MODULE_ROOT / name
        # Only conventional module-owned configuration locations are eligible.
        for subdir in ('etc', 'config'):
            collect(module / subdir, 'module/' + name + '/' + subdir, {'.conf', '.ini'})
    return {'files': files, 'excluded_file_count': sum(limits.values())}


def capture(key, module_name=None):
    if not Path('/.dockerenv').is_file():
        raise RuntimeError('capture is available only inside the verified Docker lab service')
    if (
        os.environ.get('DB_HOST') != 'database'
        or os.environ.get('DB_USER') != 'asterisk'
        or os.environ.get('DB_NAME') != 'asterisk'
        or os.environ.get('DB_PORT', '3306') != '3306'
        or os.environ.get('DB_SOCKET')
    ):
        raise RuntimeError('capture refused a non-lab database configuration')

    import pymysql

    connection = pymysql.connect(
        host=os.environ.get('DB_HOST', ''),
        user=os.environ.get('DB_USER', ''),
        password=os.environ.get('DB_PASSWORD', ''),
        database=os.environ.get('DB_NAME', ''),
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=5,
        read_timeout=20,
    )
    try:
        database = snapshot_database(connection, key)
        cursor = connection.cursor()
        cursor.execute("SELECT value FROM admin WHERE variable='need_reload' LIMIT 1")
        row = cursor.fetchone()
        pending = bool(row and str(row.get('value', '')).lower() == 'true')
    finally:
        connection.close()
    return {
        'database': database,
        'astdb': snapshot_astdb(key),
        'files': snapshot_files(key, module_name),
        'need_reload': pending,
        'captured_at': int(time.time()),
    }


def _run(args, input_data=None, check=True):
    completed = subprocess.run(args, input=input_data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if check and completed.returncode:
        detail = completed.stderr.decode('utf-8', 'replace').strip().splitlines()
        raise RuntimeError('Docker lab command failed{}.'.format(': ' + detail[-1] if detail else ''))
    return completed


def verify_docker_lab():
    context = _run(['docker', 'context', 'inspect', '--format', '{{(index .Endpoints "docker").Host}}']).stdout.decode().strip()
    if not context.startswith('unix://'):
        raise RuntimeError('refusing discovery: Docker context is not a local Unix socket')
    project_name = os.environ.get('COMPOSE_PROJECT_NAME', 'docker')
    if project_name not in ('docker', 'what-changed-nginx'):
        raise RuntimeError('refusing discovery: Compose project is not an approved repository lab')
    project = _run(['docker', 'compose', '-f', str(COMPOSE_FILE), 'ps', '-q', 'database', 'pbx', 'custom-watcher']).stdout.decode().split()
    if len(project) != 3:
        raise RuntimeError('refusing discovery: all three declared FreePBX lab services must be running')
    expected = {'database', 'pbx', 'custom-watcher'}
    seen = set()
    for container_id in project:
        item = json.loads(_run(['docker', 'inspect', '--format', '{{json .}}', container_id]).stdout)
        labels = item.get('Config', {}).get('Labels', {})
        service = labels.get('com.docker.compose.service')
        if service not in expected or labels.get('com.docker.compose.project') != project_name:
            raise RuntimeError('refusing discovery: containers do not belong to the repository Docker lab project')
        config_files = labels.get('com.docker.compose.project.config_files', '').split(',')
        working_dir = labels.get('com.docker.compose.project.working_dir', '')
        if (len(config_files) != 1 or Path(config_files[0]).resolve() != COMPOSE_FILE.resolve()
                or Path(working_dir).resolve() != COMPOSE_FILE.parent.resolve()):
            raise RuntimeError('refusing discovery: containers were not created from this repository Compose file')
        if item.get('State', {}).get('Status') != 'running' or not item.get('State', {}).get('Health', {}).get('Status') == 'healthy':
            raise RuntimeError('refusing discovery: lab service health is not healthy')
        seen.add(service)
        if service in ('database', 'pbx'):
            mounts = item.get('Mounts', [])
            if not any(mount.get('Type') == 'volume'
                       and mount.get('Name', '').startswith(project_name + '_') for mount in mounts):
                raise RuntimeError('refusing discovery: required disposable named lab volume is missing')
    if seen != expected:
        raise RuntimeError('refusing discovery: required repository lab services are incomplete')


def capture_from_lab(key, module_name=None):
    verify_docker_lab()
    command = ['docker', 'compose', '-f', str(COMPOSE_FILE), 'exec', '-T', 'custom-watcher',
               'python', '/usr/local/bin/coverage_discovery.py', 'capture']
    if module_name:
        command.extend(['--module', safe_module_name(module_name)])
    result = _run(command, input_data=key)
    try:
        return json.loads(result.stdout)
    except (TypeError, ValueError):
        raise RuntimeError('lab capture returned invalid structured output')


def compare(before, after):
    changes = []
    old_db, new_db = before.get('database', {}), after.get('database', {})
    metadata_sources = {'_excluded_sources'}
    for table in sorted((set(old_db) | set(new_db)) - metadata_sources):
        old, new = old_db.get(table), new_db.get(table)
        if not old or not new:
            changes.append({'source': 'database', 'name': table, 'state': 'source_added_or_removed'})
            continue
        if 'excluded' in old or 'excluded' in new:
            if old.get('excluded') != new.get('excluded'):
                changes.append({'source': 'database', 'name': table, 'state': 'coverage_limit_changed'})
            continue
        old_rows, new_rows = old.get('rows', {}), new.get('rows', {})
        added = set(new_rows) - set(old_rows)
        removed = set(old_rows) - set(new_rows)
        updated = []
        fields = set()
        if added:
            fields.update(old.get('columns', []))
            fields.update(new.get('columns', []))
        if removed:
            fields.update(old.get('columns', []))
            fields.update(new.get('columns', []))
        for row_key in set(old_rows) & set(new_rows):
            changed = {field for field in set(old_rows[row_key]) | set(new_rows[row_key])
                       if old_rows[row_key].get(field) != new_rows[row_key].get(field)}
            if changed:
                updated.append(row_key)
                fields.update(changed)
        if added or removed or updated:
            changes.append({
                'source': 'database', 'name': table,
                'columns': sorted(fields), 'added': len(added),
                'removed': len(removed), 'updated': len(updated),
            })
    excluded_before = set(old_db.get('_excluded_sources', []))
    excluded_after = set(new_db.get('_excluded_sources', []))
    if excluded_before != excluded_after:
        changes.append({
            'source': 'database', 'state': 'excluded_source_set_changed',
            'excluded_added': sorted(excluded_after - excluded_before),
            'excluded_removed': sorted(excluded_before - excluded_after),
        })
    old_ast, new_ast = before.get('astdb', {}), after.get('astdb', {})
    for family in sorted(set(old_ast.get('families', {})) | set(new_ast.get('families', {}))):
        old, new = old_ast.get('families', {}).get(family, {}), new_ast.get('families', {}).get(family, {})
        added, removed = set(new) - set(old), set(old) - set(new)
        updated = sum(1 for item in set(old) & set(new) if old[item] != new[item])
        if added or removed or updated:
            changes.append({'source': 'astdb', 'family': family, 'key_shape': '/{}/<redacted>'.format(family),
                            'added': len(added), 'removed': len(removed), 'updated': updated})
    old_files, new_files = before.get('files', {}).get('files', {}), after.get('files', {}).get('files', {})
    for path in sorted(set(old_files) | set(new_files)):
        if old_files.get(path) != new_files.get(path):
            changes.append({'source': 'file', 'path': path, 'state': 'changed'})
    return {
        'changes': changes,
        'apply_config_pending': bool(after.get('need_reload')),
        'setting_appeared_immediately_effective': bool(changes)
            and not bool(before.get('need_reload')) and not bool(after.get('need_reload')),
        'excluded_tables': sorted(name for name, data in new_db.items() if isinstance(data, dict) and data.get('excluded')),
        'ignored_runtime_tables': sorted(new_db.get('_excluded_sources', [])),
        'excluded_file_count': int(after.get('files', {}).get('excluded_file_count', 0)),
    }


def public_report(report):
    """Rebuild the export from an explicit scalar/label allowlist."""
    output = {
        'changes': [],
        'apply_config_pending': bool(report.get('apply_config_pending')),
        'setting_appeared_immediately_effective': bool(report.get('setting_appeared_immediately_effective')),
        'excluded_tables': [str(x) for x in report.get('excluded_tables', [])],
        'ignored_runtime_tables': [str(x) for x in report.get('ignored_runtime_tables', [])],
        'excluded_file_count': int(report.get('excluded_file_count', 0)),
    }
    for change in report.get('changes', []):
        item = {'source': change['source']}
        for field in ('name', 'family', 'path', 'state', 'key_shape'):
            if field in change:
                item[field] = str(change[field])
        for field in ('excluded_added', 'excluded_removed'):
            if field in change:
                item[field] = [str(x) for x in change[field]]
        if 'columns' in change:
            item['columns'] = sorted(str(x) for x in change['columns'])
        for field in ('added', 'removed', 'updated'):
            if field in change:
                item[field] = int(change[field])
        output['changes'].append(item)
    return output


def ensure_private(path, content):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    descriptor = os.open(str(path), flags, stat.S_IRUSR | stat.S_IWUSR)
    with os.fdopen(descriptor, 'wb') as target:
        target.write(content)
    os.chmod(path, 0o600)


def command_begin(args):
    case = case_paths(args.case)
    if case.exists():
        raise RuntimeError('case already exists; choose a new name or compare the existing case')
    case.mkdir(mode=0o700, parents=True)
    key = secrets.token_bytes(32)
    ensure_private(case / 'hmac.key', key)
    try:
        capture_data = capture_from_lab(key, args.module)
        capture_data['selected_module'] = args.module
        ensure_private(case / 'begin.json', canonical(capture_data))
    except Exception:
        key_path = case / 'hmac.key'
        if key_path.exists():
            key_path.unlink()
        case.rmdir()
        raise
    print('Captured bounded lab baseline for case {}.'.format(args.case))


def command_compare(args):
    case = case_paths(args.case)
    key_path = case / 'hmac.key'
    before_path = case / 'begin.json'
    if not key_path.is_file() or not before_path.is_file():
        raise RuntimeError('case has no complete begin capture')
    key = key_path.read_bytes()
    if len(key) != 32 or stat.S_IMODE(key_path.stat().st_mode) != 0o600:
        raise RuntimeError('case HMAC key is invalid or has unsafe permissions')
    before = json.loads(before_path.read_text())
    if args.module and args.module != before.get('selected_module'):
        raise RuntimeError('selected module differs from begin capture; use the same --module option')
    module_name = before.get('selected_module')
    after = capture_from_lab(key, module_name)
    report = public_report(compare(before, after))
    # No row identifiers or values are added here; output and persisted report
    # share the same strict field allowlist.
    ensure_private(case / 'report.json', canonical(report))
    (case / 'hmac.key').unlink()
    print(json.dumps(report, sort_keys=True, indent=2))


def main():
    parser = argparse.ArgumentParser(description='Docker-only, privacy-safe FreePBX coverage discovery')
    commands = parser.add_subparsers(dest='command', required=True)
    begin = commands.add_parser('begin')
    begin.add_argument('case')
    begin.add_argument('--module')
    begin.set_defaults(run=command_begin)
    comparison = commands.add_parser('compare')
    comparison.add_argument('case')
    comparison.add_argument('--module')
    comparison.set_defaults(run=command_compare)
    capture_cmd = commands.add_parser('capture', help=argparse.SUPPRESS)
    capture_cmd.add_argument('--module')

    args = parser.parse_args()
    if args.command == 'capture':
        if not Path('/.dockerenv').is_file():
            raise RuntimeError('capture is available only inside the verified Docker lab service')
        key = sys.stdin.buffer.read(33)
        if len(key) != 32:
            raise RuntimeError('capture key must be exactly 32 bytes')
        sys.stdout.write(json.dumps(capture(key, args.module), sort_keys=True, separators=(',', ':')))
        return
    args.module = safe_module_name(args.module) if args.module else None
    args.run(args)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print('coverage-discovery: {}'.format(error), file=sys.stderr)
        sys.exit(2)
