-- O identificador vazio preserva os informes e entregas de clientes anteriores.
ALTER TABLE campo_acompanhamento
    DROP CONSTRAINT campo_acompanhamento_pkey,
    ADD COLUMN aparelho text NOT NULL DEFAULT '',
    ADD COLUMN falhas integer CHECK (falhas >= 0 AND falhas <= pendentes),
    ADD COLUMN pendente_desde text,
    ADD COLUMN ultimo_envio text,
    ADD COLUMN sincronizado_em text,
    ADD PRIMARY KEY (id_usuario, setor, aparelho);

ALTER TABLE campo_push_aparelhos
    DROP CONSTRAINT campo_push_aparelhos_pkey,
    ADD COLUMN destino text NOT NULL DEFAULT '',
    ADD COLUMN ultimo_aceite text,
    ADD PRIMARY KEY (id_usuario, endpoint);

ALTER TABLE campo_push_entregas
    DROP CONSTRAINT campo_push_entregas_pkey,
    ADD COLUMN destino text NOT NULL DEFAULT '',
    ADD PRIMARY KEY (id_usuario, id_agente, id_resultado, destino);
