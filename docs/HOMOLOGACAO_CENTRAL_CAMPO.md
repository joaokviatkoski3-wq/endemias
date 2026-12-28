# Homologação da Central de Campo 2.67.0

A etapa 9 reúne as mudanças de integridade dos registros, revisão
administrativa, ficha do RG, mapas, Agenda e uso offline. A versão 2.67.0
foi ativada em produção em 27/12/2026, release `2e4aa581`. A versão de
referência usada no ensaio de atualização foi a 2.66.1, release `68fc3638`.

## PE e visitas de hoje

Na 2.68.1, ativada em 28/12/2026, PE, TB, PVE e LIRAa pedem a quantidade de depósitos
tratados e a quantidade de BTI em gramas quando o agente marca “Sim”.
As duas quantidades devem ser positivas. O campo em gramas aceita casas
decimais e informa que 1 g corresponde aproximadamente a uma colher
medidora pequena, conforme orientação da equipe. No TBO, a quantidade
é lançada por categoria de depósito com tratamento informado.
O BRI mantém os campos próprios para a aplicação residual.

No PE, o sistema interpreta a opção “Não” pelo rótulo, pois o modelo do
Kobo reutiliza nessa pergunta um código de produto. A Central atribui
BTI (pó) ao registro quando há tratamento. Rascunhos da versão anterior
abrem com as perguntas e valores originais. O Kobo usa seu formulário
externo, e a mudança se aplica aos novos registros da Central.

No painel, “Visitas de hoje” soma as visitas da data já recebidas pelo
sistema, em revisão ou registradas. A aprovação muda a distribuição
sem duplicar o total. A contagem considera a data da visita. Já o indicador
de formulários recebidos usa a data de recebimento e inclui outros tipos
de ficha. Cadastro de PE e atualização de RG não contam como visitas.
Sem rede, o painel identifica a última consulta do dia e mostra a fila
local à parte. Sincronize para incluir as visitas offline no total.
O histórico e os relatórios oficiais continuam diferenciando os estados.

Para conferir em ambiente isolado, execute o teste de PE em
`tests/test_formularios_kobo.py` e `scripts/testar_integridade_campo.py`.
Verifique a reabertura de um rascunho anterior, um novo PE sem seleção
de produto, a fila offline, a sincronização e a passagem pelo aceite.

## Ensaios técnicos concluídos

| Fluxo | Resultado |
| --- | --- |
| Atualização do aplicativo | No Edge, em perfil com largura de celular, a interface da 2.66.1 guardou uma ortofoto e um rascunho BRI. Após atualizar a interface para 2.67.0 no mesmo navegador, o rascunho abriu em modo avião simulado e manteve os dados. A ortofoto foi reaproveitada sem nova requisição do lote. A base vetorial antiga foi baixada uma vez para receber a assinatura que identifica cópias reutilizáveis. O ensaio usou mosaicos sintéticos e a API da candidata. |
| Migrações PostgreSQL | Em uma transação descartável de `endemias_teste`, o esquema passou de 132 para 134 tabelas. As migrações 0068, 0069 e 0070 preservaram os quatro formulários fictícios. A ficha devolvida passou para Em revisão e o motivo anterior permaneceu no histórico. |
| Revisão administrativa | Seleção em várias páginas, edição e aceite de 32 visitas BRI fictícias. As 32 foram conferidas no destino oficial de teste. |
| RG, Agenda e mapas | Layout compacto no celular, tabela do RG em duas orientações de tablet, recuperação de rascunho, consulta offline de ruas, Agenda com feriado, mapa com ortofoto e rota de ovitrampas com GPS simulado. |
| Envio de campo | A fila permaneceu no dispositivo sem rede. O retorno da conexão gerou recebimento e atualizou o acompanhamento da produção. |
| Formulários cadastrados | As 11 definições usadas pelo catálogo interno compilaram em leitura. O ensaio de preenchimento, revisão e sincronização usou dados fictícios. |

A suíte Python ampliada registrou 210 aprovações em 212 testes. O ensaio de
instalação das definições passou ao ser repetido com a dependência Windows
disponível. O teste de acesso a uma camada do GeoVSATT por usuário indicado
retornou HTTP 403 também com o código da 2.66.1 e a mesma massa sintética.
Os ensaios de acesso offline, troca de conta e GeoVSATT offline em Node passaram.

Os ensaios com navegador usam os scripts `testar_atualizacao_central_campo.py`,
`testar_integridade_campo.py` e `testar_revisao_lote.py`, em `scripts/`. O ensaio
do banco está em `scripts/testar_migracao_central_campo.py`.

