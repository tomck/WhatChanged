<?php

namespace FreePBX\modules\Pendingchanges\Service;

use FreePBX\modules\Pendingchanges\Baseline\BaselineRepository;
use FreePBX\modules\Pendingchanges\Diff\SnapshotDiffer;
use FreePBX\modules\Pendingchanges\Security\Redactor;
use FreePBX\modules\Pendingchanges\Snapshot\DatabaseSnapshotter;
use FreePBX\modules\Pendingchanges\Snapshot\FileSnapshotter;
use FreePBX\modules\Pendingchanges\Support\PathResolver;
use FreePBX\modules\Pendingchanges\Watcher\Probe;

class PendingChangesService
{
    /**
     * Watcher-covered tables the framework-only fallback does not snapshot.
     * This is the documented delta between the external watcher's
     * DEFAULT_WATCH_TABLES (docker/custom-watcher/watcher.py) and the BMO
     * WATCH_TABLES list (Pendingchanges.class.php). The parity gate
     * (docker/test-table-parity.php) fails if either side drifts without
     * updating this list, so a watcher-less pilot can never silently claim
     * full coverage.
     */
    const FRAMEWORK_FALLBACK_UNCOVERED_TABLES = array(
        'findmefollow',
        'kvstore_FreePBX_modules_Customappsreg',
        'kvstore_FreePBX_modules_Calendar',
        'incoming',
        'freepbx_settings',
        'outbound_route_email',
        'outbound_route_patterns',
        'outbound_route_sequence',
        'outbound_route_trunks',
        'sipsettings',
        'kvstore_Sipsettings',
        'kvstore_FreePBX_modules_Customappsreg',
        'paging_config',
        'paging_groups',
        'pinsets',
        'soundlang_customlangs',
        'timegroups_groups',
    );

    private $database;
    private $tables;
    private $paths;
    private $redactor;
    private $baseline;
    private $databaseSnapshotter;
    private $fileSnapshotter;
    private $differ;
    private $probe;

    public function __construct(
        $module,
        $database,
        array $tables,
        $maxRows,
        $baselineConfigKey,
        $legacyBaselineTable
    ) {
        $this->database = $database;
        $this->tables = $tables;
        $this->paths = new PathResolver();

        $redactor = new Redactor($this->paths);
        $this->redactor = $redactor;
        $this->baseline = new BaselineRepository(
            $module,
            $database,
            $redactor,
            $baselineConfigKey,
            $legacyBaselineTable
        );
        $this->databaseSnapshotter = new DatabaseSnapshotter(
            $database,
            $redactor,
            $tables,
            $maxRows
        );
        $this->fileSnapshotter = new FileSnapshotter($this->paths);
        $this->differ = new SnapshotDiffer($redactor);
        $this->probe = new Probe($this->paths);
    }

    public function install()
    {
        $this->baseline->migrateLegacy();
    }

    public function uninstall()
    {
        $this->baseline->delete();
    }

    public function needReload()
    {
        $statement = $this->database->prepare(
            "SELECT value FROM admin WHERE variable = 'need_reload'"
        );
        $statement->execute();

        return $statement->fetchColumn() === 'true';
    }

    public function baseline()
    {
        return $this->baseline->get();
    }

    public function seedBaseline()
    {
        if ($this->needReload()) {
            throw new \RuntimeException(
                'Cannot seed a baseline while Apply Changes is pending. '
                . 'Apply or clear the pending reload first.'
            );
        }

        $database = $this->databaseSnapshotter->capture();
        $files = $this->fileSnapshotter->capture();
        $this->baseline->save($database, $files);

        return array('tables' => count($database), 'files' => count($files));
    }

    public function status()
    {
        $probe = $this->probe->inspect();
        $watcher = $probe['status'];
        $health = $probe['health'];

        if ($watcher !== null) {
            return $this->watcherStatus($watcher, $health);
        }

        return $this->frameworkStatus($health);
    }

    public static function coverageRegression(array $limitations)
    {
        $regressed = false;
        $tables = array();

        foreach ($limitations as $limitation) {
            if (
                !is_array($limitation)
                || (isset($limitation['reason']) ? $limitation['reason'] : '')
                    !== 'table_visibility_regressed'
            ) {
                continue;
            }

            $regressed = true;
            if (isset($limitation['tables']) && is_array($limitation['tables'])) {
                $tables = array_merge($tables, $limitation['tables']);
            }
        }

        $tables = array_values(array_unique(array_map('strval', $tables)));
        sort($tables, SORT_STRING);

        return array(
            'regressed' => $regressed,
            'tables' => $tables,
        );
    }

