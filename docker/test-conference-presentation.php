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
    'database' => array('meetme' => array(
        'added' => array(array(
            'exten' => '799421', 'description' => 'Synthetic Conference', 'users' => '2',
            'userpin' => '3141', 'adminpin' => '271828', 'options' => 'secret-option',
            'joinmsg_id' => 'unowned-message', 'music' => 'private-moh-class',
        )),
        'removed' => array(), 'updated' => array(),
    )),
    'astdb' => array('added' => array(
        array('key' => '/CONFERENCE/799421/userpin', 'value' => '3141'),
        array('key' => '/CONFERENCE/799421/adminpin', 'value' => '271828'),
        array('key' => '/UNRELATED/safe/key', 'value' => 'visible'),
    ), 'removed' => array(), 'updated' => array()),
));
$encoded = json_encode($added['conferenceChanges']);
foreach (array('799421', '3141', '271828', 'secret-option', 'unowned-message', 'private-moh-class', 'userpin', 'adminpin') as $secret) {
    if (strpos($encoded, $secret) !== false) {
        throw new RuntimeException('Conference number, PIN, media, or implementation field leaked.');
    }
}
if (count($added['conferenceChanges']) !== 1
    || strpos($encoded, 'Synthetic Conference') === false
    || strpos($encoded, 'Maximum participants') === false
    || strpos($encoded, '2') === false
    || strpos($encoded, 'protected value changed') === false
    || !empty($added['otherDatabaseChanges']['meetme'])
    || count($added['astdbChanges']['added']) !== 1
    || $added['astdbChanges']['added'][0]['key'] !== '/UNRELATED/safe/key') {
    throw new RuntimeException('Conference add evidence was not grouped safely and readably.');
}
foreach ($added['conferenceChanges'][0]['fieldRows'] as $row) {
    if (!empty($row['field'])) {
        throw new RuntimeException('Conference implementation field names must not be shown.');
    }
}

$updated = $presenter->pageModel($base + array(
    'database' => array('meetme' => array(
        'added' => array(), 'removed' => array(),
        'updated' => array(array(
            'key' => '799421',
            'identity' => array('exten' => '799421', 'description' => 'Synthetic Conference Updated'),
            'fields' => array(
                'description' => array('before' => 'Synthetic Conference', 'after' => 'Synthetic Conference Updated'),
                'users' => array('before' => '2', 'after' => '3'),
                'userpin' => array('before' => '3141', 'after' => '123456'),
            ),
        )),
    )),
    'astdb' => array('added' => array(), 'removed' => array(), 'updated' => array(
        array('key' => '/CONFERENCE/799421/users', 'fields' => array('value' => array('before' => '2', 'after' => '3'))),
    )),
));
$updatedJson = json_encode($updated['conferenceChanges']);
foreach (array('799421', '3141', '123456', '/CONFERENCE/') as $private) {
    if (strpos($updatedJson, $private) !== false) {
        throw new RuntimeException('Conference update exposed a number, PIN, or raw AstDB path.');
    }
}
if (strpos($updatedJson, 'Maximum participants') === false || strpos($updatedJson, '3') === false
    || strpos($updatedJson, 'protected value changed') === false) {
    throw new RuntimeException('Conference update did not expose the safe participant limit or redact PIN.');
}

$astdbOnly = $presenter->pageModel($base + array(
    'database' => array(),
    'astdb' => array(
        'added' => array(array(
            'key' => '/CONFERENCE/799421/userpin',
            'value' => '[redacted]',
        )),
        'removed' => array(),
        'updated' => array(),
    ),
));
if (!empty($astdbOnly['conferenceChanges'])
    || count($astdbOnly['astdbChanges']['added']) !== 1
    || $astdbOnly['astdbChanges']['added'][0]['key'] !== '/CONFERENCE/799421/userpin') {
    throw new RuntimeException('AstDB-only Conference evidence was incorrectly suppressed as a duplicate.');
}

echo "Conference presentation privacy checks passed.\n";
