import hashlib
import hmac
import json
import os
import re
import sqlite3
import time
import traceback
import xml.etree.ElementTree as ElementTree
from pathlib import Path

import pymysql

try:
    WATCHER_VERSION = Path(__file__).with_name('VERSION').read_text().strip()
except OSError:
    WATCHER_VERSION = 'unknown'

STATE_DIR = Path(os.environ.get('STATE_DIR', '/var/lib/pendingchanges-watcher'))
OUTPUT = STATE_DIR / 'status.json'
BASELINE = STATE_DIR / 'baseline.json'
RUNTIME = STATE_DIR / 'runtime.json'
REDACTION_KEY = STATE_DIR / 'redaction.key'
FEEDBACK = STATE_DIR / 'feedback.jsonl'
FEEDBACK_MAX_EVENTS = int(os.environ.get('FEEDBACK_MAX_EVENTS', '500'))
ATTRIBUTION_LOG = Path(os.environ.get(
    'ATTRIBUTION_LOG',
    '/var/lib/asterisk/pendingchanges-attribution/requests.jsonl',
))
PROBE_INTERVAL = float(os.environ.get('PROBE_INTERVAL', '5'))
FULL_SCAN_INTERVAL = float(os.environ.get('FULL_SCAN_INTERVAL', '30'))
MODULE_SCAN_INTERVAL = float(os.environ.get('MODULE_SCAN_INTERVAL', '300'))
ROOT = Path(os.environ.get('WATCH_PATH', '/etc/asterisk'))
MODULE_ROOT = Path(os.environ.get('MODULE_PATH', '/var/www/html/admin/modules'))
ASTDB_PATH = Path(os.environ.get('ASTDB_PATH', '/var/lib/asterisk/astdb.sqlite3'))
DB_PORT = int(os.environ.get('DB_PORT', '3306'))
DB_SOCKET = os.environ.get('DB_SOCKET', '').strip() or None
# AstDB contains both FreePBX configuration-adjacent state and arbitrary
# application/runtime data.  Observe only named FreePBX families; never use a
# broad `database show` scrape as evidence that *everything* changed.
DEFAULT_ASTDB_FAMILIES = (
    'AMPUSER', 'DEVICE', 'CF', 'CFB', 'CFU', 'CFNA', 'DND', 'CW', 'FOLLOWME', 'BLKVM', 'QPENALTY', 'RINGGROUP',
    'CONFERENCE', 'TC', 'PINSETS',
)
ASTDB_FAMILIES = tuple(
    family.strip() for family in os.environ.get('ASTDB_FAMILIES', ','.join(DEFAULT_ASTDB_FAMILIES)).split(',')
    if re.fullmatch(r'[A-Za-z0-9_]+', family.strip())
)
ASTDB_MAX_ROWS = int(os.environ.get('ASTDB_MAX_ROWS', '10000'))
# This deliberately is an allowlist, not a "scan every table except..."
# policy.  A production PBX can contain multi-gigabyte CDR/CEL or add-on
# tables, and the watcher must never read them just because they exist.
DEFAULT_WATCH_TABLES = (
    'announcement', 'callback', 'callbacks', 'conferences', 'customappsreg', 'devices',
    'did', 'endpoint_extensions', 'incoming', 'extension_routes', 'extensions',
    'fax_details', 'featurecodes', 'freepbx_settings', 'globals',
    'iax', 'injected', 'ivr_details', 'ivr_entries', 'findmefollow', 'miscapps', 'miscdests', 'modules',
    # FreePBX 17 uses the singular `outbound_route_sequence` table. Retain
    # the historic plural entry for compatibility with older/restored PBXs,
    # and cover the separate pattern and route-to-trunk records as well.
    'outbound_route_email', 'outbound_route_patterns', 'outbound_route_sequence',
    'outbound_route_sequences', 'outbound_route_trunks', 'outbound_routes',
    'parkinglot', 'pinsets', 'pbxmfa_auth_via_all', 'pbxmfa_auth_via_app', 'pjsip',
    'queues_config', 'queues_details', 'queues_members', 'ringgroups', 'meetme', 'paging_config', 'paging_groups', 'sip', 'sipsettings', 'soundlang_customlangs', 'kvstore_Sipsettings',
    'kvstore_FreePBX_modules_Customappsreg',
    'recordings',
    'kvstore_FreePBX_modules_Calendar',
    'timeconditions', 'timegroups', 'timegroups_details', 'timegroups_groups',
    'trunk_dialpatterns', 'trunks', 'userman_users', 'userman_users_settings', 'users', 'zap',
)
WATCH_TABLES = tuple(
    table.strip() for table in os.environ.get('WATCH_TABLES', ','.join(DEFAULT_WATCH_TABLES)).split(',')
    if re.fullmatch(r'[A-Za-z0-9_]+', table.strip())
)
MAX_TABLE_ROWS = int(os.environ.get('MAX_TABLE_ROWS', '5000'))
# A named override permits a configuration table whose shape is understood to
# exceed the conservative general cap.  Keep this explicit: unknown tables
# must never become eligible simply because they are large.
def table_row_limits():
    limits = {}
    for item in os.environ.get('TABLE_ROW_LIMITS', 'sip=20000').split(','):
        name, separator, value = item.partition('=')
        if separator and re.fullmatch(r'[A-Za-z0-9_]+', name.strip()) and value.strip().isdigit():
            limits[name.strip()] = int(value.strip())
    return limits

TABLE_ROW_LIMITS = table_row_limits()
EXCLUDED_MODULES = {'pendingchanges'}
SENSITIVE_FIELD_MARKERS = (
    'password', 'passwd', 'secret', 'token', 'value_digest', 'pin',
    'credential', 'private_key', 'api_key', 'apikey', 'auth_key', 'authkey',
)
SENSITIVE_SEMANTIC_MARKERS = SENSITIVE_FIELD_MARKERS + (
    'pass', 'register', 'md5_cred', 'certkey',
)
SENSITIVE_SEMANTIC_SUFFIX_MARKERS = (
    'password', 'passwd', 'secret', 'token', 'credential', 'privatekey',
    'apikey', 'authkey', 'certkey', 'md5cred', 'register',
)
SENSITIVE_EXACT_NAMES = {
    'ampmgrpass', 'astmgrpass', 'ampdbpass', 'sslpass', 'certkey',
    'md5_cred', 'register', 'userpin', 'adminpin', 'secretcode',
}
SENSITIVE_VALUE_FIELDS = ('value', 'val', 'data')
SENSITIVE_SEMANTIC_FIELDS = ('module', 'keyword', 'key', 'variable', 'setting', 'option', 'name')
PROTECTED_VALUE_PREFIX = '[protected hmac-sha256:'
REDACTION_KEY_CACHE = None
# Some older Core tables lack a declared primary key.  These identifiers are
# stable logical keys used only as a fallback, so updates remain updates rather
# than misleading remove/add pairs.
NATURAL_KEY_FIELDS = ('extension', 'id', 'trunkid', 'route_id', 'account', 'grpnum', 'device', 'user', 'key')
# Core inbound routes do not declare a primary key. A DID may legitimately
# have more than one route when caller-ID matching differs, so the DID and
# caller-ID pair is the stable logical identity rather than `extension` alone.
NATURAL_KEY_FIELDS_BY_TABLE = {
    'incoming': ('cidnum', 'extension'),
}
# The legacy `sip.flags` column is an internal display/order ordinal. FreePBX
# rewrites it when an endpoint form is saved even when the option's value is
# unchanged, so including it turns a one-field edit into dozens of false
# updates. It is deliberately excluded as volatile metadata.
VOLATILE_COLUMNS = {
    'sip': {'flags'},
    # FreePBX caches signature-verification details in this blob.  Module
    # enable/disable and version are the reviewable administrative state; the
    # blob is bulky and may be refreshed without an administrator changing a
    # module's activation state.
    'modules': {'signature'},
}
# FreePBX represents an unset outbound-route time group as either SQL NULL or
# 0, depending on whether the route was created or later edited.  Both mean
# "no time group"; canonicalize that presentation detail so a reviewer sees
# the route change they made rather than a spurious companion update.
NULL_EQUIVALENT_ZERO_COLUMNS = {'outbound_routes': {'time_group_id'}}
NON_DIFF_COLUMNS = {'userman_users_settings': {'username'}}
IDENTITY_CONTEXT_FIELDS = (
    'username', 'uid', 'module', 'key', 'modulename', 'extension', 'ext', 'id',
    'account', 'grpnum', 'device', 'user', 'name', 'displayname', 'description',
    '__wc_name',
)
CONTENT_HASH_CACHE = {}
READ_ONLY_COMMANDS = {
    'authping', 'scheduler', 'navbartoogle', 'check-and-set-language',
}

