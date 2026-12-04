<?php

$moduleRoot = isset($argv[1]) ? $argv[1] : dirname(__DIR__);
require $moduleRoot . '/autoload.php';

$presenter = new \FreePBX\modules\Pendingchanges\Presentation\ChangePresenter();
$base = array(
    'watcher_health' => array('state' => 'healthy', 'label' => 'Healthy', 'severity' => 'success'),
    'data_current' => true,
    'baseline_provenance' => array('state' => 'trusted'),
    'coverage_regressed' => false,
    'pending' => true,
    'message' => '',
    'generated_files' => array(),
    'module_files' => array(),
    'astdb' => array(),
);
$table = 'kvstore_FreePBX_modules_Customappsreg';
$recordId = '58391';
$target = 'wc4t_sink_abcdef1234,s,1';
$notes = 'private synthetic note';
$description = 'Synthetic custom destination';
$updatedDescription = 'Synthetic custom destination updated';

$added = $presenter->pageModel($base + array(
    'database' => array($table => array(
        'added' => array(array(
            'key' => '[redacted]', 'id' => '[redacted]', 'val' => '[redacted]',
            'type' => 'json-arr', '__wc_description' => $description,
            '__wc_return' => 'No', '__wc_target' => 'protected value changed',
            '__wc_notes' => 'protected value changed',
        )),
        'removed' => array(), 'updated' => array(),
    )),
));
$addedJson = json_encode($added['customDestinationChanges']);
foreach (array($recordId, $target, $notes, $table, 'generic raw evidence') as $private) {
    if (strpos($addedJson, $private) !== false) {
        throw new RuntimeException('Custom Destination add evidence exposed an identifier or protected value.');
    }
}
if (count($added['customDestinationChanges']) !== 1
    || strpos($addedJson, $description) === false
    || strpos($addedJson, 'Dialplan target') === false
    || strpos($addedJson, 'protected value changed') === false
    || strpos($addedJson, 'No') === false
    || !empty($added['otherDatabaseChanges'][$table])) {
    throw new RuntimeException('Custom Destination add evidence was not readable and protected.');
}

$updated = $presenter->pageModel($base + array(
    'database' => array($table => array(
        'added' => array(), 'removed' => array(),
        'updated' => array(array(
            'key' => '[redacted]',
            'fields' => array(
                '__wc_description' => array('before' => $description, 'after' => $updatedDescription),
            ),
        )),
    )),
));
$updatedJson = json_encode($updated['customDestinationChanges']);
foreach (array($recordId, $target, $notes, $table) as $private) {
    if (strpos($updatedJson, $private) !== false) {
        throw new RuntimeException('Custom Destination update evidence exposed an identifier or target.');
    }
}
if (strpos($updatedJson, $description) === false
    || strpos($updatedJson, $updatedDescription) === false
    || !empty($updated['otherDatabaseChanges'][$table])) {
    throw new RuntimeException('Custom Destination update lost the safe description change.');
}

$removed = $presenter->pageModel($base + array(
    'database' => array($table => array(
        'added' => array(), 'updated' => array(),
        'removed' => array(array(
            'key' => '[redacted]', 'id' => '[redacted]', 'val' => '[redacted]',
            'type' => 'json-arr', '__wc_description' => $updatedDescription,
            '__wc_return' => 'No', '__wc_target' => 'protected value changed',
        )),
    )),
));
$removedJson = json_encode($removed['customDestinationChanges']);
foreach (array($recordId, $target, $table) as $private) {
    if (strpos($removedJson, $private) !== false) {
        throw new RuntimeException('Custom Destination removal evidence exposed an identifier or target.');
    }
}
if (strpos($removedJson, $updatedDescription) === false
    || strpos($removedJson, 'protected value changed') === false
    || !empty($removed['otherDatabaseChanges'][$table])) {
    throw new RuntimeException('Custom Destination removal evidence was not readable and protected.');
}

echo "Custom Destinations presentation privacy checks passed.\n";
