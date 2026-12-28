<?php
// BRUNO FONTES – NETWORK CONSULTING
ob_start();
ini_set('display_errors', '0');
require_once __DIR__.'/addons.class.php';
require_once '/opt/mk-auth/include/conexao.php';

header('Cache-Control: no-store');
header('X-Content-Type-Options: nosniff');
header('Referrer-Policy: same-origin');
$user = $_SESSION['MKA_Usuario'] ?? ($_SESSION['MM_Usuario'] ?? '');
if (!is_string($user) || $user === '') {
    http_response_code(403);
    header('Content-Type: text/html; charset=utf-8');
    exit('<!doctype html><html lang="pt-BR"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Entrar no MK-AUTH</title><body><p>Sua sessão do MK-AUTH expirou ou não está ativa.</p><p><a href="/admin/login.hhvm">Entrar no MK-AUTH</a></p></body></html>');
}
$query = $LOADMYSQL->prepare("SELECT a.sha FROM sis_acesso a WHERE a.login=? AND a.ativo='sim' AND EXISTS (SELECT 1 FROM sis_perm p WHERE p.usuario=a.login AND p.nome='perm_backup' AND p.permissao='sim') LIMIT 1");
if (!$query || !$query->bind_param('s', $user) || !$query->execute()) {
    http_response_code(503);
    exit('Não foi possível validar a sessão.');
}
$query->bind_result($nativeHash);
$allowed = $query->fetch();
$query->close();
if (!$allowed) {
    http_response_code(403);
    header('Content-Type: text/html; charset=utf-8');
    exit('<!doctype html><html lang="pt-BR"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Acesso negado</title><body><p>Seu usuário não tem permissão Backup em Geral → Backup do MK-AUTH.</p><p><a href="/admin/index.hhvm">Voltar ao painel</a></p></body></html>');
}
if (empty($_SESSION['backup_rede_csrf'])) {
    $_SESSION['backup_rede_csrf'] = bin2hex(random_bytes(32));
}
$csrf = $_SESSION['backup_rede_csrf'];

