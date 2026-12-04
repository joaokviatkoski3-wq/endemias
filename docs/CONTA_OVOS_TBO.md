# Envios TBO ao Conta Ovos

Em **Ovitrampas → Envios TBO**, o operador pode listar e conferir visitas, e
o administrador ou superadmin pode definir o início da fila, enviar e conciliar.
A migração PostgreSQL 0060 cria as tabelas de controle. Os registros de visita
e seus códigos SisPNCD permanecem independentes da fila.

1. Abra os grupos de 01/12/2026 e identifique pelo histórico o único grupo
   pendente. Confirme a escolha. Os demais grupos do dia ficam no histórico
   manual e as datas anteriores ficam fora do recorte.
2. Confira as visitas e os totais. Informe o ID interno do quarteirão no
   Conta Ovos e confirme a identidade com os dados retornados pelo GET.
   A integração usa apenas quarteirões existentes identificáveis no histórico
   remoto. O número local do quarteirão não é usado como ID interno.
3. Confirme o envio de um grupo por vez. A fila guarda o operador, horário,
   destino, visitas, valores transmitidos e código HTTP. Dois grupos locais
   não podem reservar o mesmo bloco remoto na mesma data.
4. Confira no Conta Ovos a data, o bloco e os totais e registre a referência
   da ação na fila. O GET documentado não garante os campos necessários para
   confirmar o registro exato automaticamente. Em caso de 409, timeout ou
   interrupção, não repita o envio. Use a conciliação após a conferência.
   Se a ação não existir ou o grupo tiver mudado, mantenha o caso em revisão.
   Uma recusa explícita permite uma nova tentativa confirmada para o mesmo
   destino. A tentativa anterior fica registrada na fila.

A carga TBO está em gramas, conforme confirmado pelo usuário. A API aplica uma
conversão automática a valores a partir de 500. A fila bloqueia esses grupos
para revisão e também bloqueia categorias de imóveis ou depósitos sem
correspondência segura. O código 409 indica outra ação para o mesmo bloco
na mesma data. A API aceita dias diferentes na mesma semana.

No SisPNCD a fila de pendências continua incluindo TBO e aceitando 0000/0000.

Referência: https://contaovos.com/pt-br/api/
