# Conta Ovos e Ovitrampas: decisao de interface

## Decisao atual

Em 08/09/2026, a central de consulta `/conta-ovos` foi retirada da interface.
Ela duplicava dados que agora sao apresentados diretamente na pagina
`/ovitrampas`, que e a area operacional adotada pelo setor.

Isso nao remove a integracao Conta Ovos. Permanecem ativos a sincronizacao dos
espelhos, as tabelas locais, a fila de leituras do Laboratorio e o envio
supervisionado de leituras pela pagina `/ovitrampas`.

A pagina `/conta-ovos-sispncd` e independente e foi preservada. Ela continua
responsavel pelas consultas TBO/Conta Ovos, pendencias de envio e consolidado
SisPNCD.

## Consolidação do SisPNCD

- A consulta usa as visitas e os registros de BRI oficiais da semana e
  localidade selecionadas, incluindo os novos formulários após oficialização.
- Cada registro BRI soma um imóvel inspecionado, trabalhado e tratado. Um
  imóvel extra explicitamente tratado também entra nas três contagens. A
  carga inclui a do imóvel principal e a carga extra registrada. Os depósitos
  ficam zerados e, na consulta exclusiva de BRI, a aba de laboratório fica oculta.
- Nos resultados de laboratório, o quarteirão da visita tem prioridade. Em PE
  sem quarteirão informado, a consulta usa o quarteirão do PE vinculado no
  cadastro territorial. A positividade é consolidada por quarteirão e localidade,
  e a marcação de ambas as espécies exige positividade das duas nesse território.

## Dados visiveis em Ovitrampas

`/ovitrampas` concentra as informacoes de interesse operacional:

- **Leituras:** usa o espelho GET do Conta Ovos como fonte das contagens,
  enriquecendo laboratorista, data da leitura e ocorrencia pelos lancamentos
  locais do Laboratorio.
- **Monitoramento:** calcula positivas recentes, ranking, localidades e
  demais indicadores sobre as contagens de proveniencia API; o historico de
  ocorrencias vem do Laboratorio.
- **Armadilhas:** o CSV permanece como contingencia e reconciliacao. A partir
  da linha de corte da importacao final de 17/09/2026, alteracoes operacionais
  feitas pelo administrador no detalhe do lote de Laboratorio atualizam o
  cadastro local e o Conta Ovos no mesmo envio supervisionado.
- **Diarios:** preserva responsaveis e telefones locais, editaveis e usados
  na impressao.
- **Laboratorio:** registra leituras, pendencias e envio supervisionado ao
  Conta Ovos.
- **Calendario:** permanece como base sensivel das datas operacionais.

## Fontes de verdade

- **Contagens de ovos:** API Conta Ovos, espelhada em
  `ovitrampas_ocorrencias_conta_ovos`. Registros historicos CSV podem existir,
  mas Leituras e Monitoramento filtram explicitamente a proveniencia API.
- **Cadastro operacional e complementos locais:** Endemias, em
  `ovitrampas_armadilhas`. O telefone e exclusivamente local. Rua, numero,
  complemento, local de instalacao, responsavel, quarteirao e coordenadas
  podem ser enviados ao Conta Ovos quando o administrador os alterar no lote.
  Pela regra municipal, a **Localidade** local e enviada com o mesmo valor para
  `ovitrap_address_district` e `ovitrap_address_sector`; bairro nao participa
  desse mapeamento.
- **Cadastro remoto disponivel pela API:** espelho
  `contaovos_registro_ovitrampas`, atualizado por GET supervisionado. Ele
  guarda somente os campos devolvidos pela API e nao sobrescreve o cadastro
  local.
- **Territorio:** Registro Geografico e `quarteiroes.geojson` continuam sendo
  a fonte local de quarteiroes e localidades.
- **Historico de ocorrencias:** lancamentos preenchidos pelo laboratorista;
  o GET `/lastcounting` nao devolve essa situacao.

## Integracao preservada

Os seguintes componentes continuam necessarios e nao devem ser removidos ao
alterar a interface:

