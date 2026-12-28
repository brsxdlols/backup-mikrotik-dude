"use strict";
const page = document.querySelector("#backup-rede");
const find = (selector) => page.querySelector(selector);
const feedback = find("#feedback");
let state;
let revealId = "";
let revealGeneration = 0;

const labels = {
  backup: "Backup", connection: "Conexão SSH", send: "Envio manual", verify: "Verificação",
  telegram_test: "Teste Telegram", preview: "Validação local", homologacao: "Homologação",
  routeros: "MikroTik RouterOS", dude: "The Dude",
  manual: "Manual", automatico: "Automático", daily: "Diário", weekly: "Semanal",
  monthly: "Mensal", interval: "Intervalo", done: "Concluído", queued: "Na fila",
  running: "Em execução", failed: "Falha", ok: "OK", gerado: "Gerado", parcial: "Parcial",
  credenciais_nao_verificadas: "Credenciais não verificadas", crc_ok: "CRC verificado",
  sha256_ok: "SHA-256 verificado", enviado: "Enviado", local: "Local",
  ssh_autenticacao_ou_chave: "Autenticação ou chave SSH inválida",
  ssh_autenticacao: "O equipamento rejeitou a autenticação. Confira usuário, senha ou identidade SSH.",
  ssh_chave_alterada: "A chave apresentada pelo equipamento é diferente da chave já confiável.",
  ssh_chave_nao_obtida: "Não foi possível ler a chave pública. Confira o endereço, a porta e o serviço SSH.",
  ssh_negociacao: "A negociação SSH falhou. Confira as versões e os algoritmos habilitados no equipamento.",
  impressao_digital_divergente: "A impressão confirmada diverge da chave que o equipamento apresentou.",
  impressao_digital_invalida: "Informe a impressão digital completa, incluindo SHA256:.",
  versao: "O SSH respondeu, mas o comando de identificação do RouterOS não retornou uma versão reconhecida.",
  dude_incompativel: "SSH funcionando, mas o comando do The Dude falhou. Confira o pacote e as permissões.",
  ssh_conexao: "Falha de conexão SSH", transferencia: "Falha de transferência",
  telegram_api: "Falha na API do Telegram", geracao: "Falha de geração", integridade: "Falha de integridade",
  espaco: "Espaço insuficiente", senha_incorreta: "Senha incorreta.",
  telegram_arquivo_sem_criptografia: "Este backup está disponível apenas no armazenamento local.",
  nenhum_equipamento_ativo_para_backup: "Nenhum equipamento está ativo no novo agendador.",
  chave_ssh_do_equipamento_pendente: "Chave SSH do equipamento ainda não validada.",
  limite_de_tentativas: "Limite de tentativas atingido. Aguarde cinco minutos.",
  equipamento_duplicado: "Já existe cadastro com este tipo, IP/hostname e porta SSH. Abra o cadastro existente para editar.",
  equipamento_inexistente: "Este equipamento não está mais cadastrado. Atualize a lista.",
  migracao_pendente: "Este cadastro está em migração. Valide-o antes de ativar ou agendar backups.",
  host_invalido: "Confira o IP ou hostname. Não use espaços nem protocolo como https://.",
  numero_invalido: "Confira a porta, o dia, o intervalo e os limites informados.",
  horario_invalido: "Informe um horário válido entre 00:00 e 23:59.",
  token_invalido: "O token do Telegram não parece válido. Confira o token do bot.",
  chat_invalido: "O Chat ID deve conter apenas números e, opcionalmente, um sinal de menos."
};
const label = (value) => labels[value] || (value ? String(value).replaceAll("_", " ") : "—");
const stamp = (value) => value ? new Date(value * 1000).toLocaleString("pt-BR", {timeZone: state.timezone || undefined}) : "—";
const size = (value) => value === undefined ? "—" : new Intl.NumberFormat("pt-BR", {maximumFractionDigits: 1}).format(value / 1024) + " KB";

