<?php

if ($argc !== 2 || !in_array($argv[1], array('create', 'update', 'remove'), true)) {
    fwrite(STDERR, "Usage: php assert-trunk-status.php create|update|remove\n");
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
$changes = isset($status['database_drift']['trunks'][$kind])
    ? $status['database_drift']['trunks'][$kind]
    : array();
$matched = false;
foreach ($changes as $change) {
    $record = $presenter->record($kind, 'trunks', $change);
    if (strpos($record['title'], 'Trunk: WhatChanged Lab Custom Trunk') !== 0
        || $record['summary'] !== 'Trunk configuration') {
        continue;
    }
    $encoded = json_encode($record);
    if (strpos($encoded, 'Local/invalid@from-internal') !== false) {
        throw new RuntimeException('Live trunk evidence exposed the protected dial string.');
    }
    if ($argv[1] !== 'update' && strpos($encoded, '[redacted]') === false) {
        throw new RuntimeException('Live trunk evidence lost its protected dial-string marker.');
    }
    $matched = true;
}
if (!$matched) {
    throw new RuntimeException('Live trunk evidence was missing or unreadable.');
}

echo "Live trunk evidence is readable and protected.\n";
