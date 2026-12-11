# Condomínios: cadastro e estimativa populacional

Esta funcionalidade foi implantada na versão 2.53.0 em 11/12/2026. A planilha
municipal foi importada em produção no mesmo dia: 86 registros, 72 com
coordenadas. Situações e vínculos com o RG exigem revisão.

O cadastro permite registrar a situação, unidades, ocupação confirmada,
moradores, coordenadas e acompanhamentos. Novos registros e atualizações são
feitos manualmente na página; a importação de planilhas não está disponível
na interface. A exportação XLSX é um relatório do cadastro.

Um administrador deve conferir situação e localização e vincular cada imóvel
residencial do RG ao condomínio correspondente. O vínculo é exclusivo para
evitar dupla contagem. É possível informar ocupação e moradores por imóvel;
quando há um único imóvel vinculado, a ficha pode fornecer esses valores.
Em obras sem ocupação confirmada, a parcela vinculada contribui zero e é
sinalizada para revisão. Sem vínculo, não é possível identificar e retirar do
RG uma obra automaticamente: o sistema apresenta um aviso e mantém os totais
do RG. Situações desconhecidas também exigem conferência.

RG, microáreas e estimativa por área no GeoVSATT usam a mesma regra. A área
desenhada distribui a população estimada do quarteirão pela proporção da área
intersectada; isso é aproximação, não a localização exata de cada morador.
A camada de condomínios aparece no GeoVSATT com as coordenadas cadastradas;
coordenadas de origem precisam ser conferidas antes de uso operacional.

A migração PostgreSQL `0062_condominios.sql` foi aplicada na implantação.
O backup anterior à importação está em `C:/ProgramData/EndemiasWeb` na pasta
`importacao-condominios-20261211-090057`; o resultado da operação está em
`C:/VSATT-Temporarios/importacao-condominios-20261211.json`.

Em 11/12/2026, o ensaio `scripts/testar_condominios_postgresql.py` passou em
`endemias_teste`, com tabelas temporárias e dados fictícios. Cobriu migração,
importação e atualização assistidas, vínculo, acompanhamento e estimativas do
RG, microárea e GeoVSATT. A planilha municipal também foi ensaiada em banco
SQLite isolado, sem importá-la para produção. Os testes específicos do módulo
e os testes selecionados de RG e microáreas passaram; a bateria geral não foi
concluída.