def watcher_health_metadata():
    """Describe the observation cadence consumed by the FreePBX module."""
    return {
        'schema': 1,
        'expected_refresh_seconds': FULL_SCAN_INTERVAL,
        'probe_interval_seconds': PROBE_INTERVAL,
        'module_scan_interval_seconds': MODULE_SCAN_INTERVAL,
    }

ATTRIBUTION_TEXT_FIELDS = (
    'event_id', 'username', 'operation', 'method', 'script', 'display',
    'module', 'type', 'action', 'command', 'handler',
)

def request_events(limit=2000):
    """Read bounded, value-free request breadcrumbs produced by web PHP."""
    if not ATTRIBUTION_LOG.is_file():
        return []
    try:
        lines = ATTRIBUTION_LOG.read_text(errors='replace').splitlines()[-limit:]
    except OSError:
        return []
    events = []
    for line in lines:
        try:
            raw = json.loads(line)
        except (TypeError, ValueError):
            continue
        if not isinstance(raw, dict) or raw.get('schema') != 1:
            continue
        if raw.get('operation') not in ('stage', 'apply'):
            continue
        try:
            finished_at = float(raw['finished_at'])
            http_status = int(raw.get('http_status', 200))
        except (KeyError, TypeError, ValueError):
            continue
        event = {
            field: str(raw.get(field, ''))[:128]
            for field in ATTRIBUTION_TEXT_FIELDS
        }
        event.update({'finished_at': finished_at, 'http_status': http_status})
        # Older sensor versions recorded every named GET. Filter their
        # background/read-only FreePBX commands as well so an existing log
        # cannot falsely identify the account whose browser was merely open.
        if event['command'].lower() in READ_ONLY_COMMANDS:
            continue
        if event['username'] and http_status < 400:
            events.append(event)
    return sorted(events, key=lambda item: item['finished_at'])

def request_attribution(events, baseline_captured_at, pending_reload, sensor_available=True):
    """Correlate admin requests with a pending interval without claiming proof.

    FreePBX does not bind a database/AstDB mutation to an authenticated user.
    These are therefore candidate actors observed during the same interval,
    never an authoritative change audit trail.
    """
    since = float(baseline_captured_at or 0) - 2.0
    staged = [event for event in events if event['operation'] == 'stage' and event['finished_at'] >= since]
    applied = [event for event in events if event['operation'] == 'apply']
    actors = sorted({event['username'] for event in staged})
    if not pending_reload:
        confidence = 'none'
        note = 'No pending reload interval is available for actor correlation.'
        staged = []
        actors = []
    elif len(actors) == 1:
        confidence = 'likely'
        note = 'One authenticated administrator account made matching write requests during this pending interval.'
    elif len(actors) > 1:
        confidence = 'possible'
        note = 'Multiple authenticated administrator accounts made write requests during this pending interval.'
    else:
        confidence = 'unavailable'
        note = 'No matching authenticated web request was observed; the change may have come from CLI, API, automation, or an uncovered path.'
    return {
        'enabled': bool(sensor_available),
        'confidence': confidence,
        'actors': actors,
        'request_count': len(staged),
        'requests': staged[-50:],
        'last_apply': applied[-1] if applied else None,
        'note': note,
        'caveat': 'Request correlation is evidence of who may have staged work, not proof that an account caused each reported state change.',
    }

def module_request_since(events, since):
    """Return true when request metadata points to Module Admin activity."""
    fields = ('display', 'module', 'type', 'command', 'handler')
    return any(
        event['finished_at'] > since and any(
            'module' in event.get(field, '').lower() for field in fields
        )
        for event in events
    )

def change_counts(changes):
    """Return a privacy-preserving change-type summary, never row values."""
    result = {}
    for source, change in sorted(changes.items()):
        counts = {kind: len(change.get(kind, [])) for kind in ('added', 'removed', 'updated')}
        fields = sorted({field for item in change.get('updated', []) for field in item.get('fields', {})})
        if any(counts.values()):
            result[source] = {**counts, 'updated_fields': fields}
    return result

def feedback_summary(observation):
    generated = sum(1 for name in observation['file_drift'] if name.startswith('generated/'))
    modules = sum(1 for name in observation['file_drift'] if name.startswith('module/'))
    voicemail = observation.get('voicemail_drift', [])
    voicemail_fields = sorted({
        field for mailbox in voicemail for field in mailbox.get('fields', {})
    })
    return {
        'schema': 1,
        'pending_reload': observation['need_reload'],
        'database': change_counts(observation['database_drift']),
        'voicemail': {
            'added': sum(1 for item in voicemail if item.get('change') == 'added'),
            'removed': sum(1 for item in voicemail if item.get('change') == 'removed'),
            'updated': sum(1 for item in voicemail if item.get('change') == 'updated'),
            'updated_fields': voicemail_fields,
        },
        'astdb': {
            kind: len(observation['astdb_drift'].get(kind, []))
            for kind in ('added', 'removed', 'updated')
        } if observation['astdb_drift'] else {},
        'files': {'generated_count': generated, 'module_count': modules},
        'coverage_limitations': sorted({item.get('reason', 'unknown') for item in observation['coverage_limitations']}),
    }

def append_feedback(observation, previous_signature):
    """Append bounded local alpha telemetry; it is never transmitted by us."""
    summary = feedback_summary(observation)
    has_signal = bool(summary['database'] or summary['astdb'] or any(summary['files'].values()) or summary['coverage_limitations'])
    signature = json.dumps(summary, sort_keys=True, separators=(',', ':'))
    if not has_signal or signature == previous_signature:
        return previous_signature
    event = {'observed_at': observation['observed_at'], **summary}
    existing = FEEDBACK.read_text().splitlines() if FEEDBACK.exists() else []
    existing.append(json.dumps(event, sort_keys=True, separators=(',', ':')))
    FEEDBACK.write_text('\n'.join(existing[-FEEDBACK_MAX_EVENTS:]) + '\n')
    os.chmod(FEEDBACK, 0o600)
    return signature

def content_digest(path):
    """Hash changed file content once; unchanged files are not re-read each poll."""
    stat = path.stat()
    cache_key = str(path)
    fingerprint = (stat.st_mtime_ns, stat.st_size, stat.st_ino)
    cached = CONTENT_HASH_CACHE.get(cache_key)
    if cached and cached[0] == fingerprint:
        return cached[1]
    digest_builder = hashlib.sha256()
    with path.open('rb') as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b''):
            digest_builder.update(chunk)
    digest = digest_builder.hexdigest()
    CONTENT_HASH_CACHE[cache_key] = (fingerprint, digest)
    return digest

def digest_files(cached_module_files=None):
    files = {
        f'generated/{p.name}': content_digest(p)
        for p in sorted(ROOT.glob('*.conf')) if p.is_file()
    }
    if cached_module_files is not None:
        files.update(cached_module_files)
        return files
    # Normal Module Admin installs change the modules table and the module's
    # release markers. Hash those markers rather than recursively walking
    # dependency trees such as UCP/PM2 node_modules. FreePBX's own module
    # signature verifier remains responsible for exhaustive file-integrity
    # checking; this watcher reports release/update evidence, not a duplicate
    # tamper audit. Module-owned files are excluded.
    if MODULE_ROOT.is_dir():
        for module in sorted(MODULE_ROOT.iterdir()):
            if not module.is_dir() or module.name in EXCLUDED_MODULES:
                continue
            digest = hashlib.sha256()
            markers = [module / name for name in ('module.xml', 'module.sig')]
            present = [path for path in markers if path.is_file()]
            if not present:
                continue
            for path in present:
                digest.update(path.name.encode())
                digest.update(bytes.fromhex(content_digest(path)))
            files[f'module/{module.name}'] = digest.hexdigest()
    return files

