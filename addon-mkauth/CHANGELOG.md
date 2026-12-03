# Changelog

## 0.1.0-rc.1

- Backups locais em ZIP sem chave age, validação local de equipamentos em migração pelo painel e manutenção da permissão nativa Geral → Backup.
- Executar todos mostra os pré-requisitos pendentes e informa quantos backups foram incluídos ou já estavam na fila.
- Modal de teste SSH com progresso, resultado por execução e substituição de chave local mediante confirmação da impressão digital e senha do MK-AUTH.
- Diagnóstico SSH disponível antes da ativação dos backups, com reaproveitamento de chaves de host previamente registradas para equipamentos legados compatíveis.
- Importação automática em quarentena durante a instalação e exibição de destinos Telegram individuais no resumo.
- Carregados os recursos nativos do MK-AUTH e substituída a chamada sudo do Apache por uma ponte autenticada em loopback executada pelo usuário dedicado.
- Atalho com ícone de disquete no menu Provedor, logo abaixo de Backup Telegram quando o bloco de referência está presente.
- Addon independente com cadastro, painel, diagnóstico, sessão nativa MK-AUTH, CSRF e confirmação de senha para visualizar credenciais.
- Worker serial com fila persistente, agendamento individual, histórico e CLI de contingência.
- Pipeline RouterOS 6/7 e The Dude, verificação ZIP, preservação local e criptografia age.
- Inventário e importação em quarentena para formatos conhecidos Legacy, V1/V2 e V3, prévia local e ativação condicionada.
- Integração Telegram independente, destinatário por equipamento, descoberta de chats e reenvio manual.
- Instalador e atualizador locais com snapshot administrativo, rollback e testes com dados sintéticos.
