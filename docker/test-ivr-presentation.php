<?php

require dirname(__DIR__) . '/autoload.php';

$presenter = new \FreePBX\modules\Pendingchanges\Presentation\ChangePresenter();
$added = $presenter->record('added', 'ivr_details', array(
    'id' => 14,
    'name' => 'WhatChanged 4H Synthetic IVR',
    'description' => 'WhatChanged 4H Synthetic IVR',
    'announcement' => null,
    'directdial' => 'ext-local',
    'timeout_time' => 10,
    'invalid_loops' => 3,
));
$labels = array_column($added['fieldRows'], 'label', 'field');
$values = array_column($added['fieldRows'], 'after', 'field');
if ($added['title'] !== 'IVR: WhatChanged 4H Synthetic IVR'
    || $added['summary'] !== 'IVR configuration'
    || $labels['timeout_time'] !== 'Digit timeout'
    || $values['directdial'] !== 'Yes'
    || isset($added['details']['id'])) {
    throw new RuntimeException('IVR identity, labels, or readable values were not presented safely');
}

$entry = $presenter->record('added', 'ivr_entries', array(
    'ivr_id' => 14, 'selection' => '7', 'dest' => 'from-did-direct,79082,1', 'ivr_ret' => 0,
));
$entryJson = json_encode($entry);
$entryRows = array_column($entry['fieldRows'], 'after', 'field');
if ($entry['title'] !== 'IVR menu entry 7'
    || $entryRows['dest'] !== 'Extension 79082'
    || $entryRows['ivr_ret'] !== 'No'
    || strpos($entryJson, 'ivr_id') !== false
    || strpos($entryJson, 'from-did-direct') !== false) {
    throw new RuntimeException('IVR digit routing was not rendered readably or retained internal IDs');
}

$update = $presenter->record('updated', 'ivr_details', array(
    'key' => '14',
    'identity' => array('id' => 14, 'name' => 'WhatChanged 4H Synthetic IVR'),
    'fields' => array(
        'timeout_time' => array('before' => '10', 'after' => '8'),
        'invalid_destination' => array('before' => '', 'after' => 'from-did-direct,79083,1'),
        'directdial' => array('before' => 'ext-local', 'after' => ''),
    ),
));
$updateRows = array_column($update['fieldRows'], null, 'field');
if ($updateRows['timeout_time']['before'] !== '10'
    || $updateRows['timeout_time']['after'] !== '8'
    || $updateRows['invalid_destination']['after'] !== 'Extension 79083'
    || $updateRows['directdial']['before'] !== 'Yes'
    || $updateRows['directdial']['after'] !== 'No') {
    throw new RuntimeException('IVR before/after controls or destination were not readable');
}

$retry = $presenter->record('updated', 'ivr_details', array(
    'key' => '14',
    'identity' => array('id' => 14, 'name' => 'WhatChanged 4H Synthetic IVR'),
    'fields' => array(
        'timeout_time' => array('before' => '10', 'after' => '8'),
        'invalid_loops' => array('before' => '3', 'after' => '2'),
        'timeout_loops' => array('before' => '3', 'after' => '2'),
    ),
));
$retryRows = array_column($retry['fieldRows'], 'label', 'field');
if ($retryRows['timeout_time'] !== 'Digit timeout'
    || $retryRows['invalid_loops'] !== 'Invalid retries'
    || $retryRows['timeout_loops'] !== 'Timeout retries') {
    throw new RuntimeException('IVR timeout/retry fields were not labeled readably');
}

echo "IVR presentation checks passed.\n";
