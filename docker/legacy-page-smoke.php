<?php
namespace FreePBX {
    interface BMO {}
}

namespace {
    class FreePBX_Helpers {}

    class PendingchangesLegacyFixture
    {
        private $moduleConfig = [
            'automatic_release_checks' => '0',
        ];

        public function status()
        {
            if (isset($GLOBALS['argv'][2]) && $GLOBALS['argv'][2] === 'voicemail') {
                return [
                    'pending' => true,
                    'baseline' => true,
                    'watcher' => true,
                    'baseline_provenance' => ['state' => 'trusted'],
                    'message' => 'Configuration drift detected since the applied baseline.',
                    'captured_at' => 1700000000,
                    'watcher_observed_at' => 1700000030,
                    'database' => [],
                    'astdb' => [],
                    'files' => ['generated/voicemail.conf' => ['before' => 'old', 'after' => 'new']],
                    'generated_files' => ['generated/voicemail.conf' => ['before' => 'old', 'after' => 'new']],
                    'module_files' => [],
                    'voicemail' => [[
                        'mailbox' => '79021',
                        'context' => 'default',
                        'change' => 'updated',
                        'fields' => [
                            'email' => ['before' => 'before@example.invalid', 'after' => 'after@example.invalid'],
                            'password' => ['before' => 'protected value changed', 'after' => 'protected value changed'],
                            'options.attach' => ['before' => 'no', 'after' => 'yes'],
                            'options.imap_password' => ['before' => 'protected value changed', 'after' => 'protected value changed'],
                        ],
                    ]],
                    'coverage_limitations' => [],
                    'coverage' => [],
                    'attribution' => [],
                    'watcher_health' => [
                        'state' => 'healthy', 'label' => 'Healthy', 'severity' => 'success',
                        'detail' => 'A completed watcher observation is current.', 'sensor_loaded' => true,
                        'observation_age_seconds' => 5,
                        'payload' => [
                            'state' => 'current', 'label' => 'Current', 'severity' => 'success',
                            'detail' => 'The installed watcher matches the bundled payload.',
                            'current' => true, 'embedded_version' => '0.1.14',
                            'installed_version' => '0.1.14', 'update_command' => null,
                        ],
                    ],
                    'data_current' => true,
                    'coverage_mode' => 'watcher',
                ];
            }
            if (isset($GLOBALS['argv'][2]) && $GLOBALS['argv'][2] === 'regressed') {
                return [
                    'pending' => false,
                    'baseline' => true,
                    'watcher' => true,
                    'baseline_provenance' => ['state' => 'trusted'],
                    'message' => 'No pending reload or observed drift.',
                    'captured_at' => 1700000000,
                    'watcher_observed_at' => 1700000030,
                    'database' => [],
                    'astdb' => [],
                    'generated_files' => [],
                    'module_files' => [],
                    'coverage_limitations' => [[
                        'reason' => 'table_visibility_regressed',
                        'tables' => ['endpoint_extensions'],
                        'remedy' => 'Re-run the watcher installer.',
                    ]],
                    'coverage_regressed' => true,
                    'coverage_regressed_tables' => ['endpoint_extensions'],
                    'coverage_regression_remedy' => 'sudo /module/bin/install-watcher',
                    'coverage' => [
                        'database_tables_configured' => ['users', 'endpoint_extensions'],
                        'database_tables_visible' => ['users'],
                        'database_tables_not_visible' => ['endpoint_extensions'],
                    ],
                    'attribution' => [],
                    'watcher_health' => [
                        'state' => 'healthy',
                        'label' => 'Healthy',
                        'severity' => 'success',
                        'detail' => 'A completed watcher observation is current.',
                        'sensor_loaded' => true,
                        'observation_age_seconds' => 5,
                        'payload' => [
                            'state' => 'current',
                            'label' => 'Current',
                            'severity' => 'success',
                            'detail' => 'The installed watcher matches the bundled payload.',
                            'current' => true,
                            'embedded_version' => '0.1.12',
                            'installed_version' => '0.1.12',
                            'update_command' => null,
                        ],
                    ],
                    'data_current' => true,
                    'coverage_mode' => 'watcher',
                ];
            }
            if (isset($GLOBALS['argv'][2]) && $GLOBALS['argv'][2] === 'degraded') {
                return [
                    'pending' => false,
                    'baseline' => true,
                    'watcher' => false,
                    'baseline_provenance' => [
                        'state' => 'degraded',
                        'detail' => 'The external watcher is unavailable.',
                    ],
                    'message' => 'Watcher health is degraded; current full-scope configuration state is unknown.',
                    'captured_at' => 1700000000,
                    'database' => [],
                    'astdb' => [],
                    'generated_files' => [],
                    'module_files' => [],
                    'coverage_limitations' => [],
                    'coverage' => [],
                    'attribution' => [],
                    'watcher_health' => [
                        'state' => 'not_installed',
                        'label' => 'Not Installed',
                        'severity' => 'warning',
                        'detail' => 'The external watcher is not installed; framework-only coverage is reduced.',
                        'sensor_loaded' => false,
                        'observation_age_seconds' => null,
                        'payload' => [
                            'state' => 'not_installed',
                            'label' => 'Not installed',
                            'severity' => 'warning',
                            'detail' => 'No installed watcher payload was found.',
                            'current' => false,
                            'embedded_version' => '0.1.9',
                            'installed_version' => null,
                            'update_command' => 'sudo '
                                . $GLOBALS['argv'][1] . '/bin/install-watcher',
                        ],
                    ],
                    'data_current' => false,
                    'coverage_mode' => 'framework',
                ];
            }
            return [
                'pending' => true,
                'baseline' => true,
                'watcher' => true,
                'baseline_provenance' => ['state' => 'trusted'],
                'message' => 'Configuration drift detected since the applied baseline.',
                'captured_at' => 1700000000,
                'watcher_observed_at' => 1700000030,
                'watcher_health' => [
                    'state' => 'healthy',
                    'label' => 'Healthy',
                    'severity' => 'success',
                    'detail' => 'A completed watcher observation is current.',
                    'sensor_loaded' => true,
                    'observation_age_seconds' => 5,
                    'payload' => [
                        'state' => 'current',
                        'label' => 'Current',
                        'severity' => 'success',
                        'detail' => 'The installed watcher matches the payload bundled with this module.',
                        'current' => true,
                        'embedded_version' => '0.1.9',
                        'installed_version' => '0.1.9',
                        'update_command' => 'sudo '
                            . $GLOBALS['argv'][1] . '/bin/install-watcher',
                    ],
                ],
                'data_current' => true,
                'coverage_mode' => 'watcher',
                'database' => [
                    'users' => [
                        'added' => [],
                        'removed' => [],
                        'updated' => [[
                            'key' => '7001',
                            'identity' => ['extension' => '7001', 'name' => 'Legacy test'],
                            'fields' => ['name' => ['before' => 'Before', 'after' => 'After']],
                        ]],
                    ],
                    'modules' => [
                        'added' => [],
                        'removed' => [],
                        'updated' => [[
                            'key' => '2',
                            'identity' => ['id' => '2', 'modulename' => 'core'],
                            'fields' => ['version' => ['before' => '17.0.32', 'after' => '17.0.33']],
                        ]],
                    ],
                    'freepbx_settings' => [
                        'added' => [],
                        'removed' => [],
                        'updated' => [[
                            'key' => 'hidden',
                            'identity' => ['name' => 'hidden'],
                            'fields' => [
                                'hidden' => ['before' => 1, 'after' => 0],
                                'emptyok' => ['before' => 1, 'after' => 0],
                            ],
                        ]],
                    ],
                ],
                'astdb' => [
                    'added' => [],
                    'removed' => [],
                    'updated' => [[
                        'key' => '/AMPUSER/7001/password',
                        'identity' => ['key' => '/AMPUSER/7001/password'],
                        'fields' => ['value' => ['before' => '[redacted]', 'after' => '[redacted]']],
                    ]],
                ],
                'generated_files' => [],
                'module_files' => [],
                'coverage_limitations' => [[
                    'reason' => 'optional_table_visibility_unknown',
                    'tables' => ['optional_one', 'optional_two'],
                    'remedy' => 'If these tables should exist, run the watcher installer.',
                ]],
                'coverage' => ['database_tables' => ['users']],
                'attribution' => [
                    'enabled' => true,
                    'confidence' => 'likely',
                    'actors' => ['legacy_admin'],
                    'request_count' => 1,
                    'requests' => [[
                        'finished_at' => 1700000020,
                        'username' => 'legacy_admin',
                        'display' => 'extensions',
                        'method' => 'POST',
                    ], [
                        'finished_at' => 1700000025,
                        'username' => 'self_service_noise',
                        'display' => 'pendingchanges',
                        'method' => 'POST',
                    ]],
                ],
            ];
        }

