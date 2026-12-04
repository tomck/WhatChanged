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
);
$added = $presenter->pageModel($base + array(
    'database' => array('announcement' => array(
        'added' => array(array(
            'announcement_id' => '[redacted]',
            'description' => 'Synthetic Announcement',
            'recording_id' => '[redacted]',
            'allow_skip' => '0',
            'post_dest' => '[redacted]',
            'return_ivr' => '0',
            'noanswer' => '0',
            'repeat_msg' => '[redacted]',
        )),
        'removed' => array(),
        'updated' => array(),
    )),
    'astdb' => array(),
));
$addedJson = json_encode($added['announcementChanges']);
foreach (array('73', '812', 'from-did-direct,79074,1', 'whatchanged-4i-silent', 'custom/', '.wav',
    'announcement_id', 'recording_id', 'post_dest', 'repeat_msg', '9') as $private) {
    if (strpos($addedJson, $private) !== false) {
        throw new RuntimeException('Announcement add evidence exposed an ID, media value, dial string, or raw field.');
    }
}
if (count($added['announcementChanges']) !== 1
    || strpos($addedJson, 'Synthetic Announcement') === false
    || strpos($addedJson, 'Announcement record') !== false
    || strpos($addedJson, 'Associated recording') === false
    || strpos($addedJson, 'Destination after playback') === false
    || strpos($addedJson, 'protected value changed') === false
    || strpos($addedJson, 'Allow caller to skip') === false
    || strpos($addedJson, 'No') === false
    || !empty($added['otherDatabaseChanges']['announcement'])) {
    throw new RuntimeException('Readable Announcement add evidence or raw-source suppression failed.');
}
foreach ($added['announcementChanges'][0]['fieldRows'] as $row) {
    if (!empty($row['field'])) {
        throw new RuntimeException('Announcement implementation field names must not be rendered.');
    }
}

$updated = $presenter->pageModel($base + array(
    'database' => array('announcement' => array(
        'added' => array(),
        'removed' => array(),
        'updated' => array(array(
            'key' => '[redacted]',
            'identity' => array('description' => 'Synthetic Announcement Updated'),
            'fields' => array(
                'description' => array('before' => 'Synthetic Announcement', 'after' => 'Synthetic Announcement Updated'),
                'allow_skip' => array('before' => '0', 'after' => '1'),
                'recording_id' => array('before' => '[redacted]', 'after' => '[redacted]'),
                'post_dest' => array('before' => '[redacted]', 'after' => '[redacted]'),
            ),
        )),
    )),
    'astdb' => array(),
));
$updatedJson = json_encode($updated['announcementChanges']);
foreach (array('73', '812', 'from-did-direct,79074,1', 'announcement_id', 'recording_id', 'post_dest') as $private) {
    if (strpos($updatedJson, $private) !== false) {
        throw new RuntimeException('Announcement update evidence exposed an ID, media value, dial string, or raw field.');
    }
}
if (strpos($updatedJson, 'Allow caller to skip') === false
    || strpos($updatedJson, 'Synthetic Announcement') === false
    || strpos($updatedJson, 'Synthetic Announcement Updated') === false
    || strpos($updatedJson, 'No') === false
    || strpos($updatedJson, 'Yes') === false
    || strpos($updatedJson, 'protected value changed') === false) {
    throw new RuntimeException('Announcement update did not show its readable boolean or protected-value changes.');
}

$removed = $presenter->pageModel($base + array(
    'database' => array('announcement' => array(
        'added' => array(),
        'removed' => array(array(
            'announcement_id' => '[redacted]',
            'description' => 'Synthetic Announcement Updated',
            'recording_id' => '[redacted]',
            'allow_skip' => '1',
            'post_dest' => '[redacted]',
            'return_ivr' => '0',
            'noanswer' => '0',
            'repeat_msg' => '9',
        )),
        'updated' => array(),
    )),
    'astdb' => array(),
));
$removedJson = json_encode($removed['announcementChanges']);
foreach (array('73', '812', 'from-did-direct,79074,1', 'whatchanged-4i-silent', '.wav',
    'announcement_id', 'recording_id', 'post_dest') as $private) {
    if (strpos($removedJson, $private) !== false) {
        throw new RuntimeException('Announcement removal evidence exposed an ID, media value, dial string, or raw field.');
    }
}
if (empty($removed['announcementChanges'][0])
    || $removed['announcementChanges'][0]['kind'] !== 'removed'
    || strpos($removedJson, 'protected value changed') === false) {
    throw new RuntimeException('Announcement removal evidence did not preserve readable protected-change semantics.');
}

echo "Announcement presentation privacy checks passed.\n";
