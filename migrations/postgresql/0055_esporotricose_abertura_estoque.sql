-- A abertura é registrada na virada, com os saldos físicos conferidos.
ALTER TABLE esporotricose_doentes_entregas
    ADD COLUMN estoque_novo integer NOT NULL DEFAULT 0 CHECK (estoque_novo IN (0, 1)),
    ADD COLUMN baixa_confirmada_por text,
    ADD COLUMN baixa_confirmada_em text;

CREATE TABLE esporotricose_estoque_abertura (
    fonte_medicacao text PRIMARY KEY CHECK (fonte_medicacao IN ('Município', 'SESA')),
    quantidade integer NOT NULL CHECK (quantidade >= 0),
    corte text NOT NULL,
    responsavel text NOT NULL,
    referencia_zoomed text NOT NULL,
    plano_sha256 text NOT NULL
);
