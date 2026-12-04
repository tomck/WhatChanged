<?php

if ($argc !== 2 || !in_array($argv[1], array('enable', 'disable'), true)) {
    fwrite(STDERR, "Usage: php assert-module-status.php enable|disable\n");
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
$changes = isset($status['database_drift']['modules']['updated'])
    ? $status['database_drift']['modules']['updated']
    : array();
$presenter = new \FreePBX\modules\Pendingchanges\Presentation\ChangePresenter();
$expectedAfter = $argv[1] === 'enable' ? 'Enabled' : 'Disabled';
$matched = false;
foreach ($changes as $change) {
    if ((isset($change['key']) ? $change['key'] : '') !== 'whatchangedlab') {
        continue;
    }
    $record = $presenter->record('updated', 'modules', $change);
    $rows = array_column($record['fieldRows'], null, 'field');
    if ($record['title'] !== 'Module: WhatChanged Docker Module Fixture — whatchangedlab'
        || $record['summary'] !== 'Module activation and version'
        || !isset($rows['enabled'])
        || $rows['enabled']['after'] !== $expectedAfter) {
        throw new RuntimeException('Live Module Admin evidence was not readable.');
    }
    $matched = true;
}
if (!$matched) {
    throw new RuntimeException('Live Module Admin fixture evidence was missing.');
}

echo "Live Module Admin evidence is readable.\n";