def voicemail_snapshot(config_path=None):
    """Parse mailbox records without ever treating the password as display data."""
    path = Path(config_path) if config_path else ROOT / 'voicemail.conf'
    if not path.is_file():
        return {}
    records = {}
    context = None
    for line in path.read_text(errors='replace').splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(('#', ';')):
            continue
        section = re.fullmatch(r'\[([^]]+)\]', stripped)
        if section:
            candidate = section.group(1).strip()
            context = candidate if re.fullmatch(r'[A-Za-z0-9_.@-]{1,80}', candidate) else None
            continue
        if context in (None, 'general', 'zonemessages', 'pbxaliases', 'device') or '=' not in stripped:
            continue
        mailbox, separator, raw = stripped.partition('=>')
        if not separator:
            mailbox, separator, raw = stripped.partition('=')
        if not separator:
            continue
        mailbox = mailbox.strip()
        if not re.fullmatch(r'[0-9]{1,32}(?:@[A-Za-z0-9_.-]{1,64})?', mailbox):
            continue
        parts = raw.split(',', 4)
        if len(parts) < 4:
            continue
        def value(item):
            item = item.strip()
            if len(item) >= 2 and item[0] == item[-1] and item[0] in ('"', "'"):
                return item[1:-1]
            return item
        options = {}
        if len(parts) == 5:
            for option in re.split(r'[|,]', parts[4]):
                name, equals, option_value = option.partition('=')
                name = name.strip().lower()
                if name and re.fullmatch(r'[A-Za-z0-9_.-]{1,80}', name):
                    options[name] = value(option_value) if equals else ''
        record_key = context + '/' + mailbox
        records[record_key] = {
            'context': context,
            'mailbox': mailbox,
            'password': value(parts[0]),
            'name': value(parts[1]),
            # FreePBX replaces commas with pipes while writing these two
            # address fields and reverses that translation when it reads the
            # mailbox back for the form.
            'email': value(parts[2]).replace('|', ','),
            'pager': value(parts[3]).replace('|', ','),
            'options': options,
        }
    return records

def protect_voicemail_snapshot(records):
    protected = {}
    for mailbox, record in records.items():
        safe = dict(record)
        safe['password'] = protect_value(record.get('password', ''))
        safe_options = {}
        for name, option_value in record.get('options', {}).items():
            if any(marker in name.lower() for marker in SENSITIVE_SEMANTIC_MARKERS):
                safe_options[name] = protect_value(option_value)
            else:
                safe_options[name] = option_value
        safe['options'] = safe_options
        protected[mailbox] = safe
    return protected

def voicemail_public_value(field, value):
    if field == 'password' or (isinstance(value, str) and value.startswith(PROTECTED_VALUE_PREFIX)):
        return 'protected value changed'
    return value

def voicemail_diff(before, after):
    """Return mailbox-scoped semantic changes with protected fields collapsed."""
    changes = []
    for record_key in sorted(set(before) | set(after)):
        old = before.get(record_key)
        new = after.get(record_key)
        identity = new if new is not None else old
        mailbox = identity.get('mailbox', record_key)
        context = identity.get('context', '')
        if old is None:
            fields = {name: {'before': None, 'after': voicemail_public_value(name, value)}
                      for name, value in new.items()
                      if name in ('name', 'email', 'pager')}
            fields['password'] = {'before': None, 'after': 'protected value changed'}
            for option, value in new.get('options', {}).items():
                fields['options.' + option] = {'before': None, 'after': voicemail_public_value(option, value)}
            changes.append({'mailbox': mailbox, 'context': context, 'change': 'added', 'fields': fields})
            continue
        if new is None:
            fields = {name: {'before': voicemail_public_value(name, value), 'after': None}
                      for name, value in old.items()
                      if name in ('name', 'email', 'pager')}
            fields['password'] = {'before': 'protected value changed', 'after': None}
            for option, value in old.get('options', {}).items():
                fields['options.' + option] = {'before': voicemail_public_value(option, value), 'after': None}
            changes.append({'mailbox': mailbox, 'context': context, 'change': 'removed', 'fields': fields})
            continue
        fields = {}
        for name in ('password', 'name', 'email', 'pager'):
            if old.get(name) != new.get(name):
                fields[name] = {
                    'before': voicemail_public_value(name, old.get(name)),
                    'after': voicemail_public_value(name, new.get(name)),
                }
        old_options, new_options = old.get('options', {}), new.get('options', {})
        for name in sorted(set(old_options) | set(new_options)):
            if old_options.get(name) != new_options.get(name):
                fields['options.' + name] = {
                    'before': voicemail_public_value(name, old_options.get(name)),
                    'after': voicemail_public_value(name, new_options.get(name)),
                }
        if fields:
            changes.append({'mailbox': mailbox, 'context': context, 'change': 'updated', 'fields': fields})
    return changes

def clean(value):
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)

def column(item, name, index):
    """Read either PyMySQL's DictCursor row or a tuple used by unit fakes."""
    return item[name] if isinstance(item, dict) else item[index]

def primary_key(cursor, table):
    # FreePBX kvstore rows have an `id` column that is commonly blank.  Their
    # meaningful identity is the setting key; using the blank id would merge
    # unrelated SIP/PJSIP settings into one false update.
    if table == 'kvstore_FreePBX_modules_Customappsreg':
        return ['id', 'key']
    if table.startswith('kvstore_'):
        cursor.execute(f"SHOW COLUMNS FROM `{table}`")
        columns = {column(item, 'Field', 0) for item in cursor.fetchall()}
        if 'key' in columns:
            return ['key']
    # The numeric row id is an implementation detail.  Using the stable module
    # name makes an enable/disable change read as `parkpro`, not `120`.
    if table == 'modules':
        return ['modulename']
    cursor.execute(f"SHOW KEYS FROM `{table}` WHERE Key_name = 'PRIMARY'")
    fields = sorted(cursor.fetchall(), key=lambda item: column(item, 'Seq_in_index', 3))
    if fields:
        return [column(field, 'Column_name', 4) for field in fields]
    # Several legacy FreePBX tables have no declared primary key even though a
    # stable logical identifier exists. Without this, editing an extension is
    # incorrectly presented as one removal plus one addition.
    cursor.execute(f"SHOW COLUMNS FROM `{table}`")
    columns = {column(item, 'Field', 0) for item in cursor.fetchall()}
    table_fields = NATURAL_KEY_FIELDS_BY_TABLE.get(table, NATURAL_KEY_FIELDS)
    return [field for field in table_fields if field in columns]

def row_key(row, fields):
    if fields:
        return '|'.join(str(row.get(field, '')) for field in fields)
    return json.dumps(row, sort_keys=True, separators=(',', ':'))

def module_display_name(rawname):
    """Return bounded local administrator-facing metadata from module.xml."""
    rawname = str(rawname or '')
    if not re.fullmatch(r'[a-z][a-z0-9_-]{0,63}', rawname):
        return ''
    path = MODULE_ROOT / rawname / 'module.xml'
    try:
        if not path.is_file() or path.stat().st_size > 1024 * 1024:
            return ''
        root = ElementTree.fromstring(path.read_bytes())
    except (OSError, ElementTree.ParseError):
        return ''
    name = str(root.findtext('name') or '').strip()
    return name[:160] if name else ''

