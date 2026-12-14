# EPIs e Equipamentos

Versão 2.56.0 em homologação, 14/12/2026. Exclusivo de Endemias.

## Central de campo

O card azul **Retirar materiais** abre `/epi/campo`. O servidor escolhe a data de recebimento e as quantidades, confere os itens e aceita o termo em cada retirada. A data pode ser retroativa. O número usa o ano da confirmação e o identificador sequencial global. O horário de confirmação vem do servidor.

O formulário exige conexão. A Central pode ser aberta offline, mas o card informa a necessidade de internet. O módulo não usa a fila de diários. Se houver dúvida após uma interrupção, confira **Minhas retiradas** antes de iniciar outro registro. A mesma confirmação assinada pelo sistema pode ser reenviada sem duplicar o registro. Outra retirada do mesmo material em até 24 horas gera um aviso na revisão.

A conta autenticada é a referência para o histórico pessoal. Nome, matrícula, função e datas vêm do vínculo explícito com o agente, quando houver. Sem vínculo, a identificação usa a conta e seu nome. Confira o vínculo antes de iniciar a operação. Usuário de campo, operador, admin e superadmin podem testar com a própria conta. Visualizador, conta exclusiva de laboratório e conta exclusiva da Vigilância Ambiental não participam. Superadmin usa a área Endemias.

## Administração

Em **Administração → EPIs e Equipamentos** (`/epi/gestao`), admin de Endemias e superadmin podem usar quatro abas.

- **Materiais** permite cadastrar, editar, disponibilizar, indisponibilizar e arquivar. Cadastre um material por tamanho ou numeração. Unidade, CA, imagem, descrição e orientação são opcionais. As imagens são reduzidas e regravadas em JPEG. O CA opcional no cadastro não dispensa a conferência pelo setor quando exigível.
- **Retiradas** lista 25 registros por página, com filtros opcionais. Em detalhes, a anulação exige motivo, justificativa e confirmação. O original fica preservado e o servidor registra novamente os itens corretos. Não há aprovação, controle de saldo ou devolução.
- **Servidores** localiza fichas por nome e matrícula, inclusive para contas inativas. O cabeçalho da ficha usa o cadastro corrente. Cada comprovante preserva a identificação da época da retirada.
- **Relatórios** oferece PDF e Excel. Consumo soma quantidades por material, tamanho e unidade. O ranking conta retiradas. Ambos excluem anulações. O catálogo disponível considera somente filtros de material e categoria. O relatório de anulações usa a data de retirada. Os documentos de retirada mostram todos os itens do registro encontrado. O filtro por material nos totais restringe os itens somados.

O mês dos indicadores considera a data informada. A disponibilidade é manual e independe da quantidade retirada.

## Termo

O texto fica em `app_core/epi.py`. A versão é derivada do conteúdo e o texto integral aceito acompanha cada registro. O termo abre por inteiro no primeiro registro e após mudança de conteúdo. Nas demais retiradas pode ser expandido. A confirmação é feita pela conta autenticada e caixa de ciência, sem certificado digital.

A referência da ficha foi corrigida para a Portaria MTb nº 3.214, de 8 de junho de 1978. Consulte a [NR-06 publicada pelo Ministério do Trabalho e Emprego](https://www.gov.br/trabalho-e-emprego/pt-br/acesso-a-informacao/participacao-social/conselhos-e-orgaos-colegiados/comissao-tripartite-partitaria-permanente/normas-regulamentadora/normas-regulamentadoras-vigentes/nr-06-atualizada-2025-ii.pdf), itens 6.5.1 e 6.5.1.1. Antes de abandonar a ficha em papel, validar com o Município o texto, o CNPJ transcrito da ficha e o procedimento de identificação e aceite.

## Homologação e implantação

Use uma worktree isolada com dependências instaladas e pasta local `.venv`. Para a demonstração, execute `python scripts/testar_epi.py --web`. O servidor atende apenas em [127.0.0.1:5002](http://127.0.0.1:5002/login), com as contas fictícias `ficticio4` e `gestorepi` e senha da massa sintética de `scripts/preparar_massa_web_teste.py`. O SQLite é novo a cada execução. Há dez materiais, oito disponíveis. Encerre com Ctrl+C. Não insira dados pessoais reais.

- Execute `python -m unittest tests.test_epi` com a referência SQLite de teste configurada. A suíte geral usa `python -m unittest discover -s tests -t .`.
- Execute `python scripts/testar_epi.py` para ensaiar com tabelas temporárias em `endemias_teste`.
- Para homologação visual, confira o card conectado e offline, selecione dois itens, revise, volte, aceite e consulte o PDF. Na gestão, confira uma ficha, anule com justificativa e verifique a exclusão dos totais.
- SQLite recebe o esquema na inicialização. PostgreSQL requer a migração versionada `migrations/postgresql/0064_epi.sql` antes de ativar o código. A migração adiciona `epi_materiais`, `epi_retiradas` e `epi_itens`, sem inserir exemplos. Confirmar backup e verificar preservação das tabelas anteriores no procedimento de implantação. Na reversão da aplicação, preservar as três tabelas e os históricos.
- A versão é lida de `app_core/version.py`. Atualizar a Central instalada com conexão para renovar o card em cache.
