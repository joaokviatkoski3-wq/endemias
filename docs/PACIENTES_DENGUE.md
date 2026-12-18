# Cadastro de pacientes de dengue

O cadastro de Endemias reúne notificação, identificação e contato do paciente, UBS, endereço, investigação, resultado e bloqueio. Admin e superadmin com acesso ao módulo podem cadastrar e editar fichas. A edição usa a revisão da ficha para evitar sobrescrever alterações feitas em outra sessão. A camada territorial e a impressão mantêm seus controles de acesso e recebem somente os campos usados no mapa.

## Troca da planilha pelo cadastro

A migração `0066_pacientes_dengue.sql` cria a tabela de fichas. A aplicação consulta o cadastro local e preserva o espelho anual para histórico. Quando uma notificação do histórico corresponde a uma ficha importada, a página e o mapa usam a ficha. A integração do servidor com a API do Google Sheets foi retirada.

1. Exporte a aba Geral de 2026 como CSV UTF-8 e confira o conteúdo com `python scripts/importar_pacientes_dengue.py CAMINHO_DO_CSV`. Esse comando só lê o arquivo e imprime contagens.
2. Em ambiente isolado, aplique a migração antes de usar o importador PostgreSQL. Para um ensaio SQLite descartável, passe `--sqlite CAMINHO_DO_BANCO --aplicar`.
3. No corte autorizado, com backup, migração aplicada e acesso PostgreSQL da operação, acrescente `--postgresql endemias --aplicar`. Faça a carga antes de iniciar a digitação de 2026. Uma nova execução com a mesma carga não duplica fichas. Alterações posteriores são feitas diretamente no cadastro.
4. Na página, use o filtro **Somente registros para revisão** para conferir números repetidos e pendências de preenchimento. Fichas distintas com o mesmo número de notificação são preservadas e ficam sem ponto no mapa até resolver a colisão. Abas por UBS servem para comparação com a Geral.

As fichas dispensam a atribuição ao ACS, as colunas de status e link de contato e os campos calculados da planilha. Celular e telefone permanecem para uso da equipe. A carga usa os valores da Geral e sinaliza datas opcionais inválidas, coordenadas inválidas ou incompletas e bloqueios realizados sem data.
