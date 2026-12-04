<?php

require dirname(__DIR__) . '/autoload.php';

$presenter = new \FreePBX\modules\Pendingchanges\Presentation\ChangePresenter();
$added = $presenter->record('added', 'queues_config', array(
    'extension' => '79050',
    'descr' => 'WhatChanged Queue Fixture',
    'dest' => 'from-did-direct,79051,1',
    'password' => 'NEVER-RENDER-QUEUE-PASSWORD',
));
$fields = array_column($added['fieldRows'], 'after', 'field');
$labels = array_column($added['fieldRows'], 'label', 'field');
$encoded = json_encode(array($added['title'], $added['details'], $added['fieldRows']));
if (strpos($added['title'], 'WhatChanged Queue Fixture') === false
    || strpos($added['title'], 'number 79050') === false
    || $added['summary'] !== 'Queue configuration'
    || $labels['descr'] !== 'Queue name'
    || $labels['dest'] !== 'Failover destination'
    || $fields['dest'] !== 'Extension 79051'
    || $fields['password'] !== 'Protected value changed'
    || strpos($encoded, 'NEVER-RENDER-QUEUE-PASSWORD') !== false) {
    throw new RuntimeException('queue configuration identity, labels, destination, or password protection failed');
}

$nameUpdate = $presenter->record('updated', 'queues_config', array(
    'key' => '79050',
    'identity' => array('extension' => '79050', 'descr' => 'WhatChanged Queue Fixture'),
    'fields' => array('descr' => array('before' => 'WhatChanged Queue Fixture', 'after' => 'WhatChanged Queue Fixture Updated')),
));
if (strpos($nameUpdate['title'], 'WhatChanged Queue Fixture Updated') === false
    || $nameUpdate['fieldRows'][0]['label'] !== 'Queue name') {
    throw new RuntimeException('queue name update was not rendered with its stable human label');
}

$member = $presenter->record('added', 'queues_details', array(
    'id' => '79050', 'keyword' => 'member', 'data' => 'PJSIP/79051,0', 'flags' => '0',
));
$memberJson = json_encode(array($member['title'], $member['details'], $member['fieldRows']));
if (strpos($member['title'], 'Queue number 79050') === false
    || strpos($member['title'], 'Static agent member') === false
    || $member['fieldRows'][0]['label'] !== 'Static agent member'
    || $member['fieldRows'][0]['after'] !== 'PJSIP member 79051 (penalty 0)'
    || strpos($memberJson, 'keyword') !== false
    || strpos($memberJson, 'flags') !== false
    || strpos($memberJson, 'PJSIP/79051,0') !== false
    || strpos($member['summary'], 'Raw evidence') !== false) {
    throw new RuntimeException('queue static member evidence was not rendered readably');
}

$setting = $presenter->record('updated', 'queues_details', array(
    'key' => '79050|strategy|ringall',
    'identity' => array('id' => '79050', 'keyword' => 'strategy', 'data' => 'ringall'),
    'fields' => array('data' => array('before' => 'ringall', 'after' => 'leastrecent')),
));
if ($setting['fieldRows'][0]['label'] !== 'Ring strategy'
    || $setting['fieldRows'][0]['before'] !== 'Ring All'
    || $setting['fieldRows'][0]['after'] !== 'Least Recent') {
    throw new RuntimeException('queue setting before/after values were not readable');
}

$announcement = $presenter->record('updated', 'queues_details', array(
    'key' => '79050|announce-frequency|0',
    'identity' => array('id' => '79050', 'keyword' => 'announce-frequency', 'data' => '0'),
    'fields' => array('data' => array('before' => '0', 'after' => '30')),
));
if ($announcement['fieldRows'][0]['label'] !== 'Wait announcement frequency'
    || $announcement['fieldRows'][0]['before'] !== 'Disabled'
    || $announcement['fieldRows'][0]['after'] !== '30 seconds') {
    throw new RuntimeException('Queue announcement persistence names were not rendered readably');
}

$dynamicPolicy = $presenter->record('updated', 'AstDB', array(
    'key' => '/QPENALTY/79050/dynmemberonly',
    'fields' => array('value' => array('before' => 'no', 'after' => 'yes')),
));
$dynamicJson = json_encode($dynamicPolicy);
if ($dynamicPolicy['title'] !== 'Queue number 79050 — Restrict dynamic agents'
    || $dynamicPolicy['summary'] !== 'Queue policy evidence'
    || $dynamicPolicy['fieldRows'][0]['before'] !== 'No'
    || $dynamicPolicy['fieldRows'][0]['after'] !== 'Yes'
    || strpos($dynamicJson, '/QPENALTY/') !== false) {
    throw new RuntimeException('Queue AstDB policy was not rendered readably');
}

echo "Queue presentation checks passed.\n";
