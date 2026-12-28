# Cadastro de pacientes de dengue

O cadastro de Endemias reúne notificação, identificação e contato do paciente, UBS, endereço, investigação, resultado e bloqueio. Admin e superadmin com acesso ao módulo podem cadastrar e editar fichas. A edição usa a revisão da ficha para evitar sobrescrever alterações feitas em outra sessão. A camada territorial e a impressão mantêm seus controles de acesso e recebem somente os campos usados no mapa.

## Troca da planilha pelo cadastro

A migração `0066_pacientes_dengue.sql` cria a tabela de fichas. A aplicação consulta o cadastro local e preserva o espelho anual para histórico. Quando uma notificação do histórico corresponde a uma ficha importada, a página e o mapa usam a ficha. A integração do servidor com a API do Google Sheets foi retirada.

1. Exporte a aba Geral de 2026 como CSV UTF-8 e confira o conteúdo com `python scripts/importar_pacientes_dengue.py CAMINHO_DO_CSV`. Esse comando só lê o arquivo e imprime contagens.
2. Em ambiente isolado, aplique a migração antes de usar o importador PostgreSQL. Para um ensaio SQLite descartável, passe `--sqlite CAMINHO_DO_BANCO --aplicar`.
3. No corte autorizado, com backup, migração aplicada e acesso PostgreSQL da operação, acrescente `--postgresql endemias --aplicar`. Faça a carga antes de iniciar a digitação de 2026. Uma nova execução com a mesma carga não duplica fichas. Alterações posteriores são feitas diretamente no cadastro.
4. Na página, use o filtro **Somente registros para revisão** para conferir números repetidos e pendências de preenchimento. Fichas distintas com o mesmo número de notificação são preservadas e ficam sem ponto no mapa até resolver a colisão. Abas por UBS servem para comparação com a Geral.

As fichas dispensam a atribuição ao ACS, as colunas de status e link de contato e os campos calculados da planilha. Celular e telefone permanecem para uso da equipe. A carga usa os valores da Geral e sinaliza datas opcionais inválidas, coordenadas inválidas ou incompletas e bloqueios realizados sem data.

## Portal da Vigilância Epidemiológica

A entrada fica em `/vigilancia-epidemiologica/login` no endereço de Endemias.
Na Administração de Usuários, o superadmin cadastra uma conta individual e
seleciona **Vigilância Epidemiológica**. A conta pode consultar, cadastrar e
editar fichas de dengue, revisar pendências e imprimir o mapa de bloqueio.
O acesso às demais páginas e APIs é bloqueado no servidor. Desativar a conta
revoga suas sessões. Recuperação de senha e termos usam o fluxo do VSATT.

Na versão 2.66.0, o cadastro apresenta Visão geral, Notificações, Pendências e
Bloqueios. Os cards usam o recorte da consulta e abrem os registros correspondentes.
A ficha distingue a localidade do endereço, a UBS de referência e a unidade
notificadora. Ao selecionar a localidade, o formulário sugere a UBS do catálogo.
Para uma referência diferente, selecione a unidade e confirme a exceção na ficha.

Em **Pendências**, o superadmin pode abrir **Prévia de padronização de UBS**.
A prévia lista grafias equivalentes da carga Geral de 2026 e expira em 30 minutos.
A aplicação registra auditoria e ignora fichas que foram editadas após a prévia.
Referências desconhecidas, divergências territoriais e questões das abas por UBS
continuam disponíveis para conferência. A migração `0067_portal_epidemiologia.sql`
adiciona os campos com valores iniciais compatíveis com os registros e contas atuais.

## Revisão de integridade das fichas · 2.67.1

A correção mantém a origem das fichas importadas da aba Geral de 2026 quando
ano ou número são corrigidos. Ficha manual e espelho com identidade coincidente
ficam sinalizados para revisão. Os totais contam registros nesses recortes.

A edição preserva campos omitidos e recusa revisões obsoletas. Uma ficha nova
ou com datas alteradas sinaliza nascimento posterior à notificação e exige a
correção para salvar. As inconsistências legadas permanecem visíveis em
Pendências, com edição disponível para os demais campos.

A busca aceita número completo com zeros iniciais. A ficha preserva a aba
e os filtros ao voltar. Pendências reúne resultados que precisam de revisão e
bloqueios realizados sem data. Estes podem ser salvos e ficam fora dos totais
quando há filtro por data do bloqueio.

O pacote usa o esquema existente. Passaram 15 testes focados em SQLite com
massa fictícia. Um PostgreSQL isolado confirmou vínculo, retorno de ano,
colisão e bloqueio entre escritas concorrentes de fichas. A concorrência entre
sincronização do espelho e edição não foi ensaiada.

## Lista de Notificações · 2.67.2

A aba Notificações mostra endereço, UBS, unidade notificadora, coleta de
sorologia, sintomas, critério e contaminação em sublinhas para os perfis com
acesso à ficha. No celular, os detalhes são empilhados. Telefones e observações
continuam na ficha individual.