- `app_core/contaovos_client.py`, `contaovos_credencial.py` e
  `contaovos_health.py`;
- `app_core/contaovos_sync.py` e o comando supervisionado de sincronizacao;
- `app_core/contaovos_registro.py` e o espelho do cadastro remoto;
- `app_core/contaovos_fila.py`, `contaovos_cadastro.py` e os envios
  supervisionados de lote/cadastro;
- `migrations/postgresql/0002_integracao_contaovos.sql` ate `0005` e `0012`;
- as rotas de sincronizacao e envio dentro de `blueprints/ovitrampas.py`;
- tabelas `contaovos_sync_cursor`, `contaovos_execucoes`,
  `contaovos_registro_ovitrampas`, `ovitrampas_ocorrencias_conta_ovos` e a
  fila das leituras.

## Regras para evolucao

1. A pagina `/ovitrampas` e a unica interface de operacao das ovitrampas.
2. Sincronizacao GET continua supervisionada e grava apenas espelhos locais.
3. Envio remoto exige confirmacao humana, reconciliacao GET posterior e nunca
   deve ser automatico ou silencioso.
4. EDLs e Quarteiroes/acoes continuam fora do escopo; a documentacao da API
   nao autoriza implementar esses dominios sem novo levantamento.
5. O fluxo de exclusao/recriacao de ovitrampas remotas, documentado em
   `docs/CONTA_OVOS_API.md`, permanece fora da interface.
6. Quando houver atualizacao cadastral, o sistema confirma primeiro o
   `POST /posteditovitrap`; se ele falhar, a leitura daquela armadilha nao e
   enviada. Resultado de rede incerto bloqueia reenvio automatico e exige nova
   revisao administrativa. O campo avancado `atualizar_desde` fica vazio por
   padrao, para preservar o historico remoto.

## Indicadores entomologicos do Monitoramento

Desde a versao `1.35.0`, o Monitoramento calcula sobre as contagens
sincronizadas:

- **IPO:** leituras com ovos / total de leituras x 100;
- **IDO:** total de ovos / leituras com ovos;
- **IMO:** total de ovos / total de leituras. Na referencia operacional do
  Conta Ovos, equivale ao Indice de Densidade Vetorial (IDV).

Uma linha de contagem do espelho API representa uma leitura. Em periodos com
mais de uma semana, a mesma ovitrampa pode ser lida varias vezes; por isso a
tela mostra separadamente o numero de leituras e o numero de IDs unicos. Os
indices sao exibidos no total filtrado, em graficos de evolucao e volume, por
semana, por localidade e no ranking por ovitrampa. Minimo de leituras, IPO, IDO
e IMO minimos e a ordenacao afetam apenas o ranking; periodo, localidade e ID da
ovitrampa delimitam todos os indicadores.

Desde a versao `1.35.1`, os filtros gerais sao aplicados automaticamente e
incluem data inicial/final. Se o ano ficar automatico e houver apenas semanas
informadas, elas sao preservadas e aplicadas ao ano mais recente; quando datas
sao usadas sem ano, o intervalo de datas nao fica preso ao ultimo ano. O
grafico de volume usa o mesmo eixo Y para leituras, leituras positivas e ovos,
evitando comparacoes enganosas entre escalas diferentes.

As formulas seguem as Diretrizes Nacionais para Prevencao e Controle das
Arboviroses Urbanas do Ministerio da Saude:
https://www.gov.br/saude/pt-br/centrais-de-conteudo/publicacoes/svsa/dengue/diretrizes-nacionais-para-prevencao-e-controle-das-arboviroses-urbanas-vigilancia-entomologica-e-controle-vetorial.pdf/@@download/file

A nomenclatura IMO e sua equivalencia operacional ao IDV seguem a Nota Tecnica
de ovitrampas da Diretoria de Vigilancia Epidemiologica de Santa Catarina:
https://dive.sc.gov.br/phocadownload/notas-tecnicas/notas-tecnicas-2026/nt%2009%202025%20ovitrampas.pdf
