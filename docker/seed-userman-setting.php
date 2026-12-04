<?php
// Prepare, identify, or remove one disposable User Management fixture inside
// the Docker lab. Form coverage changes are submitted by userman-form-fixture.py.
if (!is_file('/.dockerenv')) {
    fwrite(STDERR, "Refusing to run outside Docker.\n");
    exit(2);
}

require '/etc/freepbx.conf';

$action = getenv('FREEPBX_USERMAN_ACTION') ?: 'create';
$username = 'whatchanged_alpha_fixture';
$fixtureDescription = 'WhatChanged disposable User Management fixture';
$userman = FreePBX::Userman();
$user = $userman->getUserByUsername($username);

if (!empty($user['id']) && ($user['description'] ?? '') !== $fixtureDescription) {
    throw new RuntimeException('Refusing to change a User Management account not owned by this fixture.');
}

if ($action === 'id') {
    if (empty($user['id'])) {
        throw new RuntimeException('Disposable User Management fixture does not exist.');
    }
    echo (int) $user['id'];
    exit(0);
}

if ($action === 'cleanup') {
    if (!empty($user['id'])) {
        $userman->deleteUserByID((int) $user['id']);
        needreload();
    }
    echo "Removed disposable User Management fixture.\n";
    exit(0);
}

if ($action === 'create') {
    if (empty($user['id'])) {
        $result = $userman->addUser(
            $username,
            bin2hex(random_bytes(24)),
            'none',
            $fixtureDescription
        );
        if (empty($result['status']) || empty($result['id'])) {
            throw new RuntimeException('Could not create disposable User Management fixture.');
        }
        needreload();
    }
    echo "Created disposable User Management fixture.\n";
    exit(0);
}

throw new RuntimeException('Unsupported User Management fixture action.');
