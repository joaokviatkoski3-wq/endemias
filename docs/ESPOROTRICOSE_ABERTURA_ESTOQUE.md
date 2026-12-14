# Virada do estoque de Esporotricose

A versão 2.39.0 reúne Visitas e Doentes. O estoque calcula o saldo por fonte a partir da abertura física. O histórico do ZooMed fica no extrato e nas receitas correspondentes.

## Ativação em 02/12/2026

A versão 2.39.0 entrou em produção com corte às **15h47** e contagem
física conferida pela equipe. Os 91 registros do ZooMed foram conciliados
por fonte. A entrega SESA de 30 cápsulas que estava pendente foi vinculada
à entrega existente no VSATT, mantendo um único registro.

O backup protegido guarda os quatro registros municipais exclusivamente
locais, somando 120 cápsulas, e os 20 movimentos antigos. Entradas e saídas
do período começaram em zero, com a fila de baixas vazia. A ativação
comparou 114 tabelas fora dos conjuntos migrados e 765 arquivos operacionais.
O relatório está em `C:/ProgramData/EndemiasWeb/ativacao-esporo2390-resultado.json`.

## Histórico na lista, no estoque e na ficha

A partir da 2.39.1, o campo Saídas registradas mostra as entregas de todo
o histórico. O cartão indica as saídas do período, as anteriores
confirmadas no ZooMed e as anteriores registradas apenas no VSATT.
Somente as saídas do período entram no cálculo do saldo atual.

O extrato abre a entrega na receita do animal. A lista indica a última
entrega com data conhecida, quantidade e fonte. O CSV segue os filtros
da lista e inclui os campos da última entrega.

A correção foi ativada em 02/12/2026. As quatro entregas municipais de
120 cápsulas foram recuperadas como histórico VSATT em suas receitas
originais. A última entrega voltou a aparecer em três fichas. As 91
entregas do ZooMed foram conferidas antes da mudança. Restaram 20 fichas
sem entrega registrada entre 67. O extrato municipal reúne 870 cápsulas
do ZooMed e 120 do VSATT. A tela publicada confirmou o histórico de
1.900 cápsulas da SESA, fila vazia e saldo de abertura preservado.

Em 03/12/2026, a comparação das 91 linhas do ZooMed com o extrato
publicado por fonte, data e quantidade encontrou uma diferença de ano
em uma entrega de 30 cápsulas da SESA. O ZooMed exibe 13/03/2025. A
data de 13/03/2026 no VSATT já havia sido confirmada pelo operador em
[18/11/2026](CONCILIACAO_ZOOMED_20261118.md). As outras 90 linhas
coincidiram nesse recorte. O VSATT manteve quatro entregas municipais
exclusivamente locais, com 120 cápsulas. Não havia saídas novas ou
baixas pendentes. Os saldos exibidos eram 260 da SESA e 270 do Município.

## Organização da 2.40.0

Doentes abre diretamente na lista. Estoque tem uma aba própria. A lista
traz o mapa de bloqueio, as cápsulas prescritas, entregues e restantes
e a próxima entrega prevista com base nas informações registradas.
A situação da receita distingue pendências do tutor e do veterinário.
As 15 pendências existentes receberam o motivo veterinário na migração 0056, em 03/12/2026.
O filtro de pendência e o CSV seguem os motivos da ficha. O Estoque
também lista as saídas por fonte e período, com links para as entregas.

Administradores podem apagar visitas sem vínculo com ficha clínica.
A migração 0057 guarda uma cópia da visita e dos registros de campo com
o responsável pela exclusão. A importação ignora o UUID de uma visita
apagada. O envio original permanece no Kobo.

## Autoria, baixa e receitas na 2.40.1

Nas novas saídas, **Registrado por** identifica a conta do VSATT que
lançou a entrega. A coluna **Situação** mostra quem confirmou a baixa no
VSATT após o lançamento no ZooMed. Entregas anteriores sem autoria
preservada aparecem como **Sem autoria registrada**. O campo
**Responsável pela Entrega** do ZooMed identifica o responsável informado
no relatório daquele sistema.

Em **Receitas e entregas**, use **Confirmar baixa ZooMed** depois do
lançamento no ZooMed. Para corrigir uma confirmação no VSATT, use
**Reabrir baixa ZooMed**. A entrega volta à fila do estoque pelo mesmo
registro e o saldo permanece igual. A auditoria anota a mudança e o
responsável. As entregas conciliadas na abertura seguem no histórico.

Na lista de doentes, **Receita e medicação** mostra cada receita com a
data, o total entregue, o saldo individual e a previsão quando houver.
Receitas totalmente atendidas aparecem como **Entrega completa**. O link
leva à receita correspondente na ficha.

## Edição na 2.40.2

Em **Receitas e entregas**, o botão **Editar entrega** corrige data,
quantidade, fonte e situação da baixa, inclusive após confirmação ou em
entregas históricas. A auditoria guarda o operador e os valores anteriores
e novos. A classificação da entrega na abertura do estoque permanece. As
entregas históricas seguem no extrato. As alterações físicas nas entregas do
estoque atual recalculam o saldo pela própria entrega.

## Conciliação municipal em 03/12/2026

O ZooMed prevalece nas divergências das entregas municipais. A conferência
das 29 entregas por tutor, data e quantidade manteve os vínculos com as
receitas já validadas. A listagem de animais do ZooMed permitiu conferir as
17 fichas vinculadas e ajustar os dados de identificação divergentes.
Quatro entregas locais, de 120 cápsulas, saíram do extrato ativo e foram
arquivadas com seus dados e vínculos originais em backup protegido. A
operação foi registrada em auditoria. O extrato ativo ficou em **29
entregas e 870 cápsulas**, conforme o ZooMed.

