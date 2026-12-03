# Backup MikroTik e The Dude

**BRUNO FONTES – NETWORK CONSULTING**

Versão 0.1.0-rc.1 para revisão e homologação. O addon mantém menu, configuração Telegram, banco, cron e diretórios próprios. Consulte a [matriz de homologação](HOMOLOGACAO.md).

O acesso ao painel e às operações segue a opção **Geral → Backup** do usuário ativo no MK-AUTH. Sem destinatário age, a instalação completa gera ZIPs locais no diretório restrito do addon. A chave age é opcional para armazenamento local e exigida somente para enviar o arquivo de backup ao Telegram.

## Instalação em laboratório

Requisitos: Linux com Python 3.8+, Cryptography, Paramiko 3.2+, SQLite com funções JSON, age, cron, sudo, visudo e utilitários de administração. O MK-AUTH precisa fornecer a sessão nativa, mysqli, a permissão **perm_backup** e o esquema de autenticação observado no addon Backup Telegram.

1. Para habilitar envio de arquivos ao Telegram, gere uma identidade age na estação de recuperação, teste-a com um ZIP sintético e transfira somente os destinatários públicos para o servidor. Para uso exclusivamente local, siga para a checagem do ambiente.
2. Execute **bash backup-manager.sh --check** na réplica de laboratório. Use **--php /caminho/php** e **--web-user nome** quando o ambiente exigir. Confira também a versão do PHP do Apache e a execução sob seu perfil AppArmor.
3. Instale com **bash backup-manager.sh** para armazenamento local. Para habilitar a cifragem e o envio de arquivos ao Telegram, acrescente **--recipients /caminho/recipients.txt --recovery-confirmed**. Anote o snapshot informado. Registre as chaves de host previamente verificadas em **/etc/mka-backup-rede/known_hosts**. Para portas não padrão, use a forma **[host]:porta**. Identidades SSH de equipamento ficam em **/etc/mka-backup-rede/ssh/** com acesso restrito a root e ao grupo do worker.
4. Abra **Provedor → Backup MikroTik e The Dude**. O atalho com ícone de disquete fica logo abaixo de **Backup Telegram** quando o bloco desse addon está presente. Valide a página com usuários com e sem permissão, confira a confirmação de senha e use equipamento descartável para o teste de conexão e restauração.

**atualizar.sh** usa o mesmo instalador. Faça um snapshot da réplica ou uma cópia SQLite consistente antes de atualizar. A URL universal atualmente publicada continua servindo o instalador original. O script deste pacote pode rodar localmente ou receber **--release URL SHA256** para um tar.gz revisado com raiz **backup-mikrotik-dude**. A continuidade da URL publicada com o addon web requer publicação posterior à homologação.

Em hosts antigos, prepare Python e age em um diretório próprio administrado por root. Execute o instalador com esse Python e use **--age-bin /caminho/age**. **--panel-only** disponibiliza o painel, o atalho e o diagnóstico SSH com chaves de host conhecidas, com os backups e envios suspensos. O instalador pode reaproveitar entradas já registradas em **/root/.ssh/known_hosts** para equipamentos legados importados. Para ativar os backups, execute com o mesmo Python, o binário age e os argumentos de destinatário e confirmação de recuperação, omitindo **--panel-only**.

## Migração acompanhada

1. Em laboratório, faça snapshot e preserve uma cópia restrita de **/etc/scripts**, **/opt/backup-manager-v3**, crontabs e configurações. Consulte **python3 /usr/local/lib/mka-backup-rede/migration.py** para perfis, regras ativas e pendências. O argumento **--root /pasta/da/fixture** serve para inventário offline.
2. Após validar a ponte local, o instalador importa os cadastros compatíveis em uma transação, tanto na instalação completa quanto em **--panel-only**. Use **--stage** para repetir a importação isoladamente. Os registros entram em quarentena com os horários preservados. Formatos de cron compostos ou desconhecidos e duplicidades exigem revisão. A identificação V1/V2 é conjunta quando as assinaturas se sobrepõem.
3. Use **Validar backup local** no painel ou rode **migration.py --preview ID** para cada equipamento. O worker cria arquivos temporários no equipamento e armazena o resultado localmente. Consulte **Validação local** no histórico.
4. Depois do ensaio de restauração, desative somente as regras correspondentes aos cadastros aprovados e preserve as linhas originais. Verifique outras fontes de agendamento, como timers e agendadores externos. **migration.py --activate ID** exige arquivo de validação íntegro e recusa a ativação enquanto encontra rotinas antigas nos crons conhecidos. Repita **--activate ID** para efetivar vários cadastros em uma transação.
5. Confira o próximo horário e valide o Telegram em um destino isolado. O histórico anterior permanece nos arquivos originais. O histórico do painel começa com as operações do addon.

