<?php

require dirname(__DIR__) . '/autoload.php';

$presenter = new \FreePBX\modules\Pendingchanges\Presentation\ChangePresenter();
$group = $presenter->record('added', 'timegroups_groups', array(
    'id' => 47, 'description' => 'WhatChanged 4G Synthetic Time Group',
));
$groupRows = array_column($group['fieldRows'], null, 'field');
if ($group['title'] !== 'Time Group: WhatChanged 4G Synthetic Time Group'
    || $group['summary'] !== 'Time Group and Time Condition configuration'
    || $groupRows['description']['label'] !== 'Time Group description') {
    throw new RuntimeException('Time Group identity and description were not readable');
}

$schedule = $presenter->record('added', 'timegroups_details', array(
    'id' => 1, 'timegroupid' => 47, 'time' => '09:00-17:00|mon-fri|*|*',
));
if ($schedule['title'] !== 'Time Group schedule'
    || $schedule['fieldRows'][2]['label'] !== 'Schedule'
    || $schedule['fieldRows'][2]['after'] !== '09:00-17:00; Monday–Friday; all days of month; all months') {
    throw new RuntimeException('Time Group schedule was not rendered readably');
}

$condition = $presenter->record('added', 'timeconditions', array(
    'timeconditions_id' => 83,
    'displayname' => 'WhatChanged 4G Synthetic Time Condition',
    'time' => '47',
    'truegoto' => 'from-did-direct,79071,1',
    'falsegoto' => 'from-did-direct,79072,1',
    'fcc_password' => 'NEVER-RENDER-OVERRIDE-PIN',
    'invert_hint' => '0',
));
$rows = array_column($condition['fieldRows'], 'after', 'field');
$labels = array_column($condition['fieldRows'], 'label', 'field');
$encoded = json_encode(array($condition['title'], $condition['details'], $condition['fieldRows']));
if ($condition['title'] !== 'Time Condition: WhatChanged 4G Synthetic Time Condition'
    || $labels['truegoto'] !== 'Destination when matched'
    || $rows['truegoto'] !== 'Extension 79071'
    || $rows['falsegoto'] !== 'Extension 79072'
    || $rows['fcc_password'] !== 'Protected value changed'
    || strpos($encoded, 'NEVER-RENDER-OVERRIDE-PIN') !== false) {
    throw new RuntimeException('Time Condition destination labels or override PIN protection failed');
}

$override = $presenter->record('updated', 'AstDB', array(
    'key' => '/TC/83',
    'fields' => array('value' => array('before' => 'false_sticky', 'after' => 'true')),
));
if ($override['title'] !== 'Time Condition 83 — Override state'
    || $override['fieldRows'][0]['before'] !== 'Permanently unmatched'
    || $override['fieldRows'][0]['after'] !== 'Temporary matched'
    || strpos(json_encode($override), '/TC/') !== false) {
    throw new RuntimeException('Time Condition override state was not rendered safely');
}

echo "Time Group and Time Condition presentation checks passed.\n";
