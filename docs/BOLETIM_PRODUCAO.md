# Boletim de Produção

A consulta reúne indicadores automáticos do período selecionado. Os períodos fixos seguem o ano civil, em intervalos de um, dois, três ou quatro meses. O período personalizado inclui as duas datas informadas.

A tabela, a prévia, o texto, a imagem, o Excel e a impressão usam o último período consultado. Marque os indicadores que deseja incluir nas saídas, inclusive os com quantidade zero. Para aplicar novos filtros, selecione **Consultar**. Valores e linhas manuais salvos no fluxo anterior permanecem no banco histórico. A consulta usa os dados operacionais atuais e não grava boletins.

Em ambiente isolado, execute `python -m unittest tests.test_boletim_mensal_postgresql_compat` e os testes do boletim em `tests.test_security`. O roteiro `python scripts/testar_boletim_mensal_postgresql.py` valida o fluxo em tabelas temporárias do banco `endemias_teste` e confere as contagens públicas.