O backup anterior ao corte confirmou **990 cápsulas municipais recebidas**.
O saldo contábil a partir dos recebimentos e das saídas conciliadas é
**120 cápsulas**. A abertura física cadastrada em 02/12 continua em
**270 cápsulas**. A diferença de **150 cápsulas** foi tratada no fluxo de
compensação descrito a seguir. A conciliação das entregas foi pontual.

## Compensação Município → SESA

Em 03/12/2026, a equipe confirmou 270 cápsulas no estoque municipal e
autorizou a compensação de **150 cápsulas** pela divergência antiga de
classificação entre fontes. Na ficha, escolha a fonte **SESA** e marque
**Aplicar compensação do Município nesta entrega SESA** ao registrar uma
entrega que faça parte desse acerto. O VSATT aplica o menor valor entre
a quantidade entregue e o limite restante.

A compensação reduz o saldo municipal e credita a mesma quantidade à
SESA. A quantidade total entregue é debitada da SESA e segue o processo
usual de baixa ZooMed. O extrato registra a compensação separadamente
da entrada por recebimento e da saída da receita. A auditoria mantém o
responsável e o histórico das correções. A opção desaparece ao esgotar
o limite. Reduzir ou estornar uma entrega devolve a parte correspondente
ao limite, e transferir a entrega para o Município estorna sua compensação.

## Referência do corte

| Fonte | Contagem física informada | Entregas consultadas | Cápsulas entregues no ZooMed |
|---|---:|---:|---:|
| SESA | 260 | 62 | 1.900 |
| Município | 270 | 29 | 870 |

O relatório municipal do ZooMed é a referência das saídas históricas.
A contagem física no corte estabelece a abertura do estoque.

## Cobertura das receitas

**Necessidade dos gatos em tratamento** soma as cápsulas que ainda faltam
entregar em cada receita com quantidade definida. A conta usa as entregas
registradas, inclusive as que aguardam baixa ZooMed. O excedente entregue
para uma receita fica vinculado a ela. O cartão sinaliza quantos gatos em
tratamento estão sem receita ou com quantidade a definir.

**Cobertura do estoque** compara essa necessidade com a soma dos saldos
registrados da SESA e do Município.

## Preparação

1. Homologue a candidata com os saldos de teste. Em produção, mantenha a abertura e a atualização na mesma janela operacional.
2. Pause os lançamentos e preserve um dump externo protegido do PostgreSQL, além do backup de anexos. Valide o catálogo e o acesso controlado às cópias. Registre a contagem por fonte, o responsável e a data e hora do corte com fuso.
3. Aplique a migração aditiva 0055 conforme o fluxo oficial. Obtenha as assinaturas pós-migração com a consulta abaixo. Guarde o relatório ZooMed atualizado, as correspondências conferidas e o plano fora do repositório. Preserve as referências das linhas e mantenha cada linha legítima repetida como registro independente.
4. Vincule cada linha ZooMed à receita confirmada e, quando já existir, ao ID da entrega VSATT. Use o número da entrega, a identificação do tutor, a data, a fonte e a quantidade. Quando a correspondência for ambígua, confirme com a equipe pela ficha antes de aplicar. O histórico preserva observações das entregas correspondentes.
5. Preencha o plano privado com os campos descritos abaixo. Revise a prévia com os totais do ZooMed, a contagem física, as quantidades de registros arquivados e as assinaturas do VSATT.

## Comandos no checkout da candidata

Inventário em consulta somente leitura, após a migração de esquema:

~~~powershell
python scripts/abrir_estoque_esporotricose.py --database endemias --inventario
~~~

Prévia e aplicação usam o mesmo plano e o mesmo arquivo de origem. Ajuste os caminhos para os arquivos privados usados na virada.

~~~powershell
python scripts/abrir_estoque_esporotricose.py --database endemias --plano $plano --origem-zoomed $relatorio
python scripts/abrir_estoque_esporotricose.py --database endemias --plano $plano --origem-zoomed $relatorio --aplicar --confirmar-banco endemias --backup $dump --pg-restore $pgRestore
~~~

O plano JSON contém:

- corte em ISO 8601 com fuso e nome do responsável em responsavel.
- saldos com as chaves Município e SESA e as quantidades físicas inteiras.
- zoomed_sha256 do relatório, backup_sha256 do dump e assinaturas_vsatt do inventário.
- totais_zoomed por fonte, com registros e capsulas conforme o relatório do corte.
- entregas com referencia única da linha, fonte, data ISO, quantidade, id_receita confirmado e id_entrega para o registro existente. Omitir id_entrega somente quando a equipe confirmar que o registro ZooMed precisa ser incluído na receita indicada.

A aplicação valida assinaturas e totais sob bloqueio e grava a abertura e o histórico em uma transação. Entregas ausentes da referência e movimentos manuais antigos saem da base operacional após a verificação do backup. Repetir o plano aplicado retorna ja_aplicado. O relatório original e o plano guardam as correspondências usadas.

## Liberação

Confira os saldos de abertura, entradas e saídas do período em zero, extratos históricos por fonte, fila vazia e amostras de fichas, receitas e anexos. Reative os lançamentos após a conferência. Um lançamento real na receita desconta o saldo e entra na fila. Quando a equipe registrar a entrega no ZooMed, Confirmar baixa no VSATT conclui a pendência e mantém o saldo.