async function api(action, data = {}) {
  const response = await fetch(location.pathname, {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({...data, action, csrf: document.querySelector("meta[name=backup-csrf]").content})
  });
  const result = await response.json();
  if (!result.ok) throw new Error(label(result.error));
  return result;
}

function report(error, output = feedback) {
  output.textContent = error.message || String(error);
}
function node(tag, value) {
  const element = document.createElement(tag);
  element.textContent = value ?? "";
  return element;
}
function cells(parent, values) {
  const row = parent.insertRow();
  values.forEach(value => { row.insertCell().textContent = value; });
  return row;
}
function button(name, click, primary = false) {
  const element = node("button", name);
  element.type = "button";
  if (!primary) element.className = "secondary";
  element.addEventListener("click", click);
  return element;
}
function badge(textValue, kind) {
  const element = node("span", textValue);
  element.className = "badge " + kind;
  return element;
}
function moreMenu(items) {
  const wrapper = node("div", "");
  wrapper.className = "menu";
  const toggle = button("Mais ▾", () => {
    const wasOpen = wrapper.classList.contains("open");
    page.querySelectorAll(".menu.open").forEach(menu => menu.classList.remove("open"));
    if (!wasOpen) wrapper.classList.add("open");
  });
  toggle.className = "secondary";
  const panel = node("div", "");
  panel.className = "menu-panel";
  items.forEach(([name, click]) => panel.append(button(name, () => { wrapper.classList.remove("open"); click(); })));
  wrapper.append(toggle, panel);
  return wrapper;
}
document.addEventListener("click", event => {
  if (!event.target.closest("#backup-rede .menu")) {
    page.querySelectorAll(".menu.open").forEach(menu => menu.classList.remove("open"));
  }
});
document.addEventListener("keydown", event => {
  if (event.key === "Escape") {
    page.querySelectorAll(".menu.open").forEach(menu => menu.classList.remove("open"));
  }
});
function selectOptions(element, values) {
  const previous = element.value;
  element.replaceChildren(new Option("Todos", ""), ...values.map(([id, name]) => new Option(name, id)));
  if (Array.from(element.options).some(item => item.value === previous)) element.value = previous;
}
function showHistory() {
  if (!state) return;
  const body = find("#history");
  body.replaceChildren();
  const filter = {
    device: find("#history-device").value, date: find("#history-date").value,
    operation: find("#history-operation").value, state: find("#history-state").value
  };
  const names = new Map(state.devices.map(device => [device.id, device.name]));
  for (const job of state.jobs) {
    if (filter.device && filter.device !== job.device) continue;
    if (filter.operation && filter.operation !== job.operation) continue;
    if (filter.state && filter.state !== job.state) continue;
    if (filter.date && new Date(job.created * 1000) < new Date(filter.date + "T00:00")) continue;
    const result = job.result;
    cells(body, [stamp(job.created), names.get(job.device) || "Equipamento removido",
      label(job.operation), label(job.source), result.version || "—", result.file || "—", size(result.size),
      result.duration === undefined ? "—" : result.duration + " s", label(result.integrity), label(result.delivery),
      label(result.status || job.state)]);
  }
  if (body.rows.length === 0) cells(body, ["Nenhuma operação encontrada."]).firstChild.colSpan = 11;
}
function edit(device) {
  const form = find("#device-form");
  form.reset();
  form.querySelector(".dialog-feedback").textContent = "";
  form.dataset.deviceId = device?.id || "";
  find("#device-dialog-title").textContent = device ? "Editar equipamento" : "Adicionar equipamento";
  const help = find("#device-form-help");
  help.textContent = device
    ? "Deixe senha e token vazios para manter os valores guardados."
    : "Cadastre o endereço e acesso SSH. Destino, horário e retenção ficam nas opções avançadas.";
  const advanced = find("#device-advanced");
  if (advanced) advanced.open = true;
  if (device) {
    for (const [key, value] of Object.entries(device)) {
      const field = form.elements.namedItem(key);
      if (!field || key === "password" || key === "token" || key === "id") continue;
      if (field.type === "checkbox") field.checked = value;
      else field.value = value;
    }
  }
  updateScheduleFields();
  updateDeviceTelegramStatus();
  find("#device-dialog").showModal();
}
function updateDeviceTelegramStatus() {
  const status = find("#device-telegram-status");
  if (!status || !state) return;
  const form = find("#device-form");
  const individual = form.elements.token.value.trim() || form.elements.chat.value.trim();
  if (individual) {
    status.textContent = "Destino individual informado: os dados individuais substituem os globais correspondentes; qualquer campo individual vazio herda o valor global.";
    return;
  }
  status.textContent = state.settings.token_set && state.settings.chat
    ? "Telegram global configurado. Este equipamento herdará automaticamente o bot e o Chat ID globais."
    : "Telegram global ainda não configurado neste addon. Configure-o na aba Telegram; não é preciso preencher destino individual aqui.";
}
function updateScheduleFields() {
  const form = find("#device-form");
  if (state && !form.dataset.deviceId && !form.elements.token.value && !form.elements.chat.value) {
    form.elements.mode.value = "both";
  }
  updateDeviceTelegramStatus();

  const frequency = form.elements.frequency.value;
  form.elements.day.closest("label").hidden = !["weekly", "monthly"].includes(frequency);
  form.elements.interval.closest("label").hidden = frequency !== "interval";
}
find("#device-form").elements.frequency.addEventListener("change", updateScheduleFields);
find("#device-form").elements.token.addEventListener("input", updateDeviceTelegramStatus);
find("#device-form").elements.chat.addEventListener("input", updateDeviceTelegramStatus);
function reveal(id) {
  revealId = id;
  revealGeneration += 1;
  const form = find("#reveal-form");
  form.reset();
  form.hidden = false;
  form.querySelector("button").disabled = false;
  find("#secret-result").replaceChildren();
  find("#reveal-dialog .dialog-feedback").textContent = "";
  find("#reveal-dialog").showModal();
}
async function run(action, data, message) {
  try {
    await api(action, data);
    feedback.textContent = message;
    await refresh();
    return true;
  } catch (error) {
    report(error);
    return false;
  }
}
function render() {
  const devices = state.devices;
  const jobs = state.jobs.filter(job => job.operation === "backup");
  const archived = jobs.filter(job => job.result.file);
  const latest = archived[0];
  const active = devices.filter(device => device.enabled && !device.migration_pending);
  const batchHelp = find("#backup-all-help");
  let unavailable = "";
  if (!active.length) {
    unavailable = devices.some(device => device.migration_pending)
      ? "Valide os equipamentos importados antes de concluir a migração e liberar os backups em lote."
      : "Ative pelo menos um equipamento para executar backups em lote.";
  }
  find("#backup-all").disabled = Boolean(unavailable);
  batchHelp.textContent = unavailable;
  batchHelp.hidden = !unavailable;
  const scheduler = Date.now() / 1000 - state.heartbeat < 180 ? "Ativo" : "Sem sinal recente";
  const individualDestinations = devices.filter(device => device.individual_telegram).length;
  const telegram = state.settings.token_set && state.settings.chat ? "Destino global configurado" :
    (individualDestinations ? individualDestinations + " com destino individual" : "Sem destino configurado");
  const metrics = {
    "Equipamentos": devices.length, "Ativos": active.length,
    "MikroTik": devices.filter(device => device.kind === "routeros").length,
    "The Dude": devices.filter(device => device.kind === "dude").length,
    "Backups gerados": state.backup_counts.generated, "Falhas": state.backup_counts.failed,
    "Parciais": state.backup_counts.partial, "Credenciais não verificadas": state.backup_counts.unverified,
    "Último backup": stamp(latest?.finished), "Próximo backup": stamp(state.next_backup),
    "Agendador": scheduler, "Telegram": telegram,
    "Armazenamento local": size(state.stored)
  };
  const indicators = find("#indicators");
  indicators.replaceChildren();
  Object.entries(metrics).forEach(([name, value]) => {
    const card = node("div", "");
    card.className = "metric";
    card.append(node("span", name), node("strong", value));
    indicators.append(card);
  });
  const overview = find("#overview-status");
  if (overview) {
    overview.replaceChildren();
    const summary = node("p", "Equipamentos: " + devices.length + " · Ativos: " + active.length + " · Falhas: " + state.backup_counts.failed + " · Pendentes de migração: " + devices.filter(d => d.migration_pending).length);
    overview.append(summary);
  }
  const body = find("#devices");
  body.replaceChildren();
  const search = (find("#device-search")?.value || "").toLowerCase();
  const typeFilter = find("#device-type")?.value || "";
  const stateFilter = find("#device-state")?.value || "";
  const filtered = devices.filter(device => {
    if (search && !(device.name.toLowerCase().includes(search) || (device.host + "").toLowerCase().includes(search))) return false;
    if (typeFilter && device.kind !== typeFilter) return false;
    if (stateFilter === "active" && (!device.enabled || device.migration_pending)) return false;
    if (stateFilter === "migration" && !device.migration_pending) return false;
    if (stateFilter === "disabled" && device.enabled) return false;
    return true;
  });
  const cards = find("#device-cards");
  cards.replaceChildren();
  for (const device of filtered) {
    const schedule = device.frequency === "manual" ? "Manual" : label(device.frequency) + " · " + device.time;
    const statusKind = device.migration_pending ? "none" : (device.enabled ? "ok" : "warn");
    const statusText = device.migration_pending ? "Migração pendente" : (device.enabled ? "Ativo" : "Desativado");
    const latestBackup = jobs.find(job => job.device === device.id);
    const backupText = latestBackup?.result?.file
      ? label(latestBackup.result.status) + " · " + stamp(latestBackup.finished || latestBackup.created)
      : (device.migration_pending ? "Histórico indisponível · cadastro importado" : "Sem backup registrado");
    const sshJobs = state.jobs.filter(job => job.device === device.id && job.operation === "connection");
    const latestSsh = sshJobs[0];
    const sshText = latestSsh
      ? (latestSsh.state === "done" ? "SSH OK" : latestSsh.state === "failed" ? label(latestSsh.result.status) : label(latestSsh.state)) + " · " + stamp(latestSsh.finished || latestSsh.created)
      : "Sem teste SSH"; // latest evidence per device.
    const row = body.insertRow();
    const statusCell = row.insertCell();
    statusCell.append(badge(statusText, statusKind));
    [device.name, backupText, sshText, schedule].forEach(value => { row.insertCell().textContent = value; });
    const actions = row.insertCell();
    actions.className = "actions";
    const id = device.id;
    const queued = (name, operation) => button(name, () => run(operation, {id}, "Operação adicionada à fila."));
    actions.append(button("Testar SSH", () => testSsh(device), true),
      button("Backup agora", () => run("backup", {id}, "Operação adicionada à fila.")));
    const moreItems = [["Editar", () => edit(device)],
      ["Histórico", () => {find("#history-device").value = id; showHistory(); document.querySelector('.tab[data-tab="history"]').click();}],
      ["Credenciais", () => reveal(id)],
      ["Verificar último", () => run("verify", {id}, "Operação adicionada à fila.")],
      ["Testar Telegram", () => run("telegram_test", {id}, "Operação adicionada à fila.")]];
    if (state.recovery) moreItems.push(["Enviar último", () => run("send", {id}, "Operação adicionada à fila.")]);
    if (device.migration_pending) moreItems.unshift(["Validar backup local", () => run("preview", {id}, "Operação adicionada à fila.")]);
    moreItems.push([device.enabled ? "Desativar" : "Ativar", () => run("toggle", {id}, "Equipamento atualizado.")]);
    moreItems.push(["Remover", () => { if (window.confirm("Remover o cadastro de " + device.name + "?")) run("remove", {id, confirm: true}, "Equipamento removido."); }]);
    actions.append(moreMenu(moreItems));
    // Build only one responsive representation so each device has one live action menu.
    if (window.matchMedia("(max-width: 760px)").matches) {
      const card = node("div", "");
      card.className = "device-card";
      const title = node("div", device.name + " · " + label(device.kind));
      title.className = "title";
      const meta = node("div", "");
      meta.className = "meta";
      meta.append(node("span", "Estado: " + statusText), node("span", "Backup: " + backupText),
        node("span", "SSH: " + sshText), node("span", "Agendamento: " + schedule),
        node("span", "Endereço: " + device.host + ":" + device.port));
      const cardActions = node("div", "");
      cardActions.className = "actions";
      cardActions.append(button("Testar SSH", () => testSsh(device), true), button("Backup", () => run("backup", {id}, "Operação adicionada à fila.")), moreMenu(moreItems));
      card.append(title, meta, cardActions);
      cards.append(card);
    }
  }
  if (window.matchMedia("(max-width: 760px)").matches) body.replaceChildren();
  if (!filtered.length) { cells(body, ["Nenhum equipamento encontrado."]).firstChild.colSpan = 6; }
  if (!devices.length) cells(body, ["Nenhum equipamento cadastrado."]).firstChild.colSpan = 6;
  selectOptions(find("#history-device"), devices.map(device => [device.id, device.name]));
  selectOptions(find("#history-operation"), ["backup", "connection", "verify", "send", "telegram_test", "preview"].map(value => [value, label(value)]));
  selectOptions(find("#history-state"), ["queued", "running", "done", "failed"].map(value => [value, label(value)]));
  const diagnostics = find("#diagnostics");
  diagnostics.replaceChildren();
  Object.entries({"Versão do addon": state.version, "Worker": scheduler, "Banco de dados": "SQLite acessível",
    "Espaço livre": size(state.disk_free), "Chaves de host SSH": state.known_hosts ? "Arquivo presente" : "Arquivo ausente",
    "Formato dos backups": "ZIP aberto (descompactável)",
    "Migração pendente": devices.filter(device => device.migration_pending).length
  }).forEach(([key, value]) => diagnostics.append(node("dt", key), node("dd", value)));
  showHistory();
}
let sshGeneration = 0;
let sshDevice;

