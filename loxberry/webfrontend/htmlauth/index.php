<?php
// CalDAV Extended - LoxBerry configuration page.
@include_once "loxberry_system.php";
@include_once "loxberry_web.php";

if (PHP_SAPI !== 'cli' && session_status() !== PHP_SESSION_ACTIVE) {
    session_start();
}
if (!isset($_SESSION['caldav_extended_csrf'])) {
    $_SESSION['caldav_extended_csrf'] = bin2hex(random_bytes(32));
}
$csrf_token = $_SESSION['caldav_extended_csrf'];

if (!headers_sent()) {
    header('Content-Type: text/html; charset=utf-8');
}

// Fatale Fehler auf der Konfigseite anzeigen statt die Seite still
// mitten im Markup abzuschneiden.
@ini_set('display_errors', '0');
@ini_set('log_errors', '1');
error_reporting(E_ERROR | E_PARSE | E_CORE_ERROR | E_COMPILE_ERROR | E_RECOVERABLE_ERROR);

$plugindir = basename(__DIR__);
$lbhome = getenv('LBHOMEDIR') ? getenv('LBHOMEDIR') : '/opt/loxberry';
$configdir = isset($lbpconfigdir) ? $lbpconfigdir : $lbhome . '/config/plugins/' . $plugindir;
$bindir = isset($lbpbindir) ? $lbpbindir : $lbhome . '/bin/plugins/' . $plugindir;
$datadir = isset($lbpdatadir) ? $lbpdatadir : $lbhome . '/data/plugins/' . $plugindir;
$configfile = $configdir . '/config.yaml';
$python = file_exists($datadir . '/venv/bin/python') ? $datadir . '/venv/bin/python' : '/usr/bin/python3';
$tool = $bindir . '/config_tool.py';
$mask = '******';
$msg = '';
$msg_ok = true;
$detected = array('rooms' => array(), 'groups' => array(), 'labels' => array());

function h($value) {
    return htmlspecialchars((string)$value, ENT_QUOTES, 'UTF-8');
}

function run_tool($args, $stdin = null, &$rc = 0) {
    global $python, $tool;
    $cmd = escapeshellarg($python) . ' ' . escapeshellarg($tool);
    foreach ($args as $arg) {
        $cmd .= ' ' . escapeshellarg($arg);
    }
    $desc = array(0 => array('pipe', 'r'), 1 => array('pipe', 'w'), 2 => array('pipe', 'w'));
    $proc = proc_open($cmd, $desc, $pipes);
    if (!is_resource($proc)) { $rc = 1; return 'tool start failed'; }
    if ($stdin !== null) { fwrite($pipes[0], $stdin); }
    fclose($pipes[0]);
    $out = stream_get_contents($pipes[1]);
    $err = stream_get_contents($pipes[2]);
    fclose($pipes[1]); fclose($pipes[2]);
    $rc = proc_close($proc);
    return $rc === 0 ? $out : ($err ? $err : $out);
}

function split_values($text) {
    if (is_array($text)) {
        $out = array();
        foreach ($text as $value) {
            $value = trim((string)$value);
            if ($value !== '') { $out[] = $value; }
        }
        return $out;
    }
    $parts = preg_split('/[\r\n,|]+/', (string)$text);
    $out = array();
    foreach ($parts as $part) {
        $part = trim($part);
        if ($part !== '') { $out[] = $part; }
    }
    return $out;
}

function yes($value) {
    return in_array(strtolower((string)$value), array('1', 'true', 'yes', 'on', 'ja'), true);
}

function bounded_int($value, $default, $minimum, $maximum) {
    $parsed = filter_var($value, FILTER_VALIDATE_INT);
    if ($parsed === false) { return $default; }
    return max($minimum, min($maximum, $parsed));
}

function comparable_key($value) {
    $text = strtolower(trim((string)$value));
    $text = str_replace('ß', 'ss', $text);
    $ascii = @iconv('UTF-8', 'ASCII//TRANSLIT//IGNORE', $text);
    if ($ascii !== false) { $text = $ascii; }
    $key = preg_replace('/[^a-z0-9]+/', '', $text);
    return preg_replace('/^all+e[nm]?/', 'alle', $key);
}

function row_matches_value($row, $value, $fields) {
    $key = comparable_key($value);
    if ($key === '' || !is_array($row)) { return false; }
    foreach ($fields as $field) {
        if (!isset($row[$field])) { continue; }
        $values = is_array($row[$field]) ? $row[$field] : split_values($row[$field]);
        if (!is_array($row[$field])) { array_unshift($values, $row[$field]); }
        foreach ($values as $candidate) {
            if (comparable_key($candidate) === $key) { return true; }
        }
    }
    return false;
}

function unique_config_key($items, $base) {
    $base = trim((string)$base);
    if ($base === '') { $base = 'Eintrag'; }
    if (!isset($items[$base])) { return $base; }
    for ($i = 2; $i < 1000; $i++) {
        $candidate = $base . '_' . $i;
        if (!isset($items[$candidate])) { return $candidate; }
    }
    return $base . '_' . time();
}

function add_room_to_config(&$cfg, $name) {
    $name = trim((string)$name);
    if ($name === '') { return false; }
    if (!isset($cfg['rooms']) || !is_array($cfg['rooms'])) { $cfg['rooms'] = array(); }
    foreach ($cfg['rooms'] as $room_id => $room) {
        $row = is_array($room) ? $room : array('name' => $room, 'aliases' => array());
        $row['id'] = $room_id;
        if (row_matches_value($row, $name, array('id', 'name', 'aliases'))) { return false; }
    }
    $id = unique_config_key($cfg['rooms'], $name);
    $cfg['rooms'][$id] = array('name' => $name, 'aliases' => array());
    return true;
}

function default_group_rooms_for_name($name, $rooms) {
    if (!is_array($rooms)) { return array(); }
    $key = comparable_key($name);
    $ids = array_keys($rooms);
    if ($key === 'alle') { return $ids; }
    if ($key !== 'alleoben' && $key !== 'alleunten') { return array(); }
    $selected = array();
    foreach ($ids as $room_id) {
        if (preg_match('/(\d+)/', (string)$room_id, $matches)) {
            $num = intval($matches[1]);
            if (($key === 'alleoben' && $num >= 7) || ($key === 'alleunten' && $num > 0 && $num <= 6)) {
                $selected[] = $room_id;
            }
        }
    }
    return $selected;
}

function add_group_to_config(&$cfg, $name) {
    $name = trim((string)$name);
    if ($name === '') { return false; }
    if (!isset($cfg['groups']) || !is_array($cfg['groups'])) { $cfg['groups'] = array(); }
    foreach ($cfg['groups'] as $group_name => $rooms) {
        if (comparable_key($group_name) === comparable_key($name)) { return false; }
    }
    $group_name = unique_config_key($cfg['groups'], $name);
    $cfg['groups'][$group_name] = default_group_rooms_for_name($name, isset($cfg['rooms']) ? $cfg['rooms'] : array());
    return true;
}

function detected_candidates($detected) {
    $items = array();
    foreach (array('rooms', 'labels', 'groups') as $kind) {
        $list = isset($detected[$kind]) && is_array($detected[$kind]) ? $detected[$kind] : array();
        foreach ($list as $item) {
            if (!is_array($item)) { continue; }
            $name = trim(isset($item['name']) ? $item['name'] : '');
            if ($name === '') { continue; }
            $key = comparable_key($name);
            if ($key === '') { continue; }
            if (!isset($items[$key])) {
                $items[$key] = array('name' => $name, 'count' => 0, 'kinds' => array());
            }
            $items[$key]['count'] += intval(isset($item['count']) ? $item['count'] : 0);
            $items[$key]['kinds'][$kind] = true;
        }
    }
    $result = array_values($items);
    usort($result, function($a, $b) {
        if ($a['count'] === $b['count']) {
            return strcasecmp($a['name'], $b['name']);
        }
        return $b['count'] - $a['count'];
    });
    return $result;
}

function parse_calendar_rows($rows) {
    global $mask;
    $calendars = array();
    if (!is_array($rows)) { return $calendars; }
    foreach ($rows as $row) {
        if (!is_array($row)) { continue; }
        $name = trim(isset($row['name']) ? $row['name'] : '');
        $url = trim(isset($row['ics_url']) ? $row['ics_url'] : '');
        $user = trim(isset($row['username']) ? $row['username'] : '');
        $password = isset($row['password']) ? trim($row['password']) : '';
        if ($name === '' && $url === '' && $user === '' && $password === '') { continue; }
        if ($name === '') { $name = 'Kalender'; }
        if (!empty($row['clear_password'])) {
            $password = '';
        } elseif ($password === '' && !empty($row['password_set'])) {
            $password = $mask;
        }
        $calendars[] = array(
            'name' => $name,
            'old_name' => isset($row['old_name']) ? trim($row['old_name']) : $name,
            'enabled' => !empty($row['enabled']),
            'ics_url' => $url,
            'username' => $user,
            'password' => $password,
            'timeout_seconds' => intval(isset($row['timeout_seconds']) && $row['timeout_seconds'] !== '' ? $row['timeout_seconds'] : 30),
        );
    }
    return $calendars;
}

