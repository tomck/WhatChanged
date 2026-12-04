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
);
$identifier = (string) mt_rand(100000, 999999);
$oldPin = (string) mt_rand(100000000, 999999999);
$newPin = (string) mt_rand(100000000, 999999999);
$description = 'Synthetic PIN Set';
$updatedDescription = 'Synthetic PIN Set Updated';

$added = $presenter->pageModel($base + array(
    'database' => array('pinsets' => array(
        'added' => array(array(
            'pinsets_id' => '[redacted]',
            'description' => $description,
            'passwords' => '[redacted]',
            'addtocdr' => '0',
            'deptname' => '',
        )),
        'removed' => array(),
        'updated' => array(),
    )),
    'astdb' => array(),
));
$addedJson = json_encode($added['pinSetChanges']);
foreach (array($identifier, $oldPin, $newPin, 'pinsets_id', 'passwords', 'deptname') as $private) {
    if (strpos($addedJson, $private) !== false) {
        throw new RuntimeException('PIN Set add evidence exposed an identifier, PIN, or raw field.');
    }
}
if (count($added['pinSetChanges']) !== 1
    || strpos($addedJson, $description) === false
    || strpos($addedJson, 'PIN Set description') === false
    || strpos($addedJson, 'Add PIN to CDR') === false
    || strpos($addedJson, 'No') === false
    || strpos($addedJson, 'PIN collection') === false
    || strpos($addedJson, 'protected value changed') === false
    || !empty($added['otherDatabaseChanges']['pinsets'])) {
    throw new RuntimeException('PIN Set add semantics were not readable or raw table evidence was not suppressed.');
}

$updated = $presenter->pageModel($base + array(
    'database' => array('pinsets' => array(
        'added' => array(),
        'removed' => array(),
        'updated' => array(array(
            'key' => '[redacted]',
            'identity' => array('description' => $updatedDescription),
            'fields' => array(
                'pinsets_id' => array('before' => '[redacted]', 'after' => '[redacted]'),
                'description' => array('before' => $description, 'after' => $updatedDescription),
                'passwords' => array('before' => $oldPin, 'after' => $newPin),
                'addtocdr' => array('before' => '0', 'after' => '1'),
            ),
        )),
    )),
    'astdb' => array(),
));
$updatedJson = json_encode($updated['pinSetChanges']);
foreach (array($identifier, $oldPin, $newPin, 'pinsets_id', 'passwords') as $private) {
    if (strpos($updatedJson, $private) !== false) {
        throw new RuntimeException('PIN Set update evidence exposed an identifier, PIN, or raw field.');
    }
}
if (strpos($updatedJson, $description) === false
    || strpos($updatedJson, $updatedDescription) === false
    || strpos($updatedJson, 'Add PIN to CDR') === false
    || strpos($updatedJson, 'Yes') === false
    || strpos($updatedJson, 'protected value changed') === false) {
    throw new RuntimeException('PIN Set update lost safe description, boolean, or protected collection evidence.');
}

$astdbOnly = $presenter->pageModel(array_replace($base, array(
    'database' => array(),
    'astdb' => array(
        'added' => array(array('key' => '[redacted]', 'value' => '[redacted]', 'family' => 'PINSETS')),
        'removed' => array(),
        'updated' => array(),
    ),
)));
$astdbJson = json_encode($astdbOnly['pinSetChanges']);
if (strpos($astdbJson, 'PINSETS') !== false
    || strpos($astdbJson, 'protected value changed') === false
    || !empty($astdbOnly['astdbChanges']['added'])) {
    throw new RuntimeException('PIN Set AstDB evidence was not rendered with safe semantics.');
}

echo "PIN Sets presentation privacy checks passed.\n";
