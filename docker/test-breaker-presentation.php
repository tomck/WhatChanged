<?php

$moduleRoot = isset($argv[1]) ? $argv[1] : dirname(__DIR__);
require $moduleRoot . '/autoload.php';

$presenter = new \FreePBX\modules\Pendingchanges\Presentation\ChangePresenter();

foreach (array('allow.reload', 'pjsip_allow_reload') as $key) {
    $change = $presenter->record('updated', 'kvstore_Sipsettings', array(
        'key' => $key,
        'identity' => array('key' => $key, 'id' => 'pjsip'),
        'fields' => array('val' => array('before' => 'yes', 'after' => 'no')),
    ));
    $values = array_column($change['fieldRows'], null, 'field');
    if ($change['title'] !== 'SIP/PJSIP setting: Allow Transports Reload'
        || $change['summary'] !== 'SIP/PJSIP configuration'
        || $values['val']['label'] !== 'Configured value'
        || $values['val']['before'] !== 'Yes'
        || $values['val']['after'] !== 'No') {
        throw new RuntimeException('Allow Transports Reload evidence was not presented readably.');
    }
}

$secret = 'synthetic-sip-secret-must-not-appear';
$protected = $presenter->record('updated', 'kvstore_Sipsettings', array(
    'key' => 'turnpassword',
    'identity' => array('key' => 'turnpassword', 'id' => 'general'),
    'fields' => array('val' => array('before' => '[redacted]', 'after' => '[redacted]')),
));
$protectedJson = json_encode($protected);
if (strpos($protectedJson, $secret) !== false || strpos($protectedJson, '[redacted]') === false) {
    throw new RuntimeException('Protected SIP/PJSIP evidence was exposed or lost.');
}

$advanced = $presenter->record('updated', 'freepbx_settings', array(
    'key' => 'RINGTIMER',
    'identity' => array('name' => 'RINGTIMER'),
    'fields' => array('value' => array('before' => '15', 'after' => '16')),
));
$advancedValues = array_column($advanced['fieldRows'], null, 'field');
if ($advanced['title'] !== 'Setting: Default extension ring time'
    || $advanced['summary'] !== 'Advanced Settings configuration'
    || $advancedValues['value']['label'] !== 'Configured value'
    || $advancedValues['value']['before'] !== '15'
    || $advancedValues['value']['after'] !== '16') {
    throw new RuntimeException('Advanced Settings evidence was not presented readably.');
}

echo "Breaker presentation and privacy checks passed.\n";
