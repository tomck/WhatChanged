<?php

namespace FreePBX\modules\Pendingchanges\Presentation;

class ChangePresenter
{
    public function pageModel(array $status)
    {
        $extensionChanges = $this->extensionChanges($status['database']);
        $otherDatabaseChanges = $status['database'];
        unset($otherDatabaseChanges['users'], $otherDatabaseChanges['devices']);
        $astdbChanges = isset($status['astdb']) && is_array($status['astdb'])
            ? $status['astdb']
            : array();
        $recordingChanges = $this->extractRecordingChanges($otherDatabaseChanges, $astdbChanges);
        $announcementChanges = $this->extractAnnouncementChanges($otherDatabaseChanges);
        $followMeChanges = $this->extractFollowMeChanges($otherDatabaseChanges, $astdbChanges);
        $conferenceChanges = $this->extractConferenceChanges($otherDatabaseChanges, $astdbChanges);
        $callbackChanges = $this->extractCallbackChanges($otherDatabaseChanges);
        $miscDestinationChanges = $this->extractMiscDestinationChanges($otherDatabaseChanges);
        $miscApplicationChanges = $this->extractMiscApplicationChanges($otherDatabaseChanges);
        $pinSetChanges = $this->extractPinSetChanges($otherDatabaseChanges, $astdbChanges, $status);
        $customLanguageChanges = $this->extractSoundLanguageChanges($otherDatabaseChanges);
        $customDestinationChanges = $this->extractCustomDestinationChanges($otherDatabaseChanges);
        $calendarChanges = $this->extractCalendarChanges($otherDatabaseChanges);

        $watcherHealth = isset($status['watcher_health']) && is_array($status['watcher_health'])
            ? $status['watcher_health']
            : array(
                'state' => 'invalid',
                'label' => 'Unknown',
                'severity' => 'danger',
                'detail' => 'Watcher health information is unavailable.',
                'sensor_loaded' => false,
                'observation_age_seconds' => null,
            );
        $watcherPayload = isset($watcherHealth['payload']) && is_array($watcherHealth['payload'])
            ? $watcherHealth['payload']
            : array(
                'state' => 'unknown',
                'label' => 'Unknown',
                'severity' => 'danger',
                'detail' => 'Watcher payload version information is unavailable.',
                'current' => false,
                'embedded_version' => null,
                'installed_version' => null,
                'update_command' => null,
            );
        $dataCurrent = !empty($status['data_current']);
        $baselineProvenance = isset($status['baseline_provenance'])
            && is_array($status['baseline_provenance'])
            ? $status['baseline_provenance']
            : array('state' => 'uncertain');
        $baselineTrusted = (isset($baselineProvenance['state'])
            ? $baselineProvenance['state']
            : '') === 'trusted';
        $severity = isset($watcherHealth['severity']) ? $watcherHealth['severity'] : '';
        $hasDrift = !empty($status['database'])
            || !empty($status['astdb'])
            || !empty($status['files'])
            || !empty($status['voicemail']);
        $coverageRegressed = !empty($status['coverage_regressed']);
        $coverageComplete = $dataCurrent && !$coverageRegressed;

        if ($coverageRegressed && !$status['pending'] && !$hasDrift) {
            $status['message'] = 'Watcher database coverage regressed; no all-clear is available until '
                . 'the missing source visibility is explained or restored.';
        }

        if ($severity === 'danger') {
            $messageClass = 'alert-danger';
        } elseif (
            $severity === 'warning'
            || !$baselineTrusted
            || $status['pending']
            || $hasDrift
            || $coverageRegressed
        ) {
            $messageClass = 'alert-warning';
        } else {
            $messageClass = 'alert-success';
        }

        return array(
            'status' => $status,
            'extensionChanges' => $extensionChanges,
            'recordingChanges' => $recordingChanges,
            'announcementChanges' => $announcementChanges,
            'followMeChanges' => $followMeChanges,
            'conferenceChanges' => $conferenceChanges,
            'callbackChanges' => $callbackChanges,
            'miscDestinationChanges' => $miscDestinationChanges,
            'miscApplicationChanges' => $miscApplicationChanges,
            'pinSetChanges' => $pinSetChanges,
            'customLanguageChanges' => $customLanguageChanges,
            'customDestinationChanges' => $customDestinationChanges,
            'calendarChanges' => $calendarChanges,
            'otherDatabaseChanges' => $otherDatabaseChanges,
            'voicemailChanges' => isset($status['voicemail']) && is_array($status['voicemail'])
                ? $status['voicemail']
                : array(),
            'astdbChanges' => $astdbChanges,
            'attribution' => $this->attribution(
                isset($status['attribution']) && is_array($status['attribution'])
                    ? $status['attribution']
                    : array(),
                !empty($status['pending'])
            ),
            'watcherHealth' => $watcherHealth,
            'watcherPayload' => $watcherPayload,
            'dataCurrent' => $dataCurrent,
            'coverageRegressed' => $coverageRegressed,
            'coverageComplete' => $coverageComplete,
            'baselineProvenance' => $baselineProvenance,
            'baselineTrusted' => $baselineTrusted,
            'messageClass' => $messageClass,
        );
    }

    public function escape($value)
    {
        return htmlentities((string) $value, ENT_QUOTES, 'UTF-8');
    }

    public function json($value)
    {
        return $this->escape(json_encode($value, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES));
    }

    public function tableLabel($table)
    {
        $labels = array(
            'fax_details' => 'Fax Configuration',
            'callback' => 'Callbacks',
            'endpoint_extensions' => 'Endpoint Manager extensions',
            'incoming' => 'Inbound Routes',
            'outbound_route_email' => 'Outbound Route notifications',
            'freepbx_settings' => 'FreePBX settings',
            'kvstore_Sipsettings' => 'SIP/PJSIP settings',
            'modules' => 'FreePBX modules',
            'pbxmfa_auth_via_all' => 'User MFA policy',
            'pbxmfa_auth_via_app' => 'User MFA authenticator',
            'recordings' => 'System Recordings',
            'findmefollow' => 'Follow Me',
            'miscdests' => 'Misc Destinations',
            'miscapps' => 'Misc Applications',
            'featurecodes' => 'Feature codes',
            'timeconditions' => 'Time Conditions',
            'timegroups_groups' => 'Time Groups',
            'timegroups_details' => 'Time Group schedules',
            'ivr_details' => 'IVR configuration',
            'ivr_entries' => 'IVR menu entries',
            'userman_users' => 'User Management users',
            'userman_users_settings' => 'User Management / UCP settings',
        );

        return isset($labels[$table])
            ? $labels[$table]
            : ucwords(str_replace('_', ' ', $table));
    }

    public function requestTarget(array $event)
    {
        if ((isset($event['operation']) ? $event['operation'] : '') === 'apply') {
            return 'Apply Config';
        }

        foreach (array('display', 'type', 'module', 'action', 'command', 'handler', 'script') as $field) {
            if (!empty($event[$field])) {
                return (string) $event[$field];
            }
        }

        return 'FreePBX admin request';
    }

    private function attribution(array $attribution, $pending)
    {
        if (empty($attribution['requests']) || !is_array($attribution['requests'])) {
            return $attribution;
        }

        $requests = array();
        foreach ($attribution['requests'] as $event) {
            if (!is_array($event)) {
                continue;
            }
            $display = strtolower(isset($event['display']) ? (string) $event['display'] : '');
            $module = strtolower(isset($event['module']) ? (string) $event['module'] : '');
            if ($display === 'pendingchanges' || $module === 'pendingchanges') {
                continue;
            }
            $requests[] = $event;
        }

        $actors = array();
        foreach ($requests as $event) {
            $username = isset($event['username']) ? (string) $event['username'] : '';
            if ($username !== '') {
                $actors[$username] = true;
            }
        }
        $actors = array_keys($actors);
        sort($actors, SORT_STRING);

        $attribution['requests'] = $requests;
        $attribution['request_count'] = count($requests);
        $attribution['actors'] = $actors;
        if (!$pending) {
            $attribution['confidence'] = 'none';
            $attribution['note'] = 'No pending reload interval is available for actor correlation.';
        } elseif (count($actors) === 1) {
            $attribution['confidence'] = 'likely';
            $attribution['note'] = 'One authenticated administrator account made matching write requests '
                . 'during this pending interval.';
        } elseif (count($actors) > 1) {
            $attribution['confidence'] = 'possible';
            $attribution['note'] = 'Multiple authenticated administrator accounts made write requests '
                . 'during this pending interval.';
        } else {
            $attribution['confidence'] = 'unavailable';
            $attribution['note'] = 'No matching authenticated web request was observed; the change may have '
                . 'come from CLI, API, automation, or an uncovered path.';
        }

        return $attribution;
    }

    public function record($kind, $table, array $item)
    {
        $symbols = array('added' => '+', 'removed' => '−', 'updated' => '~');
        if ($table === 'AstDB') {
            $timeConditionOverride = $this->timeConditionOverrideRecord($kind, $item, $symbols);
            if ($timeConditionOverride !== null) {
                return $timeConditionOverride;
            }
            $queuePolicy = $this->queueAstdbPolicyRecord($kind, $item, $symbols);
            if ($queuePolicy !== null) {
                return $queuePolicy;
            }
            $ringGroupPolicy = $this->ringGroupAstdbPolicyRecord($kind, $item, $symbols);
            if ($ringGroupPolicy !== null) {
                return $ringGroupPolicy;
            }
        }
        $row = $kind === 'updated'
            ? array('id' => isset($item['key']) ? $item['key'] : 'record')
            : $item;
        $details = $kind === 'updated'
            ? (isset($item['fields']) ? $item['fields'] : array())
            : $item;
        $identity = $kind === 'updated' && !empty($item['identity'])
            ? $item['identity']
            : $row;
        if ($table === 'incoming' && $kind === 'updated' && isset($item['key'])) {
            $routeKey = explode('|', (string) $item['key'], 2);
            if (!isset($identity['cidnum'])) {
                $identity['cidnum'] = isset($routeKey[0]) ? $routeKey[0] : '';
            }
            if (!isset($identity['extension']) && isset($routeKey[1])) {
                $identity['extension'] = $routeKey[1];
            }
        }

        $queueTable = in_array($table, array('queues_config', 'queues_details'), true);
        $ringGroupTable = $table === 'ringgroups';
        $pagingTable = in_array($table, array('paging_config', 'paging_groups'), true);
        $ivrTable = in_array($table, array('ivr_details', 'ivr_entries'), true);
        if ($queueTable && $table === 'queues_config') {
            $details = $this->queueConfigSafeDetails($details);
        } elseif ($queueTable && $table === 'queues_details') {
            $details = $this->queueDetailSafeDetails($kind, $item, $details);
        } elseif ($ringGroupTable) {
            $details = $this->ringGroupSafeDetails($details);
        } elseif ($pagingTable) {
            $details = $this->pagingSafeDetails($table, $details);
        } elseif ($table === 'timeconditions') {
            $details = $this->timeConditionSafeDetails($details);
        } elseif ($ivrTable) {
            $details = $this->ivrSafeDetails($table, $details);
        } elseif ($table === 'recordings') {
            $details = $this->systemRecordingSafeDetails($details);
        }

        if ($table === 'incoming') {
            $title = $this->incomingRouteIdentity($identity, $details);
        } elseif ($queueTable) {
            $title = $this->queueIdentity($table, $identity, $row, $details);
        } elseif ($ringGroupTable) {
            $title = $this->ringGroupIdentity($identity, $row, $details);
        } elseif ($pagingTable) {
            $title = $this->pagingIdentity($table, $identity, $details);
        } elseif ($table === 'timeconditions' && !empty($identity['displayname'])) {
            $title = 'Time Condition: ' . (string) $identity['displayname'];
        } elseif ($table === 'timegroups_groups' && !empty($identity['description'])) {
            $title = 'Time Group: ' . (string) $identity['description'];
        } elseif ($table === 'timegroups_details') {
            $title = 'Time Group schedule';
        } elseif ($table === 'ivr_details' && !empty($identity['name'])) {
            $title = 'IVR: ' . (string) $identity['name'];
        } elseif ($table === 'ivr_entries') {
            $selection = isset($identity['selection']) ? (string) $identity['selection'] : '';
            $title = 'IVR menu entry' . ($selection !== '' ? ' ' . $selection : '');
        } elseif ($table === 'freepbx_settings' && $kind === 'updated') {
            $title = 'Setting: ' . $this->settingNameLabel(
                (string) (isset($item['key']) ? $item['key'] : 'record')
            );
        } elseif ($table === 'kvstore_Sipsettings' && $kind === 'updated') {
            $title = 'SIP/PJSIP setting: ' . $this->sipSettingLabel(
                (string) (isset($item['key']) ? $item['key'] : 'record')
            );
        } elseif ($kind === 'updated' && !empty($item['identity'])) {
            $title = $this->identity(
                $table,
                $identity
            );
        } elseif ($table === 'fax_details') {
            $title = $this->faxSettingLabel(
                (string) (isset($item['key']) ? $item['key'] : 'record')
            );
        } else {
            $title = $kind === 'updated'
                ? (string) (isset($item['key']) ? $item['key'] : 'record')
                : $this->identity($table, $row);
        }

        $fieldRows = $queueTable && $table === 'queues_details'
            ? $this->queueDetailFieldRows($kind, $item)
            : $this->fieldRows($table, $kind, $details);
        if ($pagingTable) {
            foreach ($fieldRows as &$fieldRow) {
                $fieldRow['field'] = '';
            }
            unset($fieldRow);
        }

        return array(
            'kind' => $kind,
            'symbol' => $symbols[$kind],
            'title' => $title,
            'summary' => $this->recordSummary($table, $kind),
            'details' => $details,
            'fieldRows' => $fieldRows,
        );
    }