## Acesso ao piloto em celular e tablet

O endereço é [piloto.vsatt.com.br](https://piloto.vsatt.com.br/login), versão
2.67.0, com a faixa de ambiente de teste. As contas são `admin` (superadmin
exclusivo do piloto) e `campo-piloto` (agente fictício). As senhas próprias
ficam no arquivo local ignorado da instância. O piloto serve os 60.020
mosaicos reais da ortofoto AMEP 2023 a partir de uma cópia de 275 MiB. O RG
contém apenas dados fictícios, com `Localidade Ficticia`, quarteirão `0001` e
`Rua Ficticia`. As duas ovitrampas da rota de teste também são fictícias. As duas contas abriram as páginas e baixaram o
primeiro lote em HTTPS. O ensaio no Edge baixou os 235 lotes, exibiu o mapa
sem conexão e reabriu um rascunho do RG na largura de tablet. A origem
recusou o acesso à ortofoto sem login.

1. No navegador de cada aparelho, entre como `campo-piloto`. Na Central de
   Campo abra **Instalação e uso offline** e toque em **Preparar para uso offline**.
   Espere a ortofoto terminar. Cada aparelho e cada conta mantém a própria
   cópia. No Android, a instalação pode ser feita na Central ou pelo menu do
   navegador. No iPhone, use Safari e **Adicionar à Tela de Início**.
2. Ligue o modo avião e abra **Mapa de ovitrampas**. Confirme a ortofoto
   offline, aproxime, afaste e mova o mapa. Teste a **Rota fictícia do piloto**.
   Ao reconectar, use a preparação de novo e confira o reaproveitamento.
3. Ainda sem rede, abra **RG** e escolha o quarteirão `0001` de
   `Localidade Ficticia`. Preencha dois imóveis fictícios, confirme o
   salvamento e feche/reabra a Central. No tablet, confira a tabela em ambas
   as orientações. No celular, use a lista compacta. Envie uma ficha para
   revisão e reconecte para conferir o recebimento.
4. Abra a conta `admin` em outro perfil do navegador ou aparelho para
   revisar a ficha de teste. Confira a correção e o aceite no piloto.

A origem fica na estação Windows com escuta local em 5002 e entrada HTTPS
em 5003 por meio do Tunnel existente. O comando de retomada é
`python -B scripts/piloto_web.py --ortofoto <arquivo MBTiles AMEP 2023>`
na cópia de trabalho da Central. A instância guarda o banco de teste em
`.venv/piloto-campo` e preserva contas e registros nas reinicializações do
processo. O acesso fica indisponível quando a estação desliga, suspende
ou reinicia até o processo ser retomado.

## Piloto com aparelhos reais

1. **Superadmin e conta de campo de teste.** Homologar em ambiente de teste,
   com cadastro e visitas fictícios. Usar Android, tablet e iPhone se houver
   aparelhos desse tipo na equipe. Conferir a ficha do RG no tablet em pé e
   deitado e a lista compacta no celular. Testar com os agentes os rótulos,
   a ordem dos campos, o teclado, as mensagens e a retomada dos rascunhos.
2. **Grupo de 3 a 5 agentes.** Acompanhar uma jornada completa depois de
   liberar o piloto. Conferir as tarefas do dia, o diário, os avisos e a
   localização. Usar um pacote de mapa de tamanho real, interromper e retomar
   o download, fechar e reabrir a Central sem rede e trocar de versão com a
   ortofoto pronta. Conferir espaço usado e quais componentes voltam a baixar.
3. **Uma equipe.** Repetir o ciclo com a rede da rotina e verificar as
   notificações com o aplicativo fechado. Comparar os rascunhos, a fila, os
   comprovantes, os ajustes administrativos e os registros nos módulos de
   destino. Conferir o fluxo misto com Kobo para identificar duplicidades.
4. **Todas as equipes.** Ampliar após conferir que a etapa anterior concluiu
   os envios e preservou os registros e os mapas. Registrar por aparelho a
   versão, o roteiro executado, o resultado e as pendências.

Durante o piloto, conferir um envio da captura até o destino oficial em cada
atividade habilitada. Se houver perda de dados, duplicidade ou descarte de
ortofoto válida, interromper a ampliação e tratar o caso antes de retomar. Se
houver falha de aparelho ou conexão, registrar a mensagem, o estado da fila
e o resultado após reconectar, sem limpar os dados locais.

O teste em aparelhos físicos permanece pendente. O piloto isolado continua disponível para esse ensaio.

## Plano aprovado para encerramento do piloto

### Etapa 10 — Acompanhamento por aparelho

Ativada em produção na 2.68.0 em 28/12/2026, com a migração 0071.
A conferência após a ativação confirmou os 60.020 mosaicos ativos da
ortofoto de 2023 e 12 contas de campo de nível usuário criadas em 27/12
com 12 vínculos distintos a agentes ativos. A instalação em produção não
encerrou o piloto separado nem substitui a conferência dos aparelhos.

Em **Instalação e uso offline → Conferir aparelho**, o agente encontra o
código curto do navegador. Cada conta recebe uma identificação por perfil de
navegador, persistida no IndexedDB. Limpar o armazenamento gera outro código.
No **Acompanhamento de campo**, a administração pode abrir os totais por
agente e identificar os aparelhos, a versão, o horário da comunicação, a
última fila vazia confirmada e o último envio recebido. A data do filtro
seleciona os recebimentos. Os dados locais refletem o último contato de cada
aparelho. Uma conta sem informe aparece aguardando a primeira conferência.
O informe de cliente antigo fica separado dos totais quando já existem
informes com código para a conta, para evitar dupla contagem.

Os alertas destacam falhas, versões anteriores, filas a partir de 24 horas e
aparelhos sem comunicação há pelo menos 24 horas. O acesso offline continua
válido por 30 dias após a preparação ou renovação. No sino, ative os avisos
de laboratório em cada Chrome para Android. A lista de inscrições permite
desativar outro navegador da própria conta e mostra o aceite pelo serviço de
notificações. A exibição na tela bloqueada exige teste físico.

Passaram 104 testes focados. No Edge, dois perfis de navegador reproduziram
três fichas em correção no celular simulado e zero no tablet. A gestão viu
as três pendências e os alertas. O ensaio de atualização da interface 2.66.1
preservou a ortofoto de teste e o rascunho. O teste de notificações simulou
falha em um destino, repetição seletiva e remoção por conta.

### Etapa 11 — Desempenho e escala

Ensaios locais na candidata 2.68.0 com 15 contas fictícias. O script
`scripts/testar_escala_campo.py` exige cópia isolada. Executar sem argumentos
para os três lotes. Use `rapido` para apenas 100 fichas, `consulta` para
paginação, `rg` para PostgreSQL
(esquema descartável em `endemias_teste`) ou `mapa <arquivo.mbtiles>` para a
ortofoto de 2023. As medições usam clientes Flask locais e incluem leitura
das respostas. Os volumes são dos corpos das respostas sem compressão HTTP.
São observações com outras tarefas em execução, sem garantia de tempo em campo.

- **Ortofoto.** Em 141,60 s os 15 clientes receberam 60.020 mosaicos JPEG
  distintos cada, sem falhas inesperadas. Incluindo a repetição do 11º pacote
  após descarte da resposta, foram 5.404.101.360 bytes no total, cerca de
  360 MB por conta. O teste separado no Edge interrompeu a preparação com
  uma ortofoto pequena, retomou pelo reparo e abriu o mapa sem rede.
  Preparar os aparelhos no Wi-Fi e escalonar se a conexão for limitada.
- **RG.** 47.828 imóveis sintéticos em 1.412 quarteirões. Uma cópia integral
  teve 9.995.672 bytes e levou 2,48 s antes e 2,75 a 3,14 s depois.
  Com 15 consultas simultâneas sem mudança, o tempo caiu de 18,73 s para
  1,20 a 1,25 s (525 bytes somados). Após mudar uma observação, caiu de
  19,14 s para 1,29 a 1,42 s (3.656.865 bytes somados). Cada resposta
  trouxe o índice, as assinaturas e as linhas só do quarteirão alterado.
  A recomposição coincidiu com a cópia integral. Passaram também a alteração
  da localidade, a remoção do último imóvel e o reparo de uma assinatura.
  O servidor confere o conteúdo no PostgreSQL na mesma transação do índice.
  Reutiliza em memória só as assinaturas. Após reinício, recalcula as versões
  preservando o protocolo e a cópia do aparelho.
- **Revisão.** Com 1.001 fichas BRI em SQLite de teste, a primeira página
  por tipo passou de 75,7 para 19,2 ms e a consulta com data de 76,3 para
  43,6 ms. A lista reaproveita as definições dos campos por versão e evita
  resumir fichas fora da página quando dispensa filtros de conteúdo.
  A seleção continua a incluir todas as páginas. Conferidas as páginas
  1, 2, 34 e 35, inclusive a última parcial e a seguinte vazia.

| Fichas BRI | Conferência | Aceite |
| ---: | ---: | ---: |
| 100 | 0,89 s | 14,63 s |
| 500 | 4,31 s | 95,49 s |
| 1.000 | 10,97 s | 425,10 s |

Os tempos de gravação são do ensaio inicial com SQLite, em grupos de cinco,
antes do ajuste da listagem. O processamento de aceite foi mantido.
Em cada lote uma versão vencida foi recusada, as outras quatro passaram e a
repetição com versão correta registrou só a pendente. Ao final, 1.600 fichas
oficializadas e 1.600 entradas adicionais em BRI com identificadores distintos.
Uma ficha fora da data continuou pendente. No Edge, edição e aceite entre
páginas passaram com 32 registros. Após o ajuste, a repetição isolada do
lote de 100 confirmou os números e identificadores distintos, com 26,40 s
no aceite sob carga concorrente. Houve variação entre rodadas e aumento
do tempo por ficha nos lotes maiores do ensaio inicial. Medir também
o aceite em PostgreSQL antes de prever a duração operacional de grandes lotes.
O ensaio não substitui rede móvel, armazenamento em aparelhos físicos ou
conciliação dos demais diários da etapa 13.

Passaram 104 testes focados, incluindo a regressão de Minhas visitas, e
o teste de isolamento do armazenamento offline por usuário.

### Etapa 12 — Preparação da equipe

Cadastro conferido em produção em 27/12/2026. Dos 15 ACE ativos pelo cargo
de agente de combate às endemias, três já tinham acesso e 12 receberam conta
de campo. A conferência após a gravação confirmou os 15 vínculos e os 12
eventos de criação. Um agente com acesso exclusivo ao laboratório recebeu
uma conta de campo separada. A coordenação tem cargo próprio.

Material de treinamento preparado em 27/12/2026.

- [Primeiro acesso](campo/primeiro-acesso.pdf) — folha A4 com QR Code do
  [login oficial](https://endemias.vsatt.com.br/login), troca manual de senha,
  preparação e conferência do dia.
- [Manual ilustrado](campo/manual-agente.pdf) — nove páginas com telas da
  candidata 2.68.0 em ambiente isolado. Os exemplos usam contas fictícias
  e mapa simulado. A conferência do aparelho já existe em 2.67.0. A identificação
  por código depende da etapa 10.
- [Controle da equipe](campo/controle-equipe.pdf) — ficha A4 horizontal
  preenchível com 15 linhas. Guardar cada cópia diária preenchida em local
  restrito, fora do repositório. Não registrar senhas.

A troca manual em /minha-senha e um novo login passaram com conta fictícia
no Edge. O QR Code foi decodificado e o endereço oficial respondeu HTTP 200.
A ficha em branco foi conferida com preenchimento e releitura de 138 campos.

**Roteiro presencial pendente**

1. Entregar cada acesso em particular. Quem já tem conta usa a própria.
   Acompanhar o primeiro acesso e confirmar a troca das senhas provisórias
   sem pedir que os agentes revelem a nova senha.
2. Preparar cada navegador ou aplicativo no Wi-Fi. Anotar o aparelho e,
   quando disponível, o código. Sem rede, reabrir a Central, consultar RG,
   conferir a imagem da ortofoto na área e abrir o diário. Treinar envios
   fictícios apenas no piloto com a conta de teste. Reativar a conexão.
3. No retorno, comparar a fila de cada aparelho e os recebimentos do dia
   com o acompanhamento administrativo. Evitar somar recebimentos da mesma
   conta repetidos em mais de um navegador. Conferir rascunhos, falhas,
   envios em revisão e diferenças com a produção registrada. Anotar a ação
   e atribuir um responsável para cada pendência antes de encerrar.
4. Registrar a data e a cobertura real da equipe. A entrega individual,
   a troca efetiva de senhas e os testes físicos não foram confirmados.

### Etapa 13 — Homologação definitiva

Executar o roteiro acima em aparelhos reais, com 3 a 5 agentes e depois
uma equipe. Conciliar os envios com os módulos de destino, relatórios e
Kobo, incluindo registros corrigidos. Documentar os resultados e resolver
pendências antes de ampliar a rotina e desativar o ambiente de piloto.
