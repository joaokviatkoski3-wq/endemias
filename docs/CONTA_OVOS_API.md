# Integracao privada com a API Conta Ovos

## Documento de referencia da API

O contrato externo fornecido pelo usuario esta preservado em
`docs/CONTA_OVOS_API_REFERENCIA.md`. Este arquivo continua sendo o registro do
estado da integracao no Endemias; a referencia externa pode mudar e deve ser
confrontada com este estado antes de implementar novos endpoints.

Estado atualizado em 17/09/2026: fundacao, sincronizacao GET, fila local das
leituras do laboratorio e fundacao GET do cadastro remoto de ovitrampas estao
implementadas; credencial protegida, escopo privado, idempotencia real e semana
epidemiologica foram validados. A pagina operacional Ovitrampas concentra os
dados visiveis e possui sincronizacao GET dos espelhos para administradores e
envio supervisionado por lote via `/postcounting`. A antiga central de consulta
`/conta-ovos` foi retirada por duplicidade; a pagina `/conta-ovos-sispncd`
permanece independente para TBO e SisPNCD.

A preferencia operacional atual e ampliar e usar primeiro a **leitura local do
espelho**, nao escrever na API. A primeira sincronizacao real do cadastro remoto
de ovitrampas ainda aguarda autorizacao operacional. Leia tambem
`docs/ESTADO_ATUAL_PROJETO.md` para a prioridade vigente antes de iniciar lote.

## Regras de seguranca

- A chave nunca entra no Git, no PostgreSQL, em argumento de processo ou em
  log.
- O arquivo padrao e `C:\ProgramData\Endemias\contaovos.key`, com ACL apenas
  para `SYSTEM` e Administradores.
- A chave e solicitada com `Read-Host -AsSecureString` e gravada por troca
  atomica.
- A API exige `key` na query string. O cliente nunca publica a URL final em
  mensagens de erro.
- A suite define `ENDEMIAS_TEST_BLOCK_CONTAOVOS_NETWORK=1`; sem transporte
  falso injetado, o cliente recusa qualquer chamada real.
- Nao existe sandbox documentado. Testes automatizados nunca usam a chave.

## Configuracao e validacao supervisionada

Execute como administrador:

```text
configurar_contaovos.bat
```

O configurador:

1. solicita a chave em entrada mascarada;
2. protege o arquivo para `SYSTEM` e Administradores;
3. cria uma tarefa agendada temporaria com nome aleatorio;
4. executa como `SYSTEM` uma unica consulta `GET /lastcounting?page=1`;
5. confirma que todos os registros retornados pertencem ao codigo municipal
   `4100400` e ao estado `PR`;
6. grava apenas o resultado sanitizado em
   `C:\ProgramData\Endemias\contaovos_status.json`;
7. remove a tarefa temporaria e seu arquivo de retorno.

O endpoint de validacao nao envia, altera ou exclui dados. A chave recebida
possui formato diferente dos 45 caracteres alfabeticos descritos na
documentacao; por isso o formato nao e rejeitado localmente. A aceitacao pela
API e o escopo retornado sao a verificacao autoritativa.

## Componentes do lote

- `app_core/contaovos_credencial.py`: localiza e le a chave protegida.
- `app_core/contaovos_client.py`: cliente GET, timeout, respostas defensivas,
  tentativas limitadas para rede/HTTP 500 e mascaramento.
- `app_core/contaovos_health.py`: le e grava somente o status sanitizado.
- `app_core/contaovos_integracao.py`: schema dual de cursor e execucoes.
- `scripts/verificar_contaovos.py`: prova supervisionada de autenticacao e
  escopo.
- `scripts/configurar_credencial_contaovos_system.ps1`: instalacao da chave.
- `scripts/testar_credencial_contaovos_system.ps1`: prova real como `SYSTEM`.
- Central do Sistema: mostra configuracao, ultima verificacao e escopo, sem
  consultar a API durante o carregamento da pagina.

## Schema inicial

`migrations/postgresql/0002_integracao_contaovos.sql` cria:

- `contaovos_sync_cursor`: um cursor por fluxo, com IDs remotos como `text`;
- `contaovos_execucoes`: historico sanitizado de execucoes.

