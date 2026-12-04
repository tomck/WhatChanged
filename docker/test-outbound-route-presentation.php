<?php

$moduleRoot = isset($argv[1]) ? $argv[1] : dirname(__DIR__);
require $moduleRoot . '/autoload.php';

$presenter = new \FreePBX\modules\Pendingchanges\Presentation\ChangePresenter();

$added = $presenter->record('added', 'outbound_routes', array(
    'route_id' => '42',
    'name' => 'WhatChanged Lab Outbound Route',
    'outcid' => '',
    'password' => '[redacted]',
));
$addedRows = array_column($added['fieldRows'], null, 'field');
if ($added['title'] !== 'Outbound route: WhatChanged Lab Outbound Route'
    || $added['summary'] !== 'Outbound route configuration'
    || $addedRows['name']['label'] !== 'Route name'
    || $addedRows['password']['label'] !== 'Route password'
    || $addedRows['password']['after'] !== '[redacted]') {
    throw new RuntimeException('Outbound route evidence was not readable and protected.');
}

$updated = $presenter->record('updated', 'outbound_routes', array(
    'key' => '42',
    'identity' => array('name' => 'WhatChanged Lab Outbound Route Updated'),
    'fields' => array(
        'name' => array(
            'before' => 'WhatChanged Lab Outbound Route',
            'after' => 'WhatChanged Lab Outbound Route Updated',
        ),
    ),
));
$updatedRows = array_column($updated['fieldRows'], null, 'field');
if ($updated['title'] !== 'Outbound route: WhatChanged Lab Outbound Route Updated'
    || $updatedRows['name']['before'] !== 'WhatChanged Lab Outbound Route'
    || $updatedRows['name']['after'] !== 'WhatChanged Lab Outbound Route Updated') {
    throw new RuntimeException('Outbound route update evidence lost its human identity.');
}

$pattern = $presenter->record('added', 'outbound_route_patterns', array(
    'route_id' => '42',
    'match_pattern_prefix' => '',
    'match_pattern_pass' => '9X.',
    'match_cid' => '',
    'prepend_digits' => '',
));
$patternRows = array_column($pattern['fieldRows'], null, 'field');
if ($pattern['title'] !== 'Outbound route dial pattern: 9X.'
    || $pattern['summary'] !== 'Outbound route dial-pattern configuration'
    || $patternRows['match_pattern_pass']['label'] !== 'Dial pattern'
    || $patternRows['match_pattern_pass']['after'] !== '9X.') {
    throw new RuntimeException('Outbound route dial-pattern evidence was not readable.');
}

$notifications = $presenter->record('added', 'outbound_route_email', array(
    'route_id' => '42',
    'emailfrom' => '[redacted]',
    'emailto' => '[redacted]',
    'emailsubject' => '[redacted]',
    'emailbody' => '[redacted]',
));
$notificationRows = array_column($notifications['fieldRows'], null, 'field');
if ($notifications['title'] !== 'Outbound route notifications — Route 42'
    || $notifications['summary'] !== 'Outbound route notification configuration'
    || $notificationRows['emailto']['label'] !== 'Notification recipients'
    || $notificationRows['emailto']['after'] !== '[redacted]'
    || $notificationRows['emailsubject']['after'] !== '[redacted]') {
    throw new RuntimeException('Outbound route notification evidence was not readable and protected.');
}

echo "Outbound route presentation and privacy checks passed.\n";
