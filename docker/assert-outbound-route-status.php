<?php

if ($argc !== 2 || !in_array($argv[1], array('create', 'update', 'remove'), true)) {
    fwrite(STDERR, "Usage: php assert-outbound-route-status.php create|update|remove\n");
    exit(2);
}

$root = dirname(__DIR__);
require $root . '/autoload.php';
$status = json_decode(
    file_get_contents('/var/lib/asterisk/pendingchanges-watcher/status.json'),
    true
);
if (!is_array($status)) {
    throw new RuntimeException('Watcher status is not valid JSON.');
}
$presenter = new \FreePBX\modules\Pendingchanges\Presentation\ChangePresenter();
$kind = $argv[1] === 'create' ? 'added' : ($argv[1] === 'remove' ? 'removed' : 'updated');
$routeChanges = isset($status['database_drift']['outbound_routes'][$kind])
    ? $status['database_drift']['outbound_routes'][$kind]
    : array();
$routeReadable = false;
foreach ($routeChanges as $change) {
    $record = $presenter->record($kind, 'outbound_routes', $change);
    if (strpos($record['title'], 'Outbound route: WhatChanged Lab Outbound Route') === 0
        && $record['summary'] === 'Outbound route configuration') {
        $routeReadable = true;
    }
}
if (!$routeReadable) {
    throw new RuntimeException('Live outbound-route evidence was not readable.');
}

$patternKinds = $argv[1] === 'update' ? array('added', 'removed') : array($kind);
$patterns = array();
foreach ($patternKinds as $patternKind) {
    $items = isset($status['database_drift']['outbound_route_patterns'][$patternKind])
        ? $status['database_drift']['outbound_route_patterns'][$patternKind]
        : array();
    foreach ($items as $item) {
        $record = $presenter->record($patternKind, 'outbound_route_patterns', $item);
        if ($record['summary'] !== 'Outbound route dial-pattern configuration') {
            throw new RuntimeException('Live dial-pattern evidence retained a raw summary.');
        }
        $patterns[] = $record['title'];
    }
}
$expectedPatterns = $argv[1] === 'create'
    ? array('Outbound route dial pattern: X.')
    : ($argv[1] === 'remove'
        ? array('Outbound route dial pattern: 9X.')
        : array('Outbound route dial pattern: 9X.', 'Outbound route dial pattern: X.'));
sort($patterns, SORT_STRING);
sort($expectedPatterns, SORT_STRING);
if ($patterns !== $expectedPatterns) {
    throw new RuntimeException('Live outbound-route dial-pattern evidence was incomplete.');
}

if ($argv[1] !== 'update') {
    $emailRows = isset($status['database_drift']['outbound_route_email'][$kind])
        ? $status['database_drift']['outbound_route_email'][$kind]
        : array();
    if (count($emailRows) !== 1) {
        throw new RuntimeException('Live outbound-route notification evidence was missing.');
    }
    $emailRecord = $presenter->record($kind, 'outbound_route_email', $emailRows[0]);
    if ($emailRecord['summary'] !== 'Outbound route notification configuration'
        || strpos($emailRecord['title'], 'Outbound route notifications') !== 0) {
        throw new RuntimeException('Live outbound-route notification evidence was not readable.');
    }
}

echo "Live outbound-route evidence is readable.\n";