As filas de contagens e visitas nao pertencem a este lote. Elas serao tabelas
especificas por dominio, com FKs e estados de recuperacao, antes das primeiras
escritas remotas.

`migrations/postgresql/0003_contaovos_sync_lock.sql` acrescenta ao cursor o
token e o instante da execucao corrente. A aquisicao e atomica nos dois bancos;
uma trava abandonada pode ser retomada depois de 30 minutos, e a execucao
interrompida fica registrada como erro sanitizado.

## Sincronizacao GET das contagens

`app_core/contaovos_sync.py` pagina `/lastcounting`, valida o municipio em cada
item, normaliza o identificador da ovitrampa com a mesma regra do modulo
Ovitrampas e grava por `counting_id` na tabela historica ja alimentada pelo CSV.
A leitura de todas as paginas termina antes da primeira escrita local. Se o
limite de 100 paginas for atingido, nenhuma contagem e gravada e o operador deve
informar um intervalo de datas menor.

O endpoint privado documentado nao aceita filtro por `counting_id`. Portanto o
ID remoto funciona como cursor, chave idempotente e detector de novos itens,
mas nao e enviado como parametro inventado. A paginacao pode ser completa ou
limitada por `date_start`/`date_end`. O importador CSV permanece disponivel.

O comando supervisionado e `sincronizar_contaovos.bat`. No modo rotineiro ele
consulta os ultimos 45 dias, com sobreposicao; a reconciliacao anual permanece
como escolha deliberada para conferir o ano corrente inteiro e agora divide o
periodo em meses, pois o ensaio real encontrou mais de 100 paginas no ano.
Primeiro o script consulta todos os periodos sem alterar o banco; somente depois
de confirmacao humana repete as consultas e atualiza o historico local. A
operacao e exclusivamente GET na API.

Quando a resposta de `/lastcounting` trouxer apenas `ovitrap_website_id`, o
sincronizador resolve esse ID interno pelo espelho publico do cadastro
(`contaovos_registro_ovitrampas`) e grava o respectivo `ovitrap_group_id`.
Assim, o ID interno do site nunca e confundido com o numero cadastral da
ovitrampa. Registros sem correspondencia segura sao ignorados e reportados,
sem impedir a atualizacao das demais contagens.

Zeros a esquerda continuam preservados no identificador persistido. Para
comparar a API com o cadastro local, uma chave separada ignora apenas essa
variacao. Quando ha exatamente um cadastro correspondente, o historico usa o ID
local existente; duas variantes locais equivalentes interrompem o lote como
ambiguidade, sem gravacao parcial.

Em 03/08/2026, `0002` e `0003` foram aplicadas nos bancos `endemias` e
`endemias_teste`. O ensaio PostgreSQL temporario passou e a reconciliacao real
de 2026 processou 5.383 contagens: 1.452 inseridas e 3.931 atualizadas. A
repeticao dos ultimos 45 dias terminou com 1.108 itens sem alteracao e cursor
`3569727`, comprovando a idempotencia no ambiente oficial.

## Fila local das leituras do laboratorio

`migrations/postgresql/0004_contaovos_fila_contagens.sql` e
`app_core/contaovos_fila.py` preparam uma linha de fila para cada item concluido
do laboratorio. A fila guarda estado, tentativas, ID remoto, erro sanitizado e
SHA-256 do payload esperado. O payload nao e enviado neste lote.

A preparacao bloqueia o lote inteiro antes da primeira escrita quando falta
coordenada, quando a ocorrencia nao possui mapeamento seguro ou quando um item
ja confirmado foi alterado. O codigo remoto e derivado por inversao de
`ovitrampas.CONTA_OVOS_OCORRENCIAS`; o laboratorio continua limitado aos oito
codigos que possuem correspondencia conhecida. Leituras iguais no historico
GET ficam `confirmado`, ausentes ficam `pendente` e divergencias ficam `erro`.
Uma tentativa futura interrompida nunca volta automaticamente a pendente sem
reconciliacao.

