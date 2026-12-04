<?php

$moduleRoot = isset($argv[1]) ? $argv[1] : dirname(__DIR__);
require $moduleRoot . '/autoload.php';

$presenter = new \FreePBX\modules\Pendingchanges\Presentation\ChangePresenter();
$base = array(
    'watcher_health' => array('state' => 'healthy', 'label' => 'Healthy', 'severity' => 'success'),
    'data_current' => true,
    'baseline_provenance' => array('state' => 'trusted'),
    'coverage_regressed' => false,
    'pending' => true,
    'message' => '',
);
$added = $presenter->pageModel($base + array(
    'database' => array('callback' => array(
        'added' => array(array(
            'callback_id' => '[redacted]', 'description' => 'Synthetic Callback',
            'callbacknum' => '', 'destination' => '[redacted]',
            'sleep' => '0', 'deptname' => '', 'timeout' => '0',
            'callerid' => '',
        )),
        'removed' => array(), 'updated' => array(),
    )),
    'astdb' => array(),
));
$addedJson = json_encode($added['callbackChanges']);
foreach (array('42', '18005550155', 'from-did-direct,79073,1', 'Private Caller', 'Private Dept',
    'callback_id', 'callbacknum', 'callerid', 'destination', 'deptname') as $private) {
    if (strpos($addedJson, $private) !== false) {
        throw new RuntimeException('Callback add evidence exposed a record, number, destination, or implementation field.');
    }
}
if (count($added['callbackChanges']) !== 1
    || strpos($addedJson, 'Synthetic Callback') === false
    || strpos($addedJson, 'Delay before callback') === false
    || strpos($addedJson, 'protected value changed') === false
    || strpos($addedJson, 'Callback number') !== false
    || strpos($addedJson, 'Caller ID') !== false
    || strpos($addedJson, 'Department') !== false
    || !empty($added['otherDatabaseChanges']['callback'])) {
    throw new RuntimeException('Readable Callback add evidence or raw-source suppression failed.');
}
foreach ($added['callbackChanges'][0]['fieldRows'] as $row) {
    if (!empty($row['field'])) {
        throw new RuntimeException('Callback implementation field names must not appear under readable labels.');
    }
}

$updated = $presenter->pageModel($base + array(
    'database' => array('callback' => array(
        'added' => array(), 'removed' => array(),
        'updated' => array(array(
            'key' => '[redacted]',
            'identity' => array('description' => 'Synthetic Callback Updated'),
            'fields' => array(
                'description' => array('before' => 'Synthetic Callback', 'after' => 'Synthetic Callback Updated'),
                'sleep' => array('before' => '0', 'after' => '1'),
                'callbacknum' => array('before' => '[redacted]', 'after' => '[redacted]'),
                'destination' => array('before' => '[redacted]', 'after' => '[redacted]'),
            ),
        )),
    )),
    'astdb' => array(),
));
$updatedJson = json_encode($updated['callbackChanges']);
foreach (array('42', '18005550155', '18005550156', 'from-did-direct,79073,1', 'callback_id', 'callbacknum', 'destination') as $private) {
    if (strpos($updatedJson, $private) !== false) {
        throw new RuntimeException('Callback update exposed a record identifier or protected value.');
    }
}
if (strpos($updatedJson, 'Delay before callback') === false || strpos($updatedJson, '1') === false
    || strpos($updatedJson, 'protected value changed') === false) {
    throw new RuntimeException('Callback update did not show readable delay or protected-change evidence.');
}

echo "Callback presentation privacy checks passed.\n";
