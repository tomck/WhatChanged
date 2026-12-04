<?php

$moduleRoot = isset($argv[1]) ? $argv[1] : dirname(__DIR__);
require $moduleRoot . '/autoload.php';

$presenter = new \FreePBX\modules\Pendingchanges\Presentation\ChangePresenter();
$added = $presenter->record('added', 'paging_config', array(
    'page_group' => '[redacted]', 'description' => 'WhatChanged 4M Paging Group',
    'force_page' => '[redacted]', 'duplex' => '[redacted]', 'announcement' => '[redacted]',
));
$addedJson = json_encode($added);
$groupRows = array_column($added['fieldRows'], null, 'label');
if ($added['title'] !== 'Paging group: WhatChanged 4M Paging Group'
    || $added['summary'] !== 'Paging group configuration'
    || $groupRows['Paging group name']['after'] !== 'WhatChanged 4M Paging Group'
    || $groupRows['Protected settings']['after'] !== 'protected value changed'
    || $groupRows['Paging group name']['field'] !== ''
    || strpos($addedJson, '79070') !== false
    || strpos($addedJson, 'page_group') !== false
    || strpos($addedJson, 'announcement') !== false) {
    throw new RuntimeException('Paging group creation exposed an identifier, unsupported setting, or unreadable name.');
}

$membership = $presenter->record('added', 'paging_groups', array(
    'page_number' => '[redacted]', 'ext' => '[redacted]',
));
$membershipJson = json_encode($membership);
if ($membership['title'] !== 'Paging group membership'
    || count($membership['fieldRows']) !== 1
    || $membership['fieldRows'][0]['label'] !== 'Member list'
    || $membership['fieldRows'][0]['after'] !== 'protected value changed'
    || strpos($membershipJson, '79070') !== false
    || strpos($membershipJson, '79071') !== false
    || strpos($membershipJson, 'page_number') !== false
    || strpos($membershipJson, 'Member destination') !== false) {
    throw new RuntimeException('Paging membership exposed a group or extension identifier.');
}

$update = $presenter->record('updated', 'paging_config', array(
    'key' => '[redacted]',
    'identity' => array('page_group' => '[redacted]', 'description' => 'WhatChanged 4M Paging Group'),
    'fields' => array(
        'description' => array('before' => 'WhatChanged 4M Paging Group', 'after' => 'WhatChanged 4M Paging Updated'),
        'duplex' => array('before' => '0', 'after' => '1'),
    ),
));
$updateRows = array_column($update['fieldRows'], null, 'label');
$updateJson = json_encode($update);
if ($update['title'] !== 'Paging group: WhatChanged 4M Paging Updated'
    || $updateRows['Paging group name']['before'] !== 'WhatChanged 4M Paging Group'
    || $updateRows['Paging group name']['after'] !== 'WhatChanged 4M Paging Updated'
    || $updateRows['Protected settings']['before'] !== 'protected value changed'
    || $updateRows['Protected settings']['after'] !== 'protected value changed'
    || $updateRows['Paging group name']['field'] !== ''
    || strpos($updateJson, '79070') !== false
    || strpos($updateJson, 'page_group') !== false) {
    throw new RuntimeException('Paging update did not preserve safe description changes and protect other values.');
}

$extension = $presenter->extension('added', array(
    'id' => '79071', 'name' => 'WhatChanged 4M Paging Member One',
    'evidence' => array('Extension' => array('extension' => '79071', 'name' => 'WhatChanged 4M Paging Member One')),
));
$extensionJson = json_encode($extension);
if ($extension['title'] !== '79071 — WhatChanged 4M Paging Member One'
    || strpos($extensionJson, '79071') === false
    || strpos($extensionJson, 'WhatChanged 4M Paging Member One') === false) {
    throw new RuntimeException('Authenticated Core extension evidence lost its readable admin identity.');
}

echo "Paging presentation privacy checks passed.\n";