    public static function doctorExitCode(array $status, $payloadCurrent, $keyBroken)
    {
        $trusted = isset($status['baseline_provenance']['state'])
            && $status['baseline_provenance']['state'] === 'trusted';

        return empty($status['data_current'])
            || !$trusted
            || !$payloadCurrent
            || $keyBroken
            || !empty($status['coverage_regressed'])
                ? 2
                : 0;
    }

    public static function reconcilePendingState($watcherPending, $livePending, $watcherCurrent)
    {
        $watcherPending = (bool) $watcherPending;
        $livePending = (bool) $livePending;
        $watcherCurrent = (bool) $watcherCurrent;

        return array(
            'pending' => $watcherCurrent
                ? ($watcherPending || $livePending)
                : $livePending,
            'watcher_lagging' => $watcherCurrent && $livePending && !$watcherPending,
        );
    }

    public function feedback()
    {
        $path = $this->paths->asteriskVariableRoot() . '/pendingchanges-watcher/feedback.jsonl';
        if (!is_readable($path)) {
            return array(
                'schema' => 1,
                'events' => array(),
                'message' => 'No local watcher feedback ledger is available.',
            );
        }

        $events = array();
        foreach (file($path, FILE_IGNORE_NEW_LINES | FILE_SKIP_EMPTY_LINES) ?: array() as $line) {
            $event = json_decode($line, true);
            if (is_array($event) && (isset($event['schema']) ? $event['schema'] : null) === 1) {
                $events[] = $event;
            }
        }

        return array(
            'schema' => 1,
            'privacy' => 'Types, counts, field names, coverage-limit reasons, and timestamps only. '
                . 'No configuration values, identifiers, hostnames, credentials, or call data.',
            'events' => $events,
        );
    }

    public function paths()
    {
        return $this->paths;
    }

    public function differ()
    {
        return $this->differ;
    }

    public function redactionKeyStatus()
    {
        return $this->redactor->keyStatus();
    }

    private function watcherStatus(array $watcher, array $health)
    {
        $files = $watcher['file_drift'];
        $coverageLimitations = isset($watcher['coverage_limitations'])
            && is_array($watcher['coverage_limitations'])
            ? $watcher['coverage_limitations']
            : array();
        $coverageRegression = self::coverageRegression($coverageLimitations);
        $current = $health['state'] === 'healthy';
        $provenance = isset($watcher['baseline_provenance'])
            && is_array($watcher['baseline_provenance'])
            ? $watcher['baseline_provenance']
            : array(
                'state' => 'uncertain',
                'reason' => 'watcher_status_does_not_report_baseline_provenance',
                'detail' => 'This watcher version cannot prove baseline continuity across service interruptions.',
            );
        $pendingState = self::reconcilePendingState(
            $watcher['need_reload'],
            $this->needReload(),
            $current
        );
        $pending = $pendingState['pending'];
        $message = $watcher['message'];

        if ($pendingState['watcher_lagging']) {
            $health['state'] = 'delayed';
            $health['label'] = 'Catching Up';
            $health['severity'] = 'warning';
            $health['detail'] = 'FreePBX already reports pending Apply Config, but the latest completed '
                . 'watcher observation predates that state. Current drift evidence may be incomplete.';
            $current = false;
            $message = 'Reload requested; the watcher is still incorporating the latest FreePBX change.';
        } elseif ($health['state'] === 'delayed') {
            $message = 'Watcher observation is delayed; current configuration state may be incomplete.';
        } elseif ($health['state'] === 'stale') {
            $message = 'Watcher results are stale. Current configuration state is unknown.';
        } elseif (strpos($health['state'], 'payload_') === 0) {
            $message = 'The installed watcher payload does not match this module; '
                . 'current full-scope coverage cannot be confirmed.';
        } elseif ((isset($provenance['state']) ? $provenance['state'] : '') === 'uncertain') {
            $message = 'Baseline provenance is uncertain after a watcher interruption; '
                . 'reported drift may span an Apply Config.';
        } elseif ((isset($provenance['state']) ? $provenance['state'] : '') === 'unavailable') {
            $message = 'No applied baseline is available because Apply Config was already pending '
                . 'when the watcher started; the earlier origin cannot be reconstructed.';
        } elseif ((isset($provenance['state']) ? $provenance['state'] : '') !== 'trusted') {
            $message = 'Baseline provenance is not trusted; review the reported evidence and watcher health.';
        }

        return array(
            'pending' => $pending,
            'database' => $watcher['database_drift'],
            'astdb' => isset($watcher['astdb_drift']) ? $watcher['astdb_drift'] : array(),
            'files' => $files,
            'voicemail' => isset($watcher['voicemail_drift']) && is_array($watcher['voicemail_drift'])
                ? $watcher['voicemail_drift']
                : array(),
            'generated_files' => $this->differ->fileScope($files, 'generated/'),
            'module_files' => $this->differ->fileScope($files, 'module/'),
            'coverage_limitations' => $coverageLimitations,
            'coverage_regressed' => $coverageRegression['regressed'],
            'coverage_regressed_tables' => $coverageRegression['tables'],
            'coverage_regression_remedy' => $coverageRegression['regressed']
                ? 'sudo ' . $this->paths->pendingChangesModuleRoot() . '/bin/install-watcher'
                : null,
            'coverage' => isset($watcher['coverage']) ? $watcher['coverage'] : array(),
            'attribution' => isset($watcher['attribution']) ? $watcher['attribution'] : array(),
            'message' => $message,
            'baseline' => $watcher['baseline_available'],
            'baseline_provenance' => $provenance,
            'captured_at' => isset($watcher['baseline_captured_at'])
                ? $watcher['baseline_captured_at']
                : null,
            'watcher_observed_at' => $watcher['observed_at'],
            'watcher' => true,
            'watcher_health' => $health,
            'data_current' => $current,
            'coverage_mode' => 'watcher',
        );
    }

