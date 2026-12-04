<?php

require dirname(__DIR__) . '/autoload.php';

$presenter = new \FreePBX\modules\Pendingchanges\Presentation\ChangePresenter();
$added = $presenter->record('added', 'recordings', array(
    'id' => '987654',
    'displayname' => 'WhatChanged 4I Synthetic Recording',
    'description' => 'Synthetic silent recording fixture',
    'filename' => 'custom/whatchanged-4i-silent.wav',
    'fcode' => 0,
    'fcode_pass' => 'secret-feature-code-password',
));
$json = json_encode($added);
if ($added['title'] !== 'Recording: WhatChanged 4I Synthetic Recording'
    || $added['summary'] !== 'System Recording configuration'
    || strpos($json, 'custom/whatchanged-4i-silent.wav') !== false
    || strpos($json, 'secret-feature-code-password') !== false
    || strpos($json, '987654') !== false) {
    throw new RuntimeException('System Recording identity or protected values were presented unsafely.');
}
$audio = null;
$password = null;
foreach ($added['fieldRows'] as $row) {
    if ($row['field'] === 'filename') {
        $audio = $row;
    }
    if ($row['field'] === 'fcode_pass') {
        $password = $row;
    }
}
if ($audio === null || $audio['label'] !== 'Associated audio'
    || $audio['after'] !== 'protected value changed'
    || $password === null || $password['label'] !== 'Feature code password'
    || $password['after'] !== 'protected value changed') {
    throw new RuntimeException('System Recording file/password fields were not clearly redacted.');
}

$updated = $presenter->record('updated', 'recordings', array(
    'key' => '987654',
    'identity' => array('id' => '987654', 'displayname' => 'WhatChanged 4I Synthetic Recording'),
    'fields' => array('description' => array(
        'before' => 'Synthetic silent recording fixture',
        'after' => 'Updated synthetic silent recording fixture',
    ), 'filename' => array(
        'before' => 'custom/old-private.wav',
        'after' => 'custom/new-private.wav',
    )),
));
$updatedJson = json_encode($updated);
if (strpos($updatedJson, 'old-private.wav') !== false || strpos($updatedJson, 'new-private.wav') !== false
    || strpos($updatedJson, '987654') !== false
    || strpos($updatedJson, 'Updated synthetic silent recording fixture') === false) {
    throw new RuntimeException('System Recording metadata update did not stay readable and path-safe.');
}

echo "System Recordings presentation checks passed.\n";