function sshProgress(message, nextStep = "Você pode fechar esta janela; o cadastro e o teste continuam no histórico.") {
  find("#ssh-result").textContent = message;
  find("#ssh-next-step").textContent = nextStep;
  find("#ssh-result").dataset.kind = "info";
  find("#ssh-progress").hidden = false;
  find("#ssh-inspect").hidden = true;
  find("#ssh-close").textContent = "Fechar e acompanhar depois";
}

function sshFinish(message, canInspect = false, nextStep = "") {
  find("#ssh-result").textContent = message;
  find("#ssh-next-step").textContent = nextStep;
  find("#ssh-progress").hidden = true;
  find("#ssh-inspect").hidden = !canInspect;
  find("#ssh-close").textContent = "Concluir";
}

function sshCurrent(generation) {
  return sshGeneration === generation && find("#ssh-dialog").open;
}

function sshMessage(test) {
  const status = test?.result?.status;
  const address = sshDevice.host + ":" + sshDevice.port;
  if (test?.state === "done") {
    return {
      text: "Comunicação OK com " + address + "." + (test.result.version ? " Versão RouterOS " + test.result.version + "." : ""),
      kind: "ok", inspect: false
    };
  }
  const messages = {
    chave_ssh_do_equipamento_pendente: ["O equipamento respondeu, mas ainda não confiamos na chave SSH apresentada. Verifique a impressão digital num console confiável do equipamento antes de continuar.", "warn", true],
    ssh_chave_alterada: ["A chave SSH mudou desde a última validação. Não continue antes de confirmar a mudança num console confiável do equipamento.", "warn", true],
    ssh_conexao: ["Não foi possível conectar a " + address + " após novas tentativas. Confira endereço, rota, firewall e porta SSH.", "fail", false],
    ssh_autenticacao: ["O equipamento recusou a autenticação. Confira o usuário, a senha e se a conta permite SSH.", "fail", false],
    ssh_negociacao: ["O equipamento respondeu, mas não foi possível negociar os algoritmos SSH. Confira a versão/configuração SSH do equipamento.", "fail", false],
    ssh_chave_nao_obtida: ["Não foi possível ler a chave SSH apresentada. Confira se o serviço SSH está ativo e acessível.", "fail", false],
    versao: ["A conexão SSH foi feita, mas não consegui confirmar a versão do RouterOS. Revise as permissões da conta.", "warn", false],
    dude_incompativel: ["A conexão SSH respondeu, mas o comando de verificação do The Dude falhou. Confira pacote e permissões.", "fail", false]
  };
  const [textValue, kind, inspect] = messages[status] || [
    "O teste SSH terminou sem identificar a causa com segurança (" + label(status || test?.state) + "). Veja o histórico ou tente novamente.",
    "warn", false
  ];
  return {text: textValue, kind, inspect};
}