O botao **Preparar e conferir** na administracao de Ovitrampas apenas grava e
reconcilia a fila local. O fluxo manual **Marcar envio manual** permanece como
contingencia. `scripts/verificar_semanas_contaovos.py` compara por GET os campos
brutos `date/year/week` da API com o algoritmo local; essa prova supervisionada
e condicao para qualquer lote posterior que habilite `/postcounting`.

O lote foi aprovado sem achados e integrado no merge `c81b6aa`. A migracao
`0004` foi aplicada nos bancos `endemias_teste` e `endemias`. O ensaio isolado
da fila passou sem alterar a tabela publica. A prova real percorreu 5.405
contagens brutas de 2026 por GET e encontrou zero divergencias entre
`date/year/week` remotos e o algoritmo epidemiologico local.

## Fundacao GET do cadastro remoto de ovitrampas

`app_core/contaovos_registro.py` mantem um espelho local separado,
`contaovos_registro_ovitrampas` (migracao `0005`), do endpoint publico
`getmunicipalityovitrapspublic`. Esse endpoint e publico: nao exige `key`, ao
contrario de `lastcounting`. A fundacao pagina ate lista vazia ou o limite de
100 paginas, valida municipio/estado de cada registro e so escreve depois de
validar tudo, com upsert atomico por `ovitrampa_id_remoto` (zeros a esquerda
preservados, como devolvido pela API).

A tabela guarda somente campos remotos (coordenadas, `ovitrap_id` interno,
media de ovos, IDs de grupo/bloco/usuario remotos, instante de sincronizacao).
Responsavel, telefone e demais complementos continuam exclusivos de
`ovitrampas_armadilhas` e não são sobrescritos por este sincronizador.
A reconciliacao entre ID remoto e ID local usa a mesma chave de
comparacao ja homologada em `ovitrampas.chave_comparacao_ovitrampa_id`.

`scripts/sincronizar_registro_ovitrampas_contaovos.py` continua sendo o comando
supervisionado para ensaios e operacao de linha de comando, com confirmacao
explicita e banco padrao `endemias_teste`. A pagina operacional Ovitrampas
tambem oferece ao administrador a sincronizacao conjunta dos espelhos, sempre
por GET e com auditoria local. A migracao `0005` foi aplicada e o ensaio
PostgreSQL temporario passou sem alterar tabelas publicas.

Na candidata de sincronização de coordenadas, a ação da página também atualiza
o cadastro local quando o ID possui correspondência única e as coordenadas
remotas são válidas. As alterações entram no histórico da armadilha. IDs
ambíguos, coordenadas inválidas e edições concorrentes aparecem como pendências.
O comando de sincronização do espelho mantém seu comportamento anterior.
Esta funcionalidade está em desenvolvimento e ainda depende de homologação.

Em 16/12/2026, o ensaio com PostgreSQL 18 em servidor temporário e banco
`endemias_teste` validou a atualização de coordenadas vazias, o histórico e
a repetição sem nova alteração. Com dados fictícios, os testes verificaram
que o GeoVSATT e o pacote da Central retornam a posição atualizada. Um ensaio
no Chrome verificou a substituição e leitura offline do pacote no IndexedDB,
com servidor e service worker simulados. A exibição visual e o uso offline
em aparelho de campo continuam pendentes de homologação.

## Integracao visivel em Ovitrampas

A pagina `/ovitrampas` mostra os dados operacionais de interesse: Leituras e
Monitoramento usam o espelho API, Laboratorio enriquece laboratorista/data da
leitura/ocorrencia, Armadilhas preserva o cadastro local, Diarios preservam
responsaveis e telefones, e Calendario permanece como base das datas. A
sincronizacao dos espelhos e o envio supervisionado continuam nas rotas da
pagina `/ovitrampas`; a interface nao consulta a API em cada carregamento.

## Edicao supervisionada do cadastro de ovitrampas

Desde a versao `1.43.0`, o administrador pode expandir as leituras de um lote
concluido em **Ovitrampas > Laboratorio** e preencher os dados alterados de
cada armadilha a partir do diario fisico. Ao confirmar o mesmo botao **Enviar
ao Conta Ovos**, o Endemias grava primeiro a alteracao local e cria uma fila
separada `contaovos_fila_cadastro_ovitrampas` (migracao `0012`); em seguida
envia `POST /posteditovitrap` e somente transmite a leitura pelo
`/postcounting` depois de a edicao cadastral estar confirmada.

