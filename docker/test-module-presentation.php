<?php

$moduleRoot = isset($argv[1]) ? $argv[1] : dirname(__DIR__);
require $moduleRoot . '/autoload.php';

$presenter = new \FreePBX\modules\Pendingchanges\Presentation\ChangePresenter();
$change = $presenter->record('updated', 'modules', array(
    'key' => 'whatchangedlab',
    'identity' => array(
        'modulename' => 'whatchangedlab',
        '__wc_name' => 'WhatChanged Docker Module Fixture',
    ),
    'fields' => array('enabled' => array('before' => 1, 'after' => 0)),
));
$rows = array_column($change['fieldRows'], null, 'field');
if ($change['title'] !== 'Module: WhatChanged Docker Module Fixture — whatchangedlab'
    || $change['summary'] !== 'Module activation and version'
    || $rows['enabled']['label'] !== 'Enabled'
    || $rows['enabled']['before'] !== 'Enabled'
    || $rows['enabled']['after'] !== 'Disabled') {
    throw new RuntimeException('Module Admin evidence was not presented by human name and state.');
}

echo "Module Admin presentation checks passed.\n";