    private function recordSummary($table, $kind)
    {
        $summaries = array(
            'kvstore_Sipsettings' => 'SIP/PJSIP configuration',
            'freepbx_settings' => 'Advanced Settings configuration',
            'incoming' => 'Inbound route configuration',
            'outbound_routes' => 'Outbound route configuration',
            'outbound_route_email' => 'Outbound route notification configuration',
            'outbound_route_patterns' => 'Outbound route dial-pattern configuration',
            'outbound_route_sequence' => 'Outbound route ordering',
            'trunks' => 'Trunk configuration',
            'modules' => 'Module activation and version',
            'recordings' => 'System Recording configuration',
            'ivr_details' => 'IVR configuration',
            'ivr_entries' => 'IVR configuration',
            'timeconditions' => 'Time Group and Time Condition configuration',
            'timegroups_groups' => 'Time Group and Time Condition configuration',
            'timegroups_details' => 'Time Group and Time Condition configuration',
            'queues_config' => 'Queue configuration',
            'queues_details' => 'Queue setting evidence',
            'ringgroups' => 'Ring Group configuration',
            'paging_config' => 'Paging group configuration',
            'paging_groups' => 'Paging group configuration',
        );

        return isset($summaries[$table])
            ? $summaries[$table]
            : ($kind === 'updated' ? 'Raw evidence' : 'Evidence');
    }

    private function systemRecordingSafeDetails(array $details)
    {
        unset($details['id']);
        foreach (array('filename', 'fcode_pass') as $field) {
            if (!array_key_exists($field, $details)) {
                continue;
            }
            $value = $details[$field];
            if (is_array($value) && (array_key_exists('before', $value) || array_key_exists('after', $value))) {
                foreach (array('before', 'after') as $side) {
                    if (isset($value[$side]) && $value[$side] !== '') {
                        $value[$side] = 'protected value changed';
                    }
                }
                $details[$field] = $value;
            } elseif ($value !== null && $value !== '') {
                $details[$field] = 'protected value changed';
            }
        }

        return $details;
    }

    private function timeConditionOverrideRecord($kind, array $item, array $symbols)
    {
        $key = isset($item['key']) ? (string) $item['key'] : '';
        if (!preg_match('#^/TC/([0-9]+)$#', $key, $matches)) {
            return null;
        }
        $raw = $kind === 'updated' && isset($item['fields']['value'])
            ? $item['fields']['value']
            : array(
                'before' => $kind === 'removed' && isset($item['value']) ? $item['value'] : '',
                'after' => $kind === 'added' && isset($item['value']) ? $item['value'] : '',
            );
        $before = isset($raw['before']) ? $this->timeConditionOverrideValue($raw['before']) : '';
        $after = isset($raw['after']) ? $this->timeConditionOverrideValue($raw['after']) : '';
        $row = array(
            'field' => 'override_state',
            'label' => 'Time Condition override state',
            'description' => 'Time Condition override stored in immediate Asterisk state.',
            'before' => $kind === 'added' ? '' : $this->displayValue($before),
            'after' => $kind === 'removed' ? '' : $this->displayValue($after),
        );
        return array(
            'kind' => $kind,
            'symbol' => $symbols[$kind],
            'title' => 'Time Condition ' . $matches[1] . ' — Override state',
            'summary' => 'Time Condition immediate state',
            'details' => array('override_state' => array('before' => $row['before'], 'after' => $row['after'])),
            'fieldRows' => array($row),
        );
    }

    private function timeConditionOverrideValue($value)
    {
        $labels = array(
            '' => 'No override',
            'true' => 'Temporary matched',
            'true_sticky' => 'Permanently matched',
            'false' => 'Temporary unmatched',
            'false_sticky' => 'Permanently unmatched',
        );
        $value = strtolower((string) $value);
        return isset($labels[$value]) ? $labels[$value] : 'Protected value changed';
    }

    private function ringGroupAstdbPolicyRecord($kind, array $item, array $symbols)
    {
        $key = isset($item['key']) ? (string) $item['key'] : '';
        if (!preg_match('#^/RINGGROUP/([^/]+)/(changecid|fixedcid)$#', $key, $matches)) {
            return null;
        }
        $field = $matches[2];
        $label = $field === 'changecid' ? 'Caller ID mode' : 'Fixed Caller ID';
        $raw = $kind === 'updated' && isset($item['fields']['value'])
            ? $item['fields']['value']
            : array(
                'before' => $kind === 'removed' && isset($item['value']) ? $item['value'] : '',
                'after' => $kind === 'added' && isset($item['value']) ? $item['value'] : '',
            );
        $before = isset($raw['before']) ? $raw['before'] : '';
        $after = isset($raw['after']) ? $raw['after'] : '';
        if ($field === 'fixedcid') {
            $before = $before === '' ? '' : 'Protected value changed';
            $after = $after === '' ? '' : 'Protected value changed';
        } else {
            $before = $this->ringGroupCallerIdMode($before);
            $after = $this->ringGroupCallerIdMode($after);
        }
        $row = array(
            'field' => $field,
            'label' => $label,
            'description' => 'Ring Group setting stored in immediate Asterisk state.',
            'before' => $kind === 'added' ? '' : $this->displayValue($before),
            'after' => $kind === 'removed' ? '' : $this->displayValue($after),
        );
        return array(
            'kind' => $kind,
            'symbol' => $symbols[$kind],
            'title' => 'Ring Group ' . $matches[1] . ' — ' . $label,
            'summary' => 'Ring Group policy evidence',
            'details' => array($field => array('before' => $row['before'], 'after' => $row['after'])),
            'fieldRows' => array($row),
        );
    }

    private function ringGroupCallerIdMode($value)
    {
        $labels = array(
            'default' => 'Default',
            'did' => 'Use Dialed Number',
            'forcedid' => 'Force Dialed Number',
            'fixed' => 'Fixed CID Value',
            'extern' => 'Outside Calls Fixed CID Value',
        );
        $value = strtolower((string) $value);
        return isset($labels[$value]) ? $labels[$value] : $value;
    }

    private function ringGroupSafeDetails(array $details)
    {
        if (!array_key_exists('fixedcid', $details)) {
            return $details;
        }
        $value = $details['fixedcid'];
        if (is_array($value)) {
            $before = isset($value['before']) ? $value['before'] : '';
            $after = isset($value['after']) ? $value['after'] : '';
            if ((string) $before !== '' || (string) $after !== '') {
                $details['fixedcid'] = array(
                    'before' => 'Protected value changed',
                    'after' => 'Protected value changed',
                );
            }
        } elseif ((string) $value !== '') {
            $details['fixedcid'] = 'Protected value changed';
        }
        return $details;
    }

    private function pagingSafeDetails($table, array $details)
    {
        if ($table === 'paging_groups') {
            $protected = false;
            foreach (array('page_number', 'ext') as $field) {
                if (!empty($details[$field])) {
                    $protected = true;
                }
            }
            return $protected ? array('members' => 'protected value changed') : array();
        }

        unset($details['page_group']);
        $protectedSettings = null;
        foreach ($details as $field => $value) {
            if ($field === 'description') {
                continue;
            }
            if (is_array($value)) {
                foreach (array('before', 'after') as $side) {
                    if (isset($value[$side]) && $value[$side] !== '') {
                        $value[$side] = 'protected value changed';
                    }
                }
                $protectedSettings = $value;
            } elseif ($value !== null && $value !== '') {
                $protectedSettings = 'protected value changed';
            }
            unset($details[$field]);
        }
        if ($protectedSettings !== null) {
            $details['protected settings'] = $protectedSettings;
        }
        return $details;
    }

    private function pagingIdentity($table, array $identity, array $details)
    {
        if ($table === 'paging_groups') {
            return 'Paging group membership';
        }
        $description = isset($identity['description']) ? (string) $identity['description'] : '';
        if (isset($details['description'])) {
            $value = $details['description'];
            if (is_array($value)) {
                $description = (string) (isset($value['after']) && $value['after'] !== ''
                    ? $value['after']
                    : (isset($value['before']) ? $value['before'] : $description));
            } elseif ($value !== '') {
                $description = (string) $value;
            }
        }
        return $description !== '' ? 'Paging group: ' . $description : 'Paging group';
    }

    private function ringGroupIdentity(array $identity, array $row, array $details)
    {
        $name = isset($identity['description']) ? (string) $identity['description'] : '';
        if (isset($details['description'])) {
            $value = $details['description'];
            if (is_array($value)) {
                $name = (string) (
                    isset($value['after']) && $value['after'] !== ''
                    ? $value['after']
                    : (isset($value['before']) ? $value['before'] : $name)
                );
            } elseif ($value !== '') {
                $name = (string) $value;
            }
        }
        $number = isset($identity['grpnum'])
            ? (string) $identity['grpnum']
            : (isset($row['grpnum']) ? (string) $row['grpnum'] : 'record');
        return ($name !== '' ? 'Ring Group: ' . $name : 'Ring Group') . ' — number ' . $number;
    }

    private function queueAstdbPolicyRecord($kind, array $item, array $symbols)
    {
        $key = isset($item['key']) ? (string) $item['key'] : '';
        if (!preg_match('#^/QPENALTY/([^/]+)/dynmemberonly$#', $key, $matches)) {
            return null;
        }
        $raw = $kind === 'updated' && isset($item['fields']['value'])
            ? $item['fields']['value']
            : array(
                'before' => $kind === 'removed' && isset($item['value']) ? $item['value'] : '',
                'after' => $kind === 'added' && isset($item['value']) ? $item['value'] : '',
            );
        $before = isset($raw['before']) ? $this->queueDetailValue('dynmemberonly', $raw['before']) : '';
        $after = isset($raw['after']) ? $this->queueDetailValue('dynmemberonly', $raw['after']) : '';
        $label = $this->fieldLabel('queues_details', 'dynmemberonly');
        $row = array(
            'field' => 'dynmemberonly',
            'label' => $label,
            'description' => 'Queue dynamic-agent admission policy stored in immediate Asterisk state.',
            'before' => $kind === 'added' ? '' : $this->displayValue($before),
            'after' => $kind === 'removed' ? '' : $this->displayValue($after),
        );
        return array(
            'kind' => $kind,
            'symbol' => $symbols[$kind],
            'title' => 'Queue number ' . $matches[1] . ' — ' . $label,
            'summary' => 'Queue policy evidence',
            'details' => array('dynmemberonly' => array('before' => $row['before'], 'after' => $row['after'])),
            'fieldRows' => array($row),
        );
    }

    private function queueIdentity($table, array $identity, array $row, array $details)
    {
        if ($table === 'queues_config') {
            $name = isset($identity['descr']) ? (string) $identity['descr'] : '';
            if (isset($details['descr'])) {
                $value = $details['descr'];
                if (is_array($value)) {
                    $name = (string) (isset($value['after']) && $value['after'] !== ''
                        ? $value['after']
                        : (isset($value['before']) ? $value['before'] : $name));
                } elseif ($value !== '') {
                    $name = (string) $value;
                }
            }
            $number = isset($identity['extension'])
                ? (string) $identity['extension']
                : (isset($row['extension']) ? (string) $row['extension'] : '');
            return $name !== ''
                ? 'Queue: ' . $name . ($number !== '' ? ' — number ' . $number : '')
                : 'Queue number ' . ($number !== '' ? $number : 'record');
        }

        $number = isset($identity['id']) ? (string) $identity['id'] : 'record';
        $keyword = isset($identity['keyword']) ? (string) $identity['keyword'] : '';
        $setting = $keyword !== '' ? $this->fieldLabel('queues_details', $keyword) : 'Queue setting';
        return 'Queue number ' . $number . ' — ' . $setting;
    }

    private function queueConfigSafeDetails(array $details)
    {
        if (!array_key_exists('password', $details)) {
            return $details;
        }
        $value = $details['password'];
        if (is_array($value)) {
            $before = isset($value['before']) ? $value['before'] : '';
            $after = isset($value['after']) ? $value['after'] : '';
            if ((string) $before !== '' || (string) $after !== '') {
                $details['password'] = array(
                    'before' => 'Protected value changed',
                    'after' => 'Protected value changed',
                );
            }
        } elseif ((string) $value !== '') {
            $details['password'] = 'Protected value changed';
        }
        return $details;
    }

    private function queueDetailSafeDetails($kind, array $item, array $details)
    {
        $identity = $kind === 'updated' && isset($item['identity']) && is_array($item['identity'])
            ? $item['identity']
            : $item;
        $keyword = isset($identity['keyword']) ? (string) $identity['keyword'] : 'setting';
        $value = $kind === 'updated' && isset($details['data'])
            ? $details['data']
            : array(
                'before' => $kind === 'removed' && isset($item['data']) ? $item['data'] : '',
                'after' => $kind === 'added' && isset($item['data']) ? $item['data'] : '',
            );
        if (is_array($value) && (array_key_exists('before', $value) || array_key_exists('after', $value))) {
            return array($keyword => array(
                'before' => isset($value['before']) ? $this->queueDetailValue($keyword, $value['before']) : '',
                'after' => isset($value['after']) ? $this->queueDetailValue($keyword, $value['after']) : '',
            ));
        }
        return array($keyword => $this->queueDetailValue($keyword, $value));
    }

    private function queueDetailFieldRows($kind, array $item)
    {
        $identity = $kind === 'updated' && isset($item['identity']) && is_array($item['identity'])
            ? $item['identity']
            : $item;
        $keyword = isset($identity['keyword']) ? (string) $identity['keyword'] : 'setting';
        $raw = $kind === 'updated' && isset($item['fields']['data'])
            ? $item['fields']['data']
            : array(
                'before' => $kind === 'removed' && isset($item['data']) ? $item['data'] : '',
                'after' => $kind === 'added' && isset($item['data']) ? $item['data'] : '',
            );
        $before = isset($raw['before']) ? $raw['before'] : '';
        $after = isset($raw['after']) ? $raw['after'] : '';
        return array(array(
            'field' => $keyword,
            'label' => $this->fieldLabel('queues_details', $keyword),
            'description' => 'Queue configuration setting.',
            'before' => $kind === 'added' ? '' : $this->displayValue($this->queueDetailValue($keyword, $before)),
            'after' => $kind === 'removed' ? '' : $this->displayValue($this->queueDetailValue($keyword, $after)),
        ));
    }

