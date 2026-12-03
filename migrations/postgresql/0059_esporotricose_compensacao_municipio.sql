CREATE TABLE esporotricose_estoque_compensacao_municipio (
    id integer PRIMARY KEY CHECK (id = 1),
    limite integer NOT NULL CHECK (limite > 0)
);

ALTER TABLE esporotricose_doentes_entregas
    ADD COLUMN compensacao_municipio integer NOT NULL DEFAULT 0,
    ADD CONSTRAINT esporo_entrega_compensacao_valida CHECK (
        compensacao_municipio = 0 OR (
            compensacao_municipio BETWEEN 1 AND quantidade
            AND estoque_novo = 1 AND fonte_medicacao = 'SESA'
        )
    );

-- Limite autorizado para a conciliação municipal de 03/12/2026.
INSERT INTO esporotricose_estoque_compensacao_municipio (id, limite)
SELECT 1, 150 WHERE (SELECT COUNT(*) FROM esporotricose_estoque_abertura) = 2;
