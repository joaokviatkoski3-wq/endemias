ALTER TABLE acoes_setor ADD COLUMN equipamento_uid TEXT REFERENCES equipamentos_publicos(uid);
ALTER TABLE acoes_setor ADD COLUMN responsavel_nome TEXT;
ALTER TABLE acoes_setor ADD COLUMN responsavel_cargo TEXT;
CREATE TABLE IF NOT EXISTS acoes_setor_acs (
    id_acao BIGINT NOT NULL REFERENCES acoes_setor(id_acao) ON DELETE CASCADE,
    acs_codigo TEXT NOT NULL REFERENCES acs_catalogo(acs_codigo),
    PRIMARY KEY (id_acao, acs_codigo)
);
CREATE INDEX IF NOT EXISTS idx_acoes_setor_equipamento ON acoes_setor(equipamento_uid, data);
