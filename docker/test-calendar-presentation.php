<?php

$moduleRoot = isset($argv[1]) ? $argv[1] : dirname(__DIR__);
require $moduleRoot . '/autoload.php';

$presenter = new \FreePBX\modules\Pendingchanges\Presentation\ChangePresenter();
$base = array(
    'watcher_health' => array('state' => 'healthy', 'label' => 'Healthy', 'severity' => 'success'),
    'data_current' => true,
    'baseline_provenance' => array('state' => 'trusted'),
    'coverage_regressed' => false,
    'pending' => false,
    'message' => '',
    'generated_files' => array(),
    'module_files' => array(),
    'astdb' => array(),
);
$table = 'kvstore_FreePBX_modules_Calendar';
$private = array(
    'f3e4cafe-1234-5678-9012-abcdefabcdef',
    'https://private-calendar.invalid/feed.ics',
    'oauth-secret-synthetic',
    'event-subject-private',
    'America/Chicago',
    'serialized-calendar-json',
);

$add = $presenter->pageModel($base + array(
    'database' => array($table => array(
        'added' => array(array(
            'key' => 'protected hmac-sha256:abcdefgh', 'id' => 'calendars', 'type' => 'json-arr',
            'val' => 'protected hmac-sha256:ijklmnop', '__wc_name' => 'Owned Local Calendar',
            '__wc_description' => 'Safe metadata description', '__wc_type' => 'Local',
            '__wc_timezone' => 'protected hmac-sha256:qrstuvwx',
            '__wc_other' => 'protected hmac-sha256:yzabcdef',
        )),
        'removed' => array(), 'updated' => array(),
    )),
));
$addJson = json_encode($add['calendarChanges']);
foreach ($private as $value) {
    if (strpos($addJson, $value) !== false) {
        throw new RuntimeException('Local Calendar add evidence exposed a protected identifier or value.');
    }
}
if (count($add['calendarChanges']) !== 1
    || strpos($addJson, 'Owned Local Calendar') === false
    || strpos($addJson, 'Safe metadata description') === false
    || strpos($addJson, 'Local') === false
    || strpos($addJson, 'protected value changed') === false
    || !empty($add['otherDatabaseChanges'][$table])) {
    throw new RuntimeException('Local Calendar add evidence was not readable and protected.');
}

$update = $presenter->pageModel($base + array(
    'database' => array($table => array(
        'added' => array(), 'removed' => array(),
        'updated' => array(array(
            'key' => 'protected row key',
            'fields' => array(
                '__wc_description' => array('before' => 'Safe metadata description', 'after' => 'Updated safe description'),
                '__wc_timezone' => array('before' => 'protected before', 'after' => 'protected after'),
                '__wc_other' => array('before' => 'protected before', 'after' => 'protected after'),
            ),
        )),
    )),
));
$updateJson = json_encode($update['calendarChanges']);
foreach ($private as $value) {
    if (strpos($updateJson, $value) !== false) {
        throw new RuntimeException('Local Calendar update evidence exposed a protected identifier or value.');
    }
}
if (strpos($updateJson, 'Safe metadata description') === false
    || strpos($updateJson, 'Updated safe description') === false
    || strpos($updateJson, 'protected value changed') === false
    || !empty($update['otherDatabaseChanges'][$table])) {
    throw new RuntimeException('Local Calendar update evidence lost safe metadata or exposed protected settings.');
}

$remove = $presenter->pageModel($base + array(
    'database' => array($table => array(
        'added' => array(), 'updated' => array(),
        'removed' => array(array(
            'key' => 'protected row key', 'id' => 'calendars', 'type' => 'json-arr',
            'val' => 'protected serialized value', '__wc_name' => 'Owned Local Calendar',
            '__wc_description' => 'Updated safe description', '__wc_type' => 'Local',
            '__wc_timezone' => 'protected before', '__wc_other' => 'protected before',
        )),
    )),
));
$removeJson = json_encode($remove['calendarChanges']);
foreach ($private as $value) {
    if (strpos($removeJson, $value) !== false) {
        throw new RuntimeException('Local Calendar removal evidence exposed a protected identifier or value.');
    }
}
if (strpos($removeJson, 'Updated safe description') === false
    || strpos($removeJson, 'Local') === false
    || !empty($remove['otherDatabaseChanges'][$table])) {
    throw new RuntimeException('Local Calendar removal evidence was not readable and protected.');
}

echo "Local Calendar presentation privacy checks passed.\n";