## CLI de contingência

Como administrador do host, chame o mesmo serviço sob o usuário dedicado. Envie JSON via stdin. Para payloads com senhas, use um arquivo de entrada restrito e evite gravar segredos no histórico do shell.

~~~sh
printf '%s\n' '{"action":"status","actor":"root"}' |
  sudo -u mka-backup-rede /usr/local/bin/mka-backup-rede
printf '%s\n' '{"action":"connection","id":"ID_DO_EQUIPAMENTO","actor":"root"}' |
  sudo -u mka-backup-rede /usr/local/bin/mka-backup-rede
~~~

Ações comuns incluem status, save, toggle, connection, backup, all, verify, settings, telegram_test, send e reorganize. A ação remove exige confirm igual a true.

## Armazenamento e recuperação

Os arquivos definitivos ficam em **/var/lib/mka-backup-rede/archives**. A fila usa o fuso do servidor e processa uma operação por tick, com bloqueio do worker. A checagem web confirma o SHA-256 do arquivo cifrado e o histórico indica o CRC do ZIP antes da cifragem. Pendências Telegram ficam protegidas para reenvio manual. Inspecione a área privada **staging** com o worker parado. Ela pode conter originais que precisam ser resgatados após uma falha de compactação ou cifragem.

Na estação offline, guarde em custódia separada a identidade de recuperação age. Mantenha a chave privada fora do servidor e do Telegram. Teste a recuperação antes de instalar.

~~~sh
umask 077
age-keygen -o identidade.txt
age-keygen -y identidade.txt > recipients.txt
age -R recipients.txt -o amostra.zip.age amostra.zip
age -d -i identidade.txt -o recuperado.zip amostra.zip.age
unzip -t recuperado.zip
~~~

Na recuperação real, transfira o arquivo cifrado por um meio autorizado, decifre-o em diretório restrito, confira a versão de origem e valide o ZIP. Ensaios de restauração devem usar equipamento compatível e descartável. Restrinja o acesso ao conteúdo descriptografado. Para recuperação do addon em si, preserve uma cópia consistente do SQLite e guarde separadamente **/etc/mka-backup-rede/credentials.key**, a chave Fernet dos campos sensíveis.

## RouterOS e The Dude

RouterOS 6 usa **/export file=...**. RouterOS 7 usa **/export show-sensitive file=...**. O worker consulta a política sensitive antes de gerar o RSC. A ausência de confirmação resulta em backup parcial com o binário, se disponível. A contagem de campos é heurística. Faça um ensaio com credenciais sintéticas PPP, RADIUS, VPN, IPsec, wireless e chaves exportáveis.

O export do RouterOS omite senhas de usuários do sistema, certificados instalados, chaves SSH e bancos The Dude e User Manager. A MikroTik recomenda recuperar o binário na versão compatível. Teste a recuperação do banco The Dude separadamente. [Exportação RouterOS](https://help.mikrotik.com/docs/spaces/ROS/pages/328155/Configuration%20Management) · [Backup binário RouterOS](https://help.mikrotik.com/docs/spaces/ROS/pages/40992852/Backup)

## Rollback

1. Em uma janela controlada, aguarde o worker e suspenda a execução do cron dedicado sem editar o conteúdo original do arquivo registrado no snapshot.
2. Execute **bash backup-manager.sh --rollback /var/backups/mka-backup-rede/install-...** para restaurar os arquivos administrativos. O rollback detecta alterações posteriores no mesmo arquivo e pede reconciliação.
3. Em rollback de migração, suspenda a nova rotina antes de restaurar somente as regras antigas correspondentes. Verifique duplicidades.
4. Preserve SQLite, chaves, arquivos cifrados e staging. A reversão administrativa conserva esses dados.

## Testes

~~~sh
python3 -m unittest discover -s tests -v
php -l web/index.php
node --check web/app.js
bash -n backup-manager.sh
bash -n atualizar.sh
~~~
