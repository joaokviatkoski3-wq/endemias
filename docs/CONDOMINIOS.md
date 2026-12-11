# Condomínios: cadastro e estimativa populacional

Esta funcionalidade está preparada na versão de desenvolvimento 2.53.0; sua
presença neste documento não indica implantação em produção ou importação de dados.

O cadastro permite registrar a situação, unidades, ocupação confirmada,
moradores, coordenadas e acompanhamentos. A importação assistida aceita a
planilha municipal original, apresenta uma prévia e só grava os itens escolhidos.
Uma nova importação pode atualizar um cadastro da mesma origem: campos vazios
não substituem valores existentes, ocupação e moradores são preservados e
coordenadas só são alteradas quando escolhidas explicitamente. Se a ficha tiver
mudado depois da prévia, é necessário preparar outra importação. A exportação
XLSX é um relatório do cadastro; para atualizações em lote, utilize a planilha
municipal de origem na importação assistida.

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

Antes da implantação, aplicar a migração PostgreSQL `0062_condominios.sql`
conforme o procedimento de produção e validar a disponibilidade dos módulos.
Nenhuma importação de registros reais deve ser presumida a partir dos testes.

Em 11/12/2026, o ensaio `scripts/testar_condominios_postgresql.py` passou em
`endemias_teste`, com tabelas temporárias e dados fictícios. Cobriu migração,
importação e atualização assistidas, vínculo, acompanhamento e estimativas do
RG, microárea e GeoVSATT. A planilha municipal também foi ensaiada em banco
SQLite isolado, sem importá-la para produção. Os testes específicos do módulo
e os testes selecionados de RG e microáreas passaram; a bateria geral não foi
concluída.