    private function queueDetailValue($keyword, $value)
    {
        $value = (string) $value;
        if ($keyword === 'member' || $keyword === 'dynmember') {
            if (
                preg_match(
                    '/^(PJSIP|SIP|IAX2|Agent|ZAP|DAHDI|Local)\/([^,@]+)(?:@[^,]+)?,([0-9]+)$/',
                    $value,
                    $matches
                )
            ) {
                return $matches[1] . ' member ' . $matches[2] . ' (penalty ' . $matches[3] . ')';
            }
            return $value;
        }
        $choices = array(
            'ringall' => 'Ring All', 'leastrecent' => 'Least Recent',
            'fewestcalls' => 'Fewest Calls', 'random' => 'Random',
            'rrmemory' => 'Round Robin with Memory', 'rrordered' => 'Round Robin Ordered',
            'linear' => 'Linear', 'wrandom' => 'Weighted Random',
            'yes' => 'Yes', 'no' => 'No', 'strict' => 'Strict', 'loose' => 'Loose',
            'once' => 'Once', 'dontcare' => "Don't Care", 'force' => 'Force',
            'never' => 'Never', 'enabled' => 'Enabled', 'disabled' => 'Disabled',
        );
        if (isset($choices[strtolower($value)])) {
            return $choices[strtolower($value)];
        }
        if ($value === '0' && in_array($keyword, array('announcefreq', 'announce-frequency', 'maxwait'), true)) {
            return 'Disabled';
        }
        if (
            ctype_digit($value) && in_array(
                $keyword,
                array(
                'timeout', 'retry', 'wrapuptime', 'maxwait', 'memberdelay',
                'announcefreq', 'announce-frequency', 'min-announce', 'min-announce-frequency',
                ),
                true
            )
        ) {
            return $value . ' seconds';
        }
        if ($keyword === 'maxlen' && ctype_digit($value)) {
            return $value . ' callers';
        }
        return $value;
    }

    private function incomingRouteIdentity(array $identity, array $details)
    {
        $description = isset($identity['description']) ? (string) $identity['description'] : '';
        if (isset($details['description'])) {
            $value = $details['description'];
            if (is_array($value)) {
                $description = (string) (isset($value['after']) && $value['after'] !== ''
                    ? $value['after']
                    : (isset($value['before']) ? $value['before'] : $description));
            } elseif ($value !== '') {
                $description = (string) $value;
            }
        }
        $did = isset($identity['extension']) && $identity['extension'] !== ''
            ? (string) $identity['extension']
            : 'Any DID';
        $callerId = isset($identity['cidnum']) && $identity['cidnum'] !== ''
            ? (string) $identity['cidnum']
            : 'Any Caller ID';
        $label = $description !== '' ? $description : 'Inbound route';
        return 'Inbound route: ' . $label . ' — DID ' . $did . ' — Caller ID ' . $callerId;
    }

    public function extension($kind, array $item)
    {
        $symbols = array('added' => '+', 'removed' => '−', 'updated' => '~');

        return array(
            'kind' => $kind,
            'symbol' => $symbols[$kind],
            'title' => $item['id'] . ($item['name'] !== '' ? ' — ' . $item['name'] : ''),
            'summary' => 'Extension and endpoint evidence',
            'details' => $item['evidence'],
            'fieldRows' => array(),
        );
    }

    private function identity($table, array $row)
    {
        if ($table === 'modules') {
            $module = (string) (isset($row['modulename']) ? $row['modulename'] : '');
            if ($module === '') {
                $module = (string) (isset($row['name']) ? $row['name'] : '');
            }
            if ($module !== '') {
                $name = (string) (isset($row['__wc_name'])
                    ? $row['__wc_name']
                    : (isset($row['name']) ? $row['name'] : ''));
                return 'Module: ' . ($name !== '' ? $name : $module)
                    . ($name !== '' && $name !== $module ? ' — ' . $module : '');
            }
        }

        if ($table === 'freepbx_settings') {
            $name = (string) (isset($row['name']) ? $row['name'] : '');
            if ($name !== '') {
                return 'Setting: ' . $this->settingNameLabel($name);
            }
        }

        if ($table === 'kvstore_Sipsettings') {
            $key = (string) (isset($row['key']) ? $row['key'] : '');
            if ($key !== '') {
                return 'SIP/PJSIP setting: ' . $this->sipSettingLabel($key);
            }
        }

        if ($table === 'outbound_routes') {
            $name = (string) (isset($row['name']) ? $row['name'] : '');
            if ($name !== '') {
                return 'Outbound route: ' . $name;
            }
        }

        if ($table === 'outbound_route_patterns') {
            $pattern = (string) (isset($row['match_pattern_pass']) ? $row['match_pattern_pass'] : '');
            if ($pattern !== '') {
                return 'Outbound route dial pattern: ' . $pattern;
            }
        }

        if ($table === 'outbound_route_sequence') {
            $routeId = (string) (isset($row['route_id']) ? $row['route_id'] : '');
            return 'Outbound route order' . ($routeId !== '' ? ' — Route ' . $routeId : '');
        }

        if ($table === 'outbound_route_email') {
            $routeId = (string) (isset($row['route_id']) ? $row['route_id'] : '');
            return 'Outbound route notifications' . ($routeId !== '' ? ' — Route ' . $routeId : '');
        }

        if ($table === 'trunks') {
            $name = (string) (isset($row['name']) ? $row['name'] : '');
            if ($name !== '') {
                return 'Trunk: ' . str_replace('_', ' ', $name);
            }
        }

        if ($table === 'userman_users') {
            $username = (string) (isset($row['username']) ? $row['username'] : '');
            $id = (string) (isset($row['id']) ? $row['id'] : '');
            if ($username !== '') {
                return $username . ($id !== '' ? ' — User ' . $id : '');
            }
        }

        if ($table === 'recordings') {
            $name = (string) (isset($row['displayname']) ? $row['displayname'] : '');
            if ($name !== '') {
                return 'Recording: ' . $name;
            }
        }

        if ($table === 'pbxmfa_auth_via_all' || $table === 'pbxmfa_auth_via_app') {
            $username = (string) (isset($row['username']) ? $row['username'] : '');
            if ($username !== '') {
                return 'MFA user: ' . $username;
            }
        }

        if ($table === 'userman_users_settings') {
            $user = (string) (isset($row['username'])
                ? $row['username']
                : 'User ' . (isset($row['uid']) ? $row['uid'] : 'record'));

            return $user . ' — ' . (string) (isset($row['module']) ? $row['module'] : 'setting')
                . ' / ' . (string) (isset($row['key']) ? $row['key'] : 'value');
        }

        foreach (array('extension', 'ext', 'id', 'account', 'grpnum', 'device', 'user', 'key') as $field) {
            if (array_key_exists($field, $row) && $row[$field] !== '') {
                $label = (string) $row[$field];
                if (!empty($row['name'])) {
                    $label .= ' — ' . (string) $row['name'];
                } elseif (!empty($row['description'])) {
                    $label .= ' — ' . (string) $row['description'];
                }

                return $label;
            }
        }

        return $table . ' record';
    }

    private function settingNameLabel($name)
    {
        $labels = array(
            'RINGTIMER' => 'Default extension ring time',
        );

        return isset($labels[$name]) ? $labels[$name] : (string) $name;
    }

    private function sipSettingLabel($key)
    {
        $labels = array(
            'allow.reload' => 'Allow Transports Reload',
            'pjsip_allow_reload' => 'Allow Transports Reload',
        );

        return isset($labels[$key])
            ? $labels[$key]
            : ucwords(str_replace(array('.', '_', '-'), ' ', (string) $key));
    }

    public function fieldRows($table, $kind, array $details)
    {
        $rows = array();
        foreach ($details as $field => $value) {
            $before = '';
            $after = '';
            if (
                $kind === 'updated'
                && is_array($value)
                && (array_key_exists('before', $value) || array_key_exists('after', $value))
            ) {
                $before = array_key_exists('before', $value) ? $value['before'] : '';
                $after = array_key_exists('after', $value) ? $value['after'] : '';
            } elseif ($kind === 'added') {
                $after = $value;
            } else {
                $before = $value;
            }

            $rows[] = array(
                'field' => (string) $field,
                'label' => $this->fieldLabel($table, $field),
                'description' => $this->fieldDescription($table, $field),
                'before' => $this->displayValue($this->presentFieldValue($table, $field, $before)),
                'after' => $this->displayValue($this->presentFieldValue($table, $field, $after)),
            );
        }

        return $rows;
    }

    public function displayValue($value)
    {
        if (is_array($value) || is_object($value)) {
            return json_encode($value, JSON_UNESCAPED_SLASHES);
        }

        if ($value === null) {
            return '—';
        }

        if ($value === '') {
            return '(empty)';
        }

        return (string) $value;
    }

    private function routeFieldValue($table, $field, $value)
    {
        if ($table === 'incoming' && $field === 'destination') {
            $value = (string) $value;
            if (preg_match('/^from-did-direct,([^,]+),[0-9]+$/', $value, $matches)) {
                return 'Extension ' . $matches[1];
            }
            if (preg_match('/^ext-group,([^,]+),[0-9]+$/', $value, $matches)) {
                return 'Ring Group ' . $matches[1];
            }
        }
        if ($table === 'incoming' && $field === 'alertinfo' && strtolower((string) $value) === 'custom') {
            return 'Custom';
        }
        if (
            $table !== 'incoming' || !in_array(
                $field,
                array('pricid', 'privacyman', 'faxenabled', 'faxdetection', 'fanswer', 'ringing', 'reversal'),
                true
            )
        ) {
            return $value;
        }
        if ($value === 'CHECKED' || (string) $value === '1' || strtolower((string) $value) === 'yes') {
            return 'Yes';
        }
        if ($value === '' || (string) $value === '0' || strtolower((string) $value) === 'no') {
            return 'No';
        }
        return $value;
    }

    private function presentFieldValue($table, $field, $value)
    {
        if ($table === 'timeconditions') {
            if ($field === 'time' && ctype_digit((string) $value)) {
                return 'Time Group record ' . (string) $value;
            }
            if ($field === 'truegoto' || $field === 'falsegoto') {
                return $this->timeConditionDestination($value);
            }
        }
        if ($table === 'timegroups_details' && $field === 'time') {
            return $this->timeGroupSchedule($value);
        }
        if ($table === 'recordings' && in_array($field, array('filename', 'fcode_pass'), true)) {
            return $value === null || $value === '' ? $value : 'protected value changed';
        }
        if ($table === 'kvstore_Sipsettings' && $field === 'val') {
            $normalized = strtolower((string) $value);
            if ($normalized === 'yes' || $normalized === 'no') {
                return ucfirst($normalized);
            }
        }
        if (
            $table === 'trunks' && in_array(
                $field,
                array('disabled', 'keepcid', 'continue', 'routedisplay'),
                true
            )
        ) {
            return in_array(strtolower((string) $value), array('on', 'yes', '1', 'true'), true)
                ? 'Yes'
                : 'No';
        }
        if ($table === 'modules' && $field === 'enabled') {
            return (string) $value === '1' ? 'Enabled' : 'Disabled';
        }
        if ($table === 'ringgroups') {
            if ($field === 'grplist') {
                $members = preg_split('/[-\s&,;]+/', trim((string) $value), -1, PREG_SPLIT_NO_EMPTY);
                return 'Extensions ' . implode(' → ', $members);
            }
            if ($field === 'postdest') {
                $value = (string) $value;
                if (preg_match('/^from-did-direct,([^,]+),[0-9]+$/', $value, $matches)) {
                    return 'Extension ' . $matches[1];
                }
            }
            if ($field === 'strategy') {
                $strategies = array(
                    'ringall' => 'Ring All',
                    'ringall-prim' => 'Ring All, Primary First',
                    'ringallv2-prim' => 'Ring All, Primary First',
                    'hunt' => 'Hunt',
                    'hunt-prim' => 'Hunt, Primary First',
                    'memoryhunt' => 'Memory Hunt',
                    'memoryhunt-prim' => 'Memory Hunt, Primary First',
                    'firstavailable' => 'First Available',
                    'firstnotonphone' => 'First Not on Phone',
                    'random' => 'Random',
                );
                $key = strtolower((string) $value);
                return isset($strategies[$key]) ? $strategies[$key] : $value;
            }
            if (in_array($field, array('cwignore', 'cfignore', 'cpickup', 'needsconf'), true)) {
                $enabled = in_array(strtolower((string) $value), array('yes', '1', 'on', 'checked'), true);
                return $enabled ? 'Yes' : 'No';
            }
            if ($field === 'grptime' && ctype_digit((string) $value)) {
                return (string) $value . ' seconds';
            }
        }
        if (in_array($table, array('paging_config', 'paging_groups'), true)) {
            if ($table === 'paging_config' && $field === 'description') {
                return $value;
            }
            return $value === null || $value === '' ? $value : 'protected value changed';
        }
        if ($table === 'queues_config' && $field === 'dest') {
            $value = (string) $value;
            if (preg_match('/^from-did-direct,([^,]+),[0-9]+$/', $value, $matches)) {
                return 'Extension ' . $matches[1];
            }
            if (preg_match('/^ext-group,([^,]+),[0-9]+$/', $value, $matches)) {
                return 'Ring Group ' . $matches[1];
            }
        }
        return $this->routeFieldValue($table, $field, $value);
    }

    private function timeConditionSafeDetails(array $details)
    {
        if (!array_key_exists('fcc_password', $details)) {
            return $details;
        }
        $value = $details['fcc_password'];
        if (is_array($value)) {
            $before = isset($value['before']) ? $value['before'] : '';
            $after = isset($value['after']) ? $value['after'] : '';
            if ((string) $before !== '' || (string) $after !== '') {
                $details['fcc_password'] = array(
                    'before' => 'Protected value changed',
                    'after' => 'Protected value changed',
                );
            }
        } elseif ((string) $value !== '') {
            $details['fcc_password'] = 'Protected value changed';
        }
        return $details;
    }

