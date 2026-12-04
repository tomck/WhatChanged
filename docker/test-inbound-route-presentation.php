<?php

require dirname(__DIR__) . '/autoload.php';

$presenter = new \FreePBX\modules\Pendingchanges\Presentation\ChangePresenter();
$base = $presenter->record('added', 'incoming', array(
    'extension' => '5555550142',
    'cidnum' => '',
    'description' => 'WhatChanged Fixture Route',
    'destination' => 'from-did-direct,79041,1',
    'pricid' => '',
));
$callerSpecific = $presenter->record('added', 'incoming', array(
    'extension' => '5555550142',
    'cidnum' => '5555550198',
    'description' => 'WhatChanged Fixture Caller Route',
    'destination' => 'ext-group,79042,1',
));

if (strpos($base['title'], 'WhatChanged Fixture Route') === false
    || strpos($base['title'], 'Any Caller ID') === false
    || strpos($callerSpecific['title'], 'WhatChanged Fixture Caller Route') === false
    || strpos($callerSpecific['title'], 'Caller ID 5555550198') === false
    || $base['title'] === $callerSpecific['title']) {
    throw new RuntimeException('inbound route labels did not preserve distinct DID/caller-ID route identities');
}
if ($base['summary'] !== 'Inbound route configuration') {
    throw new RuntimeException('inbound route evidence remained generically labeled as raw evidence');
}

$updated = $presenter->record('updated', 'incoming', array(
    'key' => '|5555550143',
    'identity' => array('extension' => '5555550143', 'cidnum' => ''),
    'fields' => array(
        'description' => array('before' => 'WhatChanged Fixture Route', 'after' => 'WhatChanged Fixture Route Updated'),
        'extension' => array('before' => '5555550142', 'after' => '5555550143'),
        'cidnum' => array('before' => '', 'after' => '5555550198'),
        'destination' => array('before' => 'from-did-direct,79041,1', 'after' => 'ext-group,79042,1'),
        'pricid' => array('before' => '', 'after' => 'CHECKED'),
        'privacyman' => array('before' => 0, 'after' => 1),
        'faxenabled' => array('before' => '', 'after' => 'CHECKED'),
        'alertinfo' => array('before' => '', 'after' => 'custom'),
    ),
));
$labels = array_column($updated['fieldRows'], 'label', 'field');
$values = array_column($updated['fieldRows'], 'after', 'field');
if (strpos($updated['title'], 'WhatChanged Fixture Route Updated') === false
    || $labels['extension'] !== 'DID number'
    || $labels['cidnum'] !== 'Caller ID number'
    || $labels['destination'] !== 'Destination'
    || $labels['pricid'] !== 'CID priority route'
    || $labels['privacyman'] !== 'Privacy Manager'
    || $labels['faxenabled'] !== 'Fax detection'
    || $labels['alertinfo'] !== 'Alert information'
    || $values['destination'] !== 'Ring Group 79042'
    || $values['pricid'] !== 'Yes'
    || $values['privacyman'] !== 'Yes'
    || $values['faxenabled'] !== 'Yes'
    || $values['alertinfo'] !== 'Custom'
    || strpos($updated['summary'], 'Raw evidence') !== false) {
    throw new RuntimeException('inbound route update evidence was not presented readably');
}

$specificUpdate = $presenter->record('updated', 'incoming', array(
    'key' => '5555550198|5555550142',
    'identity' => array('extension' => '5555550142', 'description' => 'WhatChanged Fixture Caller Route'),
    'fields' => array('destination' => array('before' => 'from-did-direct,79041,1', 'after' => 'ext-group,79042,1')),
));
if (strpos($specificUpdate['title'], 'Caller ID 5555550198') === false) {
    throw new RuntimeException('updated caller-ID-specific route lost its distinct composite identity');
}

$removed = $presenter->record('removed', 'incoming', array(
    'extension' => '5555550142',
    'cidnum' => '',
    'description' => 'WhatChanged Fixture Route',
));
if (strpos($removed['title'], 'WhatChanged Fixture Route') === false
    || strpos($removed['title'], 'Any Caller ID') === false) {
    throw new RuntimeException('inbound route removal lost its stable human label');
}

echo "Inbound route presentation checks passed.\n";
