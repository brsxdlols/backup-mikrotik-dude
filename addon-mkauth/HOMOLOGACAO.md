# Relatório de homologação local

**BRUNO FONTES – NETWORK CONSULTING**

Backup MikroTik e The Dude — 0.1.0-rc.1 — 03/12/2026

## Escopo e fontes

- Repositório Backup Manager, main no commit 48b075b34f8b125d02257da772feea14a9db578e e v3-beta no commit c1e0136c437e2629c6fa834c1cdd6e73c73ef305. A revisão técnica concentrou-se nos formatos de cron e cadastro, exportação, histórico, caminhos de instalação, retenção e fluxo de atualização. Os formatos de histórico dos scripts antigos ficaram fora da importação.
- Addon Backup Telegram, referência local identificada como v1.6.1. A revisão de integração usou sessão nativa, perm_backup, consulta preparada, confirmação de senha, CSRF, marcação de menu, detecção PHP e estratégia de permissões. O novo addon usa dados, worker e destinos próprios.
- Execução local no Windows com dados sintéticos e validação do painel no Devuan 3 da Paulo Telecom. As rotinas anteriores foram preservadas. Os testes usaram respostas Telegram simuladas.

## Resultados

| Verificação | Resultado |
| --- | --- |
| Suíte Python | 19 testes aprovados |
| Atalho em Provedor | Inclusão após Backup Telegram e atualização sem duplicação validadas com uma amostra do menu |
| Legacy, Manager e V3 | Amostras sintéticas reconhecidas, incluindo IPv6 e horários |
| Cron duplicado e comando composto | Duplicidade sinalizada e linha perigosa recusada |
| Importação interrompida | Transação revertida após falha injetada, reexecução sem registros duplicados |
| Ativação condicionada | Recusada com rotina ativa ou validação ausente |
| Falhas SSH e SCP | Três tentativas testadas com dependências simuladas e estado parcial após falha de um artefato |
| Export incompleto | Detectados marcador de erro e continuação truncada |
| Export V7 | Comando sensível e ausência de fallback em teste simulado |
| Compactação e preservação | CRC do ZIP e limpeza remota após preservação validados com dados sintéticos |
| Telegram | Resposta JSON negativa recusada, arquivo cifrado mantido após falha simulada, alerta repetido limitado e recuperação anunciada |
| Cifragem age v1.2.1 | Recuperação de amostra sintética e recusa de arquivo truncado |
| Rollback do instalador | Arquivo anterior restaurado e arquivo novo removido com falha injetada. A escrita atômica POSIX foi simulada no teste Windows |
| PHP 7.1.33 e 8.0.30 | Sintaxe da página validada com ambos os binários |
| JavaScript | Sintaxe validada com Node.js |
| Devuan 3 da Paulo Telecom | Runtime privado e painel instalados. Consulta de status validada por HTTPS no Apache sob AppArmor em modo enforce, atalho confirmado em Provedor e agendamentos de backup do addon suspensos |

## Pendências para aprovação

- Instalação do zero, atualização idempotente e rollback real sob Linux. Homologar MK-AUTH 25.04 e 26.03 em físico, VM e LXC. Verificar autorização, sessão, senha nativa, CSRF, PHP web, AppArmor e execução do cron enquanto o painel está fechado.
- Teste com RouterOS 6/7 e The Dude em laboratório. Exercitar SCP, permissões de host e grupo, crescimento de arquivos, versões específicas, perda de conexão e falha de energia. Comparar campos sensíveis esperados em uma configuração conhecida e realizar recuperação real com o binário e a base The Dude. A RC trata a contagem de campos como indicativa.
- Homologar Legacy, V1/V2 e V3 com cópias sanitizadas representativas. O corte das rotinas antigas é supervisionado. Histórico legado, cron não reconhecido, rotinas indiretas e timers exigem análise adicional.
- Verificar Telegram em destino próprio de teste durante homologação autorizada, incluindo avisos de falha e normalização, agrupamento de alertas repetidos, permissões e reenvio manual. A coleta automática de staging abandonado permanece pendente.
- Revalidar latência com vários equipamentos, execução sob AppArmor e recuperação após encerramento abrupto do host. A cota atual é preventiva e pode ser ultrapassada pelo tamanho de um backup individual.
- Confirmar coexistência em réplica equivalente à Paulo Telecom. Validar que a rotina existente continua operando durante o inventário e a quarentena, que a configuração do Backup Telegram se mantém íntegra e que o corte produz um único agendamento efetivo por equipamento.

A revisão e a homologação em réplica precedem qualquer publicação na main ou instalação em produção.