function parse_room_rows($rows) {
    $rooms = array();
    if (!is_array($rows)) { return $rooms; }
    foreach ($rows as $row) {
        if (!is_array($row)) { continue; }
        if (!empty($row['delete'])) { continue; }
        $id = trim(isset($row['id']) ? $row['id'] : '');
        if ($id === '') { continue; }
        $name = trim(isset($row['name']) ? $row['name'] : '');
        $rooms[$id] = array(
            'name' => $name !== '' ? $name : $id,
            'aliases' => split_values(isset($row['aliases']) ? $row['aliases'] : ''),
        );
    }
    return $rooms;
}

function parse_group_rows($rows) {
    $groups = array();
    if (!is_array($rows)) { return $groups; }
    foreach ($rows as $row) {
        if (!is_array($row)) { continue; }
        if (!empty($row['delete'])) { continue; }
        $name = trim(isset($row['name']) ? $row['name'] : '');
        if ($name === '') { continue; }
        $groups[$name] = split_values(isset($row['rooms']) ? $row['rooms'] : '');
    }
    return $groups;
}

function posted_match_fields($post) {
    if (isset($post['match_fields_text'])) {
        $fields = array();
        foreach (split_values($post['match_fields_text']) as $field) {
            $key = comparable_key($field);
            if (in_array($key, array('titel', 'title', 'summary'), true)) { $fields[] = 'summary'; }
            if (in_array($key, array('ort', 'location'), true)) { $fields[] = 'location'; }
            if (in_array($key, array('beschreibung', 'description'), true)) { $fields[] = 'description'; }
        }
        $fields = array_values(array_unique($fields));
        return $fields ? $fields : array('summary');
    }
    if (isset($post['match_fields'])) {
        $fields = split_values($post['match_fields']);
        return $fields ? $fields : array('summary');
    }
    $fields = array();
    if (!isset($post['match_summary']) || yes($post['match_summary'])) { $fields[] = 'summary'; }
    if (!isset($post['match_location']) || yes($post['match_location'])) { $fields[] = 'location'; }
    if (isset($post['match_description']) && yes($post['match_description'])) { $fields[] = 'description'; }
    return $fields ? $fields : array('summary');
}

function posted_use_prefixes($post) {
    if (isset($post['use_prefixes_text'])) {
        return yes($post['use_prefixes_text']);
    }
    return yes(isset($post['use_prefixes']) ? $post['use_prefixes'] : '');
}

function posted_payload($post) {
    $refresh = bounded_int(isset($post['dashboard_refresh_seconds']) ? $post['dashboard_refresh_seconds'] : 60, 60, 0, 86400);
    if ($refresh > 0 && $refresh < 10) { $refresh = 10; }
    return array(
        'service' => array(
            'host' => '0.0.0.0',
            'port' => bounded_int(isset($post['port']) ? $post['port'] : 5000, 5000, 1, 65535),
            'cache_ttl_seconds' => bounded_int(isset($post['cache_ttl_seconds']) ? $post['cache_ttl_seconds'] : 60, 60, 5, 86400),
            'timezone' => trim(isset($post['timezone']) ? $post['timezone'] : 'Europe/Berlin'),
            'dashboard_fwdays' => bounded_int(isset($post['dashboard_fwdays']) ? $post['dashboard_fwdays'] : 7, 7, 0, 366),
            'dashboard_options' => split_values(isset($post['dashboard_options']) ? $post['dashboard_options'] : '7,14,30'),
            'dashboard_refresh_seconds' => $refresh,
            'loxone_default_fwdays' => bounded_int(isset($post['loxone_default_fwdays']) ? $post['loxone_default_fwdays'] : 30, 30, 0, 366),
            'gunicorn_workers' => bounded_int(isset($post['gunicorn_workers']) ? $post['gunicorn_workers'] : 1, 1, 1, 2),
            'gunicorn_timeout' => bounded_int(isset($post['gunicorn_timeout']) ? $post['gunicorn_timeout'] : 120, 120, 10, 300),
            'max_ics_bytes' => bounded_int(isset($post['max_ics_mb']) ? round(floatval($post['max_ics_mb']) * 1024 * 1024) : 5242880, 5242880, 65536, 52428800),
            'api_user' => trim(isset($post['api_user']) ? $post['api_user'] : ''),
            'api_pass' => !empty($post['clear_api_pass']) ? '' : (isset($post['api_pass']) ? trim($post['api_pass']) : ''),
            'keep_api_pass' => empty($post['clear_api_pass']) && (!isset($post['api_pass']) || trim($post['api_pass']) === ''),
            'allow_unauthenticated' => yes(isset($post['allow_unauthenticated']) ? $post['allow_unauthenticated'] : ''),
        ),
        'calendars' => parse_calendar_rows(isset($post['calendars']) ? $post['calendars'] : array()),
        'rooms' => parse_room_rows(isset($post['rooms']) ? $post['rooms'] : array()),
        'groups' => parse_group_rows(isset($post['groups']) ? $post['groups'] : array()),
        'parsing' => array(
            'use_prefixes' => posted_use_prefixes($post),
            'match_fields' => posted_match_fields($post),
        ),
    );
}

function action_arg($action, $prefix) {
    return strpos($action, $prefix) === 0 ? substr($action, strlen($prefix)) : null;
}

function row_keys($prefix, $count) {
    $keys = array();
    for ($i = 1; $i <= $count; $i++) {
        $keys[] = $prefix . $i;
    }
    return $keys;
}

function load_config_public() {
    global $configfile;
    $rc = 0;
    $raw = run_tool(array('get', $configfile), null, $rc);
    if ($rc !== 0) { return null; }
    $cfg = json_decode($raw, true);
    return is_array($cfg) ? $cfg : null;
}

function fallback_config() {
    return array(
        'service' => array('port' => 5000, 'cache_ttl_seconds' => 60, 'timezone' => 'Europe/Berlin',
            'dashboard_fwdays' => 7, 'dashboard_options' => array(7, 14, 30),
            'dashboard_refresh_seconds' => 60, 'loxone_default_fwdays' => 30,
            'gunicorn_workers' => 1, 'gunicorn_timeout' => 120,
            'max_ics_bytes' => 5242880,
            'api_user' => '', 'api_pass_set' => false, 'allow_unauthenticated' => false),
        'calendars' => array(array('name' => 'Default', 'enabled' => true, 'ics_url' => '',
            'username' => '', 'password_set' => false, 'timeout_seconds' => 30)),
        'rooms' => array(),
        'groups' => array(),
        'parsing' => array('use_prefixes' => false, 'match_fields' => array('summary', 'location')),
    );
}

function calendar_rows($cfg) {
    $raw = isset($cfg['calendars']) && is_array($cfg['calendars']) ? $cfg['calendars'] : array();
    $rows = array();
    foreach ($raw as $key => $row) {
        if (!is_array($row)) { continue; }
        if (!isset($row['name']) && !is_int($key)) { $row['name'] = $key; }
        $rows[] = array(
            'name' => isset($row['name']) && trim((string)$row['name']) !== '' ? $row['name'] : 'Default',
            'enabled' => !isset($row['enabled']) || yes($row['enabled']),
            'ics_url' => isset($row['ics_url']) ? $row['ics_url'] : '',
            'username' => isset($row['username']) ? $row['username'] : '',
            'password_set' => !empty($row['password_set']) || !empty($row['password']),
            'timeout_seconds' => isset($row['timeout_seconds']) ? $row['timeout_seconds'] : 30,
        );
    }
    if (!$rows && isset($cfg['calendar']) && is_array($cfg['calendar'])) {
        $legacy = $cfg['calendar'];
        $rows[] = array(
            'name' => isset($legacy['name']) && trim((string)$legacy['name']) !== '' ? $legacy['name'] : 'Default',
            'enabled' => true,
            'ics_url' => isset($legacy['ics_url']) ? $legacy['ics_url'] : '',
            'username' => isset($legacy['username']) ? $legacy['username'] : '',
            'password_set' => !empty($legacy['password_set']) || !empty($legacy['password']),
            'timeout_seconds' => isset($legacy['timeout_seconds']) ? $legacy['timeout_seconds'] : 30,
        );
    }
    if (!$rows) {
        $rows[] = array('name' => 'Default', 'enabled' => true, 'ics_url' => '',
            'username' => '', 'password_set' => false, 'timeout_seconds' => 30);
    }
    return $rows;
}

function default_calendar_row() {
    return array('name' => 'Default', 'enabled' => true, 'ics_url' => '',
        'username' => '', 'password_set' => false, 'timeout_seconds' => 30);
}

