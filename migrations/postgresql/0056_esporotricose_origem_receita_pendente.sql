ALTER TABLE esporotricose_doentes_receitas
    ADD COLUMN receita_pendente_origem text
        CHECK (receita_pendente_origem IN ('tutor', 'veterinario'));

UPDATE esporotricose_doentes_receitas
   SET receita_pendente_origem = 'veterinario'
 WHERE receita_pendente = 1;
