# Envios TBO ao Conta Ovos

Em **Ovitrampas → Envios TBO**, o operador pode listar e conferir visitas, e
o administrador ou superadmin pode definir o início da fila, enviar e conciliar.
As migrações PostgreSQL 0060 e 0061 preparam as tabelas de controle. Os registros de visita
e seus códigos SisPNCD permanecem independentes da fila.

1. A fila começa em 01/12/2026. A definição do primeiro grupo libera a
   operação. A aba **Pendentes** reúne os grupos que ainda precisam de envio
   ou revisão. **Enviados** reúne os aceitos pela API, os conciliados e os
   registrados como enviados manualmente. Grupos da mesma data são
   classificados separadamente.
2. Abra **Conferir**, revise as visitas e clique em **Enviar ao Conta Ovos**.
   O VSATT prepara automaticamente o código municipal e o contorno da malha
   ativa. O Conta Ovos usa o quarteirão com esse código ou cadastra um novo
   junto com a ação. Se houver código ambíguo ou geometria incompatível,
   confira o cadastro territorial antes de enviar.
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