function prepared_calendar_rows($cfg) {
    $rows = array();
    if (isset($cfg['calendars']) && is_array($cfg['calendars'])) {
        foreach ($cfg['calendars'] as $key => $row) {
            if (!is_array($row)) { continue; }
            if (!isset($row['name']) && !is_int($key)) { $row['name'] = $key; }
            $rows[] = array(
                'name' => isset($row['name']) && trim((string)$row['name']) !== '' ? $row['name'] : 'Default',
                'enabled' => !isset($row['enabled']) || yes($row['enabled']),
                'ics_url' => isset($row['ics_url']) ? $row['ics_url'] : '',
                'username' => isset($row['username']) ? $row['username'] : '',
                'password_set' => !empty($row['password_set']) || !empty($row['password']),
                'timeout_seconds' => isset($row['timeout_seconds']) ? $row['timeout_seconds'] : 30,
            );
        }
    }
    if (!$rows && isset($cfg['calendar']) && is_array($cfg['calendar'])) {
        $legacy = $cfg['calendar'];
        $rows[] = array(
            'name' => isset($legacy['name']) && trim((string)$legacy['name']) !== '' ? $legacy['name'] : 'Default',
            'enabled' => true,
            'ics_url' => isset($legacy['ics_url']) ? $legacy['ics_url'] : '',
            'username' => isset($legacy['username']) ? $legacy['username'] : '',
            'password_set' => !empty($legacy['password_set']) || !empty($legacy['password']),
            'timeout_seconds' => isset($legacy['timeout_seconds']) ? $legacy['timeout_seconds'] : 30,
        );
    }
    if (!$rows) { $rows[] = default_calendar_row(); }
    return $rows;
}

function room_rows($cfg) {
    $rows = array();
    if (isset($cfg['rooms']) && is_array($cfg['rooms'])) {
        foreach ($cfg['rooms'] as $id => $room) {
            if (trim((string)$id) === '') { continue; }
            $rows[] = array(
                'id' => $id,
                'name' => is_array($room) && isset($room['name']) ? $room['name'] : $room,
                'aliases' => is_array($room) && isset($room['aliases']) && is_array($room['aliases'])
                    ? implode(', ', $room['aliases']) : '',
            );
        }
    }
    return $rows;
}

function prepared_room_rows($cfg) {
    return room_rows($cfg);
}

function group_rows($cfg) {
    $rows = array();
    if (isset($cfg['groups']) && is_array($cfg['groups'])) {
        foreach ($cfg['groups'] as $name => $rooms) {
            $rows[] = array('name' => $name, 'rooms' => implode(', ', is_array($rooms) ? $rooms : array()));
        }
    }
    return $rows;
}

function editable_group_rows($cfg) {
    $rows = group_rows($cfg);
    if (!$rows) {
        $rows[] = array('name' => '', 'rooms' => '');
    }
    return $rows;
}

function checked($flag) {
    return $flag ? ' checked' : '';
}

function selected($flag) {
    return $flag ? ' selected' : '';
}

function match_checked($cfg, $field) {
    $fields = isset($cfg['parsing']['match_fields']) ? $cfg['parsing']['match_fields'] : array();
    // Alte Configs können match_fields als String enthalten; in_array() auf
    // einem String ist unter PHP 8 ein fataler TypeError.
    if (!is_array($fields)) { $fields = split_values($fields); }
    return in_array($field, $fields, true);
}

function match_fields_text($cfg) {
    $labels = array();
    if (match_checked($cfg, 'summary')) { $labels[] = 'Titel'; }
    if (match_checked($cfg, 'location')) { $labels[] = 'Ort'; }
    if (match_checked($cfg, 'description')) { $labels[] = 'Beschreibung'; }
    return implode(', ', $labels ? $labels : array('Titel'));
}

function use_prefixes_text($cfg) {
    return !empty($cfg['parsing']['use_prefixes']) ? 'ja' : 'nein';
}

$action = isset($_POST['action']) ? $_POST['action'] : '';
$method = isset($_SERVER['REQUEST_METHOD']) ? $_SERVER['REQUEST_METHOD'] : 'GET';
$csrf_valid = true;
if ($method === 'POST' && PHP_SAPI !== 'cli') {
    $posted_csrf = isset($_POST['csrf_token']) ? (string)$_POST['csrf_token'] : '';
    $csrf_valid = hash_equals($csrf_token, $posted_csrf);
    if (!$csrf_valid) {
        http_response_code(403);
        exit('Ungültige Anfrage. Bitte die Pluginseite neu laden.');
    }
}
$render_cfg = null;
$manual_room_count = max(3, intval(isset($_POST['room_blank_count']) ? $_POST['room_blank_count'] : 3));
$manual_group_count = max(3, intval(isset($_POST['group_blank_count']) ? $_POST['group_blank_count'] : 3));

if ($method === 'POST' && isset($_POST['detected_json'])) {
    $posted_detected = json_decode((string)$_POST['detected_json'], true);
    if (is_array($posted_detected)) {
        foreach (array('rooms', 'groups', 'labels') as $kind) {
            if (isset($posted_detected[$kind]) && is_array($posted_detected[$kind])) {
                $detected[$kind] = $posted_detected[$kind];
            }
        }
    }
}

$delete_room_key = action_arg($action, 'delete_room:');
if ($method === 'POST' && $delete_room_key !== null) {
    if (isset($_POST['rooms']) && is_array($_POST['rooms']) && array_key_exists($delete_room_key, $_POST['rooms'])) {
        unset($_POST['rooms'][$delete_room_key]);
    }
    $render_cfg = posted_payload($_POST);
    $msg = 'Raum aus der Ansicht entfernt. Zum dauerhaft übernehmen bitte speichern.';
    $msg_ok = true;
}

$delete_group_key = action_arg($action, 'delete_group:');
if ($method === 'POST' && $delete_group_key !== null) {
    if (isset($_POST['groups']) && is_array($_POST['groups']) && array_key_exists($delete_group_key, $_POST['groups'])) {
        unset($_POST['groups'][$delete_group_key]);
    }
    $render_cfg = posted_payload($_POST);
    $msg = 'Gruppe aus der Ansicht entfernt. Zum dauerhaft übernehmen bitte speichern.';
    $msg_ok = true;
}

$take_room_name = action_arg($action, 'take_room:');
if ($method === 'POST' && $take_room_name !== null) {
    $render_cfg = posted_payload($_POST);
    if (add_room_to_config($render_cfg, $take_room_name)) {
        $msg = 'Raum "' . $take_room_name . '" wurde in die Liste übernommen. Zum dauerhaft übernehmen bitte speichern.';
    } else {
        $msg = 'Raum "' . $take_room_name . '" ist bereits in der Liste.';
    }
    $msg_ok = true;
}

$take_group_name = action_arg($action, 'take_group:');
if ($method === 'POST' && $take_group_name !== null) {
    $render_cfg = posted_payload($_POST);
    if (add_group_to_config($render_cfg, $take_group_name)) {
        $msg = 'Gruppe "' . $take_group_name . '" wurde in die Liste übernommen. Zum dauerhaft übernehmen bitte speichern.';
    } else {
        $msg = 'Gruppe "' . $take_group_name . '" ist bereits in der Liste.';
    }
    $msg_ok = true;
}

if ($method === 'POST' && $action === 'add_room') {
    $manual_room_count++;
    $render_cfg = posted_payload($_POST);
    $msg = 'Weitere Raumzeile hinzugefügt. Zum dauerhaft übernehmen bitte speichern.';
    $msg_ok = true;
}

if ($method === 'POST' && $action === 'add_group') {
    $manual_group_count++;
    $render_cfg = posted_payload($_POST);
    $msg = 'Weitere Gruppenzeile hinzugefügt. Zum dauerhaft übernehmen bitte speichern.';
    $msg_ok = true;
}

if ($method === 'POST' && $action === 'save') {
    $payload = posted_payload($_POST);

    if (!is_dir($configdir)) { @mkdir($configdir, 0750, true); }
    $rc = 0;
    $out = run_tool(array('save', $configfile), json_encode($payload), $rc);
    if ($rc !== 0) {
        $msg = 'Konfiguration konnte nicht gespeichert werden: ' . $out;
        $msg_ok = false;
    } else {
        exec('bash ' . escapeshellarg($bindir . '/restart.sh') . ' 2>&1', $restart_out, $restart_rc);
        $msg = $restart_rc === 0
            ? 'Gespeichert und Dienst neu gestartet.'
            : 'Gespeichert, aber Neustart fehlgeschlagen: ' . implode(' | ', $restart_out);
        $msg_ok = ($restart_rc === 0);
    }
}

if ($method === 'POST' && $action === 'restart') {
    exec('bash ' . escapeshellarg($bindir . '/restart.sh') . ' 2>&1', $out, $rc);
    $msg = $rc === 0 ? 'Dienst neu gestartet.' : 'Neustart fehlgeschlagen: ' . implode(' | ', $out);
    $msg_ok = ($rc === 0);
}