    private function ivrSafeDetails($table, array $details)
    {
        unset($details['id'], $details['ivr_id']);
        foreach ($details as $field => $value) {
            if (
                $table === 'ivr_details' && in_array($field, array(
                'invalid_destination', 'timeout_destination',
                ), true)
            ) {
                if (is_array($value) && (array_key_exists('before', $value) || array_key_exists('after', $value))) {
                    $details[$field] = array(
                        'before' => isset($value['before']) ? $this->ivrDestination($value['before']) : '',
                        'after' => isset($value['after']) ? $this->ivrDestination($value['after']) : '',
                    );
                } else {
                    $details[$field] = $this->ivrDestination($value);
                }
            } elseif ($table === 'ivr_entries' && $field === 'dest') {
                if (is_array($value) && (array_key_exists('before', $value) || array_key_exists('after', $value))) {
                    $details[$field] = array(
                        'before' => isset($value['before']) ? $this->ivrDestination($value['before']) : '',
                        'after' => isset($value['after']) ? $this->ivrDestination($value['after']) : '',
                    );
                } else {
                    $details[$field] = $this->ivrDestination($value);
                }
            } elseif ($table === 'ivr_entries' && $field === 'ivr_ret') {
                $details[$field] = $this->ivrBoolean($value);
            } elseif (
                $table === 'ivr_details' && in_array($field, array(
                'directdial', 'accept_pound_key', 'invalid_append_announce', 'timeout_append_announce',
                'invalid_ivr_ret', 'timeout_ivr_ret', 'retvm',
                ), true)
            ) {
                if (is_array($value) && (array_key_exists('before', $value) || array_key_exists('after', $value))) {
                    $details[$field] = array(
                        'before' => isset($value['before']) ? $this->ivrBoolean($value['before']) : '',
                        'after' => isset($value['after']) ? $this->ivrBoolean($value['after']) : '',
                    );
                } else {
                    $details[$field] = $this->ivrBoolean($value);
                }
            }
        }
        return $details;
    }

    private function ivrDestination($value)
    {
        $value = (string) $value;
        if (preg_match('/^from-did-direct,([^,]+),[0-9]+$/', $value, $matches)) {
            return 'Extension ' . $matches[1];
        }
        return $value === '' ? '(empty)' : $value;
    }

    private function ivrBoolean($value)
    {
        if (is_array($value) && (array_key_exists('before', $value) || array_key_exists('after', $value))) {
            return array(
                'before' => isset($value['before']) ? $this->ivrBoolean($value['before']) : '',
                'after' => isset($value['after']) ? $this->ivrBoolean($value['after']) : '',
            );
        }
        if ($value === null || $value === '') {
            return 'No';
        }
        $value = strtolower((string) $value);
        if (in_array($value, array('0', 'no', 'off', 'false'), true)) {
            return 'No';
        }
        if (in_array($value, array('1', 'yes', 'on', 'true', 'ext-local'), true)) {
            return 'Yes';
        }
        return $value;
    }

    private function timeConditionDestination($value)
    {
        $value = (string) $value;
        if (preg_match('/^from-did-direct,([^,]+),[0-9]+$/', $value, $matches)) {
            return 'Extension ' . $matches[1];
        }
        return $value;
    }

    private function timeGroupSchedule($value)
    {
        $parts = explode('|', (string) $value);
        if (count($parts) !== 4) {
            return $value;
        }
        $days = array(
            'sun' => 'Sunday', 'mon' => 'Monday', 'tue' => 'Tuesday', 'wed' => 'Wednesday',
            'thu' => 'Thursday', 'fri' => 'Friday', 'sat' => 'Saturday', '*' => 'all days',
        );
        $months = array(
            'jan' => 'January', 'feb' => 'February', 'mar' => 'March', 'apr' => 'April',
            'may' => 'May', 'jun' => 'June', 'jul' => 'July', 'aug' => 'August',
            'sep' => 'September', 'oct' => 'October', 'nov' => 'November', 'dec' => 'December',
            '*' => 'all months',
        );
        $dayParts = explode('-', $parts[1], 2);
        $dayStart = isset($days[$dayParts[0]]) ? $days[$dayParts[0]] : $dayParts[0];
        $dayEnd = isset($dayParts[1]) && isset($days[$dayParts[1]]) ? $days[$dayParts[1]] : '';
        $day = $dayEnd !== '' && $dayEnd !== $dayStart ? $dayStart . '–' . $dayEnd : $dayStart;
        $monthParts = explode('-', $parts[3], 2);
        $monthStart = isset($months[$monthParts[0]]) ? $months[$monthParts[0]] : $monthParts[0];
        $monthEnd = isset($monthParts[1]) && isset($months[$monthParts[1]]) ? $months[$monthParts[1]] : '';
        $month = $monthEnd !== '' && $monthEnd !== $monthStart
            ? $monthStart . '–' . $monthEnd
            : $monthStart;
        $monthDays = $parts[2] === '*' ? 'all days of month' : 'day of month ' . str_replace('-', '–', $parts[2]);
        return $parts[0] . '; ' . $day . '; ' . $monthDays . '; ' . $month;
    }

    public function fieldLabel($table, $field)
    {
        $ringGroupLabels = array(
            'grpnum' => 'Ring Group number',
            'description' => 'Ring Group name',
            'grplist' => 'Extension order',
            'strategy' => 'Ring strategy',
            'grptime' => 'Ring time',
            'grppre' => 'Caller ID name prefix',
            'postdest' => 'Failover destination',
            'cwignore' => 'Call waiting',
            'cfignore' => 'Call forwarding',
            'cpickup' => 'Call pickup',
            'needsconf' => 'Confirm calls',
            'ringing' => 'Music or ringback',
            'annmsg_id' => 'Announcement',
            'remotealert_id' => 'Remote announcement',
            'toolate_id' => 'Too-late announcement',
            'recording' => 'Call recording policy',
            'progress' => 'Progress indicator',
            'elsewhere' => 'Ring elsewhere policy',
            'rvolume' => 'Ringer volume override',
            'changecid' => 'Caller ID mode',
            'fixedcid' => 'Fixed Caller ID',
        );
        if ($table === 'ringgroups' && isset($ringGroupLabels[$field])) {
            return $ringGroupLabels[$field];
        }

        $pagingLabels = array(
            'description' => 'Paging group name',
            'members' => 'Member list',
            'protected settings' => 'Protected settings',
            'page_group' => 'Paging group number',
            'page_number' => 'Paging group number',
            'ext' => 'Member destination',
            'force_page' => 'Busy extension behavior',
            'duplex' => 'Duplex paging',
            'announcement' => 'Alert tone',
            'volume' => 'Speaker volume override',
        );
        if (in_array($table, array('paging_config', 'paging_groups'), true) && isset($pagingLabels[$field])) {
            return $pagingLabels[$field];
        }

        $timeLabels = array(
            'displayname' => 'Time Condition name',
            'description' => 'Time Group description',
            'time' => $table === 'timegroups_details' ? 'Schedule' : 'Time Group',
            'truegoto' => 'Destination when matched',
            'falsegoto' => 'Destination when not matched',
            'fcc_password' => 'Override PIN',
            'timezone' => 'Time zone',
            'invert_hint' => 'Invert BLF hint',
            'mode' => 'Time Condition mode',
            'calendar_id' => 'Calendar',
            'calendar_group_id' => 'Calendar group',
            'generate_hint' => 'BLF hint enabled',
        );
        if (
            in_array($table, array('timeconditions', 'timegroups_groups', 'timegroups_details'), true)
            && isset($timeLabels[$field])
        ) {
            return $timeLabels[$field];
        }

        $ivrLabels = array(
            'name' => 'IVR name', 'description' => 'IVR description', 'announcement' => 'Announcement',
            'alertinfo' => 'Alert information', 'rvolume' => 'Ringer volume override',
            'directdial' => 'Direct dial', 'accept_pound_key' => 'Ignore trailing #',
            'strict_dial_timeout' => 'Strict dial timeout', 'timeout_time' => 'Digit timeout',
            'timeout_enabled' => 'Timeout enabled',
            'invalid_loops' => 'Invalid retries', 'timeout_loops' => 'Timeout retries',
            'invalid_retry_recording' => 'Invalid retry recording',
            'invalid_recording' => 'Invalid destination recording',
            'timeout_retry_recording' => 'Timeout retry recording',
            'timeout_recording' => 'Timeout destination recording',
            'invalid_append_announce' => 'Append announcement on invalid',
            'timeout_append_announce' => 'Append announcement on timeout',
            'invalid_ivr_ret' => 'Return to parent IVR on invalid',
            'timeout_ivr_ret' => 'Return to parent IVR on timeout', 'retvm' => 'Return to IVR after voicemail',
            'invalid_destination' => 'Invalid destination', 'timeout_destination' => 'Timeout destination',
            'selection' => 'Digit or entry', 'dest' => 'Destination', 'ivr_ret' => 'Return to IVR',
        );
        if (in_array($table, array('ivr_details', 'ivr_entries'), true) && isset($ivrLabels[$field])) {
            return $ivrLabels[$field];
        }

        $recordingLabels = array(
            'recording_in_external' => 'Inbound external call recording',
            'recording_out_external' => 'Outbound external call recording',
            'recording_in_internal' => 'Inbound internal call recording',
            'recording_out_internal' => 'Outbound internal call recording',
            'recording_ondemand' => 'On-demand recording',
            'recording_priority' => 'Recording priority policy',
        );
        if (isset($recordingLabels[$field])) {
            return $recordingLabels[$field];
        }

        $queueConfigLabels = array(
            'extension' => 'Queue number',
            'descr' => 'Queue name',
            'grppre' => 'Caller ID name prefix',
            'alertinfo' => 'Alert information',
            'ringing' => 'Signal RINGING',
            'maxwait' => 'Maximum wait time',
            'password' => 'Queue password',
            'ivr_id' => 'IVR destination',
            'dest' => 'Failover destination',
            'cwignore' => 'Call waiting override',
            'queuewait' => 'Wait time prefix',
            'use_queue_context' => 'Agent restrictions',
            'togglehint' => 'Queue hint toggle',
            'qnoanswer' => 'Queue no answer',
            'callconfirm' => 'Call confirmation',
            'callconfirm_id' => 'Call confirmation announcement',
            'qregex' => 'Agent regular expression filter',
            'agentannounce_id' => 'Agent announcement',
            'joinannounce_id' => 'Join announcement',
            'monitor_type' => 'Call monitoring type',
            'monitor_heard' => 'Monitoring heard policy',
            'monitor_spoken' => 'Monitoring spoken policy',
            'callback_id' => 'Queue callback',
        );
        if ($table === 'queues_config' && isset($queueConfigLabels[$field])) {
            return $queueConfigLabels[$field];
        }

        $queueDetailLabels = array(
            'strategy' => 'Ring strategy',
            'timeout' => 'Agent timeout',
            'timeoutrestart' => 'Agent timeout restart',
            'retry' => 'Retry interval',
            'wrapuptime' => 'Wrap-up time',
            'maxlen' => 'Maximum callers',
            'weight' => 'Queue weight',
            'joinempty' => 'Join when empty',
            'leavewhenempty' => 'Leave when empty',
            'announcefreq' => 'Wait announcement frequency',
            'announce-frequency' => 'Wait announcement frequency',
            'announceposition' => 'Announce caller position',
            'announce-position' => 'Announce caller position',
            'announceholdtime' => 'Announce hold time',
            'announce-holdtime' => 'Announce hold time',
            'min-announce' => 'Minimum announcement interval',
            'min-announce-frequency' => 'Minimum announcement interval',
            'member' => 'Static agent member',
            'dynmember' => 'Dynamic agent member',
            'dynmemberonly' => 'Restrict dynamic agents',
            'autofill' => 'Queue autofill',
            'autopause' => 'Automatic agent pause',
            'autopausebusy' => 'Pause on busy',
            'autopauseunavail' => 'Pause when unavailable',
            'autopausedelay' => 'Automatic pause delay',
            'memberdelay' => 'Member delay',
            'maxwait' => 'Maximum wait time',
            'timeoutpriority' => 'Maximum wait time mode',
            'servicelevel' => 'Service level',
            'reportholdtime' => 'Report hold time',
            'recording' => 'Call recording policy',
            'music' => 'Music on hold class',
            'rvol_mode' => 'Ringer volume mode',
            'rvolume' => 'Ringer volume override',
        );
        if ($table === 'queues_details') {
            return isset($queueDetailLabels[$field])
                ? $queueDetailLabels[$field]
                : ucwords(str_replace(array('_', '-'), ' ', (string) $field));
        }

        $incomingLabels = array(
            'extension' => 'DID number',
            'cidnum' => 'Caller ID number',
            'description' => 'Description',
            'destination' => 'Destination',
            'pricid' => 'CID priority route',
            'alertinfo' => 'Alert information',
            'privacyman' => 'Privacy Manager',
            'pmmaxretries' => 'Maximum Privacy Manager attempts',
            'pmminlength' => 'Minimum Caller ID length',
            'faxenabled' => 'Fax detection',
            'faxdetection' => 'Fax detection',
            'faxdetectionwait' => 'Fax detection wait',
            'faxring' => 'Fax ring',
            'fanswer' => 'Force answer',
            'ringing' => 'Signal RINGING',
            'reversal' => 'Reject reverse charges',
            'delay_answer' => 'Pause before answer',
            'rvolume' => 'Ringer volume override',
            'mohclass' => 'Music on hold class',
            'grppre' => 'Caller ID name prefix',
            'indication_zone' => 'Indication zone country',
        );
        if ($table === 'incoming' && isset($incomingLabels[$field])) {
            return $incomingLabels[$field];
        }

        $labels = array(
            'freepbx_settings' => array(
                'name' => 'Setting key',
                'value' => 'Configured value',
                'hidden' => 'Hidden from menus',
                'emptyok' => 'Empty value allowed',
            ),
            'kvstore_Sipsettings' => array(
                'key' => 'Setting key',
                'id' => 'Setting group',
                'type' => 'Stored value type',
                'val' => 'Configured value',
            ),
            'outbound_routes' => array(
                'route_id' => 'Route record',
                'name' => 'Route name',
                'outcid' => 'Route caller ID',
                'outcid_mode' => 'Caller ID mode',
                'password' => 'Route password',
                'emergency_route' => 'Emergency route',
                'intracompany_route' => 'Intra-company route',
                'mohclass' => 'Music on hold class',
                'time_group_id' => 'Time Group',
                'dest' => 'Destination',
                'time_mode' => 'Time mode',
                'timezone' => 'Time zone',
                'calendar_id' => 'Calendar',
                'calendar_group_id' => 'Calendar group',
                'notification_on' => 'Notification trigger',
            ),
            'outbound_route_patterns' => array(
                'route_id' => 'Route record',
                'match_pattern_prefix' => 'Prefix',
                'match_pattern_pass' => 'Dial pattern',
                'match_cid' => 'Caller ID match',
                'prepend_digits' => 'Prepend digits',
            ),
            'outbound_route_sequence' => array(
                'route_id' => 'Route record',
                'seq' => 'Route order',
            ),
            'outbound_route_email' => array(
                'route_id' => 'Route record',
                'emailfrom' => 'Notification sender',
                'emailto' => 'Notification recipients',
                'emailsubject' => 'Notification subject',
                'emailbody' => 'Notification message',
            ),
            'trunks' => array(
                'trunkid' => 'Trunk record',
                'tech' => 'Trunk technology',
                'channelid' => 'Custom dial string',
                'name' => 'Trunk name',
                'outcid' => 'Outbound caller ID',
                'keepcid' => 'Preserve caller ID',
                'maxchans' => 'Maximum channels',
                'dialoutprefix' => 'Dialed-number prefix',
                'usercontext' => 'User context',
                'provider' => 'Provider',
                'disabled' => 'Disabled',
                'continue' => 'Continue if busy',
                'routedisplay' => 'Show in route selection',
            ),
            'modules' => array(
                'modulename' => 'Module identifier',
                '__wc_name' => 'Module name',
                'name' => 'Module name',
                'version' => 'Installed version',
                'enabled' => 'Enabled',
                'type' => 'Module type',
                'status' => 'Module status',
            ),
            'recordings' => array(
                'displayname' => 'Recording name',
                'filename' => 'Associated audio',
                'description' => 'Description',
                'fcode' => 'Feature code enabled',
                'fcode_lang' => 'Feature code language',
                'fcode_pass' => 'Feature code password',
            ),
            'pbxmfa_auth_via_all' => array(
                'username' => 'User name',
                'usermail' => 'User email',
                'extension' => 'Extension',
                'isUserHasSelectedDefaultMFA' => 'Default MFA selected',
                'defaultmfatype' => 'Default MFA method',
            ),
            'pbxmfa_auth_via_app' => array(
                'username' => 'User name',
                'usermail' => 'User email',
                'isUserHasConfiguredApp' => 'Authenticator app configured',
                'secretcode' => 'Authenticator secret',
            ),
        );
        if (isset($labels[$table][$field])) {
            return $labels[$table][$field];
        }

        return ucwords(str_replace('_', ' ', (string) $field));
    }

