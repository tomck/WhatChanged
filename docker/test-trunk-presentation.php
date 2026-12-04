<?php

$moduleRoot = isset($argv[1]) ? $argv[1] : dirname(__DIR__);
require $moduleRoot . '/autoload.php';

$presenter = new \FreePBX\modules\Pendingchanges\Presentation\ChangePresenter();

$added = $presenter->record('added', 'trunks', array(
    'trunkid' => '42',
    'tech' => 'custom',
    'channelid' => '[redacted]',
    'name' => 'WhatChanged_Lab_Custom_Trunk',
    'outcid' => '[redacted]',
    'disabled' => 'on',
    'maxchans' => '1',
));
$rows = array_column($added['fieldRows'], null, 'field');
if ($added['title'] !== 'Trunk: WhatChanged Lab Custom Trunk'
    || $added['summary'] !== 'Trunk configuration'
    || $rows['channelid']['label'] !== 'Custom dial string'
    || $rows['channelid']['after'] !== '[redacted]'
    || $rows['outcid']['after'] !== '[redacted]'
    || $rows['disabled']['after'] !== 'Yes') {
    throw new RuntimeException('Trunk evidence was not readable and protected.');
}

$updated = $presenter->record('updated', 'trunks', array(
    'key' => '[redacted]',
    'identity' => array('name' => 'WhatChanged_Lab_Custom_Trunk_Updated'),
    'fields' => array(
        'name' => array(
            'before' => 'WhatChanged_Lab_Custom_Trunk',
            'after' => 'WhatChanged_Lab_Custom_Trunk_Updated',
        ),
    ),
));
$updatedRows = array_column($updated['fieldRows'], null, 'field');
if ($updated['title'] !== 'Trunk: WhatChanged Lab Custom Trunk Updated'
    || $updatedRows['name']['label'] !== 'Trunk name'
    || $updatedRows['name']['before'] !== 'WhatChanged_Lab_Custom_Trunk'
    || $updatedRows['name']['after'] !== 'WhatChanged_Lab_Custom_Trunk_Updated') {
    throw new RuntimeException('Trunk update evidence lost its human identity.');
}

echo "Trunk presentation and privacy checks passed.\n";
