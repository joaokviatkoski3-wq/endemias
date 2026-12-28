# Estado atual e passagem de contexto do projeto

Atualizado em 28/12/2026. Consulte [o contexto](../CONTEXTO_PARA_IA.md) para
regras de trabalho e isolamento de testes.

## Central de Campo 2.68.1 em produção

Ativada em 28/12/2026, release `969e399c`. Padroniza os lançamentos de BTI
em PE, TB, TBO, PVE e LIRAa e inclui as visitas recebidas para revisão no
total diário. Passaram 106 testes e os ensaios de captura offline e de
revisão administrativa no Edge.

A ativação criou os backups e comparou os dados de 134 tabelas. Confirmou
os 60.020 mosaicos da ortofoto e o restabelecimento da automação Kobo.
Os endereços públicos de Endemias, Ambiental e GeoVSATT responderam com a
2.68.1. A versão dispensou migração. Relatório em
`C:/ProgramData/EndemiasWeb/ativacao-central-campo2681-resultado.json`.
Consulte [os critérios de conferência](HOMOLOGACAO_CENTRAL_CAMPO.md#pe-e-visitas-de-hoje).

## Ativação anterior da Central de Campo 2.68.0

Ativada em 28/12/2026, release `2285f0d1`, com as correções da 2.67.2.
A migração 0071 habilitou o acompanhamento e as notificações por aparelho.
A versão otimiza a atualização do RG e a revisão. Passaram 104 testes de
formulários e campo, 15 de dengue e os ensaios de migração e navegador.
A ativação validou o catálogo do backup PostgreSQL, gerou o backup completo,
preservou as 134 tabelas comparadas e os arquivos operacionais e restabeleceu
a automação Kobo. Endemias, Ambiental e GeoVSATT responderam com a versão nova.
Relatório em `C:/ProgramData/EndemiasWeb/ativacao-central-campo2680-resultado.json`.

Na etapa 12 foram preparados o [guia rápido](campo/primeiro-acesso.pdf),
o [manual ilustrado](campo/manual-agente.pdf) e a [ficha de controle](campo/controle-equipe.pdf).
Permanecem pendentes a entrega individual e a conferência em aparelhos reais.
A cópia `campo-integridade/endemias` atende ao piloto isolado na versão
2.67.0. Consulte [ensaios e plano de encerramento](HOMOLOGACAO_CENTRAL_CAMPO.md).

## Detalhes na aba Notificações em produção

A versão **2.67.2**, release `71712e47`, foi ativada em 28/12/2026.
A lista mostra endereço, UBS, unidade notificadora e detalhes da investigação
em sublinhas para perfis com acesso à ficha. No celular a lista se reorganiza
para apresentar os detalhes sem rolagem lateral.

Passaram 16 testes focados e o fluxo do portal da VE foi validado no navegador
com dados fictícios. A ativação preservou os dados das 134 tabelas verificadas
e restabeleceu a automação Kobo. O login da VE e o estilo atualizado foram
confirmados no servidor. Consulte o [guia do módulo](PACIENTES_DENGUE.md) e
o relatório `C:/ProgramData/EndemiasWeb/ativacao-dengue2672-resultado.json`.

## Pacientes Dengue em produção

A versão **2.67.1**, release `037589d3`, foi ativada em 28/12/2026.
A revisão preserva o vínculo de origem das fichas importadas, sinaliza colisões
entre ficha manual e espelho, mantém os filtros ao editar e sinaliza resultados
e bloqueios que precisam de conferência.

O procedimento comparou 134 tabelas, verificou a preservação dos dados e dos
arquivos operacionais, confirmou as entradas e restabeleceu a automação Kobo.
A atualização não exigiu migração. Os logins de Endemias e da VE responderam
com a nova versão. Passaram 15 testes focados em SQLite e um ensaio em
PostgreSQL isolado com massa fictícia. A concorrência entre sincronização
do espelho e edição permanece sem ensaio.

[Operação](PACIENTES_DENGUE.md). Relatório de ativação em
`C:/ProgramData/EndemiasWeb/ativacao-dengue2671-resultado.json`.

## Central de Campo em produção

A versão **2.67.0**, release `2e4aa581`, foi ativada em 27/12/2026.
A Central ganhou revisão administrativa em lote com correção antes do aceite,
ficha do RG em lista compacta no celular e em tabela no tablet, atualização
offline por componente e acompanhamento do trabalho de campo.

A ativação conferiu os backups, aplicou as migrações 0068 a 0070,
preservou as 132 tabelas anteriores, criou duas tabelas operacionais e
restabeleceu a automação Kobo. Havia zero fichas devolvidas a arquivar.
As entradas locais e públicas foram conferidas, e o catálogo oficial manteve
os 60.020 mosaicos da ortofoto AMEP 2023.

O piloto separado continua disponível em `piloto.vsatt.com.br`. O navegador
de teste baixou a ortofoto e reabriu um rascunho de RG sem conexão. A
conferência nos aparelhos físicos segue pendente. Consulte o
[registro e o roteiro do piloto](HOMOLOGACAO_CENTRAL_CAMPO.md) e o relatório
`C:/ProgramData/EndemiasWeb/ativacao-central-campo2670-resultado.json`.

## SisPNCD em produção

A versão **2.66.1**, release `68fc3638`, foi ativada em 22/12/2026.
O SisPNCD soma os imóveis e a carga dos registros BRI, com depósitos zerados.
Os quarteirões positivos de PE usam o quarteirão do cadastro vinculado quando
ele está ausente na visita. Os 59 testes focados passaram, incluindo a
oficialização dos formulários e a leitura de laboratório no boletim.

A ativação conferiu os backups, preservou as 132 tabelas, validou as entradas
e restabeleceu a automação Kobo, sem migração. A conferência em leitura da
versão ativa retornou o quarteirão 1077, em São Venâncio, positivo para
*Aedes aegypti* no lançamento 0456/2026. Na semana 40/2026, o BRI retornou
seis imóveis, carga 7 e zero depósitos tratados.
[Regras do SisPNCD](CONTA_OVOS_INTERFACE.md). Relatórios em
`C:/ProgramData/EndemiasWeb/ativacao-sispncd2661-resultado.json` e
`C:/VSATT-Temporarios/verificacao-sispncd2661.json`.

## Portal da Vigilância Epidemiológica em produção

A versão **2.66.0**, release `0e2816a5`, foi ativada em 18/12/2026.
O portal de dengue oferece Visão geral, Notificações, Pendências e Bloqueios.
A entrada exclusiva fica em `/vigilancia-epidemiologica/login` no endereço de
Endemias. O superadmin cria e revoga contas individuais da Epidemiologia.

A migração `0067_portal_epidemiologia.sql` preservou as 132 tabelas existentes.
As entradas responderam e a automação Kobo foi restabelecida. Passaram 45
testes focados e o fluxo foi conferido no navegador em 1440 e 390 px.
Em produção, a prévia abriu com superadmin. Uma conta de ensaio entrou no
portal, teve o acesso aos outros módulos bloqueado e foi desativada ao final.
A prévia identificou 134 grafias equivalentes entre 135 fichas de 2026.
As 134 padronizações foram gravadas e auditadas, com zero propostas restantes.
A UBS sem correspondência e as divergências das abas por UBS ficaram para revisão.
[Operação](PACIENTES_DENGUE.md). Relatórios em
`C:/ProgramData/EndemiasWeb/ativacao-portal-epidemiologia2660-resultado.json` e
`C:/VSATT-Temporarios/verificacao-portal-epidemiologia2660.json` e
`C:/VSATT-Temporarios/padronizacao-ubs-dengue2660.json`.

## Cadastro de pacientes de dengue em produção

A versão **2.65.0**, release `44a81b2d`, foi ativada em 18/12/2026.
A migração `0066_pacientes_dengue.sql` criou o cadastro de Endemias e preservou
as 131 tabelas existentes. Os backups foram conferidos e a automação Kobo
foi restabelecida.

A carga da aba Geral de 2026 gravou **135 fichas** e confirmou os dados
no PostgreSQL após a gravação. Há 127 números de notificação distintos,
7 números repetidos e 6 fichas com pendências de preenchimento. As
divergências das abas por UBS ficaram para conferência.

A verificação em leitura confirmou lista, fichas, cadastro, filtro de revisão
e abertura de mapa com perfil superadmin. Nenhuma conta admin de Endemias
testada tinha acesso ao módulo na configuração vigente.
[Operação](PACIENTES_DENGUE.md). Relatórios em
`C:/ProgramData/EndemiasWeb/ativacao-pacientes-dengue2650-resultado.json`,
`C:/VSATT-Temporarios/ativacao-pacientes-dengue2650-execucao.json` e
`C:/VSATT-Temporarios/verificacao-pacientes-dengue2650.json`.

## Folha ampliada dos mapas de risco de ovitrampas

A versão **2.64.5**, release `fe4e3cac`, foi ativada em 17/12/2026.
A folha A4 amplia o mapa, prioriza os números dos quarteirões atingidos e
posiciona os nomes de ruas conforme o espaço disponível. A lista lateral de
quarteirões foi retirada da folha de risco.

Passaram 15 testes focados. Um ensaio com os dados da prévia fornecida mostrou
os 24 números de quarteirão em uma página A4, sem imagem de satélite no
ambiente de ensaio. A conferência de impressão com a imagem real permanece
com o usuário. A ativação validou os backups, preservou 131 tabelas e
restabeleceu a automação Kobo. Relatório em
`C:/ProgramData/EndemiasWeb/ativacao-mapa-risco-a42645-resultado.json`.

## Etiquetas nos mapas de risco de ovitrampas

A versão **2.64.4**, release `b0d95883`, foi ativada em 17/12/2026.
Os mapas de raio e quarteirão tentam exibir nomes também em trechos curtos
ou com pouco espaço, preservando a imagem de satélite. Em áreas densas podem
ocorrer sobreposições e a cobertura depende da base de logradouros.

Passaram 15 testes focados. O ensaio no navegador e em PDF usou dados fictícios.
A conferência dos mapas impressos permanece com o usuário. A ativação validou
os backups, preservou 131 tabelas e restabeleceu a automação Kobo. Relatório em
`C:/ProgramData/EndemiasWeb/ativacao-etiquetas-risco2644-resultado.json`.

## Ordenação em Risco e alertas de ovitrampas

A versão **2.64.3**, release `075513dd`, foi ativada em 17/12/2026.
A lista pode ordenar as ações da maior para a menor prioridade ou no sentido
inverso, combinando a escolha com os filtros de faixa, situação e localidade.
Os 12 testes focados passaram, assim como o ensaio no navegador com dados
fictícios. A conferência de uso pelo usuário permanece pendente.

A ativação validou backups, preservou 131 tabelas e restabeleceu a automação
Kobo. Relatório em `C:/ProgramData/EndemiasWeb/ativacao-ordem-risco2643-resultado.json`.

## Preservação da ortofoto offline

A versão **2.64.2**, release `6d93b3b3`, foi ativada em 17/12/2026.
A Central conserva uma referência independente da ortofoto e confere os
mosaicos antes de reutilizar a cópia. Os 40 testes da Central passaram. No
Chromium, o código implantado preservou e recuperou cópias fictícias, migrou
a versão anterior sem baixar mosaicos e manteve a cópia após falha. A ativação
validou os backups, preservou 131 tabelas e restabeleceu a automação Kobo.
Login e JavaScript responderam na versão ativa. A conferência em aparelho
físico permanece pendente. Relatório em
`C:/ProgramData/EndemiasWeb/ativacao-preservar-ortofoto2642-resultado.json`.

## Cores na Agenda de campo

A versão **2.64.1**, release `89cffab3`, foi ativada em 17/12/2026.
A Agenda apresenta as cores dos grupos e feriados com legenda mensal. Toque
em uma data para abrir seus detalhes. O ensaio Chromium cobriu cores, legenda,
navegação, detalhes e consulta offline com dados fictícios. A ativação validou
os backups, preservou 131 tabelas e restabeleceu a automação Kobo. O login e o
JavaScript da Agenda responderam na versão ativa. A conferência visual em
aparelho físico permanece pendente. Relatório em
`C:/ProgramData/EndemiasWeb/ativacao-agenda-cores2641-resultado.json`.

## Agenda da Central de campo

A versão **2.64.0**, release `855fbd86`, foi ativada em 16/12/2026.
O card Agenda apresenta as atividades e os feriados do calendário de ovitrampas.
A preparação offline reúne o ano atual, o anterior e o seguinte. Os 56 testes
focados passaram e o ensaio Chromium cobriu navegação e consulta offline com
dados fictícios em largura de celular. A ativação validou backups, preservou
131 tabelas e restabeleceu a automação Kobo. A conferência em leitura retornou
195 eventos de 2026, incluindo 19 feriados, para usuário, admin e superadmin.
A conferência visual em aparelho físico permanece pendente. Relatórios em
`C:/ProgramData/EndemiasWeb/ativacao-agenda-campo2640-resultado.json` e
`C:/VSATT-Temporarios/verificacao-agenda-campo2640-producao.json`.

## Coordenadas de ovitrampas em produção

A versão **2.63.1**, release `061c5f9d`, foi ativada em 16/12/2026.
Ao atualizar os espelhos GET, o cadastro local recebe coordenadas válidas
quando a correspondência é única, com registro no histórico e indicação de
pendências. GeoVSATT e Central consultam o cadastro atualizado.

Passaram 67 testes focados e o ensaio em PostgreSQL temporário. O ensaio de
pacote offline usou navegador com servidor e service worker simulados. A
conferência visual e offline no aparelho permanece pendente. A ativação
validou os backups, preservou 131 tabelas e restabeleceu a automação Kobo.
Relatório em `C:/ProgramData/EndemiasWeb/ativacao-coordenadas-ovitrampas2631-resultado.json`.

## Ortofoto offline na Central de campo

A versão **2.63.0**, release `8c2e9bc7`, foi ativada em 16/12/2026.
A preparação da Central baixa a ortofoto AMEP 2023 e a usa como base inicial
offline no mapa de ovitrampas. A cópia ocupa aproximadamente 300 MB no aparelho.
A atualização conserva a cópia anterior se o download falhar. Os 39 testes da
Central passaram e o ensaio Chromium conferiu a preparação e a abertura offline
com imagem sintética. A ativação validou os backups, preservou 131 tabelas e
restabeleceu a automação Kobo. A conferência em leitura retornou dois lotes
reais distintos de 256 mosaicos, de um total de 60.020. A conferência visual
em aparelho físico permanece pendente. Relatórios em
`C:/ProgramData/EndemiasWeb/ativacao-ortofoto-offline-campo2630-resultado.json`
e `C:/VSATT-Temporarios/verificacao-lotes-ortofoto2630-producao.json`.

## Ortofoto na Central de campo

A versão **2.62.0**, release `2d7ba886`, foi ativada em 16/12/2026.
O mapa de ovitrampas da Central oferece a ortofoto AMEP 2023 online para
contas autorizadas na camada do GeoVSATT. A versão publicada é consultada ao
selecionar a base. A ativação validou backups, preservou 131 tabelas e
restabeleceu a automação Kobo. A conferência em leitura retornou a página,
a versão 13 e um mosaico para usuário de campo, admin e superadmin. A
validação visual em aparelho está pendente. Relatórios em
`C:/ProgramData/EndemiasWeb/ativacao-ortofoto-campo2620-resultado.json` e
`C:/VSATT-Temporarios/verificacao-ortofoto-campo2620.json`.

## Carregamento de ortofotos em produção

A versão **2.61.3**, release `cc9e6613`, foi ativada em 16/12/2026.
O GeoVSATT solicita mosaicos de ortofoto em lotes autenticados e mantém
um cache limitado no navegador durante a navegação. A camada usa um buffer
maior e atualiza os mosaicos após a animação de zoom.

O teste de leitura em lote e permissões passou. A ativação validou os backups,
preservou os dados e restabeleceu a automação Kobo. A fluidez visual na
conexão do usuário ainda requer conferência. Relatório em
`C:/ProgramData/EndemiasWeb/ativacao-ortofoto-zoom2613-resultado.json`.

## Ortofoto AMEP 2023 publicada

O catálogo do GeoVSATT recebeu a camada `ortofoto-amep-2023`, versão 13,
como mapa-base. Fonte informada pela equipe de fornecimento da imagem
AMEP, Almirante Tamandaré/PR. O ano 2023 consta no nome do arquivo original.
O GeoTIFF original tem resolução aproximada de 31 cm/pixel. O MBTiles web
usa JPEG 85, bandas 3-2-1 e zoom 12–19, com 60.020 mosaicos.
O acesso foi habilitado para os níveis do GeoVSATT nos setores Endemias
e Ambiental. A licença de uso permanece sem informação cadastrada.

O backup PostgreSQL foi validado antes da importação. O catálogo confirmou
a versão publicada e os metadados. Relatório em
`C:/ProgramData/EndemiasWeb/publicacao-ortofoto-amep-2023.json`.

## Rótulos de quarteirão de ovitrampas em produção

A versão **2.61.2**, release `38a05041`, foi ativada em 16/12/2026.
O mapa de quarteirão mantém a imagem de satélite e usa os eixos de
logradouros para posicionar as etiquetas, com as linhas invisíveis.
Os 12 testes de Riscos e Alertas passaram. A conferência visual das
etiquetas permanece pendente.

A ativação validou os backups, preservou 131 tabelas e os arquivos
operacionais e restabeleceu a automação Kobo. Relatório em
`C:/ProgramData/EndemiasWeb/ativacao-rotulos-ovitrampas2612-resultado.json`.

## Busca CNEFE em produção

A versão **2.61.1**, release `a4adb30d`, foi ativada em 16/12/2026.
O GeoVSATT aceita buscas por logradouro com ou sem número no catálogo
IBGE/CNEFE. A busca por rua aceita grafias sem acento e termos parciais.
Quando o número não corresponde, a consulta pode apresentar resultados
do logradouro para conferência.

O teste específico passou. A suíte GeoVSATT teve uma falha de permissão
de catálogo reproduzida também na versão anterior. A ativação confirmou
os backups, preservou 131 tabelas e restabeleceu a automação Kobo.
Relatório em `C:/ProgramData/EndemiasWeb/ativacao-busca-cnefe2611-resultado.json`.

## Filtros de Esporotricose em produção

A versão **2.61.0**, release `6b0d2f18`, foi ativada em 16/12/2026.
A lista de doentes permite selecionar várias opções por filtro. Situação inclui
bloqueios e pendências de ficha de epizootia e SINAN. A exportação CSV segue
os filtros. Os 94 testes do módulo passaram antes da ativação. A conferência
visual e os testes de uso ficaram com o usuário.

A ativação confirmou os backups, preservou as 131 tabelas, validou as entradas
e restabeleceu a automação Kobo. Relatório em
`C:/ProgramData/EndemiasWeb/ativacao-filtros-esporotricose2610-resultado.json`.

## Seleção de indicadores em produção

A versão **2.60.1**, release `b404cace`, foi ativada em 16/12/2026.
O boletim voltou a permitir selecionar indicadores para a prévia e as
exportações. A ativação confirmou os backups, preservou as 131 tabelas
e restabeleceu a automação Kobo. A validação de uso ficou com o usuário.

## Boletim de Produção em produção

A versão **2.60.0**, release `ad58a5ce`, foi ativada em 16/12/2026.
O boletim consulta períodos mensais, bimestrais, trimestrais, quadrimestrais
ou personalizados. O fluxo de salvamento foi retirado e os dados históricos
permanecem preservados. [Operação](BOLETIM_PRODUCAO.md)

Os testes focados, o navegador e o ensaio PostgreSQL em tabelas temporárias
passaram. A suíte completa foi interrompida durante a comparação com a
versão anterior. A ativação preservou 131 tabelas, confirmou os backups e
restabeleceu a automação Kobo. A verificação em leitura confirmou consulta,
PDF e Excel para admin e superadmin. Relatórios em
`C:/ProgramData/EndemiasWeb/ativacao-boletim-producao2600-resultado.json` e
`C:/VSATT-Temporarios/verificacao-boletim-producao2600.json`.

## Reincidência de ovitrampas em produção

A versão **2.59.1**, release `02725745`, foi integrada à master e ativada em
16/12/2026. Uma leitura amarela após qualquer leitura positiva no mesmo ciclo
gera orientação preventiva em **100 m**. A aba mantém a ação mais urgente como
principal e disponibiliza o mapa de reforço quando há outra ação pendente.

Os 39 testes focados passaram. A ativação conferiu os backups, preservou
131 tabelas e arquivos operacionais e restabeleceu a automação Kobo.
A verificação com PostgreSQL em leitura confirmou **38 armadilhas no contador**
para admin e superadmin. A armadilha **40** abriu o mapa do quarteirão e o
reforço de 100 m. A **48** abriu o mapa de 100 m. O GeoVSATT manteve a
prioridade laranja da 40 e a Central de campo consultou 347 ovitrampas.

[Regras e operação](OVITRAMPAS_RISCO.md). Relatórios em
`C:/ProgramData/EndemiasWeb/ativacao-ovitrampas-reincidencia2591-resultado.json`
e `C:/VSATT-Temporarios/verificacao-ovitrampas-reincidencia2591.json`.

## Ficha de epizootia em produção

A versão **2.59.0**, release `6bf68345`, foi ativada em 14/12/2026.
O cadastro de animais doentes tem o campo **Ficha de epizootia**, com valor
inicial **Não**. A coluna **Situação** indica quando a ficha ou o SINAN
estão pendentes e as linhas têm mais espaço para leitura.

Os 93 testes de Esporotricose passaram. A migração `0065` preservou os dados
das 131 tabelas e os arquivos operacionais. Os backups foram conferidos e a
automação Kobo foi restabelecida. A verificação em leitura conferiu a lista,
os formulários de cadastro e edição e os 74 registros retornados pela API.
Relatórios em `C:/ProgramData/EndemiasWeb/ativacao-esporotricose-epizootia2590-resultado.json`
e `C:/VSATT-Temporarios/verificacao-epizootia2590.json`.

## Termo BRI em produção

A versão **2.58.0**, release `d1b735b3`, foi ativada em 14/12/2026.
Em Pontos Estratégicos, escolha **Termo BRI** na linha do PE, informe a
data do tratamento e selecione manhã ou tarde. **Imprimir** abre o PDF
com a data de emissão automática. Não há gravação de agendamento.
O modelo institucional ocupa uma folha A4 e reserva espaço para carimbo.

Os 34 testes de PE passaram. A ativação confirmou os backups, preservou
131 tabelas sem migração e restabeleceu a automação Kobo. A conferência
com PostgreSQL em leitura gerou 45 PDFs para os 45 PEs cadastrados.
Relatórios em `C:/ProgramData/EndemiasWeb/ativacao-termobri2580-resultado.json`
e `C:/VSATT-Temporarios/verificacao-termobri2580.json`.

## Estoque de Esporotricose em produção

A versão **2.57.1**, release `2155c15`, foi ativada em 14/12/2026. Ela libera
o registro de entregas com data anterior à abertura do estoque. A data
representa quando a medicação foi entregue; todo novo lançamento após a
abertura desconta o saldo atual da fonte e entra na fila de baixa ZooMed
quando aplicável. Os 18 testes focados de abertura e estoque passaram. A
ativação confirmou os backups, preservou 131 tabelas e arquivos operacionais,
restabeleceu a automação Kobo e validou Endemias, Ambiental, GeoVSATT e o
portal público. Não houve migração de esquema. Relatório em
`C:/ProgramData/EndemiasWeb/ativacao-esporotricose-datas2571-resultado.json`.

A versão **2.57.0**, release `76b1adf`, foi ativada em 14/12/2026.
O estoque ganhou os cartões de necessidade e cobertura das receitas.
O acerto por contagem física fixou, às 10h10, os saldos de **200 cápsulas
da SESA** e **120 do Município**. As 101 entregas, a fila de baixas e os
totais de saídas registrados foram preservados. A operação retirou as
marcações e os eventos ativos do fluxo anterior, com cópia recuperável
no diretório protegido da ativação. No corte, as receitas com quantidade
definida ainda exigiam 1.650 cápsulas e o déficit era de 1.330.

O ativador conferiu 131 tabelas antes do acerto, realizou os backups e
restabeleceu a automação Kobo. A implantação dispensou migração de esquema.
Relatórios em
`C:/ProgramData/EndemiasWeb/ativacao-cobertura-esporotricose2570-resultado.json`
e `C:/VSATT-Temporarios/ativacao-cobertura-esporotricose2570-conferencia.json`.

## EPIs e Equipamentos em produção

A versão **2.56.0**, release `026f7e28`, foi integrada à master e ativada em
14/12/2026. A migração `0064_epi.sql` criou três tabelas e preservou as 128
anteriores. Backups PostgreSQL e completo realizados, entradas verificadas e
automação Kobo restabelecida. O catálogo oficial começou vazio.

A verificação em leitura confirmou o card sem ícone, o histórico, a gestão
e os relatórios PDF e Excel para admin e superadmin. O perfil de campo
recebeu 403 na gestão. As gravações foram testadas somente em homologação.
Os nove testes do módulo passaram. A suíte geral teve as mesmas 15 falhas,
um erro e seis testes ignorados da base `93c908ee`. O caso de win32security
passou ao repetir com pywin32 disponível no ambiente isolado.

[Guia e testes](EPI_EQUIPAMENTOS.md). Evidências locais em
`C:/ProgramData/EndemiasWeb/ativacao-epi2560-resultado.json` e
`C:/VSATT-Temporarios/verificacao-epi2560.json`.

## Prioridades no GeoVSATT em produção

- A versão **2.55.0**, release `cda6c625`, foi integrada à `master` e
  ativada em 11/12/2026. A ativação preservou as 128 tabelas existentes e
  restabeleceu a automação Kobo. O botão **Abrir no GeoVSATT** abriu a
  camada de prioridades para admin e superadmin. A conferência em leitura
  encontrou 17 pendências mapeadas, com 16 áreas por quarteirão e um raio
  de 200 m, e abriu uma folha laranja com o quarteirão da ação. O perfil
  de campo teve o acesso à camada bloqueado e consultou 347 ovitrampas
  pelo mapa da Central.
  [Regras e operação](OVITRAMPAS_RISCO.md)
- Relatório do ativador em
  `C:/ProgramData/EndemiasWeb/ativacao-geovsatt-prioridades2550-resultado.json`
  e conferência em `C:/VSATT-Temporarios/verificacao-geovsatt-prioridades2550.json`.

## Risco e alertas em produção

- A versão **2.54.1**, release `1bce19c4`, foi ativada em 11/12/2026
  após backup e comparação das 128 tabelas existentes. As coletas da fila
  começam no ciclo 14, em 03/12/2026. O ensaio em leitura confirmou 17
  prévias para admin e superadmin (12 amarelas, 4 laranjas e 1 vermelha),
  mapa do quarteirão e acesso ao app de campo. A simulação de 01/01/2027
  retornou as 17 prévias no arquivo e zero no contador. Relatório:
  `C:/ProgramData/EndemiasWeb/ativacao-risco-ovitrampas2541-resultado.json`.
- A versão **2.54.0**, release `87bd3cf`, foi integrada à `master` e ativada
  em 11/12/2026. A migração `0063_ovitrampas_risco.sql` preservou as 126
  tabelas anteriores. O ativador confirmou as entradas e a retomada da
  automação Kobo. Relatório:
  `C:/ProgramData/EndemiasWeb/ativacao-risco-ovitrampas2540-resultado.json`.
- A conferência com o código implantado e PostgreSQL em leitura confirmou a
  aba e o contador para admin e superadmin. A fila consultou 347 armadilhas
  e retornou zero pendências. A Central e o mapa de campo responderam com
  347 ovitrampas e 1.415 quarteirões, com manifesto e service worker acessíveis.
  A API de gestão bloqueou o perfil de campo. [Regras e operação](OVITRAMPAS_RISCO.md)

## Condomínios em produção

- A versão **2.53.2**, release `e10d56e`, foi ativada em 11/12/2026.
  Condomínios abre dentro da Territorialização, sem trocar de página.
  A ativação preservou 126 tabelas, confirmou os acessos e restabeleceu a
  automação Kobo. Relatório:
  `C:/ProgramData/EndemiasWeb/ativacao-abacondominios2532-resultado.json`.
- A versão **2.53.1**, release `a9ecc42`, foi ativada em 11/12/2026:
  Condomínios integra as abas da Territorialização e a importação pela
  interface foi retirada. A ativação preservou 126 tabelas e confirmou os
  acessos e a automação Kobo. Relatório:
  `C:/ProgramData/EndemiasWeb/ativacao-condominios2531-resultado.json`.
- A versão **2.53.0**, release `c7ec401`, foi ativada em 11/12/2026 com a
  migração `0062_condominios.sql`. A ativação confirmou a preservação de 121
  tabelas, o acesso aos três setores e a retomada da automação Kobo. Relatório:
  `C:/ProgramData/EndemiasWeb/ativacao-condominios2530-resultado.json`.
  A planilha real foi importada em 11/12/2026: 86 registros, 72 com
  coordenadas; situação e vínculos requerem conferência. A regra de ocupação
  e os cuidados estão em [Condomínios](CONDOMINIOS.md).

## Produção confirmada

- **2.52.0**, release `f8e378c`, ativa desde 10/12/2026. O mapa de
  ovitrampas permite ocultar e mostrar os quarteirões, preservando a
  preferência dos números. O controle foi ensaiado online e offline em
  Chromium. A ativação preservou 121 tabelas e restabeleceu o Kobo.
  Relatório em `C:/ProgramData/EndemiasWeb/ativacao-campo2520-resultado.json`.

- **2.51.0**, release `bb44d61`, ativa desde 10/12/2026, adiciona
  Protomaps offline e Esri World Street Map online ao mapa de campo.
  O recorte Protomaps de 09/12/2026 cobre os quarteirões locais e é
  preparado com o pacote offline. O ensaio Chromium abriu ambas as bases,
  incluindo zoom no Protomaps sem rede. A ativação preservou 121 tabelas
  e restabeleceu o Kobo.
  Relatório em `C:/ProgramData/EndemiasWeb/ativacao-campo2510-resultado.json`.

- **2.50.0**, release `9606a4e`, ativa desde 10/12/2026. A Central
  prepara acesso offline por 30 dias e renova a validade após validação
  online da conta. Mostra indicador de atualização e a contagem de arquivos
  da base offline. O mapa agrupa atualizações da câmera por quadro.
  A ativação preservou 121 tabelas e restabeleceu o Kobo.
  Relatório em `C:/ProgramData/EndemiasWeb/ativacao-campo2500-resultado.json`.

- **2.49.3**, release `13ff1a2`, ativa desde 10/12/2026. A pausa dos
  pop-ups de atualização também vale nas Centrais de campo instaladas
  com código antigo. A atualização manual segue disponível em
  Instalação e uso offline. A ativação preservou 121 tabelas, dispensou
  migração e restabeleceu o Kobo. Endemias, Ambiental e GeoVSATT
  confirmaram a versão no login público e o portal respondeu.
  Relatório em `C:/ProgramData/EndemiasWeb/ativacao-campo2493-resultado.json`.

- **2.49.2**, release `20bd66f`, ativa desde 10/12/2026, exibe o mapa de ovitrampas em tela inteira com controles
  sobrepostos e pontos menores. A câmera do OpenFreeMap acompanha o
  mapa e a base abre por padrão quando disponível. O sinalizador
  `POPUPS_ATIVOS` em `app_core/release_notes.py` pausa os avisos de versão.
  A atualização manual da Central segue disponível em Instalação e uso offline.
  A ativação preservou 121 tabelas, dispensou migração e restabeleceu o Kobo.
  Relatório em `C:/ProgramData/EndemiasWeb/ativacao-mapa-campo2492-resultado.json`.

- **2.49.1**, release `0158eb7`, ativa desde 10/12/2026, atualiza o mapa de ovitrampas. A preparação offline inclui
  o OpenFreeMap do município e mantém a preparação da Central se o
  fornecedor estiver indisponível. O satélite Esri é online e tem
  contornos de quadras com contraste reforçado. O painel permite
  alternar os números das quadras, as armadilhas exibem seus IDs,
  a ponta vermelha da bússola aponta o norte e a rota foi removida.
  A ativação preservou 121 tabelas, dispensou migração e restabeleceu o Kobo.
  Relatório em `C:/ProgramData/EndemiasWeb/ativacao-mapa-campo2491-resultado.json`.

- **2.49.0**, release `ca59232`, ativa desde 10/12/2026. O mapa de
  ovitrampas oferece Esri online, OpenFreeMap online e uma área baixada
  offline, rótulos sobre as vias, pontos em outra cor, bússola e rotação
  por dois dedos. A rota segue a ordem do diário e a malha de ruas, com
  conexões aproximadas pontilhadas. O download substitui a área anterior.
  Os ensaios usaram dados fictícios, uma área real do OpenFreeMap e GPS
  simulado. A validação em aparelho físico continua pendente. A ativação
  preservou 121 tabelas, dispensou migração e restabeleceu o Kobo.
  Relatório em `C:/ProgramData/EndemiasWeb/ativacao-mapa-campo2490-resultado.json`.

- **2.48.1**, release `dbc0c86`, ativa desde 09/12/2026. O mapa de
  ovitrampas apresenta filtros e ferramentas recolhíveis, nomes de ruas
  alinhados à geometria e coordenadas por pressão no mapa. O ponto pode
  ser removido depois da cópia. O ensaio mobile cobriu uso offline e GPS
  simulado. Esri e OpenFreeMap offline continuam pendentes. A ativação
  preservou 121 tabelas, dispensou migração e restabeleceu o Kobo.
  Relatório em `C:/ProgramData/EndemiasWeb/ativacao-mapa-campo2481-resultado.json`.

- **2.48.0**, release `49cc00c`, ativa desde 09/12/2026. **Minhas visitas**
  reúne visitas oficiais vinculadas ao agente e seus envios, com totais
  e detalhes de equipe, endereço, imóvel e coletas. Os filtros incluem
  período, localidade, equipe, imóvel, morador e tubo. A cópia offline
  mantém até 100 resumos recentes. O novo card **Mapa de ovitrampas**
  combina as ruas municipais e faces do IBGE, quarteirões e armadilhas.
  O filtro usa o diário cadastrado, e o mapa tem acompanhamento do GPS
  e cópia das coordenadas de um ponto escolhido. O mapa fica disponível
  offline após preparar a Central. A ativação preservou 121 tabelas e
  os arquivos operacionais, dispensou migração e restabeleceu a
  automação Kobo. Relatório em
  `C:/ProgramData/EndemiasWeb/ativacao-visitas-mapa-campo2480-resultado.json`.

- **2.47.1**, release `693eb80`, ativa desde 04/12/2026. **Imprimir / baixar
  PDF** acrescenta os anexos depois da ficha de Esporotricose. Cada página de
  anexo é centralizada em A4 retrato ou paisagem conforme o original. PDFs e
  imagens são incluídos diretamente e os formatos do Word e do Excel são
  convertidos no servidor com LibreOffice. O PDF identifica arquivos que não
  puderam ser incluídos. A ativação preservou 121 tabelas e os arquivos
  operacionais, dispensou migração e restabeleceu a automação Kobo. Relatório
  em `C:/ProgramData/EndemiasWeb/ativacao-ficha-anexos2471-resultado.json`.

- **2.47.0**, release `06194d1`, ativa desde 04/12/2026. A ficha de
  Esporotricose no Ambiental ganhou **Imprimir / baixar PDF**. O documento
  leva a identificação, o bloqueio e as entregas separadas por receita, sem
  os anexos. A ativação preservou 121 tabelas e os arquivos operacionais,
  dispensou migração e restabeleceu a automação Kobo. Relatório em
  `C:/ProgramData/EndemiasWeb/ativacao-ficha-esporo2470-resultado.json`.

- **2.46.0**, release `e8393c2`, ativa desde 04/12/2026. A Central do
  Endemias tem o card Registro Geográfico (RG) com busca por número,
  navegação por localidade e tabela somente para consulta. O pacote
  de 24 horas incluiu 1.413 quarteirões na conferência da ativação.
  A atualização do RG fica no diário próprio. A ativação preservou
  121 tabelas, dispensou migração e restabeleceu a automação Kobo.
  Relatório em
  `C:/ProgramData/EndemiasWeb/ativacao-consulta-rg2460-resultado.json`.

- **2.45.1**, release `31129e8`, ativa desde 04/12/2026. Minhas visitas
  usa o mesmo card azul de Diários de campo. Os cards das novas ferramentas
  da Central devem usar esse componente. A ativação preservou 121 tabelas,
  dispensou migração e restabeleceu a automação Kobo. Relatório em
  `C:/ProgramData/EndemiasWeb/ativacao-cards-azuis2451-resultado.json`.

- **2.45.0**, release `95f7cbb`, ativa desde 04/12/2026. A Central ganhou
  Minhas visitas para consultar o histórico e as situações de revisão.
  Os filtros ficam recolhidos e oferecem busca por logradouro,
  quarteirão e número do envio. Os devolvidos têm contagem no atalho.
  Depois do reenvio, a lista recupera a consulta e a posição quando
  disponíveis. A ativação preservou 121 tabelas, dispensou migração e
  restabeleceu o Kobo. Relatório em
  `C:/ProgramData/EndemiasWeb/ativacao-minhas-visitas2450-resultado.json`.

- **2.44.0**, release `fade7c4`, ativa desde 04/12/2026. A Central reúne os
  Diários de campo em um card recolhível e oferece instalação,
  preparação offline por 24 horas e sincronização para os perfis com
  permissão para preencher os diários de Endemias e Ambiental. No Endemias,
  o sininho volta a consultar resultados com conexão. A ajuda de campo
  também tem orientações offline. A ativação preservou 121 tabelas,
  dispensou migração e restabeleceu a automação Kobo. As quatro entradas
  públicas responderam com a nova versão. Relatório em
  `C:/ProgramData/EndemiasWeb/ativacao-diarios-campo2440-resultado.json`.

- **2.43.0**, release `926564a`, ativa desde 04/12/2026. A Central de
  campo reúne os formulários e restringe a navegação do perfil `usuario`
  no servidor. Nos formulários compatíveis, a próxima ficha abre no topo
  depois de salvar ou enviar, com o contexto do último envio. O piloto
  mantém a preparação e a sincronização no endereço já instalado.
  O ensaio em tela de celular cobriu captura online, fila offline e
  sincronização. A ativação preservou 121 tabelas, dispensou migração
  e restabeleceu a automação Kobo. Relatório em
  `C:/ProgramData/EndemiasWeb/ativacao-central-campo2430-resultado.json`.

- **2.42.2**, release `027e863`, ativa desde 04/12/2026. A fila TBO tem
  abas Pendentes e Enviados. Cada grupo de 01/12 é classificado pela
  situação registrada. Em produção, 1398 ficou conciliado e 1399, 1400
  e 1401 ficaram pendentes. A ativação preservou 121 tabelas e dispensou
  migração. Relatório em
  `C:/ProgramData/EndemiasWeb/ativacao-tbo2422-resultado.json`.

- **2.42.1**, release `aba2bc0`, ativa desde 04/12/2026. A prévia do TBO
  oferece um único botão de envio. O VSATT resolve o cadastro territorial
  automaticamente e solicita a confirmação do grupo. A publicação não
  exigiu migração, preservou 121 tabelas e confirmou as entradas do sistema.
  Relatório em `C:/ProgramData/EndemiasWeb/ativacao-tbo2421-resultado.json`.

- **2.42.0**, release `1073de4`, ativa desde 04/12/2026. A fila TBO aceita
  o código municipal e a geometria da malha ativa do GeoVSATT para cadastrar
  o quarteirão no Conta Ovos junto com a ação, após confirmação. A consulta
  em produção validou o contorno único de 20 vértices do quarteirão 1398 de
  Tamboara e o escopo da chave. A migração `0061` preservou 121 tabelas
  existentes. Nenhuma visita foi enviada durante a implantação.
  Relatório em `C:/ProgramData/EndemiasWeb/ativacao-tbo2420-resultado.json`.

- **2.41.1**, release `97eb333`, ativa desde 04/12/2026. A importação
  TBO lê a situação pelo nome exato da pergunta e aceita somente situações
  válidas. Foram recuperadas as situações de 105 visitas de Tamboara de
  01/12/2026 usando o Kobo e os formulários oficializados no VSATT. A
  correção atualizou somente a situação e registrou auditoria. As prévias
  dos quatro quarteirões passaram na validação. A ativação preservou 121
  tabelas e está registrada em
  `C:/ProgramData/EndemiasWeb/ativacao-tbo2411-resultado.json`.

- **2.41.0**, release `5611f28`, ativa desde 04/12/2026. A migração `0060`
  criou o controle da fila **Envios TBO** em Ovitrampas. A ativação validou
  os backups, preservou 119 tabelas existentes e restabeleceu o Kobo. O
  acesso público confirmou a versão. A conferência inicial identificou
  quatro grupos em 01/12/2026, com o recorte ainda por definir e zero envios.
  O SisPNCD mantém sua própria fila de pendências. Consulte
  [o guia de operação](CONTA_OVOS_TBO.md) e o relatório em
  `C:/ProgramData/EndemiasWeb/ativacao-tbo2410-resultado.json`.

- **2.40.3**, release `cec4be0`, ativa desde 03/12/2026. A migração `0059`
  habilitou o limite de 150 cápsulas para a compensação Município → SESA.
  A ficha oferece a compensação em novas entregas SESA. O extrato registra
  os ajustes por fonte, e a auditoria registra o responsável. A tela
  publicada confirmou 150 restantes e 870 saídas municipais históricas.
  A ativação preservou 118 tabelas. Relatório em
  `C:/ProgramData/EndemiasWeb/ativacao-esporo2403-resultado.json`.
- **2.40.2**, release `7697cf1`, ativa desde 03/12/2026. É possível editar
  a data, a quantidade, a fonte e a baixa ZooMed de entregas históricas e
  confirmadas na ficha do animal. A edição registra auditoria e respeita
  a classificação na abertura do estoque. A ativação preservou 118 tabelas
  e restabeleceu o Kobo. Relatório em
  `C:/ProgramData/EndemiasWeb/ativacao-esporo2402-resultado.json`.
- **2.40.1**, release `2294d7a`, ativa desde 03/12/2026. A coluna Receita
  e medicação mostra o saldo e a previsão de cada receita. A ficha permite
  confirmar e reabrir a baixa ZooMed das entregas do estoque atual. A
  migração `0058` adicionou a autoria para novos lançamentos. A ativação
  validou o backup, comparou 118 tabelas e restabeleceu o Kobo. Relatório
  em `C:/ProgramData/EndemiasWeb/ativacao-esporo2401-resultado.json`.
- **2.40.0**, release `0916bbb`, ativa desde 03/12/2026. Visitas, Doentes
  e Estoque são abas principais da Esporotricose no Ambiental. A lista de
  doentes traz mapa de bloqueio, saldo da receita e previsão de entrega.
  O Estoque lista saídas com vínculo à ficha. As migrações `0056` e `0057`
  classificaram 15 receitas pendentes como aguardando o veterinário e
  criaram o arquivo auditável de visitas apagadas. A ativação validou o
  backup, comparou 117 tabelas anteriores e restabeleceu o Kobo.
  Relatório em `C:/ProgramData/EndemiasWeb/ativacao-esporo2400-resultado.json`.
- **2.39.1**, release `03d9286`, ativa desde 02/12/2026. O estoque de
  Esporotricose exibe as saídas históricas e do período por fonte. A lista
  mostra a última entrega, a receita, o bloqueio e os anexos. Foram
  recuperadas quatro entregas municipais do backup de corte, totalizando
  120 cápsulas, com os vínculos originais às receitas. A conferência
  publicada mostrou saldos de 270 cápsulas do Município e 260 da SESA,
  com 20 de 67 fichas sem entrega registrada. A ativação validou o backup
  e as entradas do sistema. Relatório em
  `C:/ProgramData/EndemiasWeb/ativacao-esporo2391-resultado.json`.
- **2.39.0**, release `833f74a`, ativa desde 02/12/2026. A migração
  `0055_esporotricose_abertura_estoque.sql` abriu o estoque físico da
  Esporotricose com 260 cápsulas da SESA e 270 do Município, conferidas
  pela equipe. O corte ocorreu às 15h47. Foram conciliadas 91
  entregas no ZooMed e arquivadas quatro entregas exclusivamente locais e
  20 movimentos antigos. A ativação validou os backups, preservou 114
  tabelas fora dos dois conjuntos migrados e 765 arquivos operacionais.
  As entradas locais e do Tunnel responderam na nova versão. O relatório
  está em `C:/ProgramData/EndemiasWeb/ativacao-esporo2390-resultado.json`.
- **2.38.0**, release `6ee12d2`, ativa desde 01/12/2026. A ativação confirmou
  os backups, a preservação das 115 tabelas existentes e os logins de
  Endemias, Ambiental e GeoVSATT no acesso local e na origem do Tunnel.
  A atualização do GeoVSATT não exigiu migração. O relatório está em
  `C:/ProgramData/EndemiasWeb/ativacao-acoesbri2380-resultado.json`.
  A migração `0054_acoes_instituicoes.sql` incluiu equipamentos,
  responsável e ACS em ações. Foram vinculadas 48 ações educativas e 13
  registros de BRI, incluindo São Francisco confirmado pelo setor. O caso
  do CMEI Castelo dos Sonhos permanece em revisão.
  A migração `0053_pessoal_folgas_adiantamentos.sql` foi aplicada na 2.33.0.
  A migração aditiva `0052_pessoal_folgas.sql` foi aplicada na 2.31.0.
  A migração `0051_geovsatt_posicoes_tubitos_liraa.sql` foi aplicada na 2.30.3.
  A primeira leitura do Sheets, feita na 2.29.0, consta em
  `C:/ProgramData/EndemiasWeb/ativacao-geovsatt2290-sincronizacao.json`.
- O portal `vsatt.com.br` apresenta Endemias, Ambiental e GeoVSATT. O Tunnel
  encaminha para Waitress em
  `127.0.0.1:5001`. O acesso local usa as portas 5000 (Endemias) e
  5004 (Ambiental). A tarefa `Endemias - Servidor` inicia o servidor Windows.
- Contas comuns entram nos setores autorizados. Admin e superadmin acessam
  os dois setores. Pilotos incluem o superadmin para teste próprio.
- PostgreSQL `endemias` é produção. PostgreSQL `endemias_teste` e SQLite
  temporário servem a ensaios. Os backups operacionais ficam em
  `D:/BackupsEndemias`.

## Homologação do GeoVSATT

- A 2.37.1 libera todo o histórico de visitas. A conferência é paginada em
  até 100 visitas por página e o mapa recebe o recorte em lotes. A conferência
  em produção percorreu 19.790 registros, com 3.306 localizados, 994 com
  posição aproximada e 15.490 sem posição.

- A 2.37.0 retirou o Nominatim e incluiu a camada de visitas do Endemias,
  com filtros, cores por situação e localização pelo CNEFE. A aba
  **Georreferenciar visitas** exibe a normalização e recebe as coordenadas
  de endereços completos pendentes. No ensaio com os dados operacionais,
  291 tubos tinham posição localizada e 36 tinham posição aproximada.
  [Visitas realizadas e localização pelo IBGE](GEOVSATT_IMPLEMENTACAO.md#visitas-realizadas-e-localização-pelo-ibge)

- A 2.36.0 inclui microáreas dos ACS da Territorialização, com filtro de
  cobertura e identificação da microárea no painel de notificações. A base
  local de referência reúne 89.810 feições em dez camadas, incluindo 30.559
  lotes do Paraná Interativo e 54.839 endereços do IBGE/CNEFE. A consulta
  carrega o recorte visível conforme o zoom. [Bases e microáreas](GEOVSATT_IMPLEMENTACAO.md#bases-cartográficas-de-referência-e-microáreas)
  A conferência em produção encontrou 142 microáreas cadastradas, com ACS
  atribuído em 58. Das 469 coletas consultadas, 292 têm posição validada pelo
  sistema, incluindo dez pela regra de variante de logradouro no quarteirão.

- A 2.35.1 sincroniza o tamanho do canvas do MapLibre quando o mapa passa
  para a folha de impressão ou muda de tamanho. Isso mantém as manchas de
  calor alinhadas às camadas territoriais na prévia e no PDF.
- O ZIP CNEFE do município 4100400 está configurado no serviço e carrega
  26.238 chaves de logradouro e número. O Google Sheets de dengue está
  conectado por conta de serviço leitora. A primeira sincronização registrou
  442 notificações, sendo 317 de 2025 e 125 de 2026, com 14 conflitos.
- **Gerenciar camadas** reúne abas de estilos, dengue e coletas de tubo
  exclusivas do superadmin. A camada de tubos considera 2026 em diante.
  Tubos vinculados a PEs seguem as coordenadas do ponto no cadastro.
  Em **Coletas de tubo**, o CSV para Google Earth e o retorno por KML
  foram validados de ponta a ponta com dois endereços públicos.
  O acompanhamento da localização foi validado com duas posições no Brave.
  O teste em modo avião ainda será feito em aparelho. O redirecionamento
  dos mapas antigos aguarda a conferência de Endemias e Ambiental.
  [Operação no GeoVSATT](GEOVSATT_IMPLEMENTACAO.md#operação-de-campo-a-partir-da-2300)
- **Pacientes de dengue**, no Endemias, abre no ano corrente, mantém 2025
  para consulta histórica e imprime o bloqueio de 200 m a partir de 2026.
  Após a sincronização da 2.33.1 em 27/11, 118 de 125 notificações de 2026
  têm coordenadas no município. A leitura recuperou cinco latitudes com
  vírgula final em AA. Os sete números pendentes se repetem na coluna B
  em 15 linhas de pacientes distintos e exigem conferência na origem.
- Em 27/11, havia 469 coletas desde janeiro, das quais 467 tinham resultado.
  Na 2.30.2, há 229 localizadas, sendo 169 pelo cadastro de PE, 55 pelo CNEFE
  e cinco pela coincidência de endereço com uma ovitrampa no quarteirão.
  Restaram 190 coletas em 115 endereços, 39 vinculadas a nove PEs que precisam
  de coordenadas e 11 de PE sem vínculo. Em coletas já localizadas sem vínculo
  com PE, o superadmin pode corrigir a posição visualmente no mapa, incluindo
  os tubos do LIRAa a partir da 2.30.3. Em conferência posterior, três PEs
  receberam coordenadas publicadas pelo IAT e pelo CREA-PR, confirmadas nos
  quarteirões cadastrados. Esses três PEs abrangem 15 das coletas pendentes
  do recorte de 27/11. Outros seis PEs receberam os pinos informados pelo
  setor, conferidos na malha e reabertos no Endemias após salvar. Eles
  abrangem mais 24 coletas do mesmo recorte. Com confirmação do setor, a
  Cal Elói (PE-0020) passou do quarteirão 150 para o 791 em Sede. As seis
  visitas que originaram as 11 coletas de PE sem vínculo foram conferidas
  pelas submissões do Kobo. Todas registram a ORPEC no número 4250. O alias
  `WADISLAU BUGALSKI - ORPEC` foi cadastrado para o PE-0028 em Lamenha.
  Na 2.34.1, o CNEFE localizou mais quatro coletas em três endereços pela
  equivalência confirmada dos nomes de duas vias, com o mesmo número e
  quarteirão. O recorte tem 283 coletas localizadas por endereço ou
  cadastro e 186 coletas em 112 endereços para revisar.
  Na 2.34.0, 36 das 38 coletas sem número têm uma posição provisória na
  malha. São 24 entre o centro interno da quadra e o logradouro da visita
  e 12 no centro interno. Essas coletas continuam na lista de revisão e
  ficam fora do mapa de calor até a confirmação. As outras duas têm
  divergência entre a localidade da visita e a do quarteirão na malha.
  A base de faces de logradouros do IBGE, incluída na 2.34.2, permitiu
  calcular o ponto a meio caminho da via para mais duas dessas coletas.
  Agora são 26 entre a quadra e a rua e dez no centro interno.
- A partir da 2.32.0, coletas têm filtros por espécie e tipo de trabalho na
  camada, no painel administrativo e nos CSVs desse painel. Em **Posições
  pendentes**, o superadmin pode marcar a primeira posição no mapa e abrir o
  cadastro ou a revisão de vínculo para coletas de PE. O mapa de calor usa
  os filtros da fonte e preserva raio, intensidade e opacidade nas composições.
- As folhas de bloqueio de dengue, esporotricose e ovitrampa usam nomes de ruas
  sobre seus eixos. No ensaio em A4 com a malha de Tanguá, couberam 16 etiquetas
  sobre o mapa e 11 quarteirões na lista de duas colunas.

## Continuidade por módulo

- **Positividade de Coletas.** A 2.35.0 abre em Focos positivos por imóvel,
  com um foco por visita positiva. O modo Amostras positivas lista os tubos
  do laboratório individualmente. Totais por localidade e Excel seguem o
  modo e os filtros selecionados. [Regra de contagem](POSITIVIDADE_HISTORICA.md)
- **Controle de Pessoal.** A aba Servidores reúne o cadastro. A aba Folgas e
  Ausências reúne créditos com validade, agenda administrativa de folgas e
  faltas e extrato por servidor. A 2.33.0 acrescenta adiantamento com saldo
  negativo, compensação de débitos e a aba Relatórios com Excel e PDF.
  Admin e superadmin acessam o módulo no Endemias e no Ambiental. A exclusão
  definitiva é exclusiva do superadmin. [Guia de operação](CONTROLE_PESSOAL_FOLGAS.md)
- **Esporotricose.** O Ambiental reúne Registros, Animais e Localidades em
  Visitas. Doentes abre a lista com mapa de bloqueio e medicação. Estoque
  reúne os saldos e as saídas com links para a receita. Entregas registradas
  na receita geram saída automática e entram na fila de baixas ZooMed. As exportações de visitas
  e de doentes seguem os filtros. A migração `0045` arquivou os campos
  de origem disponíveis. Foram recuperadas 910 de 2.312 visitas do Kobo.
  As outras 1.402 seguem com os dados presentes no VSATT.
  [Abertura e operação do estoque](ESPOROTRICOSE_ABERTURA_ESTOQUE.md)
- **LIRAa.** O ciclo de 2026 foi encerrado pelo usuário. O superadmin gerencia
  os ciclos e o resumo conserva as visitas, leituras e índices. Use os guias
  para interpretar inclusões, metas, sequências e resultados.
  [Operação do ciclo](LIRAA_OPERACAO_CICLO.md) ·
  [Integração Kobo](LIRAA_INTEGRACAO_OPERACIONAL.md) ·
  [Notificações](NOTIFICACOES_LABORATORIO.md)
- **Formulários.** Kobo e formulários internos convivem durante o piloto.
  O agente envia e o admin ou superadmin revisa antes da gravação definitiva.
  O aplicativo de campo oferece preparação offline para as contas do piloto,
  com atualização em conexão. Avisos Web Push têm fluxo de teste no sininho.
  [Formulários internos](FORMULARIOS_INTERNOS_KOBO.md) ·
  [Piloto RG](PILOTO_PWA_RG.md)
- **Ovitrampas e Conta Ovos.** Consultas e indicadores usam o espelho local
  da API. A sincronização GET e o envio remoto de leituras são ações distintas.
  O envio remoto é explícito e exige confirmação. Armadilhas oferece KML.
  [Interface](CONTA_OVOS_INTERFACE.md) · [API](CONTA_OVOS_API.md)
- **Territorialização.** O GeoJSON ativo contém os quarteirões. A cartografia
  local e as bases de mapa sustentam a consulta RG e a impressão.
  [GeoJSON de quarteirões](REGISTRO_GEOGRAFICO_GEOJSON.md) ·
  [Mapas-base](MAPAS_BASE_CARTOGRAFICA.md)

## Pendências operacionais

- Conferir a tarefa automática do Kobo após a retomada de 26/11. A consulta
  exige permissão de administrador do Windows.
- Retomar o exercício de restauração integral em VM isolada. Para guardar
  backups fora do servidor, siga a rotina de cópia protegida.
  [Rotina de backup](ROTINA_BACKUP_GOOGLE_DRIVE.md)
- Homologar os formulários offline e a entrega de Web Push com o aplicativo
  fechado em aparelhos reais do piloto.
- O Windows do servidor está fora de suporte e o acesso local segue em HTTP.
  Esses pontos ficaram para uma etapa de infraestrutura.
  [Infraestrutura](CLOUDFLARE_INFRAESTRUTURA.md) ·
  [Segurança](CORRECOES_SEGURANCA_180.md)

## Projetos futuros

- **Central de campo**. Ampliar a tela com consultas resumidas de visitas
  e tubitos disponíveis para o próprio agente.

- **GeoVSATT** (`geo.vsatt.com.br`). Na 2.20.0, a composição A4 permite escolher
  o recorte, o layout, as camadas e a base. A folha inclui legenda, escala,
  norte e nota. A população por área usa as residências do RG e informa a
  cobertura de quarteirões. A exportação CSV, GeoJSON e KML exige autorização
  por conta e camada e gera registro de auditoria.
  O acervo QGIS fornece os quarteirões e polígonos de localidades. O limite
  municipal aparece na abertura e o Esri pode ser escolhido no seletor.
  O catálogo administra importações, versões, metadados, permissões, estilos
  e etiquetas por camada. O mapa respeita os filtros aplicados na composição.
  A busca de endereço oferece sugestões do RG. Ovitrampas, pontos estratégicos
  e ações com coordenadas estão disponíveis conforme a permissão do setor.
  Entre 64 cadastros de Esporotricose animal, 60 têm coordenadas e quatro não
  têm. A apresentação anterior deslocava 36 dos 60 em mais de 100 m, com
  máximo de 177,1 m e um centro de célula além da divisa. Admin e superadmin
  agora veem a posição cadastrada. A publicação não alterou esses cadastros.
  O modo CEP / BrasilAPI e a imagem Sentinel‑2 continuam disponíveis.
  O acervo importado tem 12 camadas e 3.862 feições. Consulte
  [a continuidade do GeoVSATT](GEOVSATT_IMPLEMENTACAO.md).
  A versão 2.23.0 acrescentou os raios de 150 m do mapa de Esporotricose do
  Ambiental. O mapa cruza os raios com a malha ativa, mostra a situação e
  a data do bloqueio e oferece acesso ao RG e à folha do caso no Ambiental.
  A camada de execução por quarteirão depende do registro de campo.
  A versão 2.24.0 acrescentou os quarteirões trabalhados do Endemias e
  LIRAa, com filtros por período, tipo e localidade, impressão e exportação.
  A versão 2.25.0 acrescentou ortofotos MBTiles com publicação por versão,
  permissões e uso em composições. O acervo fornecido até aqui é vetorial.
  A versão 2.26.0 acrescentou classificação por faixas numéricas, prévia de
  simbologia e etiquetas compostas configuráveis.
  A versão 2.27.3 acrescenta painel de feições, símbolos na legenda
  lateral, calor e busca Nominatim pelo maps.co. A cópia offline reúne
  camadas e ortofotos autorizadas, o recorte OpenFreeMap, busca, RG, medições,
  impressão, configuração de calor em composições e filtros das visitas
  dentro do período baixado. A busca offline aceita endereços completos do
  RG e a interface retoma a cópia se o servidor ficar indisponível.
- **Biblioteca VSATT** (`biblioteca.vsatt.com.br`, nome provisório). Acervo
  interno de referências de Vigilância em Saúde, com documentos, links,
  vídeos e imagens.

## Referências de operação

- [Divisão por setor](DIVISAO_SETORES_200.md)
- [Inicialização automática](INICIALIZACAO_AUTOMATICA.md)
- [Importação automática do Kobo](KOBO_IMPORTACAO_AUTOMATICA.md)
- [Ambiente e configuração](configuracao_ambiente.md)
- [Auditoria e logs](AUDITORIA_E_LOGS.md)
- [Permissões do superadmin](SUPERADMIN_PERMISSOES.md)
- [Migração PostgreSQL](MIGRACAO_POSTGRESQL.md)

Atalhos de execução pontual ficam em `C:/VSATT-Temporarios`. O histórico das
implantações e notas detalhadas anteriores está no commit `de21b05`, nos dois
arquivos de contexto, e nos guias de cada módulo.