    private function extractRecordingChanges(array &$database, array &$astdb)
    {
        $changes = array();
        $seen = array();
        $fields = array(
            'recording_in_external' => true,
            'recording_out_external' => true,
            'recording_in_internal' => true,
            'recording_out_internal' => true,
            'recording_ondemand' => true,
            'recording_priority' => true,
        );
        if (!isset($database['sip']) || !is_array($database['sip'])) {
            $database['sip'] = array('added' => array(), 'removed' => array(), 'updated' => array());
        }
        foreach (array('added', 'removed', 'updated') as $kind) {
            if (empty($database['sip'][$kind]) || !is_array($database['sip'][$kind])) {
                continue;
            }
            $remaining = array();
            foreach ($database['sip'][$kind] as $item) {
                $identity = $kind === 'updated' && isset($item['identity']) && is_array($item['identity'])
                    ? $item['identity']
                    : $item;
                $field = isset($identity['keyword']) ? (string) $identity['keyword'] : '';
                if (!isset($fields[$field])) {
                    $remaining[] = $item;
                    continue;
                }

                $raw = $kind === 'updated' && isset($item['fields']['data'])
                    ? $item['fields']['data']
                    : array(
                        'before' => $kind === 'removed' && isset($item['data']) ? $item['data'] : '',
                        'after' => $kind === 'added' && isset($item['data']) ? $item['data'] : '',
                    );
                $before = isset($raw['before']) ? $this->recordingPolicyValue($field, $raw['before']) : '';
                $after = isset($raw['after']) ? $this->recordingPolicyValue($field, $raw['after']) : '';
                $label = $this->fieldLabel('sip', $field);
                $extension = isset($identity['id']) ? (string) $identity['id'] : 'Core extension';
                $values = array(
                    'field' => $field,
                    'label' => $label,
                    'description' => 'Core extension call-recording policy.',
                    'before' => $kind === 'added' ? '' : $this->displayValue($before),
                    'after' => $kind === 'removed' ? '' : $this->displayValue($after),
                );
                $signature = implode('|', array(
                    $kind,
                    $extension,
                    $field,
                    $values['before'],
                    $values['after'],
                ));
                $seen[$signature] = true;
                $changes[] = array(
                    'kind' => $kind,
                    'symbol' => $kind === 'added' ? '+' : ($kind === 'removed' ? '−' : '~'),
                    'title' => 'Extension ' . $extension . ' — ' . $label,
                    'summary' => 'Call-recording policy evidence',
                    'details' => array($field => array('before' => $values['before'], 'after' => $values['after'])),
                    'fieldRows' => array($values),
                );
            }
            $database['sip'][$kind] = $remaining;
        }

        if (
            empty($database['sip']['added'])
            && empty($database['sip']['removed'])
            && empty($database['sip']['updated'])
        ) {
            unset($database['sip']);
        }

        foreach (array('added', 'removed', 'updated') as $kind) {
            if (empty($astdb[$kind]) || !is_array($astdb[$kind])) {
                continue;
            }
            $remaining = array();
            foreach ($astdb[$kind] as $item) {
                $key = isset($item['key']) ? (string) $item['key'] : '';
                $field = $this->recordingAstdbField($key);
                if ($field === '') {
                    $remaining[] = $item;
                    continue;
                }
                $raw = $kind === 'updated' && isset($item['fields']['value'])
                    ? $item['fields']['value']
                    : array(
                        'before' => $kind === 'removed' && isset($item['value']) ? $item['value'] : '',
                        'after' => $kind === 'added' && isset($item['value']) ? $item['value'] : '',
                    );
                $before = isset($raw['before']) ? $this->recordingPolicyValue($field, $raw['before']) : '';
                $after = isset($raw['after']) ? $this->recordingPolicyValue($field, $raw['after']) : '';
                $label = $this->fieldLabel('AstDB', $field);
                $extension = preg_replace('#^/AMPUSER/([^/]+)/.*$#', '$1', $key);
                $row = array(
                    'field' => $field,
                    'label' => $label,
                    'description' => 'Core extension call-recording policy.',
                    'before' => $kind === 'added' ? '' : $this->displayValue($before),
                    'after' => $kind === 'removed' ? '' : $this->displayValue($after),
                );
                $signature = implode('|', array(
                    $kind,
                    $extension,
                    $field,
                    $row['before'],
                    $row['after'],
                ));
                if (isset($seen[$signature])) {
                    continue;
                }
                $seen[$signature] = true;
                $changes[] = array(
                    'kind' => $kind,
                    'symbol' => $kind === 'added' ? '+' : ($kind === 'removed' ? '−' : '~'),
                    'title' => 'Extension ' . $extension . ' — ' . $label,
                    'summary' => 'Call-recording policy evidence',
                    'details' => array($field => array('before' => $row['before'], 'after' => $row['after'])),
                    'fieldRows' => array($row),
                );
            }
            $astdb[$kind] = $remaining;
        }

        if (empty($astdb['added']) && empty($astdb['removed']) && empty($astdb['updated'])) {
            $astdb = array();
        }

        return $changes;
    }

    private function extractMiscDestinationChanges(array &$database)
    {
        $rows = isset($database['miscdests']) && is_array($database['miscdests'])
            ? $database['miscdests']
            : array();
        unset($database['miscdests']);

        $changes = array();
        foreach (array('added', 'removed', 'updated') as $kind) {
            foreach (isset($rows[$kind]) && is_array($rows[$kind]) ? $rows[$kind] : array() as $item) {
                $identity = $kind === 'updated' && isset($item['identity']) && is_array($item['identity'])
                    ? $item['identity']
                    : $item;
                $description = isset($identity['description']) ? (string) $identity['description'] : '';
                $details = $kind === 'updated' && isset($item['fields']) && is_array($item['fields'])
                    ? $item['fields']
                    : $item;
                $fieldRows = array();
                foreach ($details as $field => $value) {
                    if (!in_array($field, array('description', 'destdial'), true)) {
                        continue;
                    }
                    $raw = ($kind === 'updated' && is_array($value)
                        && (array_key_exists('before', $value) || array_key_exists('after', $value)))
                        ? $value : array('before' => '', 'after' => '');
                    if (!is_array($value) || !array_key_exists('before', $raw) && !array_key_exists('after', $raw)) {
                        $raw = array(
                            'before' => $kind === 'removed' ? $value : '',
                            'after' => $kind === 'added' ? $value : '',
                        );
                    }
                    if ($field === 'description') {
                        if (empty($raw['after']) && !empty($raw['before'])) {
                            $description = (string) $raw['before'];
                        } elseif (!empty($raw['after'])) {
                            $description = (string) $raw['after'];
                        }
                    }
                    $before = isset($raw['before']) ? (string) $raw['before'] : '';
                    $after = isset($raw['after']) ? (string) $raw['after'] : '';
                    $fieldRows[] = array(
                        'field' => '',
                        'label' => $field === 'destdial' ? 'Dial target' : 'Description',
                        'description' => 'Misc Destination setting.',
                        'before' => $before === '' ? '(empty)' : $this->displayValue($before),
                        'after' => $after === '' ? '(empty)' : $this->displayValue($after),
                    );
                }
                if (!$fieldRows) {
                    continue;
                }
                $changes[] = array(
                    'kind' => $kind,
                    'symbol' => $kind === 'added' ? '+' : ($kind === 'removed' ? '−' : '~'),
                    'title' => $description !== '' ? 'Misc Destination — ' . $description : 'Misc Destination',
                    'summary' => 'Misc Destination configuration',
                    'details' => array(),
                    'fieldRows' => $fieldRows,
                );
            }
        }
        return $changes;
    }

    private function extractConferenceChanges(array &$database, array &$astdb)
    {
        $rows = isset($database['meetme']) && is_array($database['meetme'])
            ? $database['meetme']
            : array();
        unset($database['meetme']);
        $changes = array();
        $labels = array(
            'description' => 'Conference name',
            'users' => 'Maximum participants',
            'timeout' => 'Member timeout',
            'language' => 'Language',
        );
        $protected = array('userpin', 'adminpin', 'options', 'joinmsg_id', 'music');
        foreach (array('added', 'removed', 'updated') as $kind) {
            foreach (isset($rows[$kind]) && is_array($rows[$kind]) ? $rows[$kind] : array() as $item) {
                $identity = $kind === 'updated' && isset($item['identity']) && is_array($item['identity'])
                    ? $item['identity']
                    : $item;
                $details = $kind === 'updated' && isset($item['fields']) && is_array($item['fields'])
                    ? $item['fields']
                    : $item;
                $name = isset($identity['description']) ? (string) $identity['description'] : '';
                $fieldRows = array();
                foreach ($details as $field => $value) {
                    if (!isset($labels[$field]) && !in_array($field, $protected, true)) {
                        continue;
                    }
                    $raw = $kind === 'updated' && is_array($value)
                        && (array_key_exists('before', $value) || array_key_exists('after', $value))
                        ? $value
                        : array(
                            'before' => $kind === 'removed' ? $value : '',
                            'after' => $kind === 'added' ? $value : '',
                        );
                    $before = isset($raw['before']) ? (string) $raw['before'] : '';
                    $after = isset($raw['after']) ? (string) $raw['after'] : '';
                    if ($field === 'description') {
                        $name = $after !== '' ? $after : $before;
                    }
                    if (in_array($field, $protected, true)) {
                        $before = $before === '' ? '' : 'protected value changed';
                        $after = $after === '' ? '' : 'protected value changed';
                    }
                    if ($before === '' && $after === '') {
                        continue;
                    }
                    $fieldRows[] = array(
                        'field' => '',
                        'label' => isset($labels[$field]) ? $labels[$field] : 'Protected setting',
                        'description' => 'Conference configuration setting.',
                        'before' => $before === '' ? '(empty)' : $this->displayValue($before),
                        'after' => $after === '' ? '(empty)' : $this->displayValue($after),
                    );
                }
                if (!$fieldRows) {
                    continue;
                }
                $changes[] = array(
                    'kind' => $kind,
                    'symbol' => $kind === 'added' ? '+' : ($kind === 'removed' ? '−' : '~'),
                    'title' => $name !== '' ? 'Conference — ' . $name : 'Conference settings',
                    'summary' => 'Conference configuration evidence',
                    'details' => array(),
                    'fieldRows' => $fieldRows,
                );
            }
        }

        // The module also writes the same configuration to AstDB. Suppress the
        // raw duplicate only when the bounded meetme source produced readable
        // evidence. An AstDB-only change must remain visible rather than being
        // mistaken for a harmless duplicate.
        if ($changes) {
            foreach (array('added', 'removed', 'updated') as $kind) {
                if (empty($astdb[$kind]) || !is_array($astdb[$kind])) {
                    continue;
                }
                $astdb[$kind] = array_values(array_filter($astdb[$kind], function ($item) {
                    $key = isset($item['key']) ? (string) $item['key'] : '';
                    return !preg_match('#^/CONFERENCE/[^/]+(?:/.*)?$#', $key);
                }));
            }
            if (
                isset($astdb['added']) && !$astdb['added'] && isset($astdb['removed']) && !$astdb['removed']
                && isset($astdb['updated']) && !$astdb['updated']
            ) {
                $astdb = array();
            }
        }
        return $changes;
    }

