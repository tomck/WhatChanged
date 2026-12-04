<?php

require dirname(__DIR__) . '/autoload.php';

$presenter = new \FreePBX\modules\Pendingchanges\Presentation\ChangePresenter();
$status = array(
    'database' => array(
        'sip' => array(
            'updated' => array(
                array(
                    'identity' => array('id' => '79021', 'keyword' => 'recording_in_external'),
                    'fields' => array(
                        'data' => array(
                            'before' => 'recording_in_external=dontcare',
                            'after' => 'recording_in_external=force',
                        ),
                    ),
                ),
                array(
                    'identity' => array('id' => '79021', 'keyword' => 'callwaiting'),
                    'fields' => array('data' => array('before' => 'enabled', 'after' => 'disabled')),
                ),
            ),
            'added' => array(),
            'removed' => array(),
        ),
    ),
    'astdb' => array(
        'updated' => array(
            array(
                'key' => '/AMPUSER/79021/recording/in/external',
                'fields' => array('value' => array('before' => 'dontcare', 'after' => 'force')),
            ),
            array(
                'key' => '/AMPUSER/79021/callwaiting',
                'fields' => array('value' => array('before' => 'unrelated-setting-before', 'after' => 'unrelated-setting-after')),
            ),
        ),
        'added' => array(),
        'removed' => array(),
    ),
    'watcher_health' => array('state' => 'healthy', 'label' => 'Healthy', 'severity' => 'success'),
    'data_current' => true,
    'baseline_provenance' => array('state' => 'trusted'),
    'coverage_regressed' => false,
    'pending' => true,
    'message' => '',
);
$model = $presenter->pageModel($status);

if (count($model['recordingChanges']) !== 1) {
    throw new RuntimeException('duplicate recording sources were not coalesced into one readable change');
}
$change = $model['recordingChanges'][0];
$field = $change['fieldRows'][0];
if ($change['title'] !== 'Extension 79021 — Inbound external call recording'
    || $field['before'] !== "Don't Care"
    || $field['after'] !== 'Force'
    || $field['field'] !== 'recording_in_external') {
    throw new RuntimeException('recording policy label or values were not readable');
}
if (strpos(json_encode($model['recordingChanges']), 'callwaiting') !== false
    || strpos(json_encode($model['recordingChanges']), 'unrelated-setting') !== false
    || strpos(json_encode($model['recordingChanges']), '/AMPUSER/') !== false) {
    throw new RuntimeException('unrelated extension evidence leaked into the recording policy summary');
}
if (count($model['otherDatabaseChanges']['sip']['updated']) !== 1
    || $model['otherDatabaseChanges']['sip']['updated'][0]['identity']['keyword'] !== 'callwaiting') {
    throw new RuntimeException('unrelated endpoint evidence was hidden with recording policy changes');
}
if (count($model['astdbChanges']['updated']) !== 1
    || $model['astdbChanges']['updated'][0]['key'] !== '/AMPUSER/79021/callwaiting') {
    throw new RuntimeException('unrelated AstDB evidence was hidden with recording policy changes');
}

$optionalPolicies = $presenter->pageModel(array(
    'database' => array(),
    'astdb' => array(
        'updated' => array(
            array(
                'key' => '/AMPUSER/79021/recording/ondemand',
                'fields' => array('value' => array('before' => 'disabled', 'after' => 'enabled')),
            ),
            array(
                'key' => '/AMPUSER/79021/recording/priority',
                'fields' => array('value' => array('before' => '10', 'after' => '11')),
            ),
        ),
        'added' => array(),
        'removed' => array(),
    ),
    'watcher_health' => array('state' => 'healthy', 'label' => 'Healthy', 'severity' => 'success'),
    'data_current' => true,
    'baseline_provenance' => array('state' => 'trusted'),
    'coverage_regressed' => false,
    'pending' => true,
    'message' => '',
));
$optionalJson = json_encode($optionalPolicies['recordingChanges']);
if (count($optionalPolicies['recordingChanges']) !== 2
    || strpos($optionalJson, 'Disabled') === false
    || strpos($optionalJson, 'Enabled') === false
    || strpos($optionalJson, 'Priority 10') === false
    || strpos($optionalJson, 'Priority 11') === false) {
    throw new RuntimeException('on-demand or numeric priority policy values were not readable');
}

$astdbOnly = $presenter->pageModel(array(
    'database' => array(),
    'astdb' => array(
        'updated' => array(
            array(
                'key' => '/AMPUSER/79021/recording/in/external',
                'fields' => array('value' => array('before' => 'dontcare', 'after' => 'force')),
            ),
        ),
        'added' => array(),
        'removed' => array(),
    ),
    'watcher_health' => array('state' => 'healthy', 'label' => 'Healthy', 'severity' => 'success'),
    'data_current' => true,
    'baseline_provenance' => array('state' => 'trusted'),
    'coverage_regressed' => false,
    'pending' => true,
    'message' => '',
));
if (count($astdbOnly['recordingChanges']) !== 1 || !empty($astdbOnly['astdbChanges']['updated'])) {
    throw new RuntimeException('AstDB-only recording policy drift was not extracted without SIP table drift');
}

echo "Recording presentation checks passed.\n";
