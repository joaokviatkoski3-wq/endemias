# Risco e alertas em Ovitrampas

**Admin e superadmin** acompanham a fila em **Ovitrampas → Risco e alertas**.
O contador do menu soma armadilhas com ação pendente, em andamento ou com
correção de leitura a revisar. O app de campo e os lançamentos do Laboratório
mantêm seus próprios acessos.

Na versão 2.64.3, a lista permite ordenar a prioridade da ação em ordem
crescente ou decrescente, combinando a escolha com faixa, situação e
localidade. Em empates, usa a contagem da leitura atual. Na consulta de ações
concluídas ou arquivadas, usa a maior prioridade do histórico daquela situação.
Armadilhas sem ação correspondente aparecem ao final.

| Faixa | Ovos | Ação operacional |
| --- | --- | --- |
| Verde, negativo | 0 | Rotina e troca de palheta. Reinicia a sequência positiva. |
| Amarelo, baixo | 1–24 | Orientação em 100 m quando a leitura anterior foi positiva no mesmo ciclo, em qualquer faixa. Nos demais casos, orientação no quarteirão. |
| Laranja, médio | 25–50 | Mapa de bloqueio do quarteirão para busca ativa e visita casa a casa. Após amarelo, manter o reforço em 100 m. Duas laranjas seguidas geram 150 m. |
| Vermelho, alto | 51–99 | Intervenção em 200 m já na primeira leitura. Vermelho consecutivo no mesmo ciclo do Calendário acrescenta a indicação de tratamento perifocal. |
| Roxo, crítico | 100 ou mais | Mutirão em 300 m imediato, com indicação de perifocal e cruzamento com notificações suspeitas. |

Laranja pode contar reincidência entre ciclos. A fila usa o
encadeamento das coletas da mesma armadilha. Uma coleta intermediária sem
contagem interrompe a comparação e aparece como **Sem leitura**, sem fechar
uma ação já aberta. No amarelo e no vermelho, o sistema usa o grupo, o ciclo e
a instalação do Calendário para confirmar a repetição dentro do mesmo ciclo.

A cor da leitura atual e a prioridade pendente são independentes. Uma queda
de faixa preserva a ação mais urgente até a gestão registrar o atendimento.
Quando a nova leitura amarela gera orientação em 100 m, a aba exibe o mapa
desse reforço junto ao da ação principal pendente. Por exemplo, uma visita
casa a casa no quarteirão continua como ação principal depois de uma sequência
de 40 e 2 ovos no mesmo ciclo.
O mapa usa o cadastro territorial da armadilha e a malha ativa do GeoVSATT.
Em **Abrir mapa**, confira se a área abre antes de encaminhar a ação à equipe.
Na versão 2.64.4, o mapa também apresenta nomes de logradouros em trechos
curtos ou com pouco espaço. Uma alteração em preparação amplia o mapa na folha
A4 e prioriza os números dos quarteirões atingidos. As ruas são etiquetadas
quando há espaço disponível. A base local precisa conter o nome e a geometria
do logradouro. Em áreas densas, confira as etiquetas na prévia de impressão.
No roxo, a camada cruza casos georreferenciados em investigação dentro de
300 m, com os mesmos acessos de Pacientes de dengue. O período inicial cobre
30 dias, ajustáveis na folha. A indicação de tratamento depende de validação
técnica e registro de execução em campo.

O alerta aparece na conclusão local do lote, antes da sincronização com o
Conta Ovos. A fila usa a data da coleta e começa em **03/12/2026**, início do
ciclo 14. Coletas anteriores ao início ficam fora da sequência de reincidência.
As correções recalculam a fila e sinalizam o acompanhamento já registrado
para revisão.

Os mapas com coletas de 2026 são identificados como **Prévia**. Em
**01/01/2027**, as ações de 2026 ainda pendentes ou em andamento saem do
contador e ficam em **Arquivadas de 2026**, com mapa para consulta. Uma leitura
de dezembro concluída em janeiro entra diretamente no arquivo. Ações
concluídas preservam seu estado. As leituras de dezembro continuam disponíveis
para comparar as novas coletas de janeiro.

## Camada de prioridades no GeoVSATT

Em **Vigilância → Ovitrampas · Prioridades**, admin e superadmin podem ver
as pendências da mesma fila. Use **Abrir no GeoVSATT** na aba de riscos para
abrir o mapa com a camada ligada. A cor indica a prioridade da ação pendente,
e os detalhes do ponto mostram a faixa e os ovos da última leitura. Clique
no ponto para destacar o quarteirão ou o raio da ação. A busca ativa
laranja inicial destaca o quarteirão. **Incluir armadilhas sem ação
pendente** amplia a visualização e mostra as leituras ausentes em cinza.
Os mapas arquivados ficam no histórico de Risco e alertas.
