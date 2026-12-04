<?php

$moduleRoot = isset($argv[1]) ? $argv[1] : dirname(__DIR__);
require $moduleRoot . '/autoload.php';

$presenter = new \FreePBX\modules\Pendingchanges\Presentation\ChangePresenter();
$base = array(
    'watcher_health' => array('state' => 'healthy', 'label' => 'Healthy', 'severity' => 'success'),
    'data_current' => true,
    'baseline_provenance' => array('state' => 'trusted'),
    'coverage_regressed' => false,
    'pending' => false,
    'message' => '',
    'generated_files' => array(),
    'module_files' => array(),
);
$recordId = (string) mt_rand(100000, 999999);
$languageCode = 'wc4p-' . mt_rand(1000000000, 9999999999);
$description = 'Synthetic language';
$updatedDescription = 'Synthetic language updated';

$added = $presenter->pageModel($base + array(
    'database' => array('soundlang_customlangs' => array(
        'added' => array(array(
            'id' => '[redacted]', 'language' => '[redacted]', 'description' => $description,
        )),
        'removed' => array(),
        'updated' => array(),
    )),
    'astdb' => array(),
));
$addedJson = json_encode($added['customLanguageChanges']);
foreach (array($recordId, $languageCode, 'soundlang_customlangs', 'generic raw evidence') as $private) {
    if (strpos($addedJson, $private) !== false) {
        throw new RuntimeException('Custom-language add evidence exposed an identifier or raw table data.');
    }
}
if (count($added['customLanguageChanges']) !== 1
    || strpos($addedJson, $description) === false
    || strpos($addedJson, 'Custom language description') === false
    || strpos($addedJson, 'Language code') === false
    || strpos($addedJson, 'protected value changed') === false
    || !empty($added['otherDatabaseChanges']['soundlang_customlangs'])) {
    throw new RuntimeException('Custom-language add evidence was not readable and protected.');
}

$updated = $presenter->pageModel($base + array(
    'database' => array('soundlang_customlangs' => array(
        'added' => array(),
        'removed' => array(),
        'updated' => array(array(
            'key' => '[redacted]',
            'fields' => array(
                'description' => array('before' => $description, 'after' => $updatedDescription),
            ),
        )),
    )),
    'astdb' => array(),
));
$updatedJson = json_encode($updated['customLanguageChanges']);
foreach (array($recordId, $languageCode) as $private) {
    if (strpos($updatedJson, $private) !== false) {
        throw new RuntimeException('Custom-language update evidence exposed an identifier.');
    }
}
if (strpos($updatedJson, $description) === false
    || strpos($updatedJson, $updatedDescription) === false
    || !empty($updated['otherDatabaseChanges']['soundlang_customlangs'])) {
    throw new RuntimeException('Custom-language update lost the safe description change.');
}

$removed = $presenter->pageModel($base + array(
    'database' => array('soundlang_customlangs' => array(
        'added' => array(),
        'removed' => array(array(
            'id' => '[redacted]', 'language' => '[redacted]', 'description' => $updatedDescription,
        )),
        'updated' => array(),
    )),
    'astdb' => array(),
));
$removedJson = json_encode($removed['customLanguageChanges']);
foreach (array($recordId, $languageCode, 'soundlang_customlangs') as $private) {
    if (strpos($removedJson, $private) !== false) {
        throw new RuntimeException('Custom-language removal evidence exposed an identifier or raw table name.');
    }
}
if (strpos($removedJson, $updatedDescription) === false
    || strpos($removedJson, 'protected value changed') === false
    || !empty($removed['otherDatabaseChanges']['soundlang_customlangs'])) {
    throw new RuntimeException('Custom-language removal evidence was not readable and protected.');
}

echo "Sound Languages presentation privacy checks passed.\n";