if ($method === 'POST' && $action === 'test') {
    $rc = 0;
    $raw = run_tool(array('test', $configfile), null, $rc);
    $result = json_decode($raw, true);
    if ($rc === 0 && is_array($result) && !empty($result['ok'])) {
        if (isset($result['detected']) && is_array($result['detected'])) {
            $detected = array_merge($detected, $result['detected']);
        }
        $names = array();
        foreach ($result['calendars'] as $cal) {
            $names[] = $cal['name'] . ' (' . intval($cal['events']) . ')';
        }
        $msg = 'ICS-Test erfolgreich: ' . intval($result['events']) . ' Termin(e) aus '
             . count($result['calendars']) . ' Kalender(n): ' . implode(', ', $names) . '.';
        $msg_ok = true;
    } else {
        $msg = 'ICS-Test fehlgeschlagen: '
             . (is_array($result) && isset($result['error']) ? $result['error'] : $raw);
        $msg_ok = false;
    }
}

$cfg = load_config_public();
if (!is_array($cfg)) { $cfg = fallback_config(); }
if (is_array($render_cfg)) { $cfg = $render_cfg; }

$fallback = fallback_config();
$service = isset($cfg['service']) ? $cfg['service'] : $fallback['service'];
// Vorberechnen statt im Markup aufrufen: ein Fehler hier hat frueher die
// Seite mitten im Matching-Abschnitt abgebrochen (halbes <input>-Tag).
$match_fields_value = 'Titel, Ort';
$use_prefixes_value = 'nein';
try {
    $match_fields_value = match_fields_text($cfg);
    $use_prefixes_value = use_prefixes_text($cfg);
} catch (Throwable $e) {
    $msg = trim($msg . ' | Matching-Anzeige fehlgeschlagen: ' . $e->getMessage()
        . ' in ' . basename($e->getFile()) . ':' . $e->getLine(), ' |');
    $msg_ok = false;
}
$calendar_cards = prepared_calendar_rows($cfg);
if (!is_array($calendar_cards) || count($calendar_cards) < 1) {
    $calendar_cards = array(default_calendar_row());
}
$room_cards = prepared_room_rows($cfg);
$group_cards = group_rows($cfg);
$manual_room_rows = row_keys('new_room_', $manual_room_count);
$manual_group_rows = row_keys('new_group_', $manual_group_count);
$port = isset($service['port']) ? intval($service['port']) : 5000;
$health_raw = @file_get_contents('http://127.0.0.1:' . $port . '/health');
$health = $health_raw ? json_decode($health_raw, true) : null;
$expected_service = is_array($health) && isset($health['service']) && $health['service'] === 'caldav_extended_service';
$foreign_service = is_array($health) && isset($health['status']) && $health['status'] === 'ok' && !$expected_service;
$running = is_array($health) && isset($health['status']) && $health['status'] === 'ok' && $expected_service;
$host = isset($_SERVER['HTTP_HOST']) ? preg_replace('/:\d+$/', '', $_SERVER['HTTP_HOST']) : 'LOXBERRY';
$room_ids = array_keys(isset($cfg['rooms']) && is_array($cfg['rooms']) ? $cfg['rooms'] : array());
$events = rawurlencode(implode('|', $room_ids));
$auth = '';
if (isset($service['api_user']) && $service['api_user'] !== '') {
    $auth = rawurlencode($service['api_user']) . ':' . (!empty($service['api_pass_set']) ? 'API_PASS' : '') . '@';
}
$endpoint = 'http://' . $auth . $host . ':' . $port . '/caldav4lox_clone?fwdays='
          . intval(isset($service['loxone_default_fwdays']) ? $service['loxone_default_fwdays'] : 30)
          . '&events=' . $events;
$dashboard_url = 'http://' . $auth . $host . ':' . $port . '/';