    private function frameworkStatus(array $health)
    {
        $baseline = $this->baseline->get();
        $pending = $this->needReload();
        if (!$baseline) {
            return array(
                'pending' => $pending,
                'database' => array(),
                'astdb' => array(),
                'files' => array(),
                'voicemail' => array(),
                'generated_files' => array(),
                'module_files' => array(),
                'coverage_limitations' => array(),
                'coverage_regressed' => false,
                'coverage_regressed_tables' => array(),
                'coverage_regression_remedy' => null,
                'coverage' => array(),
                'attribution' => $this->unavailableAttribution($pending),
                'baseline' => false,
                'baseline_provenance' => array(
                    'state' => 'unavailable',
                    'reason' => 'baseline_not_available',
                ),
                'captured_at' => null,
                'message' => 'No applied baseline has been seeded; full watcher coverage is unavailable.',
                'watcher' => false,
                'watcher_health' => $health,
                'data_current' => false,
                'coverage_mode' => 'framework',
            );
        }

        $currentDatabase = $this->databaseSnapshotter->capture();
        $database = $this->differ->database(
            $baseline['database'],
            $currentDatabase
        );
        $files = $this->differ->files(
            $baseline['files'],
            $this->fileSnapshotter->capture()
        );
        $hasDrift = !empty($database) || !empty($files);
        if ($hasDrift) {
            $message = $pending
                ? 'Configuration drift detected by the framework-only fallback; watcher coverage is degraded.'
                : 'Framework-only drift detected; watcher coverage is degraded.';
        } else {
            $message = $pending
                ? 'Reload requested; full origin analysis is unavailable because watcher health is degraded.'
                : 'Watcher health is degraded; current full-scope configuration state is unknown.';
        }

        return array(
            'pending' => $pending,
            'database' => $database,
            'files' => $files,
            'voicemail' => array(),
            'message' => $message,
            'generated_files' => $this->differ->fileScope($files, 'generated/'),
            'module_files' => $this->differ->fileScope($files, 'module/'),
            'coverage_limitations' => array(),
            'coverage_regressed' => false,
            'coverage_regressed_tables' => array(),
            'coverage_regression_remedy' => null,
            'astdb' => array(),
            'coverage' => array(
                'database_tables_configured' => $this->tables,
                'database_tables_visible' => array_keys($currentDatabase),
                'database_tables_not_visible' => array_values(array_diff(
                    $this->tables,
                    array_keys($currentDatabase)
                )),
                'database_exclusions' => array('modules.modulename=pendingchanges'),
                'framework_fallback_uncovered_tables' => self::FRAMEWORK_FALLBACK_UNCOVERED_TABLES,
                'astdb_families' => array(),
                'generated_files' => $this->paths->asteriskConfigRoot() . '/*.conf',
                'module_release_markers' => 'module.xml and module.sig for all modules except pendingchanges',
            ),
            'attribution' => $this->unavailableAttribution($pending),
            'baseline' => true,
            'baseline_provenance' => array(
                'state' => 'degraded',
                'reason' => 'framework_only_fallback',
                'detail' => 'The external watcher is unavailable; full baseline continuity cannot be proven.',
            ),
            'captured_at' => $baseline['captured_at'],
            'watcher' => false,
            'watcher_health' => $health,
            'data_current' => false,
            'coverage_mode' => 'framework',
        );
    }

    private function unavailableAttribution($pending)
    {
        return array(
            'enabled' => false,
            'confidence' => $pending ? 'unavailable' : 'none',
            'actors' => array(),
            'requests' => array(),
            'note' => 'Authenticated request correlation requires the external watcher sensor.',
            'caveat' => 'Request correlation is evidence of who may have staged work, '
                . 'not proof that an account caused each reported state change.',
        );
    }
}
