ALTER TABLE contaovos_tbo_envios
    ALTER COLUMN bloco_remoto TYPE TEXT USING bloco_remoto::TEXT;