if (class_exists('LBWeb')) {
    LBWeb::lbheader('CalDAV Extended', 'https://github.com/loxcode', '', true);
}
?>
<style>
.ces-wrap{max-width:1180px;margin:0 auto;padding:16px;color:#1f2933;}
.ces-header{display:flex;justify-content:space-between;gap:18px;align-items:flex-start;border-bottom:1px solid #d8dde3;padding-bottom:14px;margin-bottom:14px;}
.ces-title h2{margin:0 0 4px;font-size:28px;line-height:1.15;}
.ces-title p{margin:0;color:#4b5563;}
.ces-pill{display:inline-block;border-radius:999px;padding:7px 12px;font-weight:bold;white-space:nowrap;background:#eef3ee;color:#2e7d32;border:1px solid #c9dfc9;}
.ces-pill.bad{background:#fff0f0;color:#c62828;border-color:#f0c2c2;}
.ces-notice{border-radius:4px;padding:10px 12px;margin:0 0 14px;background:#f7f7f7;border:1px solid #2e7d32;color:#2e7d32;}
.ces-notice.bad{border-color:#c62828;color:#c62828;background:#fff7f7;}
.ces-grid{display:grid;grid-template-columns:minmax(0,2fr) minmax(310px,1fr);gap:16px;align-items:start;}
.ces-section{border:1px solid #d5dce3;background:#fff;margin-bottom:14px;border-radius:4px;overflow:hidden;}
.ces-section h3{margin:0;padding:10px 12px;background:#f4f6f8;border-bottom:1px solid #d5dce3;font-size:17px;}
.ces-body{padding:12px;}
.ces-help{color:#667085;font-size:12px;margin:4px 0 10px;}
.ces-calendar-card{border:1px solid #d8dde3;background:#fbfcfd;border-radius:4px;margin:0 0 10px;padding:12px;}
.ces-card-head{display:flex;justify-content:space-between;gap:12px;align-items:center;margin-bottom:12px;padding-bottom:10px;border-bottom:1px solid #edf0f2;}
.ces-card-title{font-weight:bold;font-size:15px;}
.ces-card-controls{display:flex!important;align-items:center!important;gap:8px!important;flex-wrap:wrap!important;}
.ces-active-toggle{position:relative!important;display:inline-flex!important;align-items:center!important;gap:6px!important;height:32px!important;min-width:72px!important;box-sizing:border-box!important;padding:5px 10px!important;border:1px solid #cfd6dd!important;border-radius:4px!important;background:#fff!important;color:#111!important;font-weight:bold!important;line-height:1.1!important;white-space:nowrap!important;}
.ces-active-input{position:absolute!important;opacity:0!important;width:1px!important;height:1px!important;min-width:1px!important;min-height:1px!important;margin:0!important;padding:0!important;overflow:hidden!important;}
.ces-checkmark{position:relative!important;display:inline-block!important;width:16px!important;height:16px!important;min-width:16px!important;box-sizing:border-box!important;border:1px solid #9aa6b2!important;border-radius:3px!important;background:#fff!important;flex:0 0 16px!important;}
.ces-active-input:checked + .ces-checkmark{background:#65b51d!important;border-color:#559a18!important;}
.ces-active-input:checked + .ces-checkmark:after{content:""!important;position:absolute!important;left:4px!important;top:1px!important;width:5px!important;height:9px!important;border:solid #fff!important;border-width:0 2px 2px 0!important;transform:rotate(45deg)!important;}
.ces-active-input:focus + .ces-checkmark{outline:2px solid #9fc08f!important;outline-offset:2px!important;}
.ces-calendar-grid{display:grid;grid-template-columns:minmax(190px,320px) 104px minmax(220px,1fr) minmax(220px,1fr);grid-template-areas:"name timeout . ." "url url url url" "user user pass pass";gap:12px 12px;align-items:start;}
.ces-calendar-grid .calendar-name{grid-area:name;max-width:320px;}
.ces-calendar-grid .timeout{grid-area:timeout;max-width:104px;}
.ces-calendar-grid .calendar-url{grid-area:url;}
.ces-calendar-grid .calendar-user{grid-area:user;}
.ces-calendar-grid .calendar-pass{grid-area:pass;}
.ces-timeout-control{display:flex;align-items:center;gap:7px;white-space:nowrap;}
.ces-field label{display:block!important;font-weight:bold!important;color:#39424e!important;margin:0 0 4px!important;font-size:12px!important;line-height:1.2!important;letter-spacing:0!important;text-transform:none!important;}
.ces-field input[type=text],.ces-field input[type=password],.ces-field input[type=url],.ces-field input[type=number]{width:100%!important;box-sizing:border-box!important;font-size:14px!important;line-height:1.25!important;height:34px!important;min-height:34px!important;padding:6px 8px!important;letter-spacing:0!important;text-transform:none!important;border:1px solid #9aa6b2!important;border-radius:3px!important;background:#fff!important;color:#111!important;}
.ces-field.timeout input{width:64px!important;max-width:64px!important;flex:0 0 64px!important;}
.ces-table{width:100%;border-collapse:collapse;}
.ces-table th{font-size:12px;text-align:left;color:#4b5563;background:#f9fafb;border-bottom:1px solid #d8dde3;padding:7px 6px;}
.ces-table td{border-bottom:1px solid #edf0f2;padding:6px;vertical-align:top;}
.ces-table tr:last-child td{border-bottom:0;}
.ces-row-highlight td{background:#f2faea!important;box-shadow:inset 0 0 0 1px #9fc08f;}
.ces-table input[type=text],.ces-table input[type=password],.ces-table input[type=url],.ces-table input[type=number]{width:100%!important;box-sizing:border-box!important;font-size:14px!important;line-height:1.25!important;height:30px!important;min-height:30px!important;padding:4px 7px!important;letter-spacing:0!important;text-transform:none!important;border:1px solid #9aa6b2!important;border-radius:3px!important;background:#fff!important;color:#111!important;}
.ces-table input[type=checkbox],.ces-field input[type=checkbox],.ces-checkline input[type=checkbox],.ces-delete input[type=checkbox]{width:auto!important;height:auto!important;min-height:0!important;padding:0!important;margin:0 5px 0 0!important;vertical-align:middle!important;}
.ces-formgrid{display:grid;grid-template-columns:170px minmax(0,1fr);gap:8px 10px;align-items:center;}
.ces-formgrid label{font-weight:bold;color:#39424e;}
.ces-formgrid input[type=text],.ces-formgrid input[type=password],.ces-formgrid input[type=number],.ces-formgrid input[type=url]{width:100%!important;box-sizing:border-box!important;font-size:14px!important;line-height:1.25!important;height:30px!important;min-height:30px!important;padding:4px 7px!important;letter-spacing:0!important;text-transform:none!important;border:1px solid #9aa6b2!important;border-radius:3px!important;background:#fff!important;color:#111!important;}
.ces-formgrid select{display:block!important;visibility:visible!important;opacity:1!important;position:static!important;width:100%!important;box-sizing:border-box!important;height:32px!important;min-height:32px!important;padding:4px 7px!important;border:1px solid #9aa6b2!important;border-radius:3px!important;background:#fff!important;color:#111!important;font-size:14px!important;}
.ces-actions{display:flex!important;gap:8px;flex-wrap:wrap;margin:14px 0 0;}
.ces-actions.top{margin:0;}
.ces-btn{width:auto!important;max-width:none!important;display:inline-block!important;padding:8px 14px!important;font-size:14px!important;line-height:1.2!important;cursor:pointer;border:1px solid #9aa6b2!important;background:#fff!important;border-radius:4px!important;color:#111!important;text-align:center!important;text-decoration:none!important;}
.ces-btn.primary{background:#65b51d!important;color:#fff!important;border-color:#559a18!important;font-weight:bold!important;}
.ces-btn.warn{color:#8a4b00;}
.ces-mini{width:70px!important;}
.ces-remove{width:32px!important;height:32px!important;min-width:32px!important;min-height:32px!important;padding:0!important;border:1px solid #d5dce3!important;background:#f2f4f6!important;border-radius:4px!important;color:#111!important;font-size:18px!important;font-weight:bold!important;cursor:pointer!important;line-height:28px!important;text-align:center!important;box-shadow:none!important;}
.ces-remove:hover{background:#e8ebef!important;color:#a00000!important;}
.ces-delete{display:inline-flex!important;align-items:center!important;gap:4px!important;color:#a00000!important;font-size:12px!important;font-weight:bold!important;white-space:nowrap!important;}
.ces-delete-btn{width:auto!important;max-width:none!important;display:inline-block!important;padding:6px 10px!important;font-size:12px!important;line-height:1.1!important;cursor:pointer!important;border:1px solid #d5a4a4!important;background:#fff7f7!important;border-radius:4px!important;color:#a00000!important;text-align:center!important;font-weight:bold!important;box-shadow:none!important;}
.ces-delete-btn:hover{background:#ffecec!important;border-color:#c77!important;}
.ces-inline-check{display:flex!important;align-items:center!important;gap:6px!important;margin:6px 0 0!important;color:#667085!important;font-size:12px!important;line-height:1.2!important;font-weight:normal!important;}
.ces-new-row td{background:#fcfcfd;}
.ces-url{font-family:monospace;width:100%;box-sizing:border-box;background:#f7f7f7;border:1px solid #cfd6dd;border-radius:4px;padding:8px;word-break:break-all;}
.ces-checkline{display:flex;gap:14px;flex-wrap:wrap;align-items:center;}
.ces-muted{color:#667085;}
.ces-side-note{font-size:12px;color:#667085;margin:6px 0 0;}
.ces-empty{border:1px dashed #c8d0d8;background:#fbfcfd;color:#667085;padding:10px 12px;margin:10px 0;border-radius:4px;}
.ces-detected{border:1px solid #cfe1c8;background:#f7fbf5;padding:10px 12px;margin:10px 0 12px;border-radius:4px;}
.ces-detected-title{font-weight:bold;margin:0 0 8px;color:#2e7d32;}
.ces-candidate-list{display:grid;gap:8px;margin-top:8px;}
.ces-candidate-row{display:grid;grid-template-columns:minmax(120px,1fr) auto;gap:10px;align-items:center;border:1px solid #dce8d8;background:#fff;border-radius:4px;padding:7px 9px;}
.ces-candidate-name{font-weight:bold;color:#1f2933;line-height:1.25;}
.ces-candidate-name small{color:#667085;margin-left:4px;}
.ces-chiprow{display:flex;gap:6px;flex-wrap:wrap;margin:6px 0;}
.ces-chip{appearance:none!important;width:auto!important;max-width:none!important;min-width:0!important;min-height:0!important;display:inline-flex!important;align-items:center!important;gap:6px!important;border:1px solid #9fc08f!important;background:#fff!important;color:#1f2933!important;border-radius:999px!important;padding:5px 9px!important;font-size:13px!important;line-height:1.2!important;font-weight:bold!important;text-decoration:none!important;cursor:pointer!important;box-shadow:none!important;}
.ces-chip.secondary{border-color:#9aa6b2!important;background:#f9fafb!important;}
.ces-chip:hover{background:#f1faed!important;border-color:#65b51d!important;}
.ces-chip small{color:#667085;}
@media (max-width:900px){.ces-grid{grid-template-columns:1fr}.ces-header{display:block}.ces-actions.top{margin-top:12px}.ces-formgrid{grid-template-columns:1fr}.ces-calendar-grid{grid-template-columns:1fr;grid-template-areas:"name" "timeout" "url" "user" "pass"}.ces-calendar-grid .calendar-name,.ces-calendar-grid .timeout{max-width:none}.ces-table{font-size:13px}}
</style>

<div class="ces-wrap">
  <div class="ces-header">
    <div class="ces-title">
      <h2>CalDAV Extended <small class="ces-muted" style="font-weight:normal;">by LOXCODE</small></h2>
      <p>Nextcloud/ICS-Kalender als CalDAV4Lox-kompatibler HTTP-Service für Loxone.</p>
    </div>
    <div>
      <span class="ces-pill<?php echo $running ? '' : ' bad'; ?>">
        <?php
          echo $running
            ? '&#9679; Dienst läuft'
            : ($foreign_service ? '&#9679; anderer Dienst auf Port' : '&#9679; Dienst nicht erreichbar');
        ?>
      </span>
      <?php if (is_array($health)) { ?>
        <div class="ces-side-note">
          <?php echo intval(isset($health['calendars']) ? $health['calendars'] : 0); ?> Kalender,
          <?php echo intval(isset($health['rooms']) ? $health['rooms'] : 0); ?> Räume,
          Cache <?php echo intval(isset($health['cache_ttl_seconds']) ? $health['cache_ttl_seconds'] : 0); ?>s
        </div>
        <?php if ($foreign_service) { ?>
          <div class="ces-side-note">Port <?php echo intval($port); ?> ist belegt, aber nicht durch CalDAV Extended.</div>
        <?php } ?>
      <?php } ?>
    </div>
  </div>

  <?php if ($msg !== '') { ?>
    <div class="ces-notice<?php echo $msg_ok ? '' : ' bad'; ?>"><?php echo h($msg); ?></div>
  <?php } ?>
  <?php if ((empty($service['api_user']) || empty($service['api_pass_set']))
          && empty($service['allow_unauthenticated'])) { ?>
    <div class="ces-notice bad">Dashboard und API sind gesperrt, bis unter Sicherheit API-Zugangsdaten gesetzt oder der ungeschützte LAN-Zugriff ausdrücklich erlaubt wurde.</div>
  <?php } ?>

  <form method="post" action="index.php" novalidate>
    <input type="hidden" name="csrf_token" value="<?php echo h($csrf_token); ?>">
    <input type="hidden" name="room_blank_count" value="<?php echo intval($manual_room_count); ?>">
    <input type="hidden" name="group_blank_count" value="<?php echo intval($manual_group_count); ?>">
    <input type="hidden" name="detected_json" value="<?php echo h(json_encode($detected, JSON_UNESCAPED_UNICODE)); ?>">

    <div class="ces-actions top">
      <button class="ces-btn primary" type="submit" name="action" value="save">Speichern &amp; neu starten</button>
      <button class="ces-btn" type="submit" name="action" value="test">ICS testen</button>
      <button class="ces-btn" type="submit" name="action" value="restart">Nur neu starten</button>
      <button class="ces-btn" type="button" onclick="window.location.href='help.php'">Hilfe &amp; Anleitung</button>
    </div>

    <div class="ces-section">
      <h3>Kalender konfigurieren</h3>
      <div class="ces-body">
        <p class="ces-help">Trage hier die ICS-URL deines Nextcloud-/Kalender-Feeds ein. Benutzer und Passwort sind nur nötig, wenn die URL nicht bereits einen geheimen Token enthält.</p>
        <div id="calendar-list">
          <?php $i = 0; foreach ($calendar_cards as $cal) {
              $password_set = !empty($cal['password_set']);
          ?>
          <div class="ces-calendar-card">
            <div class="ces-card-head">
              <div class="ces-card-title">Kalender <?php echo $i + 1; ?></div>
              <div class="ces-card-controls">
                <label class="ces-active-toggle">
                  <input type="hidden" name="calendars[<?php echo $i; ?>][enabled]" value="0">
                  <input class="ces-active-input" type="checkbox" name="calendars[<?php echo $i; ?>][enabled]" value="1"<?php echo checked(!isset($cal['enabled']) || $cal['enabled']); ?>>
                  <span class="ces-checkmark" aria-hidden="true"></span>
                  <span>aktiv</span>
                </label>
                <button type="button" class="ces-remove" onclick="removeCalendar(this)" title="Kalender entfernen">&times;</button>
              </div>
            </div>
            <input type="hidden" name="calendars[<?php echo $i; ?>][old_name]" value="<?php echo h(isset($cal['name']) ? $cal['name'] : 'Default'); ?>">
            <input type="hidden" name="calendars[<?php echo $i; ?>][password_set]" value="<?php echo $password_set ? '1' : '0'; ?>">
            <div class="ces-calendar-grid">
              <div class="ces-field calendar-name">
                <label>Kalendername</label>
                <input type="text" name="calendars[<?php echo $i; ?>][name]" value="<?php echo h(isset($cal['name']) ? $cal['name'] : 'Default'); ?>" placeholder="Familienkalender">
              </div>
              <div class="ces-field timeout">
                <label>Timeout</label>
                <div class="ces-timeout-control"><input class="ces-mini" type="number" min="1" max="120" name="calendars[<?php echo $i; ?>][timeout_seconds]" value="<?php echo h(isset($cal['timeout_seconds']) ? $cal['timeout_seconds'] : 30); ?>"><span>Sek.</span></div>
              </div>
              <div class="ces-field wide calendar-url">
                <label>ICS-Adresse</label>
                <input type="url" name="calendars[<?php echo $i; ?>][ics_url]" value="<?php echo h(isset($cal['ics_url']) ? $cal['ics_url'] : ''); ?>" placeholder="https://cloud.example.tld/remote.php/dav/public-calendars/...?...">
              </div>
              <div class="ces-field calendar-user">
                <label>Benutzername</label>
                <input type="text" name="calendars[<?php echo $i; ?>][username]" value="<?php echo h(isset($cal['username']) ? $cal['username'] : ''); ?>" autocomplete="username" placeholder="optional">
              </div>
              <div class="ces-field calendar-pass">
                <label>Passwort / App-Passwort</label>
                <input type="password" name="calendars[<?php echo $i; ?>][password]" autocomplete="new-password" placeholder="<?php echo $password_set ? 'gespeichert - leer lassen' : 'optional'; ?>">
                <?php if ($password_set) { ?>
                  <label class="ces-inline-check"><input type="checkbox" name="calendars[<?php echo $i; ?>][clear_password]" value="1"> gespeichertes Passwort löschen</label>
                <?php } ?>
              </div>
            </div>
          </div>
          <?php $i++; } ?>
        </div>
        <a class="ces-btn" href="#" onclick="addCalendarRow();return false;">Kalender hinzufügen</a>
      </div>
    </div>

    <div class="ces-grid">
      <div>

        <div class="ces-section">
          <h3>Räume und Aliase</h3>
          <div class="ces-body">
            <p class="ces-help">Räume werden nicht vorbefüllt. Starte zuerst den ICS-Test; erkannte Titel wie <code>Bad OG</code> kannst du danach übernehmen oder manuell ergänzen.</p>
            <?php
              $detected_rooms = isset($detected['rooms']) && is_array($detected['rooms']) ? $detected['rooms'] : array();
              $detected_labels = isset($detected['labels']) && is_array($detected['labels']) ? $detected['labels'] : array();
              $detected_groups = isset($detected['groups']) && is_array($detected['groups']) ? $detected['groups'] : array();
              $detected_candidates = detected_candidates($detected);
            ?>
            <?php if ($detected_candidates) { ?>
              <div class="ces-detected">
                <p class="ces-detected-title">Aus Kalender erkannt</p>
                <div class="ces-help">Wähle pro Treffer, ob er als einzelner Raum oder als Gruppe übernommen werden soll.</div>
                <div class="ces-candidate-list">
                  <?php foreach ($detected_candidates as $item) {
                    $name = isset($item['name']) ? $item['name'] : '';
                    if ($name === '') { continue; }
                  ?>
                    <div class="ces-candidate-row">
                      <div class="ces-candidate-name"><?php echo h($name); ?> <small><?php echo intval(isset($item['count']) ? $item['count'] : 0); ?>x</small></div>
                      <div class="ces-chiprow">
                        <button class="ces-chip" type="submit" name="action" value="take_room:<?php echo h($name); ?>">als Raum</button>
                        <button class="ces-chip secondary" type="submit" name="action" value="take_group:<?php echo h($name); ?>">als Gruppe</button>
                      </div>
                    </div>
                  <?php } ?>
                </div>
              </div>
            <?php } ?>
            <?php if (!$room_cards) { ?>
              <div class="ces-empty">Noch keine Räume gespeichert. Übernimm erkannte Räume aus dem ICS-Test oder füge sie manuell hinzu.</div>
            <?php } ?>
            <button class="ces-btn" type="submit" name="action" value="add_room">Raum hinzufügen</button>
            <table class="ces-table" id="room-table">
              <thead>
                <tr>
                  <th style="width:120px;">Raum-ID</th>
                  <th style="width:180px;">Anzeigename</th>
                  <th>Aliase</th>
                  <th style="width:82px;">Löschen</th>
                </tr>
              </thead>
              <tbody>
                <?php $r = 0; foreach ($room_cards as $room) { ?>
                <tr>
                  <td><input type="text" name="rooms[<?php echo $r; ?>][id]" value="<?php echo h($room['id']); ?>" placeholder="Raum-ID"></td>
                  <td><input type="text" name="rooms[<?php echo $r; ?>][name]" value="<?php echo h($room['name']); ?>" placeholder="Wohnzimmer"></td>
                  <td><input type="text" name="rooms[<?php echo $r; ?>][aliases]" value="<?php echo h($room['aliases']); ?>" placeholder="Aliase optional"></td>
                  <td><button class="ces-delete-btn" type="submit" name="action" value="delete_room:<?php echo h($r); ?>">löschen</button></td>
                </tr>
                <?php $r++; } ?>
                <?php foreach ($manual_room_rows as $new_room_key) { ?>
                <tr class="ces-new-row">
                  <td><input type="text" name="rooms[<?php echo h($new_room_key); ?>][id]" value="" placeholder="Raum-ID"></td>
                  <td><input type="text" name="rooms[<?php echo h($new_room_key); ?>][name]" value="" placeholder="Anzeigename"></td>
                  <td><input type="text" name="rooms[<?php echo h($new_room_key); ?>][aliases]" value="" placeholder="Aliase optional"></td>
                  <td><span class="ces-muted">neu</span></td>
                </tr>
                <?php } ?>
              </tbody>
            </table>
            <button class="ces-btn" type="submit" name="action" value="add_room">Weiteren Raum hinzufügen</button>
          </div>
        </div>

        <div class="ces-section">
          <h3>Gruppen</h3>
          <div class="ces-body">
            <p class="ces-help">Gruppen fassen Räume für die Loxone-Abfrage zusammen. Trage links den Gruppennamen und rechts die Raum-IDs kommagetrennt ein.</p>
            <?php if (!$group_cards) { ?>
              <div class="ces-empty">Noch keine Gruppen gespeichert. Gruppen kannst du manuell hinzufügen oder nach dem ICS-Test aus erkannten Gruppennamen übernehmen.</div>
            <?php } ?>
            <button class="ces-btn" type="submit" name="action" value="add_group">Gruppe hinzufügen</button>
            <table class="ces-table" id="group-table">
              <thead>
                <tr>
                  <th style="width:180px;">Gruppenname</th>
                  <th>Räume</th>
                  <th style="width:82px;">Löschen</th>
                </tr>
              </thead>
              <tbody>
                <?php $g = 0; foreach ($group_cards as $group) { ?>
                <tr>
                  <td><input type="text" name="groups[<?php echo $g; ?>][name]" value="<?php echo h($group['name']); ?>" placeholder="Gruppenname"></td>
                  <td><input type="text" name="groups[<?php echo $g; ?>][rooms]" value="<?php echo h($group['rooms']); ?>" placeholder="Raum-IDs, kommagetrennt"></td>
                  <td><button class="ces-delete-btn" type="submit" name="action" value="delete_group:<?php echo h($g); ?>">löschen</button></td>
                </tr>
                <?php $g++; } ?>
                <?php foreach ($manual_group_rows as $new_group_key) { ?>
                <tr class="ces-new-row">
                  <td><input type="text" name="groups[<?php echo h($new_group_key); ?>][name]" value="" placeholder="Gruppenname"></td>
                  <td><input type="text" name="groups[<?php echo h($new_group_key); ?>][rooms]" value="" placeholder="Raum-IDs, kommagetrennt"></td>
                  <td><span class="ces-muted">neu</span></td>
                </tr>
                <?php } ?>
              </tbody>
            </table>
            <button class="ces-btn" type="submit" name="action" value="add_group">Weitere Gruppe hinzufügen</button>
          </div>
        </div>
      </div>

      <div>
        <div class="ces-section">
          <h3>Loxone</h3>
          <div class="ces-body">
            <label for="loxone-url"><strong>HTTP-Eingang URL</strong></label>
            <input id="loxone-url" class="ces-url" type="text" readonly value="<?php echo h($endpoint); ?>">
            <div class="ces-actions">
              <a class="ces-btn" href="#" onclick="copyField('loxone-url');return false;">URL kopieren</a>
              <a class="ces-btn" href="<?php echo h($dashboard_url); ?>" target="_blank" style="text-decoration:none;">Dashboard öffnen</a>
            </div>
            <p class="ces-side-note">Bei gesetztem API-Passwort in der URL <code>API_PASS</code> durch das echte Passwort ersetzen.</p>
          </div>
        </div>

        <div class="ces-section">
          <h3>Basis</h3>
          <div class="ces-body ces-formgrid">
            <label>Service-Port</label>
            <div>
              <input type="number" name="port" min="1" max="65535" value="<?php echo h(isset($service['port']) ? $service['port'] : 5000); ?>">
              <div class="ces-side-note">Nach Änderung speichern &amp; neu starten. Wenn Port 5000 belegt ist, z. B. 5050 verwenden.</div>
            </div>

            <label>Zeitzone</label>
            <input type="text" name="timezone" value="<?php echo h(isset($service['timezone']) ? $service['timezone'] : 'Europe/Berlin'); ?>">

            <label>Loxone fwdays</label>
              <input type="number" name="loxone_default_fwdays" min="0" max="366" value="<?php echo h(isset($service['loxone_default_fwdays']) ? $service['loxone_default_fwdays'] : 30); ?>">

            <label>Cache</label>
            <div><input class="ces-mini" type="number" name="cache_ttl_seconds" min="5" max="86400" value="<?php echo h(isset($service['cache_ttl_seconds']) ? $service['cache_ttl_seconds'] : 60); ?>"> Sekunden</div>
          </div>
        </div>

        <div class="ces-section">
          <h3>Matching</h3>
          <div class="ces-body">
            <p class="ces-help">Steuert, wie Kalendertermine den Räumen und Gruppen zugeordnet werden.</p>
            <table class="ces-table" id="matching-table">
              <thead>
                <tr>
                  <th style="width:150px;">Einstellung</th>
                  <th>Wert</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>Suchfelder</td>
                  <td><input id="match-fields-text" type="text" name="match_fields_text" value="<?php echo h($match_fields_value); ?>" placeholder="Titel, Ort"></td>
                </tr>
                <tr>
                  <td>Prefixe erkennen</td>
                  <td><input id="use-prefixes-text" type="text" name="use_prefixes_text" value="<?php echo h($use_prefixes_value); ?>" placeholder="ja oder nein"></td>
                </tr>
              </tbody>
            </table>
            <p class="ces-side-note">Suchfelder - erlaubt: <code>Titel</code>, <code>Ort</code>, <code>Beschreibung</code> (Beispiel: <code>Titel, Ort</code>).</p>
            <p class="ces-side-note">Prefixe erkennen - <code>ja</code> erkennt <code>Raum1: Heizen</code>, <code>Bad OG - Heizen</code> oder <code>AlleOben / Warm</code>. Sonst <code>nein</code>.</p>
          </div>
        </div>

        <div class="ces-section">
          <h3>Dashboard</h3>
          <div class="ces-body ces-formgrid">
            <label>Default-Tage</label>
            <input type="number" name="dashboard_fwdays" min="0" max="366" value="<?php echo h(isset($service['dashboard_fwdays']) ? $service['dashboard_fwdays'] : 7); ?>">

            <label>Optionen</label>
            <input type="text" name="dashboard_options" value="<?php echo h(implode(',', isset($service['dashboard_options']) && is_array($service['dashboard_options']) ? $service['dashboard_options'] : array(7, 14, 30))); ?>" placeholder="7,14,30">

            <label>Refresh</label>
            <div><input class="ces-mini" type="number" name="dashboard_refresh_seconds" min="0" max="86400" value="<?php echo h(isset($service['dashboard_refresh_seconds']) ? $service['dashboard_refresh_seconds'] : 60); ?>"> Sekunden<div class="ces-side-note">0 deaktiviert Auto-Refresh, sonst mindestens 10 Sekunden.</div></div>
          </div>
        </div>

        <div class="ces-section">
          <h3>Sicherheit</h3>
          <div class="ces-body ces-formgrid">
            <label>API-Benutzer</label>
            <input type="text" name="api_user" value="<?php echo h(isset($service['api_user']) ? $service['api_user'] : ''); ?>" autocomplete="username">

            <label>API-Passwort</label>
            <div>
              <input type="password" name="api_pass" autocomplete="new-password" placeholder="<?php echo !empty($service['api_pass_set']) ? 'gespeichert - leer lassen' : 'nicht gesetzt'; ?>">
              <?php if (!empty($service['api_pass_set'])) { ?>
                <label class="ces-side-note" style="display:block;"><input type="checkbox" name="clear_api_pass" value="1"> gespeichertes Passwort löschen</label>
              <?php } ?>
            </div>

            <label>Ohne Anmeldung erlauben</label>
            <select name="allow_unauthenticated">
              <option value="0"<?php echo empty($service['allow_unauthenticated']) ? ' selected' : ''; ?>>Nein - Zugangsdaten erforderlich</option>
              <option value="1"<?php echo !empty($service['allow_unauthenticated']) ? ' selected' : ''; ?>>Ja - nur in vertrauenswürdigem LAN</option>
            </select>
          </div>
        </div>

        <details class="ces-section">
          <summary style="padding:10px 12px;background:#f4f6f8;border-bottom:1px solid #d5dce3;font-weight:bold;cursor:pointer;">Erweitert</summary>
          <div class="ces-body ces-formgrid">
            <label>Gunicorn Worker</label>
            <input type="number" name="gunicorn_workers" min="1" max="2" value="<?php echo h(isset($service['gunicorn_workers']) ? $service['gunicorn_workers'] : 1); ?>">

            <label>Gunicorn Timeout</label>
            <div><input class="ces-mini" type="number" name="gunicorn_timeout" min="10" max="300" value="<?php echo h(isset($service['gunicorn_timeout']) ? $service['gunicorn_timeout'] : 120); ?>"> Sekunden</div>

            <label>Max. ICS-Größe</label>
            <div><input class="ces-mini" type="number" name="max_ics_mb" min="0.0625" max="50" step="any" value="<?php echo h(round((isset($service['max_ics_bytes']) ? $service['max_ics_bytes'] : 5242880) / 1048576, 2)); ?>"> MiB</div>
          </div>
        </details>

        <div class="ces-section">
          <h3>TXT-Endpoints</h3>
          <div class="ces-body">
            <p class="ces-help">Beispiel für einzelne Werte:</p>
            <input class="ces-url" type="text" readonly value="<?php echo h('http://' . $host . ':' . $port . '/txt/<Raum-ID>/active'); ?>">
            <p class="ces-side-note">Felder: active, Start, End, Summary, Description, Location, Calendar, fwDay, wkDay, now.</p>
          </div>
        </div>
      </div>
    </div>

    <div class="ces-actions">
      <button class="ces-btn primary" type="submit" name="action" value="save">Speichern &amp; Dienst neu starten</button>
      <button class="ces-btn" type="submit" name="action" value="test">ICS testen</button>
      <button class="ces-btn" type="submit" name="action" value="restart">Nur neu starten</button>
    </div>
  </form>
</div>

<script>
function removeRow(button) {
  var row = button.closest ? button.closest('tr') : button.parentNode.parentNode;
  if (row && row.parentNode) { row.parentNode.removeChild(row); }
}
function removeCalendar(button) {
  var card = button.closest ? button.closest('.ces-calendar-card') : button.parentNode.parentNode.parentNode;
  if (card && card.parentNode) { card.parentNode.removeChild(card); }
}
function rowCount(tableId) {
  return document.querySelectorAll('#' + tableId + ' tbody tr').length;
}
function addCalendarRow() {
  var i = document.querySelectorAll('#calendar-list .ces-calendar-card').length + Math.floor(Math.random() * 100000);
  var list = document.getElementById('calendar-list');
  var card = document.createElement('div');
  card.className = 'ces-calendar-card';
  card.innerHTML =
    '<div class="ces-card-head">' +
      '<div class="ces-card-title">Neuer Kalender</div>' +
      '<div class="ces-card-controls"><label class="ces-active-toggle"><input type="hidden" name="calendars[' + i + '][enabled]" value="0">' +
      '<input class="ces-active-input" type="checkbox" name="calendars[' + i + '][enabled]" value="1" checked>' +
      '<span class="ces-checkmark" aria-hidden="true"></span><span>aktiv</span></label> ' +
      '<button type="button" class="ces-remove" onclick="removeCalendar(this)" title="Kalender entfernen">&times;</button></div>' +
    '</div>' +
    '<input type="hidden" name="calendars[' + i + '][old_name]" value="">' +
    '<input type="hidden" name="calendars[' + i + '][password_set]" value="0">' +
    '<div class="ces-calendar-grid">' +
      '<div class="ces-field calendar-name"><label>Kalendername</label>' +
      '<input type="text" name="calendars[' + i + '][name]" value="Kalender" placeholder="Familienkalender"></div>' +
      '<div class="ces-field timeout"><label>Timeout</label>' +
      '<div class="ces-timeout-control"><input class="ces-mini" type="number" min="1" max="120" name="calendars[' + i + '][timeout_seconds]" value="30"><span>Sek.</span></div></div>' +
      '<div class="ces-field wide calendar-url"><label>ICS-Adresse</label>' +
      '<input type="url" name="calendars[' + i + '][ics_url]" placeholder="https://cloud.example.tld/remote.php/dav/public-calendars/...?..."></div>' +
      '<div class="ces-field calendar-user"><label>Benutzername</label>' +
      '<input type="text" name="calendars[' + i + '][username]" autocomplete="username" placeholder="optional"></div>' +
      '<div class="ces-field calendar-pass"><label>Passwort / App-Passwort</label>' +
      '<input type="password" name="calendars[' + i + '][password]" autocomplete="new-password" placeholder="optional"></div>' +
    '</div>';
  list.appendChild(card);
}
function htmlAttr(value) {
  return String(value || '').replace(/[&<>"']/g, function (char) {
    return ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#039;'})[char];
  });
}
function comparableKey(value) {
  var text = String(value || '').trim().toLowerCase().replace(/ß/g, 'ss');
  if (text.normalize) {
    text = text.normalize('NFD').replace(/[\u0300-\u036f]/g, '');
  }
  return text.replace(/[^a-z0-9]/g, '').replace(/^all+e[nm]?/, 'alle');
}
function splitListValue(value) {
  return String(value || '').split(/[\r\n,|]+/).map(function (item) {
    return item.trim();
  }).filter(Boolean);
}
function rowInputs(row) {
  return row ? row.querySelectorAll('input[type="text"]') : [];
}
function isBlankRow(row) {
  var inputs = rowInputs(row);
  for (var i = 0; i < inputs.length; i++) {
    if (String(inputs[i].value || '').trim() !== '') { return false; }
  }
  return true;
}
function findBlankRow(tableId) {
  var rows = document.querySelectorAll('#' + tableId + ' tbody tr');
  for (var i = 0; i < rows.length; i++) {
    if (isBlankRow(rows[i])) { return rows[i]; }
  }
  return null;
}
function highlightRow(row) {
  if (!row) { return; }
  row.classList.add('ces-row-highlight');
  var first = row.querySelector('input[type="text"]');
  if (first) {
    first.focus();
    first.select();
  }
  setTimeout(function () {
    row.classList.remove('ces-row-highlight');
  }, 1800);
}
function removeSectionEmptyNotice(tableId) {
  var table = document.getElementById(tableId);
  var section = table && table.closest ? table.closest('.ces-section') : null;
  var empty = section ? section.querySelector('.ces-empty') : null;
  if (empty && empty.parentNode) { empty.parentNode.removeChild(empty); }
}
function findExistingRoomRow(id, displayName, aliases) {
  var keys = [id, displayName].concat(splitListValue(aliases)).map(comparableKey).filter(Boolean);
  if (!keys.length) { return null; }
  var rows = document.querySelectorAll('#room-table tbody tr');
  for (var i = 0; i < rows.length; i++) {
    if (isBlankRow(rows[i])) { continue; }
    var inputs = rowInputs(rows[i]);
    var values = [
      inputs[0] ? inputs[0].value : '',
      inputs[1] ? inputs[1].value : ''
    ].concat(splitListValue(inputs[2] ? inputs[2].value : ''));
    for (var v = 0; v < values.length; v++) {
      if (keys.indexOf(comparableKey(values[v])) !== -1) { return rows[i]; }
    }
  }
  return null;
}
function findExistingGroupRow(name) {
  var key = comparableKey(name);
  if (!key) { return null; }
  var rows = document.querySelectorAll('#group-table tbody tr');
  for (var i = 0; i < rows.length; i++) {
    if (isBlankRow(rows[i])) { continue; }
    var inputs = rowInputs(rows[i]);
    if (inputs[0] && comparableKey(inputs[0].value) === key) { return rows[i]; }
  }
  return null;
}
function ensureRemoveButton(row, title) {
  if (!row || !row.cells || !row.cells.length) { return; }
  var cell = row.cells[row.cells.length - 1];
  if (cell.querySelector('button')) { return; }
  cell.innerHTML = '<button type="button" class="ces-remove" onclick="removeRow(this)" title="' + htmlAttr(title) + ' entfernen">&times;</button>';
}
function fillRoomRow(row, id, displayName, aliases) {
  var inputs = rowInputs(row);
  if (inputs[0]) { inputs[0].value = id || ''; }
  if (inputs[1]) { inputs[1].value = displayName || id || ''; }
  if (inputs[2]) { inputs[2].value = aliases || ''; }
  ensureRemoveButton(row, 'Raum');
}
function fillGroupRow(row, name, rooms) {
  var inputs = rowInputs(row);
  if (inputs[0]) { inputs[0].value = name || ''; }
  if (inputs[1]) { inputs[1].value = rooms || ''; }
  ensureRemoveButton(row, 'Gruppe');
}
function addRoomRow(id, displayName, aliases) {
  var roomId = id || '';
  var roomName = displayName || roomId || '';
  var roomAliases = aliases || '';
  var existing = findExistingRoomRow(roomId, roomName, roomAliases);
  if (existing) {
    highlightRow(existing);
    return;
  }
  var tbody = document.querySelector('#room-table tbody');
  var tr = findBlankRow('room-table');
  if (!tr) {
    var i = rowCount('room-table') + Math.floor(Math.random() * 100000);
    tr = document.createElement('tr');
    tr.className = 'ces-new-row';
    tr.innerHTML =
      '<td><input type="text" name="rooms[' + i + '][id]" value="" placeholder="Raum-ID"></td>' +
      '<td><input type="text" name="rooms[' + i + '][name]" value="" placeholder="Anzeigename"></td>' +
      '<td><input type="text" name="rooms[' + i + '][aliases]" value="" placeholder="Aliase optional"></td>' +
      '<td><button type="button" class="ces-remove" onclick="removeRow(this)" title="Raum entfernen">&times;</button></td>';
    tbody.appendChild(tr);
  }
  fillRoomRow(tr, roomId, roomName, roomAliases);
  removeSectionEmptyNotice('room-table');
  highlightRow(tr);
}
function addGroupRow(name, rooms) {
  var groupName = name || '';
  var groupRooms = rooms || '';
  var existing = findExistingGroupRow(groupName);
  if (existing) {
    highlightRow(existing);
    return;
  }
  var tbody = document.querySelector('#group-table tbody');
  var tr = findBlankRow('group-table');
  if (!tr) {
    var i = rowCount('group-table') + Math.floor(Math.random() * 100000);
    tr = document.createElement('tr');
    tr.className = 'ces-new-row';
    tr.innerHTML =
      '<td><input type="text" name="groups[' + i + '][name]" value="" placeholder="Gruppe"></td>' +
      '<td><input type="text" name="groups[' + i + '][rooms]" value="" placeholder="Raum-IDs, kommagetrennt"></td>' +
      '<td><button type="button" class="ces-remove" onclick="removeRow(this)" title="Gruppe entfernen">&times;</button></td>';
    tbody.appendChild(tr);
  }
  fillGroupRow(tr, groupName, groupRooms);
  removeSectionEmptyNotice('group-table');
  highlightRow(tr);
}
function copyField(id) {
  var field = document.getElementById(id);
  if (!field) { return; }
  field.focus();
  field.select();
  try {
    if (navigator.clipboard) { navigator.clipboard.writeText(field.value); }
    else { document.execCommand('copy'); }
  } catch (e) {}
}
</script>
<?php
if (class_exists('LBWeb')) {
    LBWeb::lbfooter();
}
?>