def snapshot_rows(cursor, table):
    # `sip` is a normal FreePBX configuration table despite its historic
    # name.  Its rows identify an endpoint, option, and option value.  Capture
    # that structure so a review can explain *which* setting changed.  The
    # public status document is redacted below; the private baseline retains
    # only keyed fingerprints for sensitive values needed for comparison.
    if table == 'userman_users_settings':
        cursor.execute(
            "SELECT s.*, u.username FROM `userman_users_settings` s "
            "LEFT JOIN `userman_users` u ON u.id = s.uid"
        )
    elif table == 'modules':
        cursor.execute("SELECT * FROM `modules` WHERE `modulename` <> 'pendingchanges'")
    elif table == CALENDAR_TABLE:
        # Calendar shares a KVStore table with serialized remote credentials,
        # iCalendar event blobs, and caches. Read only local calendar metadata
        # rows; never fetch the event/cache groups into the watcher process.
        cursor.execute(
            "SELECT * FROM `{}` WHERE `id`='calendars' AND `type`='json-arr' "
            "AND `val` REGEXP '\"type\"[[:space:]]*:[[:space:]]*\"local\"'".format(table)
        )
    else:
        cursor.execute(f"SELECT * FROM `{table}`")
    volatile = VOLATILE_COLUMNS.get(table, set())
    normalized = []
    zero_columns = NULL_EQUIVALENT_ZERO_COLUMNS.get(table, set())
    for item in cursor.fetchall():
        row = {}
        for key, value in item.items():
            if key in volatile:
                continue
            if table == 'userman_users_settings' and key == 'val' and isinstance(value, (bytes, bytearray)):
                value = value.decode('utf-8', 'replace')
            row[key] = clean(value)
        # Customappsreg's next-ID allocator is module bookkeeping, not a
        # Custom Destination record. Its monotonic counter is intentionally
        # excluded from drift; destination rows remain covered below.
        if table == 'kvstore_FreePBX_modules_Customappsreg' and row.get('id') == 'noid' and row.get('key') == 'currentid':
            continue
        for key in zero_columns:
            if row.get(key) in (None, 0, '0'):
                row[key] = None
        if table == 'modules':
            row['__wc_name'] = module_display_name(row.get('modulename'))
        normalized.append(row)
    return normalized

def semantic_name_sensitive(value):
    """Recognize secret-like setting names without matching words such as secretary."""
    normalized = str(value or '').lower()
    compact = re.sub(r'[^a-z0-9]', '', normalized)
    exact = {re.sub(r'[^a-z0-9]', '', marker) for marker in SENSITIVE_EXACT_NAMES}
    leaf = re.sub(r'[^a-z0-9]', '', normalized.rstrip('/').split('/')[-1])
    if compact in exact or leaf in exact:
        return True
    if any(compact.endswith(marker) for marker in SENSITIVE_SEMANTIC_SUFFIX_MARKERS):
        return True
    return any(re.search(r'(^|[_.|/\s\-]){}($|[_.|/\s\-])'.format(re.escape(marker)), normalized)
               for marker in SENSITIVE_SEMANTIC_MARKERS)

def sensitive_field(field, row=None):
    name = field.lower()
    if name in SENSITIVE_EXACT_NAMES or name == 'pass' or name.endswith('_cred'):
        return True
    if any(marker in name for marker in SENSITIVE_FIELD_MARKERS):
        return True
    # Avoid treating innocent field names such as `keyword` as a secret while
    # still protecting conventional API/private-key columns.
    if name.endswith('_key') or name.startswith('key_'):
        return True
    # Several FreePBX schemas put the sensitive setting name in one column and
    # its material in a generic value/val/data column.
    if name in SENSITIVE_VALUE_FIELDS and row:
        return any(
            semantic_name_sensitive(row.get(key, ''))
            for key in SENSITIVE_SEMANTIC_FIELDS
        )
    return False

