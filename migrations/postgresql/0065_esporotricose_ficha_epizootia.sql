ALTER TABLE esporotricose_doentes_animais
    ADD COLUMN ficha_epizootia text NOT NULL DEFAULT 'Não'
        CHECK (ficha_epizootia IN ('Sim', 'Não'));