async function watchSsh(id, job, generation, phase = "salvo") {
  let lastTest;
  const phaseText = phase === "after-save" ? "Ao cadastrar" : "No teste manual"; // phase-specific operator guidance.
  for (let attempt = 0; attempt < 120 && sshCurrent(generation); attempt += 1) {
    try {
      const test = await api("connection_status", {id, job});
      lastTest = test;
      if (!sshCurrent(generation)) return {state: "cancelled"};
      if (test.state === "done" || test.state === "failed") {
        const info = sshMessage(test);
        sshFinish(info.text, info.inspect, info.inspect
          ? "A conexão pode prosseguir somente depois de conferir a impressão digital por outra via. Se não reconhecer a chave, feche esta janela e fale com o responsável pela rede."
          : info.kind === "ok" ? phaseText + ": o cadastro e a comunicação SSH foram confirmados. Se houver problema no backup, use a ação Backup agora."
          : "O cadastro foi mantido. Corrija o item indicado, depois clique em Testar SSH; só considere pronto quando aparecer Comunicação OK.");
        find("#ssh-result").dataset.kind = info.kind; // readable final state.
        await refresh().catch(() => {});
        return test;
      }
      sshProgress(test.state === "running" ? "Acessando o equipamento e verificando autenticação SSH…" : "Cadastro salvo. Aguardando o teste SSH na fila…",
        "Você pode fechar esta janela; não clique em Salvar novamente. Consulte o resultado no Histórico."); // queue guidance.
      await new Promise(resolve => setTimeout(resolve, 1500));
    } catch (error) {
      if (!sshCurrent(generation)) return {state: "cancelled"};
      sshProgress("O cadastro foi salvo, mas não consegui consultar o andamento do teste (" + (error.message || "sem resposta") + "). O resultado ainda não está confirmado.",
        "Não cadastre de novo. Espere alguns segundos e consulte Histórico; se não houver teste SSH, clique em Testar SSH uma vez."); // avoid duplicate save.
      await new Promise(resolve => setTimeout(resolve, 2500));
    }
  }
  const info = lastTest ? sshMessage(lastTest) : {text: "O cadastro foi salvo, mas não recebi a confirmação final do teste. O resultado do teste ainda é desconhecido.", kind: "warn", inspect: false};
  if (sshCurrent(generation)) {
    sshFinish(info.text, info.inspect, "Não salve novamente. Consulte Histórico; se não houver teste SSH, clique em Testar SSH uma vez.");
    find("#ssh-result").dataset.kind = info.kind;
  }
  return lastTest || {state: "unknown"};
}

