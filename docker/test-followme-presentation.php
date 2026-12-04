<?php

require dirname(__DIR__) . '/autoload.php';

$presenter = new \FreePBX\modules\Pendingchanges\Presentation\ChangePresenter();
$model = $presenter->pageModel(array(
    'database' => array(
        'findmefollow' => array(
            'added' => array(array(
                'grpnum' => '79121', 'strategy' => 'ringallv2-prim', 'grptime' => 20,
                'pre_ring' => 3, 'grplist' => '79121', 'postdest' => 'ext-local,79121,dest',
                'needsconf' => '', 'annmsg_id' => '555001', 'grppre' => 'private caller prefix',
            )),
            'removed' => array(), 'updated' => array(),
        ),
    ),
    'astdb' => array(
        'added' => array(
            array('key' => '/AMPUSER/79121/followme/ddial', 'value' => 'EXTENSION'),
            array('key' => '/AMPUSER/79121/followme/grplist', 'value' => '79121'),
            array('key' => '/AMPUSER/79121/followme/changecid', 'value' => 'default'),
            array('key' => '/AMPUSER/79121/followme/fixedcid', 'value' => '+15551234567'),
            array('key' => '/AMPUSER/79121/followme/calendar_enable', 'value' => 'private-followme-secret-marker'),
        ),
        'removed' => array(), 'updated' => array(),
    ),
    'watcher_health' => array('state' => 'healthy', 'label' => 'Healthy', 'severity' => 'success'),
    'data_current' => true,
    'baseline_provenance' => array('state' => 'trusted'),
    'coverage_regressed' => false,
    'pending' => true,
    'message' => '',
));

if (count($model['followMeChanges']) !== 1) {
    throw new RuntimeException('Follow Me table and AstDB evidence were not coalesced.');
}
$change = $model['followMeChanges'][0];
$json = json_encode($change);
foreach (array('/AMPUSER/', '+15551234567', 'private caller prefix', '555001', 'private-followme-secret-marker') as $private) {
    if (strpos($json, $private) !== false) {
        throw new RuntimeException('Raw Follow Me identifier, media selection, Caller ID, or AstDB key leaked.');
    }
}
if ($change['title'] !== 'Follow Me for Extension 79121'
    || $change['summary'] !== 'Follow Me configuration evidence'
    || strpos($json, 'Follow Me enabled') === false
    || strpos($json, 'Follow list') === false
    || strpos($json, 'Extension 79121') === false
    || strpos($json, 'Ring All, primary first') === false
    || strpos($json, 'No-answer destination') === false
    || strpos($json, 'Other Follow Me setting') === false
    || strpos($json, 'protected value changed') === false) {
    throw new RuntimeException('Readable Follow Me fields or protected media fields are missing.');
}
if (!empty($model['astdbChanges']['added']) || !empty($model['otherDatabaseChanges']['findmefollow'])) {
    throw new RuntimeException('Raw Follow Me sources were left visible beside semantic evidence.');
}

$updated = $presenter->pageModel(array(
    'database' => array('findmefollow' => array(
        'added' => array(), 'removed' => array(),
        'updated' => array(array(
            'key' => '79121', 'identity' => array('grpnum' => '79121'),
            'fields' => array(
                'strategy' => array('before' => 'ringallv2-prim', 'after' => 'hunt'),
                'pre_ring' => array('before' => 3, 'after' => 5),
                'grptime' => array('before' => 20, 'after' => 30),
            ),
        )),
    )),
    'astdb' => array(
        'added' => array(), 'removed' => array(),
        'updated' => array(array(
            'key' => '/AMPUSER/79121/followme/ddial',
            'fields' => array('value' => array('before' => 'EXTENSION', 'after' => 'DIRECT')),
        )),
    ),
    'watcher_health' => array('state' => 'healthy', 'label' => 'Healthy', 'severity' => 'success'),
    'data_current' => true,
    'baseline_provenance' => array('state' => 'trusted'),
    'coverage_regressed' => false,
    'pending' => true,
    'message' => '',
));
$updatedJson = json_encode($updated['followMeChanges']);
if (count($updated['followMeChanges']) !== 1
    || strpos($updatedJson, 'Ring strategy') === false
    || strpos($updatedJson, 'Hunt') === false
    || strpos($updatedJson, '5 seconds') === false
    || strpos($updatedJson, '30 seconds') === false
    || strpos($updatedJson, 'Yes') === false
    || strpos($updatedJson, 'No') === false
    || strpos($updatedJson, '/AMPUSER/') !== false) {
    throw new RuntimeException('Follow Me settings updates or enable/disable state were not readable.');
}

echo "Follow Me presentation checks passed.\n";
