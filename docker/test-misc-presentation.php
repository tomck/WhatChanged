<?php

require dirname(__DIR__) . '/autoload.php';

$presenter = new \FreePBX\modules\Pendingchanges\Presentation\ChangePresenter();
$added = $presenter->pageModel(array(
    'database' => array(
        'miscdests' => array(
            'added' => array(array('id' => '42', 'description' => 'Owned internal target', 'destdial' => '79131')),
            'removed' => array(), 'updated' => array(),
        ),
        'miscapps' => array(
            'added' => array(array(
                'miscapps_id' => '123', 'description' => 'Owned feature route',
                'ext' => '*879131', 'dest' => 'ext-miscdests,42,1',
            )),
            'removed' => array(), 'updated' => array(),
        ),
        'featurecodes' => array(
            'added' => array(array(
                'modulename' => 'miscapps', 'featurename' => 'miscapp_123',
                'description' => 'Owned feature route', 'defaultcode' => '*879131',
                'customcode' => '', 'enabled' => '1',
            )),
            'removed' => array(), 'updated' => array(),
        ),
    ),
    'astdb' => array(),
    'watcher_health' => array('state' => 'healthy', 'label' => 'Healthy', 'severity' => 'success'),
    'data_current' => true,
    'baseline_provenance' => array('state' => 'trusted'),
    'coverage_regressed' => false,
    'pending' => true,
    'message' => '',
));

if (count($added['miscDestinationChanges']) !== 1 || count($added['miscApplicationChanges']) !== 1) {
    throw new RuntimeException('Misc destination/application sources were not grouped semantically.');
}
$destinationJson = json_encode($added['miscDestinationChanges']);
$applicationJson = json_encode($added['miscApplicationChanges']);
foreach (array('42', '123', 'ext-miscdests,42,1', 'miscapp_123') as $private) {
    if (strpos($applicationJson, $private) !== false) {
        throw new RuntimeException('Misc Application identifier, feature code, or route value leaked.');
    }
}
if (strpos($destinationJson, 'Misc Destination') === false
    || strpos($destinationJson, 'Dial target') === false
    || strpos($destinationJson, '79131') === false
    || strpos($destinationJson, '42') !== false
    || strpos($applicationJson, 'Feature code') === false
    || strpos($applicationJson, '*879131') === false
    || strpos($applicationJson, 'Destination') === false
    || strpos($applicationJson, 'Misc Destination') === false
    || strpos($applicationJson, 'Enabled') === false
    || strpos($applicationJson, 'Yes') === false
    || !empty($added['otherDatabaseChanges']['miscdests'])
    || !empty($added['otherDatabaseChanges']['miscapps'])
    || !empty($added['otherDatabaseChanges']['featurecodes'])) {
    throw new RuntimeException('Readable Misc fields were missing or raw sources remained visible.');
}
foreach ($added['miscDestinationChanges'][0]['fieldRows'] as $fieldRow) {
    if (!empty($fieldRow['field'])) {
        throw new RuntimeException('Misc Destination implementation field names should not appear under readable labels.');
    }
}

$updated = $presenter->pageModel(array(
    'database' => array(
        'miscdests' => array('added' => array(), 'removed' => array(), 'updated' => array(array(
            'key' => '42', 'identity' => array('id' => '42', 'description' => 'Owned internal target updated'),
            'fields' => array(
                'description' => array('before' => 'Owned internal target', 'after' => 'Owned internal target updated'),
                'destdial' => array('before' => '79131', 'after' => '79131'),
            ),
        ))),
        'miscapps' => array('added' => array(), 'removed' => array(), 'updated' => array(array(
            'key' => '123', 'identity' => array('miscapps_id' => '123', 'description' => 'Owned feature route updated'),
            'fields' => array('description' => array('before' => 'Owned feature route', 'after' => 'Owned feature route updated')),
        ))),
        'featurecodes' => array('added' => array(), 'removed' => array(), 'updated' => array(array(
            'key' => 'miscapps|miscapp_123',
            'identity' => array('modulename' => 'miscapps', 'featurename' => 'miscapp_123'),
            'fields' => array('enabled' => array('before' => '1', 'after' => '0')),
        ))),
    ),
    'astdb' => array(),
    'watcher_health' => array('state' => 'healthy', 'label' => 'Healthy', 'severity' => 'success'),
    'data_current' => true,
    'baseline_provenance' => array('state' => 'trusted'),
    'coverage_regressed' => false,
    'pending' => true,
    'message' => '',
));
$updatedDestinationJson = json_encode($updated['miscDestinationChanges']);
$updatedApplicationJson = json_encode($updated['miscApplicationChanges']);
if (strpos($updatedDestinationJson, 'Owned internal target') === false
    || strpos($updatedDestinationJson, '79131') === false
    || strpos($updatedDestinationJson, '42') !== false
    || strpos($updatedApplicationJson, 'Owned feature route updated') === false
    || strpos($updatedApplicationJson, 'Yes') === false
    || strpos($updatedApplicationJson, 'No') === false
    || strpos($updatedApplicationJson, '*879131') !== false
    || strpos($updatedApplicationJson, 'miscapp_123') !== false) {
    throw new RuntimeException('Misc update values or identifier redaction failed.');
}

$unrelated = $presenter->pageModel(array(
    'database' => array('featurecodes' => array(
        'added' => array(array('modulename' => 'core', 'featurename' => 'unrelated', 'defaultcode' => '*123')),
        'removed' => array(), 'updated' => array(),
    )),
    'astdb' => array(),
    'watcher_health' => array('state' => 'healthy', 'label' => 'Healthy', 'severity' => 'success'),
    'data_current' => true,
    'baseline_provenance' => array('state' => 'trusted'),
    'coverage_regressed' => false,
    'pending' => true,
    'message' => '',
));
if (empty($unrelated['otherDatabaseChanges']['featurecodes']['added'])) {
    throw new RuntimeException('Unrelated feature-code evidence was incorrectly hidden.');
}

echo "Misc presentation checks passed.\n";