def redaction_key():
    """Return a stable local key used only for non-reversible baseline fingerprints."""
    global REDACTION_KEY_CACHE
    if REDACTION_KEY_CACHE is not None:
        return REDACTION_KEY_CACHE
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    try:
        encoded = REDACTION_KEY.read_text().strip()
    except FileNotFoundError:
        key = os.urandom(32)
        try:
            descriptor = os.open(str(REDACTION_KEY), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            encoded = REDACTION_KEY.read_text().strip()
            if not re.fullmatch(r'[a-f0-9]{64}', encoded):
                raise RuntimeError(
                    'WhatChanged redaction key is invalid; preserve it and follow the documented key recovery procedure'
                )
            key = bytes.fromhex(encoded)
        else:
            with os.fdopen(descriptor, 'w') as destination:
                destination.write(key.hex() + '\n')
            os.chmod(REDACTION_KEY, 0o600)
    except OSError as error:
        raise RuntimeError('WhatChanged redaction key cannot be read: {}'.format(error))
    else:
        if not re.fullmatch(r'[a-f0-9]{64}', encoded):
            raise RuntimeError(
                'WhatChanged redaction key is invalid; preserve it and follow the documented key recovery procedure'
            )
        key = bytes.fromhex(encoded)
    try:
        # Early watcher builds could leave an otherwise valid key group/world
        # readable. Repair that upgrade state before using the key; inability
        # to restore the owner-only boundary must degrade watcher health rather
        # than silently continuing with exposed fingerprint material.
        os.chmod(REDACTION_KEY, 0o600)
    except OSError as error:
        raise RuntimeError('WhatChanged redaction key permissions cannot be secured: {}'.format(error))
    if len(key) < 32:
        raise RuntimeError('WhatChanged redaction key is invalid')
    REDACTION_KEY_CACHE = key
    return key

def observation_message(baseline_provenance, need_reload, database_drift, astdb_drift, file_drift):
    if baseline_provenance.get('state') == 'uncertain':
        return 'Baseline provenance is uncertain after a watcher interruption; reported drift may span an Apply Config.'
    has_drift = bool(database_drift or astdb_drift or file_drift)
    if need_reload and not has_drift:
        return 'Reload requested; origin unavailable.'
    if need_reload:
        return 'Configuration drift detected since the applied baseline.'
    if astdb_drift and not database_drift and not file_drift:
        return 'Immediate Asterisk state drift detected; it may already be effective.'
    if has_drift:
        return 'Observed configuration drift exists without a pending reload; it may already be effective or out of band.'
    return 'No pending reload or observed drift.'

def protect_value(value):
    if isinstance(value, str) and value.startswith(PROTECTED_VALUE_PREFIX):
        return value
    encoded = json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
    digest = hmac.new(redaction_key(), encoded, hashlib.sha256).hexdigest()
    return '{}{}]'.format(PROTECTED_VALUE_PREFIX, digest)

def protect_astdb_row(row):
    """HMAC PIN Set IDs and PIN-bearing keys before private baseline storage."""
    if str(row.get('key', '')).startswith('/PINSETS/'):
        return {
            field: protect_value(value) if field in ('key', 'value') else value
            for field, value in row.items()
        }
    return protect_row(row, 'astdb')

PAGING_PROTECTED_COLUMNS = {
    'paging_config': frozenset(('page_group', 'announcement')),
    'paging_groups': frozenset(('page_number', 'ext')),
}
PINSETS_PROTECTED_COLUMNS = {
    'pinsets': frozenset(('pinsets_id', 'passwords')),
}
SOUNDLANG_PROTECTED_COLUMNS = {
    # The custom language code is an identifier used in generated media paths;
    # expose only the administrator-facing description in watcher evidence.
    'soundlang_customlangs': frozenset(('id', 'language')),
}
OUTBOUND_ROUTE_EMAIL_PROTECTED_COLUMNS = frozenset((
    'emailfrom', 'emailto', 'emailsubject', 'emailbody',
))
TRUNK_PROTECTED_COLUMNS = frozenset(('channelid', 'outcid'))
CUSTOMAPPSREG_TABLE = 'kvstore_FreePBX_modules_Customappsreg'
CALENDAR_TABLE = 'kvstore_FreePBX_modules_Calendar'


def protect_calendar_row(row):
    """HMAC the serialized calendar record and expose only safe Local metadata."""
    protected = dict(row)
    payload = None
    if str(row.get('id', '')) == 'calendars' and row.get('type') == 'json-arr':
        try:
            decoded = json.loads(row.get('val') or '')
            if isinstance(decoded, dict) and decoded.get('type') == 'local':
                payload = decoded
        except (TypeError, ValueError):
            payload = None
    for field in ('key', 'val'):
        value = row.get(field)
        protected[field] = protect_value(value) if value not in (None, '') else value
    # `id=calendars` is a KVStore group name, not a calendar identifier.
    # Unknown columns are protected by default rather than copied to baseline.
    for field in row:
        if field not in ('key', 'val', 'id', 'type'):
            value = row.get(field)
            protected[field] = protect_value(value) if value not in (None, '') else value
    if payload is not None:
        protected['__wc_name'] = str(payload.get('name') or '')
        protected['__wc_description'] = str(payload.get('description') or '')
        protected['__wc_type'] = 'Local'
        protected['__wc_timezone'] = protect_value(payload.get('timezone')) if payload.get('timezone') not in (None, '') else None
        extra = {key: value for key, value in payload.items()
                 if key not in ('name', 'description', 'type', 'timezone')}
        protected['__wc_other'] = protect_value(extra) if extra else None
    return protected

def protect_customappsreg_row(row):
    """Keep only safe destination semantics; HMAC IDs, targets, and free text."""
    protected = dict(row)
    payload = None
    if str(row.get('id', '')) == 'dests' and row.get('type') == 'json-arr':
        try:
            decoded = json.loads(row.get('val') or '')
            payload = decoded if isinstance(decoded, dict) else None
        except (TypeError, ValueError):
            payload = None
    protected['key'] = protect_value(row.get('key')) if row.get('key') not in (None, '') else row.get('key')
    protected['id'] = protect_value(row.get('id')) if row.get('id') not in (None, '') else row.get('id')
    protected['val'] = protect_value(row.get('val')) if row.get('val') not in (None, '') else row.get('val')
    if payload is not None:
        protected['__wc_description'] = str(payload.get('description') or '')
        protected['__wc_return'] = 'Yes' if str(payload.get('destret', '')).lower() in ('1', 'true', 'yes') else 'No'
        for field in ('target', 'dest', 'notes'):
            value = payload.get(field)
            protected['__wc_' + field] = protect_value(value) if value not in (None, '') else None
    return protected

def protect_row(row, table=None):
    if table == CUSTOMAPPSREG_TABLE:
        return protect_customappsreg_row(row)
    if table == CALENDAR_TABLE:
        return protect_calendar_row(row)
    return {
        field: protect_value(value)
        if sensitive_field(field, row)
        or field in PAGING_PROTECTED_COLUMNS.get(table, ())
        or field in PINSETS_PROTECTED_COLUMNS.get(table, ())
        or field in SOUNDLANG_PROTECTED_COLUMNS.get(table, ())
        or (table == 'outbound_route_email' and field in OUTBOUND_ROUTE_EMAIL_PROTECTED_COLUMNS)
        or (table == 'trunks' and field in TRUNK_PROTECTED_COLUMNS)
        else value
        for field, value in row.items()
    }

def protect_table_snapshot(snapshot):
    protected = {}
    for table, table_data in snapshot.items():
        keys = table_data.get('keys', [])
        rows = {}
        for row in table_data.get('rows', {}).values():
            safe_row = protect_row(row, table)
            rows[row_key(safe_row, keys)] = safe_row
        protected[table] = {'keys': keys, 'rows': rows}
    return protected

def protect_state(state):
    """Remove raw sensitive values before state can be persisted as a baseline."""
    protected = dict(state)
    protected['tables'] = protect_table_snapshot(state.get('tables', {}))
    astdb = state.get('astdb', {'keys': ['key'], 'rows': {}, 'limitations': []})
    protected_astdb = dict(astdb)
    protected_astdb['rows'] = {}
    for row in astdb.get('rows', {}).values():
        safe_row = protect_astdb_row(row)
        protected_astdb['rows'][row_key(safe_row, astdb.get('keys', ['key']))] = safe_row
    protected['astdb'] = protected_astdb
    return protected

def database_connection_parameters():
    parameters = {
        'host': os.environ['DB_HOST'], 'port': DB_PORT,
        'user': os.environ['DB_USER'], 'password': os.environ['DB_PASSWORD'],
        'database': os.environ['DB_NAME'],
        'cursorclass': pymysql.cursors.DictCursor,
    }
    if DB_SOCKET:
        parameters['unix_socket'] = DB_SOCKET
    return parameters


def probe_unlisted_table(cursor, table):
    """Classify a table hidden from SHOW TABLES without overstating certainty.

    A schema-wide account receives 1146 for an absent table. A table-scoped
    account receives 1142 both when the table is absent and when it exists but
    lacks a grant, so that outcome must remain explicitly ambiguous.
    """
    try:
        cursor.execute("SELECT 1 FROM `{}` LIMIT 0".format(table))
    except pymysql.MySQLError as error:
        code = error.args[0] if error.args else None
        if code == 1146:
            return 'absent'
        if code in (1044, 1045, 1142):
            return 'ambiguous'
        raise
    return 'readable'


def table_visibility_limitations(ambiguous_tables, baseline_readable):
    """Explain hidden optional sources without claiming that they exist."""
    ambiguous = set(ambiguous_tables)
    previously_readable = ambiguous.intersection(baseline_readable)
    never_readable = ambiguous.difference(previously_readable)
    remedy = (
        'If these tables should exist, run: sudo '
        '{}/pendingchanges/bin/install-watcher'.format(MODULE_ROOT)
    )
    limitations = []
    if previously_readable:
        limitations.append({
            'reason': 'table_visibility_regressed',
            'tables': sorted(previously_readable),
            'remedy': remedy,
        })
    if never_readable:
        limitations.append({
            'reason': 'optional_table_visibility_unknown',
            'tables': sorted(never_readable),
            'remedy': remedy,
        })
    return limitations


def database_snapshot():
    connection = pymysql.connect(**database_connection_parameters())
    with connection.cursor() as cursor:
        cursor.execute("SELECT value FROM admin WHERE variable = 'need_reload'")
        row = cursor.fetchone()
        cursor.execute("SHOW TABLES")
        tables = {column(item, next(iter(item)) if isinstance(item, dict) else '', 0) for item in cursor.fetchall()}
        snapshot = {}
        limitations = []
        readable_tables = []
        ambiguous_tables = []
        for table in WATCH_TABLES:
            if table not in tables:
                visibility = probe_unlisted_table(cursor, table)
                if visibility == 'ambiguous':
                    ambiguous_tables.append(table)
                if visibility != 'readable':
                    continue
            readable_tables.append(table)
            if table == CALENDAR_TABLE:
                cursor.execute(
                    "SELECT COUNT(*) AS row_count FROM `{}` WHERE `id`='calendars' "
                    "AND `type`='json-arr' "
                    "AND `val` REGEXP '\"type\"[[:space:]]*:[[:space:]]*\"local\"'".format(table)
                )
            else:
                cursor.execute(f"SELECT COUNT(*) AS row_count FROM `{table}`")
            row_count = int(column(cursor.fetchone(), 'row_count', 0))
            row_limit = TABLE_ROW_LIMITS.get(table, MAX_TABLE_ROWS)
            if row_count > row_limit:
                limitations.append({
                    'table': table,
                    'reason': 'table_row_limit' if table in TABLE_ROW_LIMITS else 'row_limit',
                    'rows': row_count,
                    'limit': row_limit,
                })
                continue
            rows = snapshot_rows(cursor, table)
            keys = primary_key(cursor, table)
            snapshot[table] = {'keys': keys, 'rows': {row_key(item, keys): item for item in rows}}
    connection.close()
    value = column(row, 'value', 0) if row else None
    return {
        'need_reload': bool(value == 'true'),
        'tables': snapshot,
        'limitations': limitations,
        'readable_tables': readable_tables,
        'ambiguous_tables': ambiguous_tables,
    }

def reload_requested():
    """Read only FreePBX's lightweight global reload flag."""
    connection = pymysql.connect(**database_connection_parameters())
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT value FROM admin WHERE variable = 'need_reload'")
            row = cursor.fetchone()
    finally:
        connection.close()
    value = column(row, 'value', 0) if row else None
    return value == 'true'

def attribution_log_mtime():
    try:
        return ATTRIBUTION_LOG.stat().st_mtime_ns
    except OSError:
        return 0

def observation_due(last_observation, now, previous_reload, current_reload,
                    previous_request_mtime, current_request_mtime):
    """Decide whether the expensive bounded state snapshot is needed."""
    if last_observation is None:
        return True
    if current_reload != previous_reload:
        return True
    if current_request_mtime != previous_request_mtime:
        return True
    return now - last_observation >= FULL_SCAN_INTERVAL

def astdb_snapshot():
    """Capture bounded, named AstDB families without asking Asterisk to mutate state.

    A number of FreePBX settings are written immediately on form submit rather
    than on Apply Config.  AstDB is SQLite on current Asterisk, so opening it
    read-only gives the watcher a separate, explicitly scoped evidence stream.
    """
    if not ASTDB_PATH.is_file():
        return {'keys': ['key'], 'rows': {}, 'limitations': [{'reason': 'astdb_unavailable'}]}
    connection = sqlite3.connect(f'{ASTDB_PATH.resolve().as_uri()}?mode=ro', uri=True)
    try:
        clauses = ' OR '.join('key LIKE ?' for _ in ASTDB_FAMILIES)
        if not clauses:
            return {'keys': ['key'], 'rows': {}, 'limitations': [{'reason': 'astdb_no_families'}]}
        rows = connection.execute(
            f'SELECT key, value FROM astdb WHERE {clauses} ORDER BY key LIMIT ?',
            tuple(f'/{family}/%' for family in ASTDB_FAMILIES) + (ASTDB_MAX_ROWS + 1,),
        ).fetchall()
    except sqlite3.Error as error:
        return {'keys': ['key'], 'rows': {}, 'limitations': [{'reason': 'astdb_read_error', 'detail': str(error)}]}
    finally:
        connection.close()
    if len(rows) > ASTDB_MAX_ROWS:
        return {
            'keys': ['key'], 'rows': {},
            'limitations': [{'reason': 'astdb_row_limit', 'rows': len(rows) - 1, 'limit': ASTDB_MAX_ROWS}],
        }
    values = {}
    for key, value in rows:
        row = {'key': key, 'value': value}
        if key.startswith('/PINSETS/'):
            row['family'] = 'PINSETS'
        values[key] = row
    return {'keys': ['key'], 'rows': values, 'limitations': []}

def redact(field, value, row=None):
    if isinstance(value, str) and PROTECTED_VALUE_PREFIX in value:
        return '[redacted]'
    return '[redacted]' if sensitive_field(field, row) else value

CALLBACK_PROTECTED_COLUMNS = frozenset(('callback_id', 'callbacknum', 'callerid', 'destination', 'deptname'))
ANNOUNCEMENT_PROTECTED_COLUMNS = frozenset(('announcement_id', 'recording_id', 'post_dest', 'repeat_msg'))
def redact_table_value(table, field, value, row=None):
    if table == CALENDAR_TABLE:
        if field in ('key', 'val'):
            return '[redacted]' if value not in (None, '') else value
        if field == '__wc_name':
            return str(value or '')
        if field == '__wc_description':
            return str(value or '')
        if field == '__wc_type':
            return value if value == 'Local' else '[redacted]'
        if field.startswith('__wc_'):
            return 'protected value changed' if value not in (None, '') else value
    if table == CUSTOMAPPSREG_TABLE:
        if field in ('key', 'id', 'val'):
            return '[redacted]' if value not in (None, '') else value
        if field == '__wc_description':
            return str(value or '')
        if field == '__wc_return':
            return value if value in ('Yes', 'No') else '[redacted]'
        if field.startswith('__wc_'):
            return 'protected value changed' if value not in (None, '') else value
    if table == 'callback' and field in CALLBACK_PROTECTED_COLUMNS:
        # Preserve the absence of a protected value so the presentation can
        # distinguish an empty field from a value that exists but is hidden.
        return value if value in (None, '') else '[redacted]'
    if table == 'announcement' and field in ANNOUNCEMENT_PROTECTED_COLUMNS:
        # Announcement and media IDs plus the raw post-playback dial string
        # identify PBX routing or media. Keep empty values distinguishable.
        return value if value in (None, '') else '[redacted]'
    if field in PAGING_PROTECTED_COLUMNS.get(table, ()):
        return value if value in (None, '') else '[redacted]'
    if field in PINSETS_PROTECTED_COLUMNS.get(table, ()):
        return value if value in (None, '') else '[redacted]'
    if field in SOUNDLANG_PROTECTED_COLUMNS.get(table, ()):
        return value if value in (None, '') else '[redacted]'
    if table == 'outbound_route_email' and field in OUTBOUND_ROUTE_EMAIL_PROTECTED_COLUMNS:
        return value if value in (None, '') else '[redacted]'
    if table == 'trunks' and field in TRUNK_PROTECTED_COLUMNS:
        return value if value in (None, '') else '[redacted]'
    return redact(field, value, row)

def redact_row(row, table=None):
    return {field: redact_table_value(table, field, value, row) for field, value in row.items()}

def database_diff(before, after):
    diff = {}
    for table in sorted(set(before).union(after)):
        old_rows = before.get(table, {'rows': {}})['rows']
        new_rows = after.get(table, {'rows': {}})['rows']
        # `status.json` is intentionally readable by the FreePBX web user;
        # never publish raw credentials from the private baseline there.
        added = [redact_row(new_rows[key], table) for key in new_rows.keys() - old_rows.keys()]
        removed = [redact_row(old_rows[key], table) for key in old_rows.keys() - new_rows.keys()]
        updated = []
        for key in old_rows.keys() & new_rows.keys():
            ignored = NON_DIFF_COLUMNS.get(table, set())
            if table == CUSTOMAPPSREG_TABLE:
                ignored = set(ignored).union({'val'})
            if table == CALENDAR_TABLE:
                ignored = set(ignored).union({'val'})
            changed = {field: {'before': redact_table_value(table, field, old_rows[key].get(field), old_rows[key]), 'after': redact_table_value(table, field, new_rows[key].get(field), new_rows[key])}
                       for field in old_rows[key].keys() | new_rows[key].keys()
                       if field not in ignored and old_rows[key].get(field) != new_rows[key].get(field)}
            if changed:
                identity = {
                    field: redact_table_value(table, field, new_rows[key].get(field), new_rows[key])
                    for field in IDENTITY_CONTEXT_FIELDS
                    if field in new_rows[key] and new_rows[key].get(field) not in (None, '')
                }
                if table == 'astdb' and new_rows[key].get('family') == 'PINSETS':
                    identity['family'] = 'PINSETS'
                public_key = '[redacted]' if table in ('callback', 'announcement') or PROTECTED_VALUE_PREFIX in key else key
                entry = {'key': public_key, 'fields': changed}
                if identity:
                    entry['identity'] = identity
                updated.append(entry)
        if added or removed or updated:
            diff[table] = {'added': added, 'removed': removed, 'updated': updated}
    return diff

def without_module_owned_rows(tables):
    """Remove this observer's module row from old and new snapshot formats.

    Older baselines may contain the row because module-table coverage predates
    this exclusion. Filtering both sides prevents an observer upgrade from
    appearing as an administrator's pending PBX change.
    """
    filtered = dict(tables)
    modules = tables.get('modules')
    if modules:
        rows = {
            key: row for key, row in modules.get('rows', {}).items()
            if row.get('modulename') not in EXCLUDED_MODULES
        }
        filtered['modules'] = {**modules, 'rows': rows}
    return filtered

def astdb_diff(before, after):
    return database_diff({'astdb': before}, {'astdb': after}).get('astdb', {})

def file_diff(before, after):
    result = {}
    for name in sorted(set(before).union(after)):
        if before.get(name) == after.get(name):
            continue
        result[name] = {'before': before.get(name), 'after': after.get(name)}
    return result

def comparable_tables(baseline, current, scope_changed, pending_reload,
        newly_readable=None, unreadable=None, removed_from_configuration=None,
        coverage_regressed=False):
    """Avoid calling newly enabled coverage a pending administrator change.

    A watcher upgrade may add tables while FreePBX already has Apply Config
    pending.  Those rows have no old baseline, so a normal comparison would
    misleadingly show the entire existing table as newly added.  Keep the
    proven old scope comparable until the pending work is applied; the next
    clean baseline then begins coverage for the new tables.
    """
    ignored = set(unreadable or ()).union(removed_from_configuration or ())
    baseline = {table: value for table, value in baseline.items() if table not in ignored}
    current = {table: value for table, value in current.items() if table not in ignored}
    if not (scope_changed and (pending_reload or coverage_regressed)):
        return baseline, current, []
    added_coverage = set(current).difference(baseline)
    if newly_readable is not None:
        added_coverage.update(newly_readable)
    added_coverage.difference_update(ignored)
    return (
        baseline,
        {
            table: value for table, value in current.items()
            if table not in added_coverage
        },
        sorted(added_coverage),
    )


def clean_scope_refresh_allowed(previous_scope, current_scope,
        previous_readable_fallback=()):
    """Allow clean scope upgrades, but never normalize lost table visibility."""
    previous_without_readable = dict(previous_scope)
    current_without_readable = dict(current_scope)
    previous_readable = set(previous_without_readable.pop(
        'readable_tables', previous_readable_fallback))
    current_readable = set(current_without_readable.pop('readable_tables', ()))
    current_configured = set(current_without_readable.get('watch_tables', ()))
    retained_previous = previous_readable.intersection(current_configured)
    if not retained_previous.issubset(current_readable):
        return False
    if previous_without_readable != current_without_readable:
        return True
    return previous_readable.issubset(current_readable)


def previous_scope_state_matches(baseline, current):
    """Prove that a clean scope upgrade preserves every prior evidence stream.

    A watcher payload upgrade changes the scope fingerprint by definition. On
    restart that must not make an otherwise unchanged, clean PBX permanently
    uncertain. Tables and generated/module file digests always predate the new
    semantic source, while optional AstDB or voicemail streams are compared
    only when the prior baseline already declared the same representation.
    """
    baseline_tables = baseline.get('tables', {})
    current_tables = current.get('tables', {})
    old_module_metadata = baseline.get('scope', {}).get('module_metadata_scope')
    new_module_metadata = current.get('scope', {}).get('module_metadata_scope')
    if not old_module_metadata and new_module_metadata == 'display_name_v1':
        current_tables = dict(current_tables)
        modules = current_tables.get('modules')
        if modules:
            modules = dict(modules)
            modules['rows'] = {
                key: {field: value for field, value in row.items() if field != '__wc_name'}
                for key, row in modules.get('rows', {}).items()
            }
            current_tables['modules'] = modules
    if baseline_tables != current_tables:
        return False
    if baseline.get('files', {}) != current.get('files', {}):
        return False
    if 'astdb' in baseline and baseline.get('astdb') != current.get('astdb'):
        return False
    old_parser = baseline.get('scope', {}).get('voicemail_semantic_parser')
    new_parser = current.get('scope', {}).get('voicemail_semantic_parser')
    if old_parser and old_parser == new_parser:
        if baseline.get('voicemail', {}) != current.get('voicemail', {}):
            return False
    return True

def comparable_astdb(baseline, current_state, scope_changed, pending_reload):
    """Compare private baseline fingerprints with the protected current state."""
    deferred = scope_changed and pending_reload and 'astdb' not in baseline
    if deferred:
        return {}, True
    return astdb_diff(
        baseline.get('astdb', {'keys': ['key'], 'rows': {}}),
        current_state['astdb'],
    ), False

def publish(payload):
    # The polling service may be joined by a one-shot diagnostic invocation.
    # A shared `status.tmp` name lets one writer rename the other writer's
    # temporary file away, crashing the loser. PID-scoped siblings retain the
    # atomic-replace property without that collision.
    temporary = OUTPUT.with_name(f'.{OUTPUT.name}.{os.getpid()}.tmp')
    temporary.write_text(json.dumps(payload, sort_keys=True))
    os.chmod(temporary, 0o644)
    temporary.replace(OUTPUT)

def save_json_private(path, payload):
    temporary = path.with_name('.{}.{}.tmp'.format(path.name, os.getpid()))
    temporary.write_text(json.dumps(payload, sort_keys=True))
    os.chmod(temporary, 0o600)
    temporary.replace(path)

def save_baseline(state, captured_at=None):
    save_json_private(BASELINE, state)
    if captured_at is not None:
        os.utime(BASELINE, (captured_at, captured_at))

def state_fingerprint(state):
    return hashlib.sha256(json.dumps(state, sort_keys=True, separators=(',', ':')).encode()).hexdigest()

def load_runtime():
    try:
        runtime = json.loads(RUNTIME.read_text())
    except (OSError, TypeError, ValueError):
        return None
    return runtime if isinstance(runtime, dict) and runtime.get('schema') == 1 else None

def save_runtime(state, need_reload, observed_at, provenance):
    save_json_private(RUNTIME, {
        'schema': 1,
        'observed_at': observed_at,
        'need_reload': bool(need_reload),
        'state_fingerprint': state_fingerprint(state),
        'baseline_provenance': provenance,
    })

def startup_baseline_recovery(baseline, current, need_reload, runtime, events,
                              baseline_captured_at):
    """Prove continuity after a service interruption or return an unknown state."""
    trusted = {'state': 'trusted', 'reason': 'baseline_matches_current_state'}
    if baseline == current:
        return 'keep', trusted
    if runtime:
        same_observation = (
            runtime.get('state_fingerprint') == state_fingerprint(current) and
            bool(runtime.get('need_reload')) == bool(need_reload)
        )
        prior = runtime.get('baseline_provenance', {})
        if same_observation and prior.get('state') == 'trusted':
            return 'keep', {'state': 'trusted', 'reason': 'continuous_with_last_completed_observation'}
        if bool(runtime.get('need_reload')) and not need_reload:
            return 'refresh', {'state': 'trusted', 'reason': 'pending_reload_cleared_during_interruption'}
        event_boundary = float(runtime.get('observed_at') or baseline_captured_at or 0)
    else:
        event_boundary = float(baseline_captured_at or 0)
    applies = [event for event in events
               if event.get('operation') == 'apply' and float(event.get('finished_at', 0)) > event_boundary]
    if applies and not need_reload:
        return 'refresh', {'state': 'trusted', 'reason': 'successful_web_apply_observed_during_interruption'}
    return 'keep', {
        'state': 'uncertain',
        'reason': 'state_changed_while_watcher_continuity_was_unavailable',
        'detail': 'The saved baseline may predate an Apply Config completed while the watcher was unavailable.',
    }

def observed_apply_reason(previous_reload, need_reload, events, baseline_captured_at):
    """Return why a running watcher can safely refresh an applied baseline."""
    if need_reload:
        return None
    if previous_reload:
        return 'pending_reload_cleared_while_observed'
    boundary = float(baseline_captured_at or 0)
    applies = [event for event in events
               if event.get('operation') == 'apply'
               and int(event.get('http_status', 200)) < 400
               and float(event.get('finished_at', 0)) > boundary]
    return 'successful_web_apply_observed' if applies else None

def observe_forever():
    previous_reload = None
    previous_feedback_signature = None
    last_observation = None
    previous_request_mtime = attribution_log_mtime()
    cached_module_files = None
    last_module_scan = None
    last_module_scan_wall = 0.0
    startup = True
    runtime = load_runtime()
    baseline_provenance = {'state': 'unavailable', 'reason': 'baseline_not_available'}
    while True:
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        now = time.monotonic()
        current_request_mtime = attribution_log_mtime()
        if last_observation is not None:
            current_reload = reload_requested()
            if not observation_due(
                last_observation, now, previous_reload, current_reload,
                previous_request_mtime, current_request_mtime,
            ):
                time.sleep(PROBE_INTERVAL)
                continue
        database = database_snapshot()
        astdb = astdb_snapshot()
        events = request_events()
        # A baseline created under a different scope cannot be compared
        # honestly: switching from the pre-0.1 broad scan to the bounded
        # allowlist would otherwise look like hundreds of removals.  Replace
        # such a baseline only while FreePBX is clean.
        scope = {
            'watch_tables': list(WATCH_TABLES),
            # Including the effective readable subset makes a later grant a
            # scope expansion. If Apply Config is already pending, the newly
            # visible table is deferred instead of being misreported as all
            # newly added records.
            'readable_tables': database['readable_tables'],
            'max_table_rows': MAX_TABLE_ROWS,
            'table_row_limits': TABLE_ROW_LIMITS,
            'astdb_families': list(ASTDB_FAMILIES),
            'astdb_max_rows': ASTDB_MAX_ROWS,
            'module_file_mode': 'release_markers_v1',
            'module_metadata_scope': 'display_name_v1',
            'calendar_metadata_scope': 'local_calendar_metadata_only_v1',
        }
        scan_modules = (
            cached_module_files is None or last_module_scan is None or
            now - last_module_scan >= MODULE_SCAN_INTERVAL or
            module_request_since(events, last_module_scan_wall)
        )
        files = digest_files(None if scan_modules else cached_module_files)
        if scan_modules:
            cached_module_files = {
                name: digest for name, digest in files.items()
                if name.startswith('module/')
            }
            last_module_scan = time.monotonic()
            last_module_scan_wall = time.time()
        voicemail_raw = voicemail_snapshot()
        scope['voicemail_semantic_parser'] = 2
        state = protect_state({
            'scope': scope,
            'tables': database['tables'],
            'astdb': astdb,
            'files': files,
            'voicemail': protect_voicemail_snapshot(voicemail_raw),
        })
        existing = json.loads(BASELINE.read_text()) if BASELINE.exists() else None
        if existing:
            baseline_timestamp = BASELINE.stat().st_mtime
            protected_existing = protect_state(existing)
            if protected_existing != existing:
                # Migrate 0.1.2 and older plaintext baselines in place without
                # pretending that the migration was a new Apply Config.
                save_baseline(protected_existing, baseline_timestamp)
                existing = protected_existing
        if startup and existing:
            action, baseline_provenance = startup_baseline_recovery(
                existing, state, database['need_reload'], runtime, events,
                BASELINE.stat().st_mtime,
            )
            if action == 'refresh':
                save_baseline(state)
                existing = state
        if not BASELINE.exists() and not database['need_reload']:
            save_baseline(state)
            baseline_provenance = {'state': 'trusted', 'reason': 'initial_clean_baseline'}
        elif existing and existing.get('scope') != scope and not database['need_reload'] \
                and clean_scope_refresh_allowed(
                    existing.get('scope', {}), scope, existing.get('tables', {}).keys()):
            if baseline_provenance.get('state') == 'trusted' \
                    or previous_scope_state_matches(existing, state):
                save_baseline(state)
                baseline_provenance = {
                    'state': 'trusted',
                    'reason': 'clean_scope_upgrade_with_prior_state_preserved',
                }
        refresh_reason = observed_apply_reason(
            previous_reload,
            database['need_reload'],
            events,
            BASELINE.stat().st_mtime if BASELINE.exists() else 0,
        )
        if BASELINE.exists() and refresh_reason:
            save_baseline(state)
            baseline_provenance = {'state': 'trusted', 'reason': refresh_reason}
        baseline = json.loads(BASELINE.read_text()) if BASELINE.exists() else None
        if baseline and baseline == state:
            baseline_provenance = {'state': 'trusted', 'reason': 'baseline_matches_current_state'}
        scope_changed = bool(baseline and baseline.get('scope') != scope)
        ambiguous_tables = set(database.get('ambiguous_tables', ()))
        baseline_readable = set()
        if baseline:
            baseline_scope = baseline.get('scope', {})
            baseline_readable = set(baseline_scope.get('readable_tables', baseline['tables'].keys()))
            current_readable = set(database['readable_tables'])
            coverage_regressed = bool(ambiguous_tables.intersection(baseline_readable))
            removed_from_configuration = set(baseline_scope.get('watch_tables', ())).difference(WATCH_TABLES)
            before_tables, after_tables, deferred_coverage = comparable_tables(
                baseline['tables'],
                state['tables'],
                scope_changed,
                database['need_reload'],
                newly_readable=current_readable.difference(baseline_readable),
                unreadable=ambiguous_tables,
                removed_from_configuration=removed_from_configuration,
                coverage_regressed=coverage_regressed,
            )
            database_drift = database_diff(
                without_module_owned_rows(before_tables),
                without_module_owned_rows(after_tables),
            )
            # Baselines contain keyed fingerprints for sensitive AstDB values;
            # the comparison helper must receive the equally protected state.
            astdb_drift, astdb_deferred = comparable_astdb(
                baseline, state, scope_changed, database['need_reload'],
            )
        else:
            deferred_coverage = []
            database_drift = {}
            astdb_deferred = False
            astdb_drift = {}
        file_drift = file_diff(baseline['files'], state['files']) if baseline else {}
        voicemail_ready = bool(baseline and baseline.get('scope', {}).get('voicemail_semantic_parser') == 2)
        voicemail_drift = voicemail_diff(
            baseline.get('voicemail', {}) if voicemail_ready else {},
            state.get('voicemail', {}) if voicemail_ready else {},
        ) if baseline else []
        limitations = list(database['limitations'])
        limitations.extend(table_visibility_limitations(ambiguous_tables, baseline_readable))
        limitations.extend(astdb['limitations'])
        if baseline and not voicemail_ready:
            limitations.append({'reason': 'voicemail_semantics_deferred_until_trusted_refresh'})
        if deferred_coverage:
            limitations.append({
                'reason': 'scope_expanded_while_pending'
                    if database['need_reload'] else 'scope_expanded_while_coverage_regressed',
                'tables': deferred_coverage,
            })
        if astdb_deferred:
            limitations.append({'reason': 'astdb_scope_expanded_while_pending', 'families': list(ASTDB_FAMILIES)})
        baseline_captured_at = int(BASELINE.stat().st_mtime) if baseline else None
        attribution = request_attribution(
            events,
            baseline_captured_at,
            database['need_reload'],
            sensor_available=ATTRIBUTION_LOG.parent.is_dir(),
        )
        observation = {
            'observed_at': int(time.time()),
            'watcher_version': WATCHER_VERSION,
            'watcher_health': watcher_health_metadata(),
            'need_reload': database['need_reload'],
            'baseline_available': baseline is not None,
            'baseline_captured_at': baseline_captured_at,
            'baseline_provenance': baseline_provenance,
            'database_drift': database_drift,
            'astdb_drift': astdb_drift,
            'file_drift': file_drift,
            'voicemail_drift': voicemail_drift,
            'coverage_limitations': limitations,
            'coverage': {
                'database_tables_configured': list(WATCH_TABLES),
                'database_tables_visible': sorted(database['readable_tables']),
                'database_tables_not_visible': sorted(
                    set(WATCH_TABLES).difference(database['readable_tables'])),
                'database_exclusions': ['modules.modulename=pendingchanges'],
                'astdb_families': list(ASTDB_FAMILIES),
                'generated_files': str(ROOT / '*.conf'),
                'structured_generated_sources': ['voicemail.conf mailbox records'],
                'module_release_markers': 'module.xml and module.sig for all modules except pendingchanges',
                'request_attribution': 'authenticated FreePBX web write metadata; inferred correlation only',
            },
            'attribution': attribution,
            'message': observation_message(
                baseline_provenance,
                database['need_reload'],
                database_drift,
                astdb_drift,
                file_drift,
            ),
        }
        # A smoke driver or administrator may Apply Config as soon as the
        # published status shows pending drift. Record that transition in
        # process memory before publishing, so a fast apply cannot clear the
        # flag between the atomic status write and this assignment and leave
        # the just-applied state compared against the old baseline.
        previous_reload = database['need_reload']
        last_observation = time.monotonic()
        # Keep the pre-snapshot mtime. If a request arrives during a long
        # snapshot, the next lightweight probe notices it and scans again.
        previous_request_mtime = current_request_mtime
        publish(observation)
        save_runtime(state, database['need_reload'], observation['observed_at'], baseline_provenance)
        startup = False
        runtime = None
        previous_feedback_signature = append_feedback(observation, previous_feedback_signature)
        time.sleep(PROBE_INTERVAL)

def run_resilient(observe, sleeper, reporter=traceback.print_exc):
    """Keep the sensor alive across transient database and filesystem faults."""
    while True:
        try:
            observe()
        except KeyboardInterrupt:
            raise
        except Exception:
            reporter()
            sleeper(max(PROBE_INTERVAL, 1.0))

def main():
    run_resilient(observe_forever, time.sleep)

if __name__ == '__main__':
    main()
