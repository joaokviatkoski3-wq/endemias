CREATE TABLE contaovos_tbo_inicio (
    unico INTEGER PRIMARY KEY CHECK (unico = 1),
    id_localidade INTEGER NOT NULL,
    quarteirao INTEGER NOT NULL,
    operador TEXT NOT NULL,
    registrado_em TEXT NOT NULL
);

CREATE TABLE contaovos_tbo_envios (
    data DATE NOT NULL,
    id_localidade INTEGER NOT NULL,
    quarteirao INTEGER NOT NULL,
    bloco_remoto INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('enviando','aceito','confirmado','conflito','incerto','recusado')),
    snapshot TEXT NOT NULL,
    operador TEXT NOT NULL,
    registrado_em TEXT NOT NULL,
    http INTEGER,
    revisao TEXT,
    recusas_anteriores TEXT NOT NULL DEFAULT '[]',
    PRIMARY KEY (data, id_localidade, quarteirao),
    UNIQUE (data, bloco_remoto)
);