        public function seedBaseline()
        {
            return ['tables' => 1, 'files' => 0];
        }

        public function readModuleConfig($key)
        {
            return array_key_exists($key, $this->moduleConfig)
                ? $this->moduleConfig[$key]
                : null;
        }

        public function writeModuleConfig($key, $value)
        {
            $this->moduleConfig[$key] = $value;
        }
    }

    class FreePBX
    {
        public static function Pendingchanges()
        {
            return new PendingchangesLegacyFixture();
        }
    }

    if ($argc < 2 || $argc > 3) {
        fwrite(STDERR, "usage: legacy-page-smoke.php extracted-module-directory [degraded|regressed|voicemail]\n");
        exit(2);
    }

    define('FREEPBX_IS_AUTH', true);
    $_SERVER['REQUEST_METHOD'] = 'GET';
    require $argv[1].'/Pendingchanges.class.php';
    if (!is_subclass_of('FreePBX\\modules\\Pendingchanges', 'FreePBX_Helpers')) {
        throw new \RuntimeException('Pendingchanges BMO class did not load');
    }

    ob_start();
    require $argv[1].'/page.pendingchanges.php';
    $html = ob_get_clean();
    $moduleXml = file_get_contents($argv[1].'/module.xml');
    if (
        !is_string($moduleXml)
        || preg_match('/<version>\s*([^<]+)\s*<\/version>/', $moduleXml, $versionMatch) !== 1
    ) {
        throw new \RuntimeException('Fixture module version could not be read');
    }
    $moduleVersion = trim($versionMatch[1]);
    if (isset($argv[2]) && $argv[2] === 'voicemail') {
        $expectedText = ['Pending Changes Tripwire', 'Voicemail mailboxes', 'Mailbox 79021 in default', 'Destination email', 'before@example.invalid', 'after@example.invalid', 'Voicemail password', 'IMAP password', 'protected value changed', 'may make them effective immediately', 'generated/voicemail.conf'];
    } elseif (isset($argv[2]) && $argv[2] === 'degraded') {
        $expectedText = ['Pending Changes Tripwire', 'Watcher health', 'Not Installed', 'cannot be declared clear', 'install-watcher', 'No drift appears in the available evidence'];
    } elseif (isset($argv[2]) && $argv[2] === 'regressed') {
        $expectedText = ['Pending Changes Tripwire', 'Watcher database coverage regressed', 'Reduced or last-known coverage', 'Previously available configuration coverage has been lost', 'endpoint_extensions', 'lost coverage prevents an all-clear'];
    } else {
        $expectedText = ['Pending Changes Tripwire', 'Module version', $moduleVersion, 'Automatic checks off', 'Check now', 'Watcher health', 'Healthy', 'Watcher payload', 'Current', 'Current full watcher snapshot', 'Expand all evidence', 'Collapse all evidence', '/AMPUSER/7001/password', '7001', 'Legacy test', 'legacy_admin', 'Module: core', 'Installed version', 'Hidden from menus', 'Empty value allowed', 'Whether FreePBX hides this setting', 'Whether FreePBX accepts an empty value', 'Optional table sources not visible: 2', 'Show optional source names', 'optional_one, optional_two'];
    }
    foreach ($expectedText as $expected) {
        if (strpos($html, $expected) === false) {
            throw new \RuntimeException('Rendered page omitted: '.$expected);
        }
    }
    if (strpos($html, 'self_service_noise') !== false) {
        throw new \RuntimeException('Module-owned preference request was presented as PBX-change attribution');
    }
    if (isset($argv[2]) && $argv[2] === 'voicemail' && preg_match('/\b(?:password|pin|token)\s*[:=]\s*[^<]+/i', $html)) {
        throw new \RuntimeException('Voicemail page exposed a protected value');
    }
    if (isset($argv[2]) && $argv[2] === 'degraded' && strpos($html, 'No attributable configuration or watched-file drift is currently present.') !== false) {
        throw new \RuntimeException('Degraded watcher page claimed a current clean state');
    }
    if (isset($argv[2]) && $argv[2] === 'regressed' && strpos($html, 'alert alert-success') !== false) {
        throw new \RuntimeException('Coverage regression rendered a success banner');
    }
    echo "legacy page rendering checks passed\n";
}
