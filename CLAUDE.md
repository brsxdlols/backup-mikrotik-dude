# Backup MikroTik e The Dude — passagem do projeto para o Claude

**BRUNO FONTES – NETWORK CONSULTING**

Assuma o desenvolvimento do addon independente da Paulo Telecom. O operador deve conseguir cadastrar equipamentos, configurar destinos, resolver falhas, acompanhar backups e concluir a migração pelo navegador. Use a CLI para instalação e contingência. A prioridade é que alguém de plantão consiga identificar qual backup falhou, entender a causa e agir na mesma tela.

## Ponto de partida

Abra o diretório **addon-mkauth/** do pacote. O repositório é https://github.com/brsxdlols/backup-mikrotik-dude e a branch de homologação é **addon-mkauth-backup-rede**. Confira a revisão mais recente antes de integrar. O pacote contém a cópia local da revisão que separou o diagnóstico SSH do cron e ampliou a visualização de credenciais. As mudanças visuais e a divisão de arquivos descritas abaixo são o próximo trabalho.

O painel está instalado na Paulo Telecom, MK-AUTH 25.03, Devuan 3, PHP 7.1, com runtime Python privado. O menu é **Provedor → Backup MikroTik e The Dude**. Preserve a integração com o cabeçalho e rodapé nativos, a identidade azul-marinho do Backup Telegram e o isolamento dos dados entre os addons.

Os quatro cadastros importados são dois RouterOS e dois The Dude. Os crons antigos ainda executam os backups. A captura de Telegram mostra duas entregas RouterOS e uma The Dude. O quarto equipamento depende de comprovação individual. O addon importou os quatro destinos individuais. A homologação ainda precisa validar a restauração e a troca dos agendamentos. Preserve as rotinas existentes durante a revisão.

No último diagnóstico conjunto, dois testes SSH passaram, um ficou pendente de chave conhecida e outro falhou na conexão. O código já tem modal de teste, renovação com conferência da impressão digital, confirmação de senha do MK-AUTH e fila de diagnóstico independente do cron de backups. Reaproveite esses recursos e revise se o painel acompanha o resultado de cada equipamento até o fim.

## Como quero a tela

Use a largura útil da página, com margens laterais adaptáveis e estilos restritos ao addon. No desktop, mantenha os botões principais em uma única linha por equipamento. Quando o espaço for menor, mova ações secundárias para **Mais**. No celular, transforme as linhas em cartões com dados e botões legíveis. Use o mesmo padrão nos modais.

~~~
Backup MikroTik e The Dude                            Atualizar
Visão geral    Equipamentos    Histórico    Telegram    Configurações

Último backup válido       Falhas abertas       Chaves SSH pendentes
Próxima execução           Espaço local         Entregas pendentes

Equipamentos                        Adicionar   Executar todos   Horários
Buscar por nome ou IP…              Tipo ▾       Situação ▾

Estado   Equipamento         Último resultado        Próximo     Ações
● OK     MikroTik · Borda    Hoje 05:00 · 2/2 partes Amanhã 05h  Testar SSH   Backup   Mais ▾
● Chave  The Dude · Centro   Chave alterada          Em revisão  Reparar SSH          Mais ▾
● Erro   MikroTik · POP      Porta recusada          Amanhã 06h  Diagnosticar         Mais ▾
~~~

Os nomes, horários e resultados do desenho são ilustrativos. Use dados do servidor. Ordene por falhas que exigem ação e permita ordenar por nome, data ou status. O menu **Mais** reúne edição, credenciais, histórico, integridade, ativação e remoção com confirmação. Faça o nome do equipamento abrir os detalhes. Use cabeçalhos em azul-marinho, textos auxiliares em cinza, uma ação principal azul e ações secundárias discretas. Use texto e ícone junto com a bolinha para quem tem dificuldade em distinguir cores.

### Regras dos indicadores

| Sinal | Quando mostrar | O que o operador pode fazer |
| --- | --- | --- |
| Verde · Backup concluído | Último backup aplicável gerado, validado e entregue a todos os destinos exigidos, dentro do prazo esperado | Consultar arquivo, histórico e horário |
| Laranja · Chave SSH | Chave do servidor ausente ou divergente | Conferir e reparar a chave |
| Vermelho · Falha | Falha de rede, conexão recusada, autenticação, geração, transferência, integridade ou entrega | Mostrar etapa e causa comprovada, com ação de correção |
| Cinza · Sem validação | Cadastro novo, desativado, migração pendente ou ausência de evidência recente | Validar localmente ou consultar a rotina antiga |

Mostre separadamente a situação do último backup, do último teste SSH e do agendamento. Um teste SSH bem-sucedido não confirma um backup. Uma falha SSH de hoje deve aparecer mesmo quando o backup de ontem foi entregue. Preserve a data do último sucesso junto com a falha mais recente. Para registros importados, identifique claramente a origem da informação. Mostre **Agendado pelo sistema antigo** quando houver uma regra ativa comprovada. Use **Histórico indisponível** quando faltar evidência. Em backups parciais ou atrasados, mostre o motivo em destaque. Credenciais não verificadas exigem aviso próprio, mesmo com ZIP íntegro.

### Diagnóstico e reparo SSH pela web

1. **Testar SSH** abre o modal e acompanha a execução pelo ID. Mostre fila, conexão, autenticação e resultado. Inclua endereço, porta, motivo, tempo decorrido, **Tentar novamente** e **Concluir**. A janela deve poder fechar sem perder a operação.
2. Diferencie falha de DNS, rede sem rota, host inacessível, timeout, porta recusada, negociação SSH incompatível, usuário ou senha recusados, permissão insuficiente e chave de host divergente. Um timeout sozinho permite sugerir verificação de firewall ou rota. Preserve a incerteza quando o sistema não identifica a causa.
3. Em erro de chave, ofereça **Reparar chave SSH**. Localize o registro exato por endereço e porta. Mostre as impressões digitais antiga e apresentada, o algoritmo e todos os cadastros que compartilham o destino. Para chave inédita ou alterada, peça conferência independente e senha do usuário do MK-AUTH. Releia a chave apresentada antes de salvar. Se ela mudar durante a confirmação, interrompa a alteração.
4. Substitua a associação verificada em uma transação, guarde a referência anterior para reversão e repita o teste automaticamente. Uma chave confiável coincidente permite resolver um registro duplicado ou obsoleto de forma automática. Nunca aceite silenciosamente uma chave desconhecida, apague o arquivo de confiança inteiro ou altere chaves do equipamento remoto. A renovação deve afetar apenas o addon e o destino confirmado.
5. Se a falha for de autenticação, abra **Editar acesso SSH**. Guarde a senha anterior quando o campo estiver vazio. Ao salvar, teste outra vez e registre o resultado sem qualquer segredo.

### Configuração pelo navegador

- **Equipamentos** — nome, tipo, IP ou hostname, porta, usuário, senha ou identidade SSH, destino individual, horário, periodicidade, armazenamento, retenção, observações e ativação. Abra o histórico filtrado diretamente na linha.
- **Telegram** — token e chat globais ou individuais, busca de chats, teste autorizado, limites, progresso de entrega, reenvio de pendências e instruções de restauração. Identifique claramente quando o cadastro usa o destino individual. Preserve o token e o chat do outro addon.
- **Migração** — inventário, cadastros em revisão, prévia de validação local por equipamento, resultado, rotina antiga correspondente e confirmação de ativação. Preserve os horários, evite duplicidade e permita rollback. A transição atual exige intervenção de administrador na CLI. O objetivo é torná-la acessível pelo painel com uma operação privilegiada estritamente delimitada, auditada e reversível.
- **Histórico e diagnóstico** — filtros por período, equipamento, operação e resultado, tamanho, duração, etapa da falha, pendências de envio, espaço ocupado e saúde do worker. Mostre mensagens legíveis em português. Apresente o resultado da ação no local em que ela foi iniciada.
- **Acesso** — respeite a opção **Geral → Backup** para o usuário ativo no MK-AUTH em cada requisição. Para visualizar credenciais e trocar a chave de host, confirme a senha do usuário logado. Preserve CSRF, auditoria, limite de tentativas, consultas preparadas, isolamento do worker e AppArmor. A confirmação deve limpar a senha digitada e manter o resultado visível até fechar o modal.

## Arquivos grandes e Telegram

O código desta entrega interrompe o envio acima de **49.000.000 bytes** em **telegram.py**. O uso de multipart/form-data na chamada HTTP transporta um único arquivo. A divisão automática em vários documentos ainda precisa ser implementada. A versão atual aceita ZIP local sem exigir age e restringe o envio de arquivos pelo Telegram aos arquivos cifrados. Mantenha essa política até uma decisão explícita sobre o envio de ZIP aberto. Deixe o modo de armazenamento efetivo claro no formulário e na confirmação.

1. Gere e valide os artefatos antes do envio. Compacte em ZIP, teste o CRC, calcule SHA-256 e aplique a cifragem quando configurada. Divida o arquivo final em blocos de tamanho seguro usando leitura em fluxo com memória limitada.
2. Consulte o limite aplicável ao destino. Arquivos que couberem seguem em uma única mensagem. Se a API rejeitar o tamanho, reduza o bloco e recalcule o plano com identificação de versão. Preserve partes e mensagens já confirmadas de modo que o operador consiga identificar qual conjunto é válido.
3. Nomeie as partes em ordem, por exemplo **backup-ID.zip.age.part001**, **part002** e assim por diante. Mostre **Enviando parte 2 de 5**, percentual por bytes, tamanho total e equipamento. Gere um manifesto com ordem, tamanhos, hash de cada parte e hash final. Inclua instruções de remontagem, verificação e recuperação para Windows e Linux.
4. Grave o estado por arquivo, parte e destino. Após reiniciar o worker, retome as partes pendentes. Em falhas temporárias ou limite de requisições, respeite o intervalo de nova tentativa. Em timeout com resultado incerto, sinalize a dúvida sobre a entrega para evitar duplicação silenciosa. Se faltar permissão, retenha o original e permita corrigir o destino pelo painel.
5. Registre sucesso somente depois de confirmar a resposta JSON da API para todas as partes e o manifesto. Mantenha o arquivo completo protegido enquanto houver pendências. A retenção deve respeitar esse estado. Evite que novos backups apaguem um arquivo que ainda precisa ser enviado.

## Mapa para iniciar a implementação

| Arquivo | Responsabilidade |
| --- | --- |
| web/index.php | Sessão, permissão, CSRF, reautenticação, marcação e API web |
| web/app.js e web/app.css | Indicadores, tabela, histórico, modais e responsividade |
| service.py | SQLite, fila, agendador, estado por equipamento, credenciais, retenção e entregas |
| transport.py | Conexão SSH, validação da chave de host, RouterOS 6/7, The Dude, transferência e ZIP |
| telegram.py | Cliente HTTPS, resposta da API e limite atual de tamanho |
| migration.py e installer.py | Inventário, importação, quarentena, implantação e rollback |
| tests/test_addon.py | Testes de regressão com dados sintéticos |

Mantenha o comando de exportação do RouterOS 6 compatível e o **show-sensitive** do RouterOS 7 sem fallback silencioso. Preserve o binário e o RSC disponíveis em falhas parciais. A conferência de campos sensíveis é indicativa. A restauração em laboratório continua sendo a validação operacional.

## Critérios para homologar

- Simular quatro cadastros com dois tipos no mesmo endereço e porta. Confirmar que o diagnóstico, os horários, as credenciais e os resultados ficam associados ao cadastro correto. Verificar em desktop e celular, com zoom de 100% e 125%.
- Testar chave ausente, chave divergente, chave alterada durante a confirmação, autenticação recusada, conexão recusada, falta de rota e timeout. Conferir o estado anterior após falha na gravação. Validar acesso negado para usuário sem permissão tanto por URL quanto por POST.
- Usar arquivos sintéticos logo abaixo, no limite e acima do limite de envio, um arquivo com mais de dez partes, uma parte corrompida, interrupção no meio do envio, HTTP 413, 429, 5xx, falta de espaço e reinício. Remontar e comparar o SHA-256 do arquivo original. Simular o Telegram durante essa fase.
- Executar a suíte Python, verificar o JavaScript e validar o PHP 7.1 e 8.0. Homologar em Linux com o Apache e o AppArmor reais. Diferenciar resultados de simulação, testes locais e testes autorizados no servidor.
- Trabalhar na branch de homologação e preservar a main até aprovação. O projeto está em uso com rotinas legadas. A ativação de novos horários, a desativação das rotinas antigas e o envio real de arquivos ou mensagens a terceiros exigem autorização específica para a etapa correspondente. Dados reais e segredos ficam fora do repositório e do material compartilhado.
