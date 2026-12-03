CREATE TABLE esporotricose_visitas_excluidas (
    id_visita text PRIMARY KEY,
    kobo_uuid text NOT NULL UNIQUE,
    excluida_em text NOT NULL,
    excluida_por text NOT NULL,
    dados_json text NOT NULL
);