async function testSsh(device, options = {}) {
  sshDevice = device;
  const generation = ++sshGeneration;
  find("#ssh-target").textContent = device.name + " · " + device.host + " / " + device.port;
  find("#ssh-inspect").hidden = true;
  find("#ssh-renew").reset();
  find("#ssh-renew").hidden = true;
  find("#ssh-fingerprint").textContent = "";
  find("#ssh-result").dataset.kind = options.kind || "info";
  sshProgress(options.message || "Preparando teste SSH…");
  find("#ssh-dialog").showModal();
  try {
    let queued;
    if (options.job) queued = {job: options.job};
    else queued = await api("connection", {id: device.id});
    return await watchSsh(device.id, queued.job, generation, options.phase || "manual");
  } catch (error) {
    if (sshCurrent(generation)) {
      sshFinish("Não consegui iniciar o teste SSH: " + (error.message || "falha sem detalhe") + ". O cadastro pode estar salvo; atualize a lista e confira o histórico antes de tentar novamente.");
      find("#ssh-result").dataset.kind = "fail";
    }
    return {state: "failed", result: {status: error.message || "falha"}};
  }
} // end SSH test handlers.

find("#ssh-inspect").onclick = async () => {
  const generation = sshGeneration;
  find("#ssh-inspect").hidden = true;
  sshProgress("Consultando a chave pública do equipamento…");
  try {
    const result = await api("ssh_key_inspect", {id: sshDevice.id});
    if (!sshCurrent(generation)) return;
    sshFinish("Confira a chave " + result.algorithm + " antes de confirmar.");
    find("#ssh-fingerprint").textContent = result.fingerprint;
    find("#ssh-renew").hidden = false;
    find("#ssh-renew").elements.fingerprint.focus();
  } catch (error) {
    if (sshCurrent(generation)) sshFinish(error.message, true);
  }
};

