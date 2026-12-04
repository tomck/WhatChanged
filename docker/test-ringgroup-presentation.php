<?php

require dirname(__DIR__) . '/autoload.php';

$presenter = new \FreePBX\modules\Pendingchanges\Presentation\ChangePresenter();
$added = $presenter->record('added', 'ringgroups', array(
    'grpnum' => '79060', 'description' => 'WhatChanged 4F Synthetic Ring Group',
    'grplist' => '79062-79061', 'strategy' => 'ringall', 'grptime' => '25',
    'grppre' => 'WhatChanged Ring:', 'postdest' => 'from-did-direct,79062,1',
    'cwignore' => 'yes', 'fixedcid' => 'NEVER-RENDER-CALLER-ID',
));
$rows = array_column($added['fieldRows'], 'after', 'field');
$labels = array_column($added['fieldRows'], 'label', 'field');
$encoded = json_encode(array($added['title'], $added['details'], $added['fieldRows']));
if ($added['title'] !== 'Ring Group: WhatChanged 4F Synthetic Ring Group — number 79060'
    || $added['summary'] !== 'Ring Group configuration'
    || $labels['grplist'] !== 'Extension order'
    || $rows['grplist'] !== 'Extensions 79062 → 79061'
    || $labels['strategy'] !== 'Ring strategy'
    || $rows['strategy'] !== 'Ring All'
    || $rows['grptime'] !== '25 seconds'
    || $labels['postdest'] !== 'Failover destination'
    || $rows['postdest'] !== 'Extension 79062'
    || $rows['cwignore'] !== 'Yes'
    || $rows['fixedcid'] !== 'Protected value changed'
    || strpos($encoded, 'NEVER-RENDER-CALLER-ID') !== false) {
    throw new RuntimeException('Ring Group row identity, readable fields, or protected value failed');
}

$update = $presenter->record('updated', 'ringgroups', array(
    'key' => '79060',
    'identity' => array('grpnum' => '79060', 'description' => 'WhatChanged 4F Synthetic Ring Group'),
    'fields' => array(
        'description' => array('before' => 'WhatChanged 4F Synthetic Ring Group', 'after' => 'WhatChanged 4F Synthetic Ring Group Updated'),
        'grplist' => array('before' => '79061', 'after' => '79062-79061'),
        'grppre' => array('before' => '', 'after' => 'WhatChanged Ring:'),
        'strategy' => array('before' => 'ringall', 'after' => 'hunt-prim'),
    ),
));
$updateRows = array_column($update['fieldRows'], null, 'field');
if (strpos($update['title'], 'WhatChanged 4F Synthetic Ring Group Updated') === false
    || $updateRows['grplist']['before'] !== 'Extensions 79061'
    || $updateRows['grplist']['after'] !== 'Extensions 79062 → 79061'
    || $updateRows['grppre']['label'] !== 'Caller ID name prefix'
    || $updateRows['strategy']['after'] !== 'Hunt, Primary First') {
    throw new RuntimeException('Ring Group before/after values were not readable');
}

$callerId = $presenter->record('updated', 'AstDB', array(
    'key' => '/RINGGROUP/79060/changecid',
    'fields' => array('value' => array('before' => 'default', 'after' => 'did')),
));
$callerJson = json_encode($callerId);
if ($callerId['title'] !== 'Ring Group 79060 — Caller ID mode'
    || $callerId['fieldRows'][0]['before'] !== 'Default'
    || $callerId['fieldRows'][0]['after'] !== 'Use Dialed Number'
    || strpos($callerJson, '/RINGGROUP/') !== false) {
    throw new RuntimeException('Ring Group immediate Caller ID policy was not presented semantically');
}

$fixedCallerId = $presenter->record('updated', 'AstDB', array(
    'key' => '/RINGGROUP/79060/fixedcid',
    'fields' => array('value' => array('before' => '', 'after' => '5558675309')),
));
if ($fixedCallerId['fieldRows'][0]['after'] !== 'Protected value changed'
    || strpos(json_encode($fixedCallerId), '5558675309') !== false
    || strpos(json_encode($fixedCallerId), '/RINGGROUP/') !== false) {
    throw new RuntimeException('Ring Group fixed Caller ID was exposed');
}

echo "Ring Group presentation checks passed.\n";