    private function extractCallbackChanges(array &$database)
    {
        $records = isset($database['callback']) && is_array($database['callback'])
            ? $database['callback']
            : array();
        unset($database['callback']);
        $labels = array(
            'description' => 'Description',
            'sleep' => 'Delay before callback',
            'timeout' => 'Callback timeout',
        );
        $protected = array(
            'callbacknum' => 'Callback number',
            'destination' => 'Destination after callback',
            'callerid' => 'Caller ID',
            'deptname' => 'Department',
        );
        $changes = array();
        foreach (array('added', 'removed', 'updated') as $kind) {
            foreach (isset($records[$kind]) && is_array($records[$kind]) ? $records[$kind] : array() as $item) {
                $identity = $kind === 'updated' && isset($item['identity']) && is_array($item['identity'])
                    ? $item['identity']
                    : $item;
                $details = $kind === 'updated' && isset($item['fields']) && is_array($item['fields'])
                    ? $item['fields']
                    : $item;
                $description = isset($identity['description']) ? (string) $identity['description'] : '';
                $fieldRows = array();
                foreach ($details as $field => $value) {
                    if (!isset($labels[$field]) && !isset($protected[$field])) {
                        continue;
                    }
                    $raw = $kind === 'updated' && is_array($value)
                        && (array_key_exists('before', $value) || array_key_exists('after', $value))
                        ? $value
                        : array(
                            'before' => $kind === 'removed' ? $value : '',
                            'after' => $kind === 'added' ? $value : '',
                        );
                    $before = isset($raw['before']) ? (string) $raw['before'] : '';
                    $after = isset($raw['after']) ? (string) $raw['after'] : '';
                    if ($field === 'description') {
                        $description = $after !== '' ? $after : $before;
                    }
                    if (isset($protected[$field])) {
                        $before = $before === '' ? '' : 'protected value changed';
                        $after = $after === '' ? '' : 'protected value changed';
                    }
                    if ($before === '' && $after === '') {
                        continue;
                    }
                    $fieldRows[] = array(
                        'field' => '',
                        'label' => isset($labels[$field]) ? $labels[$field] : $protected[$field],
                        'description' => 'Callback configuration setting.',
                        'before' => $before === '' ? '(empty)' : $this->displayValue($before),
                        'after' => $after === '' ? '(empty)' : $this->displayValue($after),
                    );
                }
                if (!$fieldRows) {
                    continue;
                }
                $changes[] = array(
                    'kind' => $kind,
                    'symbol' => $kind === 'added' ? '+' : ($kind === 'removed' ? '−' : '~'),
                    'title' => $description !== '' ? 'Callback — ' . $description : 'Callback settings',
                    'summary' => 'Callback configuration evidence',
                    'details' => array(),
                    'fieldRows' => $fieldRows,
                );
            }
        }
        return $changes;
    }

    private function extractAnnouncementChanges(array &$database)
    {
        $records = isset($database['announcement']) && is_array($database['announcement'])
            ? $database['announcement']
            : array();
        unset($database['announcement']);
        $labels = array(
            'description' => 'Description',
            'recording_id' => 'Associated recording',
            'allow_skip' => 'Allow caller to skip',
            'post_dest' => 'Destination after playback',
            'return_ivr' => 'Return to originating IVR',
            'noanswer' => 'Do not answer channel',
            'repeat_msg' => 'Replay key',
        );
        $protected = array('announcement_id', 'recording_id', 'post_dest', 'repeat_msg');
        $booleanLabels = array('allow_skip', 'return_ivr', 'noanswer');
        $changes = array();
        foreach (array('added', 'removed', 'updated') as $kind) {
            foreach (isset($records[$kind]) && is_array($records[$kind]) ? $records[$kind] : array() as $item) {
                $identity = $kind === 'updated' && isset($item['identity']) && is_array($item['identity'])
                    ? $item['identity']
                    : $item;
                $details = $kind === 'updated' && isset($item['fields']) && is_array($item['fields'])
                    ? $item['fields']
                    : $item;
                $description = isset($identity['description']) ? (string) $identity['description'] : '';
                $fieldRows = array();
                foreach ($details as $field => $value) {
                    if ($field === 'announcement_id') {
                        continue;
                    }
                    $raw = $kind === 'updated' && is_array($value)
                        && (array_key_exists('before', $value) || array_key_exists('after', $value))
                        ? $value
                        : array(
                            'before' => $kind === 'removed' ? $value : '',
                            'after' => $kind === 'added' ? $value : '',
                        );
                    $before = isset($raw['before']) ? (string) $raw['before'] : '';
                    $after = isset($raw['after']) ? (string) $raw['after'] : '';
                    if ($field === 'description') {
                        $description = $after !== '' ? $after : $before;
                    }
                    if ($field === 'description') {
                        // The administrator-facing name is safe and useful
                        // evidence; preserve its exact before/after values.
                    } elseif (in_array($field, $protected, true)) {
                        $before = $before === '' ? '' : 'protected value changed';
                        $after = $after === '' ? '' : 'protected value changed';
                    } elseif (in_array($field, $booleanLabels, true)) {
                        $before = $this->announcementBoolean($before);
                        $after = $this->announcementBoolean($after);
                    } else {
                        $before = $before === '' ? '' : 'protected value changed';
                        $after = $after === '' ? '' : 'protected value changed';
                    }
                    if ($before === '' && $after === '') {
                        continue;
                    }
                    $fieldRows[] = array(
                        'field' => '',
                        'label' => isset($labels[$field]) ? $labels[$field] : 'Other setting',
                        'description' => 'Announcement configuration setting.',
                        'before' => $before === '' ? '(empty)' : $this->displayValue($before),
                        'after' => $after === '' ? '(empty)' : $this->displayValue($after),
                    );
                }
                if (!$fieldRows) {
                    continue;
                }
                $changes[] = array(
                    'kind' => $kind,
                    'symbol' => $kind === 'added' ? '+' : ($kind === 'removed' ? '−' : '~'),
                    'title' => $description !== '' ? 'Announcement — ' . $description : 'Announcement settings',
                    'summary' => 'Announcement configuration evidence',
                    'details' => array(),
                    'fieldRows' => $fieldRows,
                );
            }
        }
        return $changes;
    }

    private function announcementBoolean($value)
    {
        if ($value === '' || $value === '0') {
            return 'No';
        }
        if ($value === '1') {
            return 'Yes';
        }
        return 'protected value changed';
    }

    private function extractPinSetChanges(array &$database, array &$astdb, array &$status)
    {
        $tableChanges = isset($database['pinsets']) && is_array($database['pinsets'])
            ? $database['pinsets']
            : array();
        unset($database['pinsets']);

        $astdbChanged = false;
        foreach (array('added', 'removed', 'updated') as $kind) {
            if (empty($astdb[$kind]) || !is_array($astdb[$kind])) {
                continue;
            }
            $items = $astdb[$kind];
            $remaining = array();
            foreach ($items as $item) {
                $family = isset($item['family']) ? (string) $item['family'] : '';
                if ($kind === 'updated' && isset($item['identity']['family'])) {
                    $family = (string) $item['identity']['family'];
                }
                if ($family === 'PINSETS') {
                    $astdbChanged = true;
                } else {
                    $remaining[] = $item;
                }
            }
            $astdb[$kind] = $remaining;
        }

        $changes = array();
        $hasCollectionChange = false;
        foreach (array('added', 'removed', 'updated') as $kind) {
            foreach (
                isset($tableChanges[$kind]) && is_array($tableChanges[$kind])
                ? $tableChanges[$kind] : array() as $item
            ) {
                $details = $kind === 'updated' && isset($item['fields']) && is_array($item['fields'])
                    ? $item['fields']
                    : $item;
                $fieldRows = array();
                $description = '';
                foreach (array('description', 'addtocdr', 'passwords') as $field) {
                    if (!array_key_exists($field, $details)) {
                        continue;
                    }
                    $value = $details[$field];
                    if ($kind === 'updated' && is_array($value)) {
                        $before = array_key_exists('before', $value) ? $value['before'] : '';
                        $after = array_key_exists('after', $value) ? $value['after'] : '';
                    } else {
                        $before = $kind === 'removed' ? $value : '';
                        $after = $kind === 'added' ? $value : '';
                    }
                    if ($field === 'description') {
                        $description = (string) ($after !== '' ? $after : $before);
                        $label = 'PIN Set description';
                        $before = $before === '' ? '' : $this->displayValue($before);
                        $after = $after === '' ? '' : $this->displayValue($after);
                    } elseif ($field === 'addtocdr') {
                        $label = 'Add PIN to CDR';
                        $before = $this->pinSetBoolean($before);
                        $after = $this->pinSetBoolean($after);
                    } else {
                        $label = 'PIN collection';
                        $before = $this->pinSetProtectedValue($before);
                        $after = $this->pinSetProtectedValue($after);
                        $hasCollectionChange = true;
                    }
                    $fieldRows[] = array(
                        'field' => $label,
                        'label' => $label,
                        'description' => '',
                        'before' => $before,
                        'after' => $after,
                    );
                }
                if (!$fieldRows) {
                    continue;
                }
                $detailsForPage = array();
                foreach ($fieldRows as $row) {
                    $detailsForPage[$row['label']] = array(
                        'before' => $row['before'],
                        'after' => $row['after'],
                    );
                }
                $changes[] = array(
                    'kind' => $kind,
                    'symbol' => $kind === 'added' ? '+' : ($kind === 'removed' ? '−' : '~'),
                    'title' => $description !== '' ? 'PIN Set — ' . $description : 'PIN Set configuration',
                    'summary' => 'PIN Set settings; PIN values are protected.',
                    'details' => $detailsForPage,
                    'fieldRows' => $fieldRows,
                );
            }
        }

        if (!$hasCollectionChange && $astdbChanged) {
            $changes[] = array(
                'kind' => 'updated',
                'symbol' => '~',
                'title' => 'PIN Set configuration',
                'summary' => 'PIN Set generated state; PIN values are protected.',
                'details' => array('PIN collection' => 'protected value changed'),
                'fieldRows' => array(array(
                    'field' => 'PIN collection',
                    'label' => 'PIN collection',
                    'description' => '',
                    'before' => '',
                    'after' => 'protected value changed',
                )),
            );
        }
        return $changes;
    }

    private function extractSoundLanguageChanges(array &$database)
    {
        $tableChanges = isset($database['soundlang_customlangs'])
            && is_array($database['soundlang_customlangs'])
            ? $database['soundlang_customlangs']
            : array();
        unset($database['soundlang_customlangs']);

        $changes = array();
        foreach (array('added', 'removed', 'updated') as $kind) {
            $items = isset($tableChanges[$kind]) && is_array($tableChanges[$kind])
                ? $tableChanges[$kind]
                : array();
            foreach ($items as $item) {
                $details = $kind === 'updated' && isset($item['fields']) && is_array($item['fields'])
                    ? $item['fields']
                    : $item;
                $description = '';
                $fieldRows = array();
                foreach (array('description', 'language') as $field) {
                    if (!array_key_exists($field, $details)) {
                        continue;
                    }
                    $value = $details[$field];
                    if ($kind === 'updated' && is_array($value)) {
                        $before = array_key_exists('before', $value) ? $value['before'] : '';
                        $after = array_key_exists('after', $value) ? $value['after'] : '';
                    } else {
                        $before = $kind === 'removed' ? $value : '';
                        $after = $kind === 'added' ? $value : '';
                    }
                    if ($field === 'description') {
                        $description = (string) ($after !== '' ? $after : $before);
                        $label = 'Custom language description';
                        $before = $before === '' ? '' : $this->displayValue($before);
                        $after = $after === '' ? '' : $this->displayValue($after);
                    } else {
                        $label = 'Language code';
                        $before = $this->soundLanguageProtectedValue($before);
                        $after = $this->soundLanguageProtectedValue($after);
                    }
                    $fieldRows[] = array(
                        'field' => $label,
                        'label' => $label,
                        'description' => '',
                        'before' => $before,
                        'after' => $after,
                    );
                }
                if (!$fieldRows) {
                    continue;
                }
                $detailsForPage = array();
                foreach ($fieldRows as $row) {
                    $detailsForPage[$row['label']] = array(
                        'before' => $row['before'],
                        'after' => $row['after'],
                    );
                }
                $changes[] = array(
                    'kind' => $kind,
                    'symbol' => $kind === 'added' ? '+' : ($kind === 'removed' ? '−' : '~'),
                    'title' => $description !== ''
                        ? 'Custom language — ' . $description
                        : 'Custom language metadata',
                    'summary' => 'Custom language metadata changed; no sound files were uploaded or inspected.',
                    'details' => $detailsForPage,
                    'fieldRows' => $fieldRows,
                );
            }
        }
        return $changes;
    }

    private function extractCustomDestinationChanges(array &$database)
    {
        $table = 'kvstore_FreePBX_modules_Customappsreg';
        $tableChanges = isset($database[$table]) && is_array($database[$table])
            ? $database[$table]
            : array();
        unset($database[$table]);

        $labels = array(
            '__wc_description' => 'Description',
            '__wc_return' => 'Return after target',
            '__wc_target' => 'Dialplan target',
            '__wc_dest' => 'Destination after return',
            '__wc_notes' => 'Notes',
        );
        $changes = array();
        foreach (array('added', 'removed', 'updated') as $kind) {
            $items = isset($tableChanges[$kind]) && is_array($tableChanges[$kind])
                ? $tableChanges[$kind]
                : array();
            foreach ($items as $item) {
                $details = $kind === 'updated' && isset($item['fields']) && is_array($item['fields'])
                    ? $item['fields']
                    : $item;
                $description = '';
                $fieldRows = array();
                foreach ($labels as $sourceField => $label) {
                    if (!array_key_exists($sourceField, $details)) {
                        continue;
                    }
                    $value = $details[$sourceField];
                    if ($kind === 'updated' && is_array($value)) {
                        $before = array_key_exists('before', $value) ? $value['before'] : '';
                        $after = array_key_exists('after', $value) ? $value['after'] : '';
                    } else {
                        $before = $kind === 'removed' ? $value : '';
                        $after = $kind === 'added' ? $value : '';
                    }
                    if ($sourceField === '__wc_description') {
                        $description = (string) ($after !== '' ? $after : $before);
                        $before = $before === '' ? '' : $this->displayValue($before);
                        $after = $after === '' ? '' : $this->displayValue($after);
                    } elseif ($sourceField === '__wc_return') {
                        $before = $before === '' ? '' : $this->customDestinationReturn($before);
                        $after = $after === '' ? '' : $this->customDestinationReturn($after);
                    } else {
                        $before = $this->customDestinationProtectedValue($before);
                        $after = $this->customDestinationProtectedValue($after);
                    }
                    $fieldRows[] = array(
                        'field' => $label,
                        'label' => $label,
                        'description' => '',
                        'before' => $before,
                        'after' => $after,
                    );
                }
                if (!$fieldRows) {
                    continue;
                }
                $detailsForPage = array();
                foreach ($fieldRows as $row) {
                    $detailsForPage[$row['label']] = array(
                        'before' => $row['before'],
                        'after' => $row['after'],
                    );
                }
                $changes[] = array(
                    'kind' => $kind,
                    'symbol' => $kind === 'added' ? '+' : ($kind === 'removed' ? '−' : '~'),
                    'title' => $description !== ''
                        ? 'Custom Destination — ' . $description
                        : 'Custom Destination configuration',
                    'summary' => 'Custom Destination settings; the dialplan target and identifiers are protected. '
                        . 'No call was placed.',
                    'details' => $detailsForPage,
                    'fieldRows' => $fieldRows,
                );
            }
        }
        return $changes;
    }

