CREATE TABLE ovitrampas_risco_inicio (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    concluido_desde TEXT NOT NULL
);

INSERT INTO ovitrampas_risco_inicio (id, concluido_desde)
VALUES (1, to_char(clock_timestamp() AT TIME ZONE 'America/Sao_Paulo', 'YYYY-MM-DD"T"HH24:MI:SS'));

CREATE TABLE ovitrampas_risco_acompanhamento (
    id_item BIGINT PRIMARY KEY REFERENCES ovitrampas_laboratorio_itens(id_item),
    situacao TEXT NOT NULL CHECK (situacao IN ('em_andamento', 'concluida')),
    acao TEXT NOT NULL,
    revisao TEXT,
    atualizado_por BIGINT REFERENCES usuarios(id_usuario),
    atualizado_em TEXT NOT NULL
);

CREATE INDEX idx_ovi_lab_itens_armadilha ON ovitrampas_laboratorio_itens (ovitrampa_id);
