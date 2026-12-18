ALTER TABLE usuarios ADD COLUMN somente_epidemiologia INTEGER NOT NULL DEFAULT 0
    CHECK (somente_epidemiologia IN (0,1));
ALTER TABLE usuarios ADD CONSTRAINT ck_usuarios_perfil_epidemiologia CHECK (
    somente_epidemiologia=0 OR (nivel='visualizador' AND setor='endemias'
        AND somente_laboratorio=0 AND acesso_laboratorio=0 AND id_agente IS NULL));
ALTER TABLE pacientes_dengue ADD COLUMN id_localidade BIGINT REFERENCES localidades(id_localidade);
ALTER TABLE pacientes_dengue ADD COLUMN ubs_divergencia_confirmada INTEGER NOT NULL DEFAULT 0
    CHECK (ubs_divergencia_confirmada IN (0,1));
