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
  ssh_conexao: "Falha de conexão SSH", transferencia: "Falha de transferência",
  telegram_api: "Falha na API do Telegram", geracao: "Falha de geração", integridade: "Falha de integridade",
  espaco: "Espaço insuficiente", senha_incorreta: "Senha incorreta.",
  chave_de_recuperacao_pendente: "Cadastre a chave pública age para liberar os backups e os envios.",
  chave_ssh_do_equipamento_pendente: "Chave SSH do equipamento ainda não validada.",
  limite_de_tentativas: "Limite de tentativas atingido. Aguarde cinco minutos."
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
function button(name, click) {
  const element = node("button", name);
  element.type = "button";
  element.className = "secondary";
  element.addEventListener("click", click);
  return element;
}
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
  if (device) {
    for (const [key, value] of Object.entries(device)) {
      const field = form.elements.namedItem(key);
      if (!field || key === "password" || key === "token") continue;
      if (field.type === "checkbox") field.checked = value;
      else field.value = value;
    }
  }
  find("#device-dialog").showModal();
}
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
  const scheduler = !state.recovery ? "Aguardando chave de recuperação" :
    (Date.now() / 1000 - state.heartbeat < 180 ? "Ativo" : "Sem sinal recente");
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
  const body = find("#devices");
  body.replaceChildren();
  for (const device of devices) {
    const schedule = device.frequency === "manual" ? "Manual" : label(device.frequency) + " · " + device.time;
    const row = cells(body, [device.name, label(device.kind), device.host + " / " + device.port, schedule,
      device.migration_pending ? "Migração pendente" : (device.enabled ? "Ativo" : "Desativado")]);
    const actions = row.insertCell();
    actions.className = "actions";
    const id = device.id;
    const queued = (name, operation) => button(name, () => run(operation, {id}, "Operação adicionada à fila."));
    actions.append(button("Editar", () => edit(device)), queued("Testar SSH", "connection"),
      button("Histórico", () => {find("#history-device").value = id; showHistory(); find("#history-device").focus();}),
      button("Credenciais", () => reveal(id)));
    if (!device.migration_pending) {
      actions.append(queued("Backup agora", "backup"), queued("Verificar último", "verify"),
        queued("Testar Telegram", "telegram_test"), queued("Enviar último", "send"),
        button(device.enabled ? "Desativar" : "Ativar", () => run("toggle", {id}, "Equipamento atualizado.")));
    }
    actions.append(button("Remover", () => {
      if (window.confirm("Remover o cadastro de " + device.name + "? Os backups existentes serão preservados.")) {
        run("remove", {id, confirm: true}, "Equipamento removido.");
      }
    }));
  }
  if (!devices.length) cells(body, ["Nenhum equipamento cadastrado."]).firstChild.colSpan = 6;
  selectOptions(find("#history-device"), devices.map(device => [device.id, device.name]));
  selectOptions(find("#history-operation"), ["backup", "connection", "verify", "send", "telegram_test", "preview"].map(value => [value, label(value)]));
  selectOptions(find("#history-state"), ["queued", "running", "done", "failed"].map(value => [value, label(value)]));
  const diagnostics = find("#diagnostics");
  diagnostics.replaceChildren();
  Object.entries({"Versão do addon": state.version, "Worker": scheduler, "Banco de dados": "SQLite acessível",
    "Espaço livre": size(state.disk_free), "Chaves de host SSH": state.known_hosts ? "Arquivo presente" : "Arquivo ausente",
    "Destinatário de recuperação": state.recovery ? "Arquivo presente" : "Arquivo ausente",
    "Migração pendente": devices.filter(device => device.migration_pending).length
  }).forEach(([key, value]) => diagnostics.append(node("dt", key), node("dd", value)));
  showHistory();
}
async function refresh() {
  state = await api("status");
  render();
}
find("#refresh").onclick = () => refresh().catch(report);
find("#new-device").onclick = () => edit();
find("#backup-all").onclick = () => run("all", {}, "Backups adicionados à fila.");
find("#reorganize").onclick = () => {
  if (window.confirm("Reorganizar os horários dos equipamentos agendados a partir de 02:00?")) {
    run("reorganize", {}, "Horários reorganizados.");
  }
};
find("#device-form").onsubmit = async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const device = Object.fromEntries(new FormData(form));
  const id = device.id;
  delete device.id;
  device.enabled = form.elements.enabled.checked;
  try {
    await api("save", {id, device});
    form.reset();
    find("#device-dialog").close();
    feedback.textContent = "Equipamento salvo.";
    await refresh();
  } catch (error) {
    report(error, find("#device-form .dialog-feedback"));
  }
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
    const secrets = [["Senha SSH", result.password], ["Token Telegram", result.token]];
    for (const [name, value] of secrets) if (value) {
      resultArea.append(node("dt", name), node("dd", ""));
      resultArea.lastElementChild.append(node("code", value));
    }
    if (!resultArea.childElementCount) output.textContent = "Nenhuma credencial salva.";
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
refresh().then(() => {
  const form = find("#telegram");
  form.elements.chat.value = state.settings.chat || "";
  form.elements.limit_mb.value = state.settings.limit_mb || 10240;
  form.elements.history_days.value = state.settings.history_days || 120;
}).catch(report);