function callBackupService($request) {
    $key = @include __DIR__.'/bridge-key.php';
    $payload = json_encode($request);
    if (!is_string($key) || strlen($key) !== 64 || !is_string($payload) || strlen($payload) > 32768) {
        return ['ok'=>false, 'error'=>'servico_indisponivel'];
    }
    $connection = @stream_socket_client('tcp://127.0.0.1:37641', $errno, $error, 3);
    if (!is_resource($connection)) {
        return ['ok'=>false, 'error'=>'servico_indisponivel'];
    }
    stream_set_timeout($connection, 4);
    $nonce = bin2hex(random_bytes(32));
    fwrite($connection, $nonce."\n");
    $proof = fgets($connection, 66);
    if (!is_string($proof) || !hash_equals(hash_hmac('sha256', $nonce, $key)."\n", $proof)) {
        fclose($connection);
        return ['ok'=>false, 'error'=>'servico_indisponivel'];
    }
    stream_set_timeout($connection, 55);
    $wire = $key."\n".$payload."\n";
    $sent = 0;
    while ($sent < strlen($wire)) {
        $count = fwrite($connection, substr($wire, $sent));
        if (!$count) {
            fclose($connection);
            return ['ok'=>false, 'error'=>'servico_indisponivel'];
        }
        $sent += $count;
    }
    $result = fgets($connection, 4194304);
    fclose($connection);
    $decoded = json_decode($result, true);
    return is_array($decoded) ? $decoded : ['ok'=>false, 'error'=>'servico_indisponivel'];
}

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    ob_clean();
    header('Content-Type: application/json; charset=utf-8');
    $input = json_decode(file_get_contents('php://input', false, null, 0, 32769), true);
    if (!is_array($input) || !is_string($input['csrf'] ?? null) || !hash_equals($csrf, $input['csrf'])) {
        http_response_code(403);
        exit('{"ok":false,"error":"sessao_expirada"}');
    }
    $action = $input['action'] ?? '';
    $actions = ['status','save','toggle','remove','settings','reveal','connection','connection_status','ssh_key_inspect','ssh_key_replace','backup','preview','telegram_test','send','verify','all','reorganize','discover'];
    if (!in_array($action, $actions, true)) {
        http_response_code(400);
        exit('{"ok":false,"error":"acao_invalida"}');
    }
    if (in_array($action, ['reveal','ssh_key_replace'], true)) {
        $password = $input['native_password'] ?? null;
        if (!is_string($password) || strlen($password) > 500) {
            http_response_code(400);
            exit('{"ok":false,"error":"senha_invalida"}');
        }
        $attempt = callBackupService(['action'=>'reveal_attempt','actor'=>$user]);
        if (empty($attempt['ok'])) {
            http_response_code(429);
            exit(json_encode($attempt));
        }
        if (!is_string($nativeHash) || !password_verify(hash('sha256', $password), $nativeHash)) {
            http_response_code(403);
            exit('{"ok":false,"error":"senha_incorreta"}');
        }
    }
    unset($input['native_password'], $input['csrf']);
    $input['actor'] = $user;
    session_write_close();
    echo json_encode(callBackupService($input));
    exit;
}
function escapeBackup($value) {
    return htmlspecialchars($value, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
}
?>
<!doctype html>
<html lang="pt-BR" class="has-navbar-fixed-top">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="backup-csrf" content="<?= escapeBackup($csrf) ?>">
<title>Backup MikroTik e The Dude</title>
<link rel="stylesheet" href="../../estilos/mk-auth.css">
<script src="../../scripts/jquery.js"></script>
<script src="../../scripts/mk-auth.js"></script>
<link rel="stylesheet" href="app.css?v=panel-20261228-8">
</head>
<body>
<?php include '../../topo.php'; ?>
<main id="backup-rede">
<header class="banner"><h1>Backup MikroTik e The Dude</h1><p>Gerencie, automatize e acompanhe os backups em ZIP, enviados ao Telegram e prontos para descompactar.</p></header>
<p id="feedback" role="status" aria-live="polite"></p>
<nav class="tabs" role="tablist">
<button class="tab active" data-tab="overview">Visão geral</button>
<button class="tab" data-tab="devices">Equipamentos</button>
<button class="tab" data-tab="history">Histórico</button>
<button class="tab" data-tab="telegram">Telegram</button>
<button class="tab" data-tab="settings">Configurações</button>
</nav>
<section class="panel tab-panel" data-tab="overview">
<div class="toolbar"><h2>Visão geral</h2><button id="refresh" class="secondary">Atualizar indicadores</button></div>
<div id="indicators" class="cards"></div>
<div id="overview-status" class="status-grid"></div>
</section>
<section class="panel tab-panel" data-tab="devices" hidden>
<div class="toolbar"><h2>Equipamentos</h2><div class="actions"><button id="new-device">Adicionar equipamento</button><button id="backup-all" class="secondary" aria-describedby="backup-all-help" disabled>Executar todos</button><button id="reorganize" class="secondary">Reorganizar horários</button></div></div>
<p id="backup-all-help">Carregando disponibilidade dos backups…</p>
<div class="filters"><input id="device-search" placeholder="Buscar por nome ou IP…" aria-label="Buscar equipamento"><select id="device-type"><option value="">Tipo</option><option value="routeros">MikroTik</option><option value="dude">The Dude</option></select><select id="device-state"><option value="">Situação</option><option value="active">Ativo</option><option value="migration">Migração pendente</option><option value="disabled">Desativado</option></select></div>
<div class="device-list"><table><thead><tr><th>Estado</th><th>Equipamento</th><th>Último backup</th><th>Último SSH</th><th>Agendamento</th><th>Ações</th></tr></thead><tbody id="devices"></tbody></table></div>
<div id="device-cards" class="device-cards"></div>
</section>
<section class="panel tab-panel" data-tab="telegram" hidden><h2>Integração Telegram</h2>
<form id="telegram">
<div class="fields"><label>Token do bot<input name="token" type="password" maxlength="180" autocomplete="new-password"></label><label>Chat ID<input name="chat" maxlength="25"></label><label>Limite de armazenamento (MB)<input name="limit_mb" type="number" min="128" max="1048576"></label><label>Retenção do histórico (dias)<input name="history_days" type="number" min="1" max="3650"></label></div>
<div class="actions"><button>Salvar integração</button><button id="discover" type="button" class="secondary">Buscar chats</button><button id="reveal-global" type="button" class="secondary">Visualizar token</button></div>
<select id="chats" hidden aria-label="Chats encontrados"></select>
</form>
<details><summary>Como configurar o bot</summary><ol><li>Crie um bot em <a href="https://t.me/BotFather" rel="noreferrer">BotFather</a> com <code>/newbot</code>.</li><li>Adicione o bot ao destino e permita o envio de documentos.</li><li>Envie <code>/start</code> ao bot ou <code>/start@nome_do_bot</code> no grupo e busque os chats. Depois salve o destino e use a ação de teste em um equipamento.</li></ol></details>
</section>
<section class="panel tab-panel" data-tab="history" hidden><h2>Histórico de operações</h2>
<div class="fields"><label>Equipamento<select id="history-device"></select></label><label>Desde<input id="history-date" type="date"></label><label>Operação<select id="history-operation"></select></label><label>Status<select id="history-state"></select></label></div>
<div class="scroll"><table><thead><tr><th>Data e hora</th><th>Equipamento</th><th>Operação</th><th>Origem</th><th>Versão</th><th>Arquivo</th><th>Tamanho</th><th>Duração</th><th>Integridade</th><th>Envio</th><th>Resultado</th></tr></thead><tbody id="history"></tbody></table></div>
</section>
<section class="panel tab-panel" data-tab="settings" hidden><h2>Diagnóstico</h2><dl id="diagnostics"></dl></section>
<dialog id="device-dialog" aria-labelledby="device-dialog-title">
<form id="device-form">
<h2 id="device-dialog-title">Adicionar equipamento</h2><input name="id" type="hidden">
<p id="device-form-help" class="helper">Cadastre os dados usados para acessar e identificar o equipamento.</p>
<fieldset class="form-section"><legend>Equipamento</legend><div class="fields">
<label>Nome de exibição<input name="name" maxlength="120" required autocomplete="off" placeholder="Ex.: Borda principal"></label>
<label>Tipo<select name="kind"><option value="routeros">MikroTik RouterOS</option><option value="dude">The Dude</option></select></label>
<label>IP ou hostname<input name="host" maxlength="253" required autocomplete="off" placeholder="192.0.2.10"></label>
<label>Porta SSH<input type="number" name="port" value="22" min="1" max="65535" required inputmode="numeric"></label>
<label>Usuário SSH<input name="user" maxlength="120" required autocomplete="username"></label>
<label>Senha SSH<input name="password" type="password" maxlength="500" autocomplete="new-password"><small>Em branco ao editar: mantém a senha atual.</small></label>
<label>Arquivo de identidade SSH (opcional)<input name="key" maxlength="80" autocomplete="off" placeholder="Nome instalado no servidor"></label>
</div></fieldset>
<details id="device-advanced" open><summary>Destino Telegram, agenda e retenção</summary>
<fieldset class="form-section"><legend>Destino do backup</legend>
<p class="helper">Por padrão, o equipamento usa automaticamente o Telegram global configurado nesta tela. Só preencha um destino individual se este equipamento precisar enviar para outro bot ou chat.</p><div class="fields">
<label>Token individual (opcional)<input type="password" name="token" maxlength="180" autocomplete="new-password"><small>Deixe vazio para herdar o token global.</small></label>
<label>Chat ID individual (opcional)<input name="chat" maxlength="25" inputmode="numeric" placeholder="Vazio = usar Chat ID global"></label>
<label>Armazenamento<select name="mode"><option value="both">Servidor e Telegram (ZIP)</option><option value="telegram">Somente Telegram (ZIP)</option><option value="local">Só neste servidor</option></select></label>
</div><p id="device-telegram-status" class="helper" role="status" aria-live="polite"></p></fieldset>
<fieldset class="form-section"><legend>Agenda e retenção</legend><div class="fields">
<label>Periodicidade<select name="frequency"><option value="manual">Manual</option><option value="daily">Diária</option><option value="weekly">Semanal</option><option value="monthly">Mensal</option><option value="interval">Intervalo</option></select></label>
<label>Horário do servidor<input name="time" type="time" value="02:00" required></label>
<label>Dia da semana (1–7) / dia do mês (1–31)<input type="number" name="day" value="1" min="1" max="31" required></label>
<label>Intervalo (minutos)<input type="number" name="interval" value="60" min="15" max="10080" required></label>
<label>Quantidade de backups<input type="number" name="count" value="10" min="1" max="500" required></label>
<label>Dias de retenção<input type="number" name="days" value="30" min="1" max="3650" required></label>
</div></fieldset>
<label class="notes-label">Observações<textarea name="notes" maxlength="500" rows="3"></textarea></label>
</details>
<label class="checkbox enable-control"><input type="checkbox" name="enabled" checked> Ativar agendamento e permitir backups em lote</label>
<p class="dialog-feedback" role="status" aria-live="polite"></p>
<div class="actions"><button>Salvar equipamento</button><button type="button" data-close class="secondary">Cancelar</button></div>
</form>
</dialog>
<dialog id="ssh-dialog" aria-labelledby="ssh-dialog-title">
<h2 id="ssh-dialog-title">Teste SSH</h2>
<p id="ssh-target"></p>
<p id="ssh-result" role="status" aria-live="polite"></p>
<p id="ssh-next-step" class="helper"></p>
<progress id="ssh-progress" aria-label="Andamento do teste SSH"></progress>
<button id="ssh-inspect" class="secondary" type="button" hidden>Ver chave apresentada</button>
<form id="ssh-renew" autocomplete="off" hidden>
<p>Confirme a impressão digital por um console confiável do equipamento. A substituição vale para os cadastros do addon com o mesmo endereço e porta.</p>
<p><code id="ssh-fingerprint"></code></p>
<label>Impressão digital conferida<input name="fingerprint" autocomplete="off" required></label>
<label>Senha do MK-AUTH<input name="native_password" type="password" maxlength="500" autocomplete="off" required></label>
<div class="actions"><button>Confirmar chave e testar novamente</button></div>
</form>
<div class="actions"><button id="ssh-close" type="button" data-close class="secondary">Fechar</button></div>
</dialog>
<dialog id="reveal-dialog">
<h2>Visualizar credenciais</h2>
<form id="reveal-form" autocomplete="off">
<p>Confirme a senha de <strong><?= escapeBackup($user) ?></strong> no MK-AUTH.</p>
<label>Senha do MK-AUTH<input name="native_password" type="password" maxlength="500" required autocomplete="off"></label>
<div class="actions"><button>Visualizar</button></div>
</form>
<dl id="secret-result"></dl><p class="dialog-feedback" role="status"></p>
<div class="actions"><button type="button" data-close class="secondary">Fechar</button></div>
</dialog>
</main>
<?php include '../../baixo.php'; ?>
<script src="../../menu.js.php"></script>
<script src="app.js?v=panel-20261228-6" defer></script>
</body>
</html>
