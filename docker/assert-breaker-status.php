<?php

if ($argc !== 2 || !in_array($argv[1], array('sip', 'advanced'), true)) {
    fwrite(STDERR, "Usage: php assert-breaker-status.php sip|advanced\n");
    exit(2);
}

$root = dirname(__DIR__);
require $root . '/autoload.php';
$path = '/var/lib/asterisk/pendingchanges-watcher/status.json';
$status = json_decode(file_get_contents($path), true);
if (!is_array($status)) {
    throw new RuntimeException('Watcher status is not valid JSON.');
}
$presenter = new \FreePBX\modules\Pendingchanges\Presentation\ChangePresenter();

if ($argv[1] === 'sip') {
    $changes = isset($status['database_drift']['kvstore_Sipsettings']['updated'])
        ? $status['database_drift']['kvstore_Sipsettings']['updated']
        : array();
    $expected = array('allow.reload' => true, 'pjsip_allow_reload' => true);
    foreach ($changes as $change) {
        $key = isset($change['key']) ? (string) $change['key'] : '';
        if (!isset($expected[$key])) {
            continue;
        }
        $record = $presenter->record('updated', 'kvstore_Sipsettings', $change);
        $rows = array_column($record['fieldRows'], null, 'field');
        if ($record['title'] !== 'SIP/PJSIP setting: Allow Transports Reload'
            || $record['summary'] !== 'SIP/PJSIP configuration'
            || !isset($rows['val'])
            || !in_array($rows['val']['before'], array('Yes', 'No'), true)
            || !in_array($rows['val']['after'], array('Yes', 'No'), true)
            || $rows['val']['before'] === $rows['val']['after']) {
            throw new RuntimeException('Live SIP/PJSIP breaker evidence was not readable.');
        }
        unset($expected[$key]);
    }
    if (!empty($expected)) {
        throw new RuntimeException('Live SIP/PJSIP breaker evidence was incomplete.');
    }
} else {
    $changes = isset($status['database_drift']['freepbx_settings']['updated'])
        ? $status['database_drift']['freepbx_settings']['updated']
        : array();
    $matched = false;
    foreach ($changes as $change) {
        if ((isset($change['key']) ? (string) $change['key'] : '') !== 'RINGTIMER') {
            continue;
        }
        $record = $presenter->record('updated', 'freepbx_settings', $change);
        $rows = array_column($record['fieldRows'], null, 'field');
        if ($record['title'] !== 'Setting: Default extension ring time'
            || $record['summary'] !== 'Advanced Settings configuration'
            || !isset($rows['value'])
            || $rows['value']['before'] === $rows['value']['after']) {
            throw new RuntimeException('Live Advanced Settings breaker evidence was not readable.');
        }
        $matched = true;
    }
    if (!$matched) {
        throw new RuntimeException('Live Advanced Settings breaker evidence was missing.');
    }
}

echo "Live breaker evidence is readable.\n";