find("#ssh-renew").onsubmit = async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const generation = sshGeneration;
  const id = sshDevice.id;
  const fingerprint = form.elements.fingerprint.value.trim();
  const native_password = form.elements.native_password.value;
  form.elements.native_password.value = "";
  form.hidden = true;
  sshProgress("Verificando a impressão digital e atualizando a chave…");
  try {
    const replaced = await api("ssh_key_replace", {id, fingerprint, native_password});
    if (sshCurrent(generation)) {
      form.reset();
      await watchSsh(id, replaced.job, generation);
    }
  } catch (error) {
    if (sshCurrent(generation)) {
      sshFinish(error.message);
      form.hidden = false;
    }
  }
};

find("#ssh-dialog").addEventListener("close", () => {
  if (find("#ssh-dialog").open) return;
  sshGeneration += 1;
  find("#ssh-renew").reset();
});
async function refresh() {
  state = await api("status");
  render();
}
find("#refresh").onclick = () => refresh().catch(report);
find("#new-device").onclick = () => edit();
find("#backup-all").onclick = async event => {
  const button = event.currentTarget;
  button.disabled = true;
  try {
    const result = await api("all");
    const messages = [];
    if (result.added) messages.push(result.added === 1 ? "1 backup adicionado à fila." : result.added + " backups adicionados à fila.");
    if (result.already_pending) messages.push(result.already_pending === 1 ? "1 backup já estava pendente." : result.already_pending + " backups já estavam pendentes.");
    feedback.textContent = messages.join(" ");
    await refresh();
  } catch (error) {
    report(error);
    await refresh().catch(() => {});
  }
};
find("#reorganize").onclick = () => {
  if (window.confirm("Reorganizar os horários dos equipamentos agendados a partir de 02:00?")) {
    run("reorganize", {}, "Horários reorganizados.");
  }
};
find("#device-form").onsubmit = async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const submit = form.querySelector('button[type="submit"],button:not([type])');
  const feedbackInDialog = find("#device-form .dialog-feedback");
  const device = Object.fromEntries(new FormData(form));
  const id = form.dataset.deviceId || "";
  delete device.id;
  device.enabled = form.elements.enabled.checked;
  submit.disabled = true;
  feedbackInDialog.textContent = "Validando os dados e salvando o cadastro…";
  feedbackInDialog.dataset.kind = "info";
  let saved;
  try {
    saved = await api("save", {id, device});
  } catch (error) {
    feedbackInDialog.textContent = "Não consegui salvar: " + (error.message || "erro sem detalhe") + ". Confira os campos e tente de novo.";
    feedbackInDialog.dataset.kind = "fail";
    submit.disabled = false;
    return;
  }
  const savedDevice = {...device, id: saved.id, migration_pending: false};
  form.reset();
  form.dataset.deviceId = "";
  find("#device-dialog").close();
  feedback.textContent = "Cadastro salvo. Vou testar a comunicação SSH agora; o resultado aparecerá na janela de teste.";
  const latest = await refresh().catch(error => {
    feedback.textContent = "Cadastro salvo. Não consegui atualizar a lista agora (" + (error.message || "sem resposta") + "); vou testar a comunicação com os dados cadastrados.";
    return null;
  });
  const normalizedDevice = latest?.devices.find(item => item.id === saved.id) || savedDevice;
  await testSsh(normalizedDevice, {phase: "after-save", message: "Cadastro salvo. Enfileirando o teste de comunicação SSH…"}); // save succeeded before the test begins.
};
find("#telegram").onsubmit = async event => {
  event.preventDefault();
  const form = event.currentTarget;
  if (await run("settings", Object.fromEntries(new FormData(form)), "Integração atualizada.")) form.elements.token.value = "";
};
find("#discover").onclick = async () => {
  try {
    const result = await api("discover", {token: find("#telegram").elements.token.value});
    const select = find("#chats");
    select.replaceChildren(new Option("Selecione o destino", ""), ...Object.entries(result.chats).map(([id, name]) => new Option(name + " (" + id + ")", id)));
    select.hidden = Object.keys(result.chats).length === 0;
    if (select.hidden) feedback.textContent = "Nenhum chat encontrado.";
  } catch (error) { report(error); }
};
find("#chats").onchange = event => { find("#telegram").elements.chat.value = event.target.value; };
find("#reveal-global").onclick = () => reveal("");
find("#reveal-form").onsubmit = async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const resultArea = find("#secret-result");
  const output = find("#reveal-dialog .dialog-feedback");
  const submit = form.querySelector("button");
  if (submit.disabled) return;
  submit.disabled = true;
  const generation = revealGeneration;
  const password = form.elements.native_password.value;
  form.elements.native_password.value = "";
  resultArea.replaceChildren();
  output.textContent = "";
  try {
    const result = await api("reveal", {id: revealId, native_password: password});
    if (generation !== revealGeneration || !find("#reveal-dialog").open) return;
    form.hidden = true;
    const secrets = [["Usuário SSH", result.user], ["Senha SSH", result.password],
      ["Token Telegram", result.token], ["Chat ID", result.chat]];
    for (const [name, value] of secrets) if (value) {
      resultArea.append(node("dt", name), node("dd", ""));
      resultArea.lastElementChild.append(node("code", value));
    }
    if (!resultArea.childElementCount) {
      output.textContent = revealId ? "Nenhuma credencial salva neste equipamento."
        : "Nenhum token global salvo. Para ver um token individual, use Credenciais na linha do equipamento.";
    }
  } catch (error) {
    if (generation === revealGeneration && find("#reveal-dialog").open) {
      report(error, output);
      form.elements.native_password.focus();
    }
  } finally {
    if (generation === revealGeneration) submit.disabled = false;
  }
};
find("#reveal-dialog").addEventListener("close", () => {
  if (find("#reveal-dialog").open) return;
  revealGeneration += 1;
  find("#reveal-form").reset();
  find("#secret-result").replaceChildren();
});
page.querySelectorAll("[data-close]").forEach(element => { element.onclick = () => element.closest("dialog").close(); });
page.querySelectorAll('[id^="history-"]').forEach(element => element.addEventListener("change", showHistory));
page.querySelectorAll(".tab").forEach(tab => tab.addEventListener("click", () => {
  page.querySelectorAll(".tab").forEach(item => item.classList.remove("active"));
  tab.classList.add("active");
  const selected = tab.dataset.tab;
  page.querySelectorAll(".tab-panel").forEach(panel => { panel.hidden = panel.dataset.tab !== selected; });
}));
["device-search","device-type","device-state"].forEach(id => {
  const el = find("#" + id);
  if (el) el.addEventListener("input", () => render());
  if (el) el.addEventListener("change", () => render());
});
window.addEventListener("resize", () => render());
refresh().then(() => {
  const form = find("#telegram");
  form.elements.chat.value = state.settings.chat || "";
  form.elements.limit_mb.value = state.settings.limit_mb || 10240;
  form.elements.history_days.value = state.settings.history_days || 120;
}).catch(report);