    private function extractCalendarChanges(array &$database)
    {
        $table = 'kvstore_FreePBX_modules_Calendar';
        $tableChanges = isset($database[$table]) && is_array($database[$table])
            ? $database[$table]
            : array();
        unset($database[$table]);

        $labels = array(
            '__wc_name' => 'Calendar name',
            '__wc_description' => 'Calendar description',
            '__wc_type' => 'Calendar type',
            '__wc_timezone' => 'Calendar time zone',
            '__wc_other' => 'Other calendar settings',
        );
        $changes = array();
        foreach (array('added', 'removed', 'updated') as $kind) {
            $items = isset($tableChanges[$kind]) && is_array($tableChanges[$kind])
                ? $tableChanges[$kind]
                : array();
            foreach ($items as $item) {
                $details = $kind === 'updated' && isset($item['fields']) && is_array($item['fields'])
                    ? $item['fields']
                    : $item;
                $name = '';
                $rows = array();
                foreach ($labels as $sourceField => $label) {
                    if (!array_key_exists($sourceField, $details)) {
                        continue;
                    }
                    $value = $details[$sourceField];
                    if ($kind === 'updated' && is_array($value)) {
                        $before = array_key_exists('before', $value) ? $value['before'] : '';
                        $after = array_key_exists('after', $value) ? $value['after'] : '';
                    } else {
                        $before = $kind === 'removed' ? $value : '';
                        $after = $kind === 'added' ? $value : '';
                    }
                    if ($sourceField === '__wc_name' || $sourceField === '__wc_description') {
                        $name = (string) ($after !== '' ? $after : $before);
                        $before = $before === '' ? '' : $this->displayValue($before);
                        $after = $after === '' ? '' : $this->displayValue($after);
                    } elseif ($sourceField === '__wc_type') {
                        $before = $before === '' ? '' : $this->calendarType($before);
                        $after = $after === '' ? '' : $this->calendarType($after);
                    } else {
                        $before = $this->calendarProtectedValue($before);
                        $after = $this->calendarProtectedValue($after);
                    }
                    $rows[] = array(
                        'field' => $label,
                        'label' => $label,
                        'description' => '',
                        'before' => $before,
                        'after' => $after,
                    );
                }
                if (!$rows) {
                    continue;
                }
                $detailsForPage = array();
                foreach ($rows as $row) {
                    $detailsForPage[$row['label']] = array(
                        'before' => $row['before'],
                        'after' => $row['after'],
                    );
                }
                $changes[] = array(
                    'kind' => $kind,
                    'symbol' => $kind === 'added' ? '+' : ($kind === 'removed' ? '−' : '~'),
                    'title' => $name !== '' ? 'Local Calendar — ' . $name : 'Local Calendar metadata',
                    'summary' => 'Local calendar metadata changed; event contents, credentials, and URLs are '
                        . 'not observed.',
                    'details' => $detailsForPage,
                    'fieldRows' => $rows,
                );
            }
        }
        return $changes;
    }

    private function calendarProtectedValue($value)
    {
        return $value === '' || $value === null ? '' : 'protected value changed';
    }

    private function calendarType($value)
    {
        return strtolower(trim((string) $value)) === 'local'
            ? 'Local'
            : 'protected value changed';
    }

    private function customDestinationProtectedValue($value)
    {
        return $value === '' || $value === null ? '' : 'protected value changed';
    }

    private function customDestinationReturn($value)
    {
        $normalized = strtolower(trim((string) $value));
        if ($normalized === 'yes' || $normalized === 'no') {
            return ucfirst($normalized);
        }
        return 'Protected value changed';
    }

    private function soundLanguageProtectedValue($value)
    {
        return $value === null || $value === '' ? $value : 'protected value changed';
    }

    private function pinSetBoolean($value)
    {
        $normalized = strtolower((string) $value);
        if (in_array($normalized, array('1', 'yes', 'true', 'on'), true)) {
            return 'Yes';
        }
        if (in_array($normalized, array('', '0', 'no', 'false', 'off'), true)) {
            return 'No';
        }
        return 'protected value changed';
    }

    private function pinSetProtectedValue($value)
    {
        return $value === null || $value === '' ? $value : 'protected value changed';
    }

    private function extractMiscApplicationChanges(array &$database)
    {
        $applicationRows = isset($database['miscapps']) && is_array($database['miscapps'])
            ? $database['miscapps']
            : array();
        $featureRows = isset($database['featurecodes']) && is_array($database['featurecodes'])
            ? $database['featurecodes']
            : array();
        unset($database['miscapps']);

        $groups = array('added' => array(), 'removed' => array(), 'updated' => array());
        $remainingFeatureRows = array('added' => array(), 'removed' => array(), 'updated' => array());
        foreach (array('added', 'removed', 'updated') as $kind) {
            foreach (
                isset($applicationRows[$kind]) && is_array($applicationRows[$kind])
                ? $applicationRows[$kind] : array() as $item
            ) {
                $identity = $kind === 'updated' && isset($item['identity']) && is_array($item['identity'])
                    ? $item['identity']
                    : $item;
                if (isset($identity['miscapps_id'])) {
                    $id = (string) $identity['miscapps_id'];
                } elseif (isset($identity['id'])) {
                    $id = (string) $identity['id'];
                } else {
                    $id = isset($item['key']) ? (string) $item['key'] : '';
                }
                if ($id === '' || !ctype_digit($id)) {
                    continue;
                }
                if (!isset($groups[$kind][$id])) {
                    $groups[$kind][$id] = array('description' => '', 'fields' => array());
                }
                $details = $kind === 'updated' && isset($item['fields']) && is_array($item['fields'])
                    ? $item['fields']
                    : $item;
                $this->collectMiscApplicationFields($groups[$kind][$id], $kind, $details);
            }
        }

        foreach (array('added', 'removed', 'updated') as $kind) {
            foreach (
                isset($featureRows[$kind]) && is_array($featureRows[$kind])
                ? $featureRows[$kind] : array() as $item
            ) {
                $identity = $kind === 'updated' && isset($item['identity']) && is_array($item['identity'])
                    ? $item['identity']
                    : $item;
                $featureName = isset($identity['featurename']) ? (string) $identity['featurename']
                    : (isset($item['featurename']) ? (string) $item['featurename'] : '');
                if (
                    !isset($identity['modulename']) || $identity['modulename'] !== 'miscapps'
                    || !preg_match('/^miscapp_([0-9]+)$/', $featureName, $matches)
                ) {
                    $remainingFeatureRows[$kind][] = $item;
                    continue;
                }
                $id = $matches[1];
                if (!isset($groups[$kind][$id])) {
                    $groups[$kind][$id] = array('description' => '', 'fields' => array());
                }
                $details = $kind === 'updated' && isset($item['fields']) && is_array($item['fields'])
                    ? $item['fields']
                    : $item;
                $this->collectMiscApplicationFields($groups[$kind][$id], $kind, $details);
            }
        }

        if (array_filter($remainingFeatureRows)) {
            $database['featurecodes'] = $remainingFeatureRows;
        } else {
            unset($database['featurecodes']);
        }
        $changes = array();
        foreach (array('added', 'removed', 'updated') as $kind) {
            ksort($groups[$kind], SORT_NATURAL);
            foreach ($groups[$kind] as $group) {
                if (!$group['fields']) {
                    continue;
                }
                $fieldRows = array_values($group['fields']);
                $details = array();
                foreach ($fieldRows as $row) {
                    $details[$row['field']] = array('before' => $row['before'], 'after' => $row['after']);
                }
                $title = $group['description'] !== ''
                    ? 'Misc Application — ' . $group['description']
                    : 'Misc Application';
                $changes[] = array(
                    'kind' => $kind,
                    'symbol' => $kind === 'added' ? '+' : ($kind === 'removed' ? '−' : '~'),
                    'title' => $title,
                    'summary' => 'Misc Application and feature-code configuration',
                    'details' => $details,
                    'fieldRows' => $fieldRows,
                );
            }
        }
        return $changes;
    }

    private function collectMiscApplicationFields(array &$group, $kind, array $details)
    {
        foreach ($details as $field => $value) {
            if (in_array($field, array('id', 'miscapps_id', 'modulename', 'featurename', 'key'), true)) {
                continue;
            }
            if ($field === 'ext' || $field === 'defaultcode' || $field === 'customcode') {
                $fieldName = 'feature_code';
            } elseif ($field === 'dest') {
                $fieldName = 'destination';
            } elseif (in_array($field, array('description', 'enabled'), true)) {
                $fieldName = $field;
            } else {
                continue;
            }
            $raw = ($kind === 'updated' && is_array($value)
                && (array_key_exists('before', $value) || array_key_exists('after', $value)))
                ? $value : array('before' => '', 'after' => '');
            if (!is_array($value) || (!array_key_exists('before', $raw) && !array_key_exists('after', $raw))) {
                $raw = array(
                    'before' => $kind === 'removed' ? $value : '',
                    'after' => $kind === 'added' ? $value : '',
                );
            }
            $beforeRaw = isset($raw['before']) ? (string) $raw['before'] : '';
            $afterRaw = isset($raw['after']) ? (string) $raw['after'] : '';
            if ($fieldName === 'description') {
                $group['description'] = $afterRaw !== '' ? $afterRaw : $beforeRaw;
            }
            if ($fieldName === 'feature_code') {
                if ($beforeRaw !== '') {
                    $beforeRaw = $this->displayValue($beforeRaw);
                }
                if ($afterRaw !== '') {
                    $afterRaw = $this->displayValue($afterRaw);
                }
            } elseif ($fieldName === 'destination') {
                $beforeRaw = $this->miscApplicationDestinationValue($beforeRaw);
                $afterRaw = $this->miscApplicationDestinationValue($afterRaw);
            } elseif ($fieldName === 'enabled') {
                $beforeRaw = $this->miscEnabledValue($beforeRaw);
                $afterRaw = $this->miscEnabledValue($afterRaw);
            } else {
                $beforeRaw = $beforeRaw === '' ? '' : $this->displayValue($beforeRaw);
                $afterRaw = $afterRaw === '' ? '' : $this->displayValue($afterRaw);
            }
            if (isset($group['fields'][$fieldName])) {
                continue;
            }
            $labels = array(
                'description' => 'Description', 'feature_code' => 'Feature code',
                'destination' => 'Destination', 'enabled' => 'Enabled',
            );
            $group['fields'][$fieldName] = array(
                'field' => $fieldName,
                'label' => $labels[$fieldName],
                'description' => 'Misc Application setting.',
                'before' => $beforeRaw === '' ? '(empty)' : $beforeRaw,
                'after' => $afterRaw === '' ? '(empty)' : $afterRaw,
            );
        }
    }

    private function miscApplicationDestinationValue($value)
    {
        if ($value === '') {
            return '';
        }
        if (preg_match('/^ext-miscdests,[0-9]+,[0-9]+$/', $value)) {
            return 'Misc Destination';
        }
        return 'Configured destination';
    }

    private function miscEnabledValue($value)
    {
        if (in_array(strtolower((string) $value), array('1', 'yes', 'enabled', 'true'), true)) {
            return 'Yes';
        }
        if ($value === '' || in_array(strtolower((string) $value), array('0', 'no', 'disabled', 'false'), true)) {
            return 'No';
        }
        return 'protected value changed';
    }