O payload usa `ovitrap_group_id` existente e nao permite renomear, criar ou
excluir ovitrampas. Rua, numero, complemento, local de instalacao, responsavel,
quarteirao e coordenadas seguem para a API. Telefone do responsavel fica apenas
no Endemias. A regra local e intencional: a **Localidade** e copiada tanto para
`ovitrap_address_district` quanto para `ovitrap_address_sector`; o campo
`bairro` local nao e enviado. `atualizar_desde` e opcional, vazio por padrao e
so deve ser preenchido quando se desejar propagar o novo endereco/coordenadas
ao historico remoto a partir de uma data especifica.

Nao existe transacao entre os dois endpoints. A fila persiste `enviando` antes
do POST; HTTP conhecido vira `erro`, falha sem resposta vira `incerto` e nao e
reenviada automaticamente. Um item cujo cadastro nao foi confirmado nao tem a
leitura enviada. O CSV do cadastro deixa de ser parte do fluxo rotineiro apos a
importacao final de alinhamento de 17/09/2026, mas permanece como contingencia
e reconciliacao, pois o GET publico nao devolve todos os campos de endereco.

Cadastro remoto, mapa e divergencias deixaram de ter uma central separada. Se
forem necessarios novamente, devem ser incorporados como abas de Ovitrampas,
sem criar uma segunda fonte ou pagina paralela. A separacao de fontes de
verdade e as regras de evolucao estao em `docs/CONTA_OVOS_INTERFACE.md`.

## Evidencia: exclusao e recriacao de ovitrampa

Em 08/09/2026 foi realizado um teste controlado com a ovitrampa remota
`TESTE`, mediante autorizacao explicita. O cadastro original (`website_id`
`209336`) tinha endereco com valores "A" e a leitura `3947141`.

- O `POST /postcounting` em uma ovitrampa ativa aceitou a leitura, mas ignorou
  os campos cadastrais enviados; a leitura `3947235` continuou exibindo o
  endereco "A".
- O `POST /pt-br/api/postdeleteovitrap` retornou HTTP 200. As leituras antigas
  permaneceram e passaram a aparecer como `TESTE [DELETED]209336`.
- O mesmo `ovitrap_group_id=TESTE` foi recriado pelo `/postcounting` com corpo
  `x-www-form-urlencoded`, criando `website_id=209347` e a leitura `3947301`.
  Os campos de endereco passaram a exibir "B"; as coordenadas foram mantidas.
- Durante o teste, o corpo JSON retornou HTTP 500 na recriacao; o formato
  `x-www-form-urlencoded` documentado funcionou.

Esse fluxo nao e uma edicao cadastral: ele substitui o cadastro remoto, cria
nova identidade, preserva o historico anterior com marcador `[DELETED]` e
exige aprovacao explicita e reconciliacao GET. Nao foi implementado na
interface nem deve ser automatizado pelo sincronizador.

## Ordem futura recomendada

1. Executar e conferir com o administrador a primeira sincronizacao real do
   cadastro remoto de ovitrampas pela acao GET em `/ovitrampas` ou pelo CLI; a
   interface continua lendo somente o espelho local depois da sincronizacao.
2. Avaliar EDLs e Quarteiroes/acoes como novos dominios de **consulta**, pelo
   mesmo criterio da fundacao de cadastro remoto: endpoint GET documentado,
   schema/migracao proprios e sincronizacao supervisionada antes de qualquer
   escrita.
3. Acompanhar o envio por lote já disponível em `/ovitrampas`, mantendo
   reconciliacao GET antes/depois, sem exclusao automatica e com piloto
   supervisionado. Nao ampliar para envio silencioso ou automatico.
4. Envio TBO por quarteirao somente depois de inventariar e validar IDs
   remotos, tipos de imovel, unidade de larvicida, semana epidemiologica e
   todos os efeitos colaterais documentados de `/postaction`.

Endpoints `postdelete*` permanecem fora do planejamento inicial.
