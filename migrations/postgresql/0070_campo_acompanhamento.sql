CREATE TABLE campo_acompanhamento (
    id_usuario bigint NOT NULL REFERENCES usuarios(id_usuario) ON DELETE CASCADE,
    setor text NOT NULL,
    comunicado_em text NOT NULL,
    versao text NOT NULL,
    pendentes integer NOT NULL,
    rascunhos integer NOT NULL,
    PRIMARY KEY (id_usuario, setor),
    CHECK (setor IN ('endemias', 'ambiental')),
    CHECK (pendentes >= 0 AND rascunhos >= 0)
);

CREATE INDEX idx_formularios_recebimentos ON formularios (enviado_em, usuario_id);
