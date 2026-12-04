# Envios TBO ao Conta Ovos — em andamento

Esta etapa adiciona somente uma consulta dos grupos de visitas TBO a partir
de 01/12/2026 na aba Envios TBO de Ovitrampas. Ela não envia dados, não
determina automaticamente quais grupos já foram enviados manualmente e não
altera status. A página anterior permanece enquanto não houver substituição
funcional. Não implantar esta etapa isoladamente como integração concluída.

## Contrato e decisões confirmadas

- O usuário confirmou que a quantidade de carga usada nas visitas TBO está
  em gramas. O nome `larvicida_mg` no espelho atual não é uma conversão e não
  deve ser usado para presumir que o valor está em miligramas.
- Conforme a documentação atual de `/postaction`, a duplicidade que gera 409
  é por quarteirão e data, não por semana. Datas diferentes na mesma semana
  são aceitas. A documentação também informa conversão automática para valores
  de larvicida iguais ou superiores a 500: validar o efeito antes de enviar
  qualquer grupo com esse valor em gramas.
- Os grupos anteriores ao primeiro pendente de 01/12/2026 já foram enviados
  manualmente. A escolha precisa ser confirmada com base no histórico real;
  não marcar toda a data como pendente automaticamente.
- A API documenta `block_id` remoto e `block_group_id`; não presumir que o
  código municipal isolado identifica unicamente a localidade correta.

## Necessário antes de ativar

Fila persistente com auditoria e instantâneo dos dados, escolha do primeiro
grupo pendente e tratamento dos anteriores, conferência da identidade remota,
prévia dos tipos de imóvel e depósitos, proteção contra envio simultâneo,
POST confirmado explicitamente, tratamento de 409 e de resultado incerto sem
reenvio automático, conciliação e detecção de alterações posteriores.
Confirmar o comportamento dos GETs com amostras reais sem expor credenciais.
Retirar o espelho manual da página SisPNCD somente depois que a substituição
estiver funcional, preservando a pendência TBO do SisPNCD e o código 0000/0000.

Referência consultada: https://contaovos.com/pt-br/api/ (04/12/2026).