    private function extractFollowMeChanges(array &$database, array &$astdb)
    {
        $groups = array('added' => array(), 'removed' => array(), 'updated' => array());
        $databaseRows = isset($database['findmefollow']) && is_array($database['findmefollow'])
            ? $database['findmefollow']
            : array();
        foreach (array('added', 'removed', 'updated') as $kind) {
            $items = isset($databaseRows[$kind]) && is_array($databaseRows[$kind])
                ? $databaseRows[$kind]
                : array();
            foreach ($items as $item) {
                $identity = $kind === 'updated' && isset($item['identity']) && is_array($item['identity'])
                    ? $item['identity']
                    : $item;
                $extension = isset($identity['grpnum']) ? (string) $identity['grpnum'] : '';
                if ($extension === '' && isset($item['key']) && preg_match('/^[0-9]+$/', (string) $item['key'])) {
                    $extension = (string) $item['key'];
                }
                if ($extension === '' || !ctype_digit($extension)) {
                    continue;
                }
                $details = $kind === 'updated' && isset($item['fields']) && is_array($item['fields'])
                    ? $item['fields']
                    : $item;
                if (!isset($groups[$kind][$extension])) {
                    $groups[$kind][$extension] = array('fields' => array(), 'source_fields' => array());
                }
                foreach ($details as $field => $value) {
                    if (in_array($field, array('id', 'grpnum'), true)) {
                        continue;
                    }
                    $raw = $kind === 'updated' && is_array($value)
                        && (array_key_exists('before', $value) || array_key_exists('after', $value))
                        ? $value
                        : array(
                            'before' => $kind === 'removed' ? $value : '',
                            'after' => $kind === 'added' ? $value : '',
                        );
                    $before = $this->followMeValue($field, isset($raw['before']) ? $raw['before'] : '', $extension);
                    $after = $this->followMeValue($field, isset($raw['after']) ? $raw['after'] : '', $extension);
                    if (
                        $before === '' && $after === '' && in_array($field, array(
                        'annmsg_id', 'remotealert_id', 'toolate_id', 'fixedcid', 'calendar_id',
                        'calendar_group_id', 'dring', 'grppre',
                        ), true)
                    ) {
                        continue;
                    }
                    $this->putFollowMeField($groups[$kind][$extension], (string) $field, $before, $after);
                }
            }
        }
        if (isset($database['findmefollow'])) {
            unset($database['findmefollow']);
        }

        $astdbMap = array(
            'ddial' => 'enabled', 'grplist' => 'grplist', 'grptime' => 'grptime',
            'prering' => 'pre_ring', 'strategy' => 'strategy', 'grppre' => 'grppre',
            'ringing' => 'ringing', 'postdest' => 'postdest', 'rvolume' => 'rvolume',
            'grpconf' => 'needsconf', 'changecid' => 'changecid', 'fixedcid' => 'fixedcid',
            'annmsg' => 'annmsg_id', 'remotealertmsg' => 'remotealert_id',
            'toolatemsg' => 'toolate_id',
        );
        foreach (array('added', 'removed', 'updated') as $kind) {
            if (empty($astdb[$kind]) || !is_array($astdb[$kind])) {
                continue;
            }
            $remaining = array();
            foreach ($astdb[$kind] as $item) {
                $key = isset($item['key']) ? (string) $item['key'] : '';
                if (!preg_match('#^/AMPUSER/([0-9]+)/followme(?:/([a-z_]+))?$#', $key, $matches)) {
                    $remaining[] = $item;
                    continue;
                }
                $extension = $matches[1];
                $field = isset($matches[2], $astdbMap[$matches[2]]) ? $astdbMap[$matches[2]] : 'other';
                if (!isset($groups[$kind][$extension])) {
                    $groups[$kind][$extension] = array('fields' => array(), 'source_fields' => array());
                }
                if (isset($groups[$kind][$extension]['source_fields'][$field])) {
                    continue;
                }
                $raw = $kind === 'updated' && isset($item['fields']['value'])
                    ? $item['fields']['value']
                    : array(
                        'before' => $kind === 'removed' && isset($item['value']) ? $item['value'] : '',
                        'after' => $kind === 'added' && isset($item['value']) ? $item['value'] : '',
                    );
                $before = $this->followMeValue($field, isset($raw['before']) ? $raw['before'] : '', $extension);
                $after = $this->followMeValue($field, isset($raw['after']) ? $raw['after'] : '', $extension);
                if (
                    $before === '' && $after === '' && in_array($field, array(
                    'annmsg_id', 'remotealert_id', 'toolate_id', 'fixedcid', 'calendar_id',
                    'calendar_group_id', 'dring', 'grppre',
                    ), true)
                ) {
                    continue;
                }
                $this->putFollowMeField($groups[$kind][$extension], $field, $before, $after);
            }
            $astdb[$kind] = $remaining;
        }

        $changes = array();
        foreach (array('added', 'removed', 'updated') as $kind) {
            ksort($groups[$kind], SORT_NATURAL);
            foreach ($groups[$kind] as $extension => $group) {
                $rows = array_values($group['fields']);
                if (!$rows) {
                    continue;
                }
                $details = array();
                foreach ($rows as $row) {
                    $details[$row['field']] = array('before' => $row['before'], 'after' => $row['after']);
                }
                $changes[] = array(
                    'kind' => $kind,
                    'symbol' => $kind === 'added' ? '+' : ($kind === 'removed' ? '−' : '~'),
                    'title' => 'Follow Me for Extension ' . $extension,
                    'summary' => 'Follow Me configuration evidence',
                    'details' => $details,
                    'fieldRows' => $rows,
                );
            }
        }
        return $changes;
    }

    private function putFollowMeField(array &$group, $field, $before, $after)
    {
        $label = $this->followMeFieldLabel($field);
        $row = array(
            'field' => $field,
            'label' => $label,
            'description' => 'Follow Me configuration setting.',
            'before' => $before === '' ? '(empty)' : $this->displayValue($before),
            'after' => $after === '' ? '(empty)' : $this->displayValue($after),
        );
        $group['fields'][$field] = $row;
        $group['source_fields'][$field] = true;
    }

    private function followMeFieldLabel($field)
    {
        $labels = array(
            'enabled' => 'Follow Me enabled', 'ddial' => 'Follow Me enabled',
            'grplist' => 'Follow list', 'strategy' => 'Ring strategy',
            'pre_ring' => 'Initial ring delay', 'prering' => 'Initial ring delay',
            'grptime' => 'Follow list ring time', 'needsconf' => 'Confirm calls',
            'postdest' => 'No-answer destination', 'changecid' => 'Caller ID mode',
            'grppre' => 'Caller ID prefix', 'ringing' => 'Music or ringback',
            'rvolume' => 'Ringer volume', 'annmsg_id' => 'Announcement',
            'remotealert_id' => 'Caller confirmation message', 'toolate_id' => 'Late confirmation message',
            'fixedcid' => 'Fixed Caller ID',
            'other' => 'Other Follow Me setting',
            'calendar_id' => 'Calendar', 'calendar_group_id' => 'Calendar group',
            'calendar_enable' => 'Calendar matching', 'calendar_match' => 'Calendar match rule',
            'dring' => 'Distinctive ring information',
        );
        return isset($labels[$field]) ? $labels[$field] : ucwords(str_replace('_', ' ', $field));
    }

    private function followMeValue($field, $value, $extension)
    {
        $value = (string) $value;
        if ($field === 'other') {
            return $value === '' ? '' : 'protected value changed';
        }
        if (
            in_array($field, array('annmsg_id', 'remotealert_id', 'toolate_id', 'fixedcid',
            'calendar_id', 'calendar_group_id', 'dring', 'grppre'), true)
        ) {
            return $value === '' ? '' : 'protected value changed';
        }
        if ($field === 'enabled') {
            return $value === 'EXTENSION' ? 'Yes' : ($value === 'DIRECT' ? 'No' : 'protected value changed');
        }
        if ($field === 'needsconf') {
            return in_array(strtoupper($value), array('CHECKED', 'ENABLED', 'YES', '1'), true)
                ? 'Yes' : ($value === '' || in_array(strtoupper($value), array('DISABLED', 'NO', '0'), true)
                    ? 'No' : 'protected value changed');
        }
        if ($field === 'changecid') {
            $modes = array(
                'default' => 'Default', 'did' => 'Use dialed number',
                'extern' => 'Outside calls fixed Caller ID', 'fixed' => 'Fixed Caller ID',
                'forcedid' => 'Force dialed number',
            );
            return isset($modes[strtolower($value)]) ? $modes[strtolower($value)] : 'protected value changed';
        }
        if ($field === 'strategy') {
            $strategies = array(
                'ringallv2' => 'Ring All, then Follow Me', 'ringallv2-prim' => 'Ring All, primary first',
                'ringall' => 'Ring All', 'ringall-prim' => 'Ring All, primary first',
                'hunt' => 'Hunt', 'hunt-prim' => 'Hunt, primary first',
                'memoryhunt' => 'Memory Hunt', 'memoryhunt-prim' => 'Memory Hunt, primary first',
                'firstavailable' => 'First Available', 'firstnotonphone' => 'First Not on Phone',
            );
            return isset($strategies[$value]) ? $strategies[$value] : 'protected value changed';
        }
        if ($field === 'grplist') {
            $members = preg_split('/-+/', $value, -1, PREG_SPLIT_NO_EMPTY);
            $safe = array();
            foreach ($members as $member) {
                if (preg_match('/^([0-9]+)#?$/', $member, $matches)) {
                    $safe[] = 'Extension ' . $matches[1];
                } else {
                    $safe[] = 'protected destination changed';
                }
            }
            return implode(', ', $safe);
        }
        if ($field === 'postdest') {
            if (preg_match('/^ext-local,([0-9]+),dest$/', $value, $matches)) {
                return 'Extension ' . $matches[1];
            }
            return $value === '' ? '' : 'protected destination changed';
        }
        if ($field === 'ringing') {
            return $value === '' || strtolower($value) === 'ring' ? 'Ring' : 'protected value changed';
        }
        if (in_array($field, array('grptime', 'pre_ring', 'rvolume'), true) && ctype_digit($value)) {
            return $field === 'rvolume' ? 'Level ' . $value : $value . ' seconds';
        }
        if (in_array($field, array('calendar_enable', 'calendar_match'), true)) {
            return in_array(strtolower($value), array('1', 'yes', 'true'), true) ? 'Yes' : 'No';
        }
        return $value === '' ? '' : 'protected value changed';
    }

    private function recordingAstdbField($key)
    {
        if (preg_match('#^/AMPUSER/[^/]+/recording/(in|out)/(external|internal)$#', $key, $matches)) {
            return 'recording_' . $matches[1] . '_' . $matches[2];
        }
        if (preg_match('#^/AMPUSER/[^/]+/recording/(ondemand|priority)$#', $key, $matches)) {
            return 'recording_' . $matches[1];
        }
        return '';
    }

    private function recordingPolicyValue($field, $value)
    {
        $value = (string) $value;
        $prefix = $field . '=';
        if (strpos($value, $prefix) === 0) {
            $value = substr($value, strlen($prefix));
        }
        $labels = array(
            'force' => 'Force',
            'yes' => 'Yes',
            'dontcare' => "Don't Care",
            'no' => 'No',
            'never' => 'Never',
            'disabled' => 'Disabled',
            'enabled' => 'Enabled',
            'override' => 'Override',
        );
        if (isset($labels[strtolower($value)])) {
            return $labels[strtolower($value)];
        }
        if ($field === 'recording_priority' && ctype_digit($value)) {
            return 'Priority ' . $value;
        }
        return $value;
    }

    public function voicemailFieldLabel($field)
    {
        $labels = array(
            'password' => 'Voicemail password',
            'name' => 'Display name',
            'email' => 'Destination email',
            'pager' => 'Pager destination',
        );
        if (isset($labels[$field])) {
            return $labels[$field];
        }
        if (strpos($field, 'options.') === 0) {
            $option = substr($field, strlen('options.'));
            $optionLabels = array(
                'attach' => 'Attach message',
                'delete' => 'Delete after email',
                'envelope' => 'Include envelope information',
                'saycid' => 'Announce caller ID',
                'imapuser' => 'IMAP user',
                'imappassword' => 'IMAP password',
                'imap_password' => 'IMAP password',
            );
            return isset($optionLabels[$option]) ? $optionLabels[$option] : 'Option: ' . $option;
        }
        return 'Setting: ' . $field;
    }

    public function fieldDescription($table, $field)
    {
        $descriptions = array(
            'freepbx_settings' => array(
                'name' => 'The internal FreePBX key for this setting.',
                'hidden' => 'Whether FreePBX hides this setting from ordinary menus.',
                'emptyok' => 'Whether FreePBX accepts an empty value for this setting.',
                'value' => 'The configured value for this setting.',
            ),
            'kvstore_Sipsettings' => array(
                'key' => 'The internal SIP Settings key.',
                'id' => 'The FreePBX key/value storage group.',
                'type' => 'The FreePBX key/value storage type.',
                'val' => 'The configured SIP/PJSIP value.',
            ),
            'modules' => array(
                'modulename' => 'The stable identifier FreePBX uses for this module.',
                '__wc_name' => 'The administrator-facing name from the module release metadata.',
                'name' => 'The human-readable module name.',
                'version' => 'The module version registered with FreePBX.',
                'enabled' => 'Whether FreePBX currently considers the module enabled.',
            ),
            'recordings' => array(
                'displayname' => 'The administrator-facing name of this system recording.',
                'filename' => 'The associated audio filename is protected from display.',
                'fcode' => 'Whether a feature code can replace this recording by telephone.',
                'fcode_pass' => 'The feature-code password is protected from display.',
            ),
            'pbxmfa_auth_via_all' => array(
                'defaultmfatype' => 'The user\'s selected default multi-factor authentication method.',
                'isUserHasSelectedDefaultMFA' => 'Whether the user has selected a default MFA method.',
            ),
            'pbxmfa_auth_via_app' => array(
                'isUserHasConfiguredApp' => 'Whether the user has configured an authenticator application.',
                'secretcode' => 'The authenticator secret is always redacted from evidence.',
            ),
        );

        return isset($descriptions[$table][$field]) ? $descriptions[$table][$field] : '';
    }

    private function faxSettingLabel($key)
    {
        $labels = array(
            'concurrentfax' => 'Concurrent fax channels',
            'ecm' => 'Error correction mode',
            'fax_rx_email' => 'Fax receive email',
            'force_detection' => 'Always generate detection code',
            'headerinfo' => 'Default fax header',
            'legacy_mode' => 'Legacy mode',
            'localstationid' => 'Local station identifier',
            'maxpages' => 'Maximum pages',
            'maxrate' => 'Maximum transfer rate',
            'minrate' => 'Minimum transfer rate',
            'papersize' => 'Default paper size',
            'sender_address' => 'Outgoing email address',
        );

        return isset($labels[$key]) ? $labels[$key] : ucwords(str_replace('_', ' ', $key));
    }

    private function recordId($kind, array $item)
    {
        if ($kind === 'updated') {
            return (string) (isset($item['key']) ? $item['key'] : 'record');
        }

        foreach (array('extension', 'id') as $field) {
            if (isset($item[$field]) && $item[$field] !== '') {
                return (string) $item[$field];
            }
        }

        return 'record';
    }

    private function extensionChanges(array $database)
    {
        $merged = array();
        $sources = array('users' => 'Extension', 'devices' => 'Endpoint device');

        foreach ($sources as $table => $label) {
            foreach (array('added', 'removed', 'updated') as $kind) {
                $items = isset($database[$table][$kind])
                    ? $database[$table][$kind]
                    : array();
                foreach ($items as $item) {
                    $id = $this->recordId($kind, $item);
                    if (!isset($merged[$kind][$id])) {
                        $merged[$kind][$id] = array(
                            'id' => $id,
                            'name' => '',
                            'evidence' => array(),
                        );
                    }

                    $row = $kind === 'updated'
                        ? (isset($item['identity']) ? $item['identity'] : array())
                        : $item;
                    $name = isset($row['name'])
                        ? $row['name']
                        : (isset($row['description']) ? $row['description'] : '');
                    if ($name !== '' && $merged[$kind][$id]['name'] === '') {
                        $merged[$kind][$id]['name'] = (string) $name;
                    }
                    $merged[$kind][$id]['evidence'][$label] = $kind === 'updated'
                        ? (isset($item['fields']) ? $item['fields'] : array())
                        : $item;
                }
            }
        }

        foreach ($merged as $kind => $items) {
            ksort($items, SORT_NATURAL);
            $merged[$kind] = array_values($items);
        }

        return $merged;
    }
}
