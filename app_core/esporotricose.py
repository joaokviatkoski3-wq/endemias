import hashlib
import json
import math
import re
import unicodedata
from difflib import SequenceMatcher
from datetime import datetime, timedelta, timezone

import pandas as pd
from flask import has_request_context

from app_core import agentes as agentes_db
from app_core import acs as acs_core
from app_core import audit
from app_core import db as db_core
from app_core import normalizadores
from app_core import visitas as visitas_core


VISITAS_TABLE = "esporotricose_visitas"
VISITAS_EXCLUIDAS_TABLE = "esporotricose_visitas_excluidas"
ANIMAIS_TABLE = "esporotricose_animais"
BUSCAS_FERIDO_TABLE = "esporotricose_buscas_ferido"
VISITA_AGENTES_TABLE = "esporotricose_visita_agentes"
VISITA_ACS_TABLE = "esporotricose_visita_acs"
DOENTES_TABLE = "esporotricose_doentes_animais"
DOENTES_RECEITAS_TABLE = "esporotricose_doentes_receitas"
DOENTES_ENTREGAS_TABLE = "esporotricose_doentes_entregas"
DOENTES_ANEXOS_TABLE = "esporotricose_doentes_anexos"
DOENTES_ORIGENS_TABLE = "esporotricose_doentes_origens"
DOENTES_STATUS_TABLE = "esporotricose_doentes_status"
DOENTES_ESTOQUE_TABLE = "esporotricose_estoque_medicacao"
ESTOQUE_ABERTURA_TABLE = "esporotricose_estoque_abertura"
IMOVEIS_TABLE = "esporotricose_imoveis"
VISITA_IMOVEIS_TABLE = "esporotricose_visita_imoveis"
TELEFONE_KOBO_COLUNAS = (
    "Dados do morador/Telefone", "Telefone", "Telefone do morador", "Telefone do munícipe",
    "Telefone_para_contato", "Telefone_do_morador",
)
NUMERO_KOBO_COLUNAS = ("Dados do morador/Número", "Número do imóvel", "Numero", "N_mero")
NORMAL_IMPORT_MARKER = "esporotricose_kobo_v2"
LEGACY_IMPORT_MARKER = "esporotricose_historico_legado"
DOENTES_DATAS_NOTIFICACAO_HISTORICAS = {
    ("alexandra socorro de camarao cassaro", "moca"): "2026-01-30",
    ("ana maria da luz jardeveski", "vitoria"): "2025-10-29",
    ("ana maria da luz jardeveski", "kelvin"): "2025-11-18",
    ("ana paula teixeira", "mia"): "2025-05-09",
    ("anelise marques de paula silva", "amora"): "2025-08-13",
    ("carla vatrim", "frajola"): "2025-09-09",
    ("celoni antunes bonfim", "banguela"): "2025-12-16",
    ("elvira da luz ribeiro geremias", "gato sem nome"): "2025-11-06",
    ("flavio da silva", "pricesa"): "2025-10-07",
    ("flavio da silva", "asdrubol"): "2025-10-07",
    ("giraldo quirama", "antonio"): "2025-06-05",
    ("juliane alves faria de souza", "mufasa"): "2025-11-03",
    ("larissa ventura", "fryda"): "2025-08-13",
    ("lucilene dantas", "lia"): "2026-01-28",
    ("monica aparecida pereira lima", "mingau"): "2025-09-09",
    ("rayssa cristine correia nazareno", "marshmallow"): "2025-05-13",
    ("ronaldo bazan de santana jr", "ellie"): "2025-09-04",
    ("simone marisa dos santos", "negao"): "2026-01-21",
    ("valquiria gomes de queiroz", "kiara"): "2025-10-24",
    ("wellingnton martins dos santos", "kitty"): "2025-07-09",
    ("celoni antunes bonfim", "mimi"): "2026-03-06",
    ("elisama diniz", "gata mansa"): "2026-03-30",
    ("elisa maria yamaguichi", "mafalda"): "2026-04-07",
    ("elisa maria yamaguichi", "mafalta"): "2026-04-07",
    ("yuri gabriel miserkowski ribeiro", "zoe"): "2026-04-09",
    ("yuri gabriel miserkowski ribeiro", "tina"): "2026-04-09",
    ("yuri gabriel miserkowski ribeiro", "jackinho"): "2026-04-09",
    ("maria noely pereira", "polaquinho"): "2026-04-09",
    ("izabelly dias fernandes", "apollo"): "2026-04-13",
    ("suzana sobrinho", "mamau"): "2026-05-12",
    ("flavia goncalves dos santos", "buzina"): "2026-05-12",
    ("jaciara luise dos santos badeluk march", "chita"): "2026-05-20",
    ("dayane", "sem nome"): "2026-05-13",
    ("elisama diniz", "genivaldo"): "2026-03-30",
    ("elisama diniz", "pichama"): "2026-03-30",
    ("rosilene aparecida a silva", "caramelo"): "2026-06-01",
    ("joares dos santos", "pretinha"): "2026-06-02",
    ("marcio andre de lima", "kiara"): "2026-06-02",
    ("aliciele miriam soares", "candinha"): "2026-06-10",
}
MOTIVO_ATENCAO_SQL = """CASE
    WHEN LOWER(COALESCE(a.feridas,'')) = 'sim' THEN 'Ferida informada'
    WHEN a.feridas IS NULL OR LOWER(COALESCE(a.feridas,'')) = 'desconhecido' THEN 'Feridas sem confirma\u00e7\u00e3o'
    WHEN a.vacinado IS NULL OR LOWER(COALESCE(a.vacinado,'')) = 'desconhecido' THEN 'Vacina sem confirma\u00e7\u00e3o'
    WHEN a.castrado IS NULL OR LOWER(COALESCE(a.castrado,'')) = 'desconhecido' THEN 'Castra\u00e7\u00e3o sem confirma\u00e7\u00e3o'
    WHEN a.ambiente IS NULL OR TRIM(COALESCE(a.ambiente,'')) = '' THEN 'Ambiente n\u00e3o informado'
    ELSE ''
END"""

AGENTE_COMPOSTO = {
    "ana beatriz": "Ana Beatriz",
}

AGENTE_ALIASES = {
    "ana_beatriz": "Ana Beatriz",
    "cecon": "Ceccon",
    "ceccon": "Ceccon",
    "marcio": "Márcio",
    "m_rcio": "Márcio",
    "m_arcio": "Márcio",
}

LOCALIDADES_PADRAO = {
    "sao venancio": "Sao Venancio",
    "são venâncio": "São Venâncio",
    "sao venâncio": "São Venâncio",
    "são venancio": "São Venâncio",
    "grasiela": "Graziela",
    "graziela": "Graziela",
    "tangua": "Tanguá",
    "tanguá": "Tanguá",
}

CHOICE_LABELS = {
    "c_o": "Cão",
    "cao": "Cão",
    "cão": "Cão",
    "gato": "Gato",
    "outro": "Outro",
    "outros": "Outros",
    "macho": "Macho",
    "f_mea": "Fêmea",
    "femea": "Fêmea",
    "fêmea": "Fêmea",
    "domiciliado": "Domiciliado",
    "semi_domiciliado": "Semi-domiciliado",
    "semidomiciliado": "Semi-domiciliado",
    "de_rua": "De rua",
    "derua": "De rua",
    "comunit_rio": "Comunitário",
    "comunitario": "Comunitário",
    "comunitário": "Comunitário",
    "sim": "Sim",
    "n_o": "Não",
    "nao": "Não",
    "não": "Não",
    "desconhecido": "Desconhecido",
    "resid_ncia": "Residência",
    "residencia": "Residência",
    "residência": "Residência",
    "com_rcio": "Comércio",
    "comercio": "Comércio",
    "comércio": "Comércio",
    "terreno_baldio": "Terreno Baldio",
    "terrenobaldio": "Terreno Baldio",
    "normal": "Normal",
    "fechado": "Fechado",
    "recusa": "Recusa",
    "recuperado": "Recuperado",
    "sem_tratamento": "Sem tratamento",
    "sem tratamento": "Sem tratamento",
    "em_tratamento": "Em tratamento",
    "em tratamento": "Em tratamento",
    "_bito_eutan_sia": "Óbito/Eutanásia",
    "obito_eutanasia": "Óbito/Eutanásia",
    "obito/eutanasia": "Óbito/Eutanásia",
    "óbito/eutanásia": "Óbito/Eutanásia",
    "cura": "Cura",
}

DOENTES_STATUS_PADRAO = (
    "Em tratamento",
    "Aguardando documentos",
    "Aguardando medicação",
    "Medicação disponível",
    "Acabou tratamento",
    "Faleceu",
    "Outro",
)


class ValidationError(Exception):
    pass


DOENTES_STATUS_PADRAO = (
    "Em tratamento",
    "Aguardando documentos",
    "Aguardando medicação",
    "Medicação disponível",
    "Acabou tratamento",
    "Faleceu",
    "Não é esporotricose",
    "Outro",
)

BLOQUEIO_DOENTE_OPCOES = (
    "Realizado",
    "Não realizado",
    "Não necessário",
)


ESTOQUE_MEDICACAO_TIPOS = (
    "Entrada",
    "Sa\u00edda",
    "Sobra",
    "Ajuste",
)
RECEITA_PENDENCIAS = {
    "tutor": "Aguardando receita do tutor",
    "veterinario": "Aguardando receita do veterinário",
}

FONTES_MEDICACAO = ("SESA", "Município")
BAIXA_ZOOMED_DISPENSADA = "Não se aplica"
DISPENSA_ZOOMED_MUNICIPIO_DESDE = "2026-11-08"


def _normalizar_baixa_zoomed(valor):
    if _sem_acentos(str(valor or '')).strip().casefold() == 'nao se aplica':
        return BAIXA_ZOOMED_DISPENSADA
    return _normalizar_sim_nao(valor)


def _baixa_zoomed_entrega(valor, fonte, data_entrega):
    baixa = _normalizar_baixa_zoomed(valor) or 'Não'
    dia = data_entrega or datetime.now().date().isoformat()
    dispensada = fonte == 'Município' and dia >= DISPENSA_ZOOMED_MUNICIPIO_DESDE
    if baixa == BAIXA_ZOOMED_DISPENSADA and not dispensada:
        raise ValidationError('Dispensa de baixa ZooMed apenas para entregas municipais a partir de 08/11/2026.')
    # Uma baixa efetivamente realizada continua sendo informação histórica válida.
    return BAIXA_ZOOMED_DISPENSADA if dispensada and baixa != 'Sim' else baixa


def _resumir_baixa_doente(item):
    pendentes = int(item.get('entregas_zoomed_pendentes') or 0)
    dispensadas = int(item.get('entregas_zoomed_dispensadas') or 0)
    total = int(item.get('entregas') or 0)
    feitas = max(total - pendentes - dispensadas, 0)
    item['baixa_zoomed'] = ('Pendente' if pendentes else 'Sim' if feitas
                            else BAIXA_ZOOMED_DISPENSADA if dispensadas else 'Sem entregas')
    return item


def _fonte_medicacao(valor):
    fonte = _text(valor) or "SESA"
    if fonte == "Zoomed":
        fonte = "SESA"  # Compatibilidade com formularios abertos antes da atualizacao.
    if fonte not in FONTES_MEDICACAO:
        raise ValidationError("Fonte da medicação inválida. Escolha SESA ou Município.")
    return fonte


def ensure_schema(conn):
    if getattr(conn, "backend", "sqlite") == "postgresql":
        return
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS esporotricose_visitas (
            id_visita       TEXT PRIMARY KEY,
            kobo_uuid       TEXT NOT NULL UNIQUE,
            kobo_id         INTEGER,
            data            DATE NOT NULL,
            hora_inicio     TIME,
            hora_fim        TIME,
            inicio_registro TEXT,
            fim_registro    TEXT,
            agentes_texto   TEXT,
            localidade      TEXT,
            id_localidade   INTEGER REFERENCES localidades(id_localidade),
            quarteirao      INTEGER,
            tipo_imovel     TEXT,
            logradouro      TEXT,
            numero          TEXT,
            morador         TEXT,
            visita          TEXT,
            telefone        TEXT,
            observacoes     TEXT,
            deseja_cadastrar_animal TEXT,
            acs_presente    INTEGER CHECK(acs_presente IN (0,1)),
            acs_nome        TEXT,
            origem_estrutura TEXT NOT NULL DEFAULT 'nova',
            arquivo_origem  TEXT,
            submission_time TEXT,
            processado_em   TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS esporotricose_visita_agentes (
            id_visita TEXT NOT NULL REFERENCES esporotricose_visitas(id_visita) ON DELETE CASCADE,
            id_agente INTEGER NOT NULL REFERENCES agentes(id_agente),
            PRIMARY KEY (id_visita, id_agente)
        );

        CREATE TABLE IF NOT EXISTS esporotricose_animais (
            id_animal       TEXT PRIMARY KEY,
            id_visita       TEXT NOT NULL REFERENCES esporotricose_visitas(id_visita) ON DELETE CASCADE,
            kobo_uuid       TEXT,
            especie         TEXT,
            outro_animal    TEXT,
            nome            TEXT,
            raca            TEXT,
            sexo            TEXT,
            ambiente        TEXT,
            vacinado        TEXT,
            castrado        TEXT,
            feridas         TEXT,
            regiao_ferida   TEXT,
            atendimento_veterinario TEXT,
            data_atendimento DATE,
            evolucao_caso   TEXT,
            busca_ferido_data DATE,
            busca_ferido_agente TEXT,
            busca_ferido_observacoes TEXT,
            arquivo_origem  TEXT,
            processado_em   TEXT NOT NULL,
            UNIQUE(id_visita, kobo_uuid)
        );

        CREATE TABLE IF NOT EXISTS esporotricose_visitas_excluidas (
            id_visita TEXT PRIMARY KEY,
            kobo_uuid TEXT NOT NULL UNIQUE,
            excluida_em TEXT NOT NULL,
            excluida_por TEXT NOT NULL,
            dados_json TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_esporo_visitas_data ON esporotricose_visitas(data);
        CREATE INDEX IF NOT EXISTS idx_esporo_visitas_localidade ON esporotricose_visitas(id_localidade);
        CREATE INDEX IF NOT EXISTS idx_esporo_visitas_quarteirao ON esporotricose_visitas(quarteirao);
        CREATE INDEX IF NOT EXISTS idx_esporo_visitas_kobo_uuid ON esporotricose_visitas(kobo_uuid);
        CREATE INDEX IF NOT EXISTS idx_esporo_animais_visita ON esporotricose_animais(id_visita);
        CREATE INDEX IF NOT EXISTS idx_esporo_animais_especie ON esporotricose_animais(especie);

        CREATE TABLE IF NOT EXISTS esporotricose_imoveis (
            id_imovel INTEGER PRIMARY KEY AUTOINCREMENT,
            id_localidade INTEGER NOT NULL REFERENCES localidades(id_localidade),
            localidade TEXT NOT NULL,
            quarteirao TEXT NOT NULL,
            logradouro_chave TEXT NOT NULL,
            numero_chave TEXT NOT NULL,
            chave TEXT NOT NULL UNIQUE,
            criado_em TEXT NOT NULL,
            atualizado_em TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS esporotricose_visita_acs (
            id_visita TEXT NOT NULL REFERENCES esporotricose_visitas(id_visita) ON DELETE CASCADE,
            acs_codigo TEXT NOT NULL,
            PRIMARY KEY (id_visita, acs_codigo)
        );
        CREATE INDEX IF NOT EXISTS idx_esporo_visita_acs_codigo ON esporotricose_visita_acs(acs_codigo);

        CREATE TABLE IF NOT EXISTS esporotricose_visita_imoveis (
            id_visita TEXT PRIMARY KEY REFERENCES esporotricose_visitas(id_visita) ON DELETE CASCADE,
            id_imovel INTEGER NOT NULL REFERENCES esporotricose_imoveis(id_imovel),
            origem TEXT NOT NULL CHECK(origem IN ('automatico', 'manual')),
            confianca INTEGER NOT NULL CHECK(confianca BETWEEN 0 AND 100),
            vinculado_em TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_esporo_imoveis_endereco
            ON esporotricose_imoveis(id_localidade, quarteirao, logradouro_chave, numero_chave);
        CREATE INDEX IF NOT EXISTS idx_esporo_visita_imoveis_imovel
            ON esporotricose_visita_imoveis(id_imovel);

        CREATE TABLE IF NOT EXISTS esporotricose_doentes_status (
            id_status INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT NOT NULL UNIQUE,
            ativo INTEGER NOT NULL DEFAULT 1 CHECK(ativo IN (0,1)),
            criado_em TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS esporotricose_doentes_animais (
            id_animal_doente INTEGER PRIMARY KEY AUTOINCREMENT,
            chave TEXT NOT NULL UNIQUE,
            tutor TEXT,
            nome TEXT NOT NULL,
            especie TEXT,
            sexo TEXT,
            telefone TEXT,
            cpf TEXT,
            localidade TEXT,
            quarteirao TEXT,
            endereco TEXT,
            latitude REAL,
            longitude REAL,
            sinan TEXT,
            status TEXT,
            bloqueio TEXT,
            data_bloqueio DATE,
            observacoes_entomologica TEXT,
            pedido_zoomed TEXT,
            data_notificacao DATE,
            criado_em TEXT NOT NULL,
            atualizado_em TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS esporotricose_doentes_receitas (
            id_receita INTEGER PRIMARY KEY AUTOINCREMENT,
            id_animal_doente INTEGER NOT NULL REFERENCES esporotricose_doentes_animais(id_animal_doente) ON DELETE CASCADE,
            data_notificacao DATE,
            inicio_sintomas DATE,
            data_receita DATE,
            visita_va_veterinario DATE,
            capsulas_total INTEGER,
            posologia TEXT,
            capsulas_por_dia REAL NOT NULL DEFAULT 1,
            receita_pendente INTEGER NOT NULL DEFAULT 0,
            status TEXT,
            observacoes TEXT,
            origem_linha INTEGER,
            criado_em TEXT NOT NULL,
            atualizado_em TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS esporotricose_doentes_entregas (
            id_entrega INTEGER PRIMARY KEY AUTOINCREMENT,
            id_receita INTEGER NOT NULL REFERENCES esporotricose_doentes_receitas(id_receita) ON DELETE CASCADE,
            quantidade INTEGER NOT NULL,
            data_entrega DATE,
            baixa_zoomed TEXT NOT NULL DEFAULT 'Não',
            fonte_medicacao TEXT NOT NULL DEFAULT 'SESA',
            observacoes TEXT,
            criado_em TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS esporotricose_doentes_anexos (
            id_anexo INTEGER PRIMARY KEY AUTOINCREMENT,
            id_animal_doente INTEGER NOT NULL REFERENCES esporotricose_doentes_animais(id_animal_doente) ON DELETE CASCADE,
            id_receita INTEGER REFERENCES esporotricose_doentes_receitas(id_receita) ON DELETE SET NULL,
            nome_original TEXT NOT NULL,
            nome_arquivo TEXT NOT NULL,
            caminho_rel TEXT NOT NULL,
            mime_type TEXT,
            tamanho INTEGER NOT NULL,
            criado_por TEXT,
            criado_em TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_esporo_doentes_status ON esporotricose_doentes_animais(status);
        CREATE INDEX IF NOT EXISTS idx_esporo_doentes_localidade ON esporotricose_doentes_animais(localidade);
        CREATE INDEX IF NOT EXISTS idx_esporo_doentes_receitas_animal ON esporotricose_doentes_receitas(id_animal_doente);
        CREATE INDEX IF NOT EXISTS idx_esporo_doentes_entregas_receita ON esporotricose_doentes_entregas(id_receita);
        CREATE INDEX IF NOT EXISTS idx_esporo_doentes_anexos_animal ON esporotricose_doentes_anexos(id_animal_doente);

        CREATE TABLE IF NOT EXISTS esporotricose_doentes_origens (
            id_animal_visita TEXT PRIMARY KEY REFERENCES esporotricose_animais(id_animal) ON DELETE CASCADE,
            id_animal_doente INTEGER NOT NULL REFERENCES esporotricose_doentes_animais(id_animal_doente) ON DELETE CASCADE,
            vinculado_em TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_esporo_doentes_origens_doente
            ON esporotricose_doentes_origens(id_animal_doente);

        CREATE TABLE IF NOT EXISTS esporotricose_estoque_medicacao (
            id_movimento INTEGER PRIMARY KEY AUTOINCREMENT,
            data DATE,
            tipo TEXT NOT NULL,
            quantidade INTEGER NOT NULL,
            descricao TEXT,
            origem TEXT,
            fonte_medicacao TEXT NOT NULL DEFAULT 'SESA',
            observacoes TEXT,
            criado_em TEXT NOT NULL,
            atualizado_em TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_esporo_estoque_data ON esporotricose_estoque_medicacao(data);
        CREATE INDEX IF NOT EXISTS idx_esporo_estoque_tipo ON esporotricose_estoque_medicacao(tipo);
        CREATE TABLE IF NOT EXISTS esporotricose_estoque_abertura (
            fonte_medicacao TEXT PRIMARY KEY CHECK (fonte_medicacao IN ('Município', 'SESA')),
            quantidade INTEGER NOT NULL CHECK (quantidade >= 0),
            corte TEXT NOT NULL,
            responsavel TEXT NOT NULL,
            referencia_zoomed TEXT NOT NULL,
            plano_sha256 TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS esporotricose_estoque_compensacao_municipio (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            limite INTEGER NOT NULL CHECK (limite > 0)
        );
        """
    )
    _ensure_column(conn, DOENTES_TABLE, "especie", "TEXT")
    _ensure_column(conn, DOENTES_TABLE, "cpf", "TEXT")
    _ensure_column(conn, VISITAS_TABLE, "dados_kobo_json", "TEXT")
    _ensure_column(conn, DOENTES_TABLE, "data_notificacao", "DATE")
    _ensure_column(conn, DOENTES_RECEITAS_TABLE, "capsulas_por_dia", "REAL NOT NULL DEFAULT 1")
    _ensure_column(conn, DOENTES_RECEITAS_TABLE, "receita_pendente", "INTEGER NOT NULL DEFAULT 0")
    _ensure_column(conn, DOENTES_RECEITAS_TABLE, "receita_pendente_origem",
                   "TEXT CHECK (receita_pendente_origem IN ('tutor', 'veterinario'))")
    _ensure_column(conn, DOENTES_ENTREGAS_TABLE, "baixa_zoomed", "TEXT NOT NULL DEFAULT 'Sim'")
    _ensure_column(conn, DOENTES_ENTREGAS_TABLE, "fonte_medicacao", "TEXT NOT NULL DEFAULT 'SESA'")
    _ensure_column(conn, DOENTES_ESTOQUE_TABLE, "fonte_medicacao", "TEXT NOT NULL DEFAULT 'SESA'")
    _ensure_column(conn, DOENTES_ENTREGAS_TABLE, "estoque_novo", "INTEGER NOT NULL DEFAULT 0 CHECK (estoque_novo IN (0,1))")
    _ensure_column(conn, DOENTES_ENTREGAS_TABLE, "baixa_confirmada_por", "TEXT")
    _ensure_column(conn, DOENTES_ENTREGAS_TABLE, "baixa_confirmada_em", "TEXT")
    _ensure_column(conn, DOENTES_ENTREGAS_TABLE, "registrado_por", "TEXT")
    _ensure_column(conn, DOENTES_ENTREGAS_TABLE, "compensacao_municipio", """INTEGER NOT NULL DEFAULT 0
                   CHECK (compensacao_municipio=0 OR (compensacao_municipio BETWEEN 1 AND quantidade
                          AND estoque_novo=1 AND fonte_medicacao='SESA'))""")
    _ensure_column(conn, VISITAS_TABLE, "acs_presente", "INTEGER CHECK(acs_presente IN (0,1))")
    _ensure_column(conn, VISITAS_TABLE, "acs_nome", "TEXT")
    conn.execute(f"UPDATE {DOENTES_ENTREGAS_TABLE} SET fonte_medicacao='SESA' WHERE fonte_medicacao='Zoomed'")
    conn.execute(f"UPDATE {DOENTES_ESTOQUE_TABLE} SET fonte_medicacao='SESA' WHERE fonte_medicacao='Zoomed'")
    _ensure_column(conn, ANIMAIS_TABLE, "busca_ferido_data", "DATE")
    _ensure_column(conn, ANIMAIS_TABLE, "busca_ferido_agente", "TEXT")
    _ensure_column(conn, ANIMAIS_TABLE, "busca_ferido_observacoes", "TEXT")
    _ensure_buscas_ferido_schema(conn)
    conn.execute(
        f"CREATE INDEX IF NOT EXISTS idx_esporo_doentes_data_notificacao ON {DOENTES_TABLE}(data_notificacao)"
    )
    _migrar_datas_notificacao_doentes(conn)
    _seed_doentes_status(conn)
    _normalizar_doentes_existentes(conn)
    _normalizar_visitas_animais_existentes(conn)
    _normalizar_agentes_existentes(conn)
    conn.commit()


def _ensure_column(conn, table, column, definition):
    cols = {_db_value(row, "name", 1) for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def _migrar_datas_notificacao_doentes(conn):
    historico = {
        (_norm_col(tutor), _norm_col(animal)): data
        for (tutor, animal), data in DOENTES_DATAS_NOTIFICACAO_HISTORICAS.items()
    }
    rows = conn.execute(
        f"""SELECT id_animal_doente, tutor, nome, criado_em
              FROM {DOENTES_TABLE}
             WHERE data_notificacao IS NULL OR TRIM(data_notificacao)=''"""
    ).fetchall()
    hoje = datetime.now().date().isoformat()
    for row in rows:
        chave = (_norm_col(row["tutor"]), _norm_col(row["nome"]))
        data_notificacao = historico.get(chave) or _date(row["criado_em"]) or hoje
        conn.execute(
            f"UPDATE {DOENTES_TABLE} SET data_notificacao=? WHERE id_animal_doente=?",
            (data_notificacao, row["id_animal_doente"]),
        )
    conn.execute(
        f"UPDATE {DOENTES_RECEITAS_TABLE} SET data_notificacao=NULL WHERE data_notificacao IS NOT NULL"
    )


def _ensure_buscas_ferido_schema(conn):
    if getattr(conn, "backend", "sqlite") == "postgresql":
        return
    conn.executescript(
        f"""
        CREATE TABLE IF NOT EXISTS {BUSCAS_FERIDO_TABLE} (
            id_busca INTEGER PRIMARY KEY AUTOINCREMENT,
            id_animal TEXT NOT NULL REFERENCES {ANIMAIS_TABLE}(id_animal) ON DELETE CASCADE,
            data_busca DATE,
            agente TEXT,
            observacoes TEXT,
            origem TEXT NOT NULL DEFAULT 'sistema',
            criado_em TEXT NOT NULL,
            atualizado_em TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_esporo_buscas_animal
            ON {BUSCAS_FERIDO_TABLE}(id_animal, data_busca);
        CREATE INDEX IF NOT EXISTS idx_esporo_buscas_data
            ON {BUSCAS_FERIDO_TABLE}(data_busca);
        CREATE UNIQUE INDEX IF NOT EXISTS idx_esporo_buscas_legado
            ON {BUSCAS_FERIDO_TABLE}(id_animal) WHERE origem='legado';
        """
    )
    _ensure_column(conn, ANIMAIS_TABLE, "busca_ferido_data", "DATE")
    _ensure_column(conn, ANIMAIS_TABLE, "busca_ferido_agente", "TEXT")
    _ensure_column(conn, ANIMAIS_TABLE, "busca_ferido_observacoes", "TEXT")
    agora = datetime.now().isoformat(timespec="seconds")
    conn.execute(
        f"""INSERT OR IGNORE INTO {BUSCAS_FERIDO_TABLE}
               (id_animal, data_busca, agente, observacoes, origem, criado_em, atualizado_em)
             SELECT id_animal, busca_ferido_data, busca_ferido_agente,
                    busca_ferido_observacoes, 'legado', ?, ?
               FROM {ANIMAIS_TABLE} a
              WHERE (
                    COALESCE(TRIM(busca_ferido_data), '') <> ''
                 OR COALESCE(TRIM(busca_ferido_agente), '') <> ''
                 OR COALESCE(TRIM(busca_ferido_observacoes), '') <> ''
              )""",
        (agora, agora),
    )


def _seed_doentes_status(conn):
    agora = datetime.now().isoformat(timespec="seconds")
    conn.execute(f"UPDATE {DOENTES_STATUS_TABLE} SET ativo=0")
    for nome in DOENTES_STATUS_PADRAO:
        conn.execute(
            f"""INSERT INTO {DOENTES_STATUS_TABLE}(nome, ativo, criado_em)
                VALUES (?,1,?)
                ON CONFLICT(nome) DO UPDATE SET ativo=1""",
            (nome, agora),
        )


def _normalizar_doentes_existentes(conn):
    for tabela, id_col in ((DOENTES_TABLE, "id_animal_doente"), (DOENTES_RECEITAS_TABLE, "id_receita")):
        rows = conn.execute(f"SELECT {id_col}, status FROM {tabela}").fetchall()
        for row in rows:
            status = _normalizar_status_doente(row["status"])
            if status != (row["status"] or ""):
                conn.execute(f"UPDATE {tabela} SET status=? WHERE {id_col}=?", (status, row[id_col]))

    rows = conn.execute(f"SELECT id_animal_doente, pedido_zoomed FROM {DOENTES_TABLE}").fetchall()
    for row in rows:
        zoomed = _normalizar_sim_nao(row["pedido_zoomed"])
        if zoomed != (row["pedido_zoomed"] or ""):
            conn.execute(
                f"UPDATE {DOENTES_TABLE} SET pedido_zoomed=? WHERE id_animal_doente=?",
                (zoomed, row["id_animal_doente"]),
            )

    rows = conn.execute(f"SELECT id_animal_doente, bloqueio FROM {DOENTES_TABLE}").fetchall()
    for row in rows:
        bloqueio = _normalizar_bloqueio_doente(row["bloqueio"])
        if bloqueio != (row["bloqueio"] or ""):
            conn.execute(
                f"UPDATE {DOENTES_TABLE} SET bloqueio=? WHERE id_animal_doente=?",
                (bloqueio, row["id_animal_doente"]),
            )

    rows = conn.execute(f"SELECT id_entrega, baixa_zoomed FROM {DOENTES_ENTREGAS_TABLE}").fetchall()
    for row in rows:
        baixa = _normalizar_baixa_zoomed(row["baixa_zoomed"]) or "Sim"
        if baixa != (row["baixa_zoomed"] or ""):
            conn.execute(
                f"UPDATE {DOENTES_ENTREGAS_TABLE} SET baixa_zoomed=? WHERE id_entrega=?",
                (baixa, row["id_entrega"]),
            )

    for coluna in ("inicio_sintomas", "data_receita", "visita_va_veterinario"):
        conn.execute(
            f"""UPDATE {DOENTES_RECEITAS_TABLE}
                   SET {coluna}=NULL
                 WHERE {coluna} IS NOT NULL
                   AND (TRIM({coluna})='' OR LOWER(TRIM({coluna}))='nat')"""
        )

    rows = conn.execute(
        f"""SELECT r.id_receita, r.data_receita, r.capsulas_total, r.receita_pendente, r.receita_pendente_origem,
                   COUNT(e.id_entrega) AS entregas
              FROM {DOENTES_RECEITAS_TABLE} r
              LEFT JOIN {DOENTES_ENTREGAS_TABLE} e ON e.id_receita=r.id_receita
             GROUP BY r.id_receita"""
    ).fetchall()
    for row in rows:
        pendente = _receita_pendente_flag(row)
        origem = (row["receita_pendente_origem"] or "veterinario") if pendente else None
        if pendente != int(row["receita_pendente"] or 0) or origem != row["receita_pendente_origem"]:
            conn.execute(
                f"UPDATE {DOENTES_RECEITAS_TABLE} SET receita_pendente=?, receita_pendente_origem=? WHERE id_receita=?",
                (pendente, origem, row["id_receita"]),
            )


def _normalizar_visitas_animais_existentes(conn):
    rows = conn.execute(
        f"SELECT id_visita, localidade, deseja_cadastrar_animal, tipo_imovel, visita FROM {VISITAS_TABLE}"
    ).fetchall()
    for row in rows:
        localidade = normalizadores.normalizar_localidade(_db_value(row, "localidade", 1))
        deseja = _choice(_db_value(row, "deseja_cadastrar_animal", 2))
        tipo_imovel = _choice(_db_value(row, "tipo_imovel", 3))
        visita = _choice(_db_value(row, "visita", 4))
        id_localidade = _obter_ou_criar_localidade(conn.cursor(), localidade)
        if (
            localidade != (_db_value(row, "localidade", 1) or None)
            or deseja != (_db_value(row, "deseja_cadastrar_animal", 2) or None)
            or tipo_imovel != (_db_value(row, "tipo_imovel", 3) or None)
            or visita != (_db_value(row, "visita", 4) or None)
        ):
            conn.execute(
                f"""UPDATE {VISITAS_TABLE}
                       SET localidade=?, id_localidade=?, deseja_cadastrar_animal=?,
                           tipo_imovel=?, visita=?
                     WHERE id_visita=?""",
                (
                    localidade,
                    id_localidade,
                    deseja,
                    tipo_imovel,
                    visita,
                    _db_value(row, "id_visita", 0),
                ),
            )

    rows = conn.execute(
        f"""SELECT id_animal, especie, sexo, ambiente, vacinado, castrado, feridas,
                   atendimento_veterinario, evolucao_caso
              FROM {ANIMAIS_TABLE}"""
    ).fetchall()
    for row in rows:
        valores = {
            "especie": _choice(_db_value(row, "especie", 1)),
            "sexo": _choice(_db_value(row, "sexo", 2)),
            "ambiente": _choice(_db_value(row, "ambiente", 3)),
            "vacinado": _choice(_db_value(row, "vacinado", 4)),
            "castrado": _choice(_db_value(row, "castrado", 5)),
            "feridas": _choice(_db_value(row, "feridas", 6)),
            "atendimento_veterinario": _choice(_db_value(row, "atendimento_veterinario", 7)),
            "evolucao_caso": _choice(_db_value(row, "evolucao_caso", 8)),
        }
        if any(valores[col] != (_db_value(row, col, idx) or None) for idx, col in enumerate(valores, start=1)):
            conn.execute(
                f"""UPDATE {ANIMAIS_TABLE}
                       SET especie=?, sexo=?, ambiente=?, vacinado=?, castrado=?, feridas=?,
                           atendimento_veterinario=?, evolucao_caso=?
                     WHERE id_animal=?""",
                (
                    valores["especie"],
                    valores["sexo"],
                    valores["ambiente"],
                    valores["vacinado"],
                    valores["castrado"],
                    valores["feridas"],
                    valores["atendimento_veterinario"],
                    valores["evolucao_caso"],
                    _db_value(row, "id_animal", 0),
                ),
            )


def _normalizar_agentes_existentes(conn):
    if not _table_exists(conn, "agentes"):
        return
    historicos_pessoais = [
        tabela for tabela in ("pessoal_folga_creditos", "pessoal_ocorrencias")
        if _table_exists(conn, tabela)
    ]
    for alias, correto in AGENTE_ALIASES.items():
        if _table_exists(conn, VISITAS_TABLE):
            conn.execute(
                f"UPDATE {VISITAS_TABLE} SET agentes_texto=REPLACE(agentes_texto, ?, ?) WHERE agentes_texto LIKE ?",
                (alias, correto, f"%{alias}%"),
            )
    for alias, correto in AGENTE_ALIASES.items():
        alias_norm = _norm_col(alias)
        rows = conn.execute("SELECT id_agente, nome FROM agentes").fetchall()
        aliases = [row for row in rows if _norm_col(_db_value(row, "nome", 1)) == alias_norm and _db_value(row, "nome", 1) != correto]
        if not aliases:
            continue
        destino = conn.execute("SELECT id_agente FROM agentes WHERE nome=?", (correto,)).fetchone()
        if destino:
            id_destino = _db_value(destino, "id_agente", 0)
        else:
            primeiro = aliases[0]
            id_destino = _db_value(primeiro, "id_agente", 0)
            conn.execute("UPDATE agentes SET nome=? WHERE id_agente=?", (correto, id_destino))
            aliases = aliases[1:]
        for row in aliases:
            id_origem = _db_value(row, "id_agente", 0)
            # A manutenção legada do SQLite não pode fundir históricos funcionais.
            if any(conn.execute(f"SELECT 1 FROM {tabela} WHERE id_agente=? LIMIT 1", (id_origem,)).fetchone()
                   for tabela in historicos_pessoais):
                continue
            _migrar_vinculos_agente(conn, id_origem, id_destino)
            conn.execute("DELETE FROM agentes WHERE id_agente=?", (id_origem,))


def _migrar_vinculos_agente(conn, id_origem, id_destino):
    tabelas = (
        ("visita_agentes", "id_visita"),
        ("esporotricose_visita_agentes", "id_visita"),
        ("recolhimento_agentes", "id_recolhimento"),
        ("amostra_animais_agentes", "id_amostra"),
        ("bri_agentes", "id_bri"),
        ("acoes_setor_agentes", "id_acao"),
        ("ovitrampas_calendario_agentes", "id_evento"),
        ("registro_geografico_imovel_agentes", "id_imovel"),
    )
    for tabela, chave in tabelas:
        if not _table_exists(conn, tabela):
            continue
        rows = conn.execute(
            f"SELECT {chave} FROM {tabela} WHERE id_agente=?",
            (id_origem,),
        ).fetchall()
        for row in rows:
            valor_chave = _db_value(row, chave, 0)
            conn.execute(
                f"INSERT OR IGNORE INTO {tabela}({chave}, id_agente) VALUES (?, ?)",
                (valor_chave, id_destino),
            )
        conn.execute(f"DELETE FROM {tabela} WHERE id_agente=?", (id_origem,))


def _table_exists(conn, table):
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    ).fetchone() is not None


def _db_value(row, key, index):
    try:
        return row[key]
    except (TypeError, KeyError, IndexError):
        return row[index]


def _norm_col(value):
    text = unicodedata.normalize("NFD", str(value or ""))
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return re.sub(r"[^a-z0-9]+", "", text.casefold())


def _has_col(columns, candidates):
    col_norms = [_norm_col(col) for col in columns]
    for candidate in candidates:
        wanted = _norm_col(candidate)
        if any(col == wanted or col.endswith(wanted) for col in col_norms):
            return True
    return False


def _row_get(row, candidates):
    for candidate in candidates:
        if candidate in row.index:
            value = row.get(candidate)
            if not _is_empty(value):
                return value
    indexed = [(_norm_col(col), col) for col in row.index]
    for candidate in candidates:
        wanted = _norm_col(candidate)
        for col_norm, col in indexed:
            if col_norm == wanted or col_norm.endswith(wanted):
                value = row.get(col)
                if not _is_empty(value):
                    return value
    return None


def _is_empty(value):
    if value is None:
        return True
    try:
        if pd.isna(value):
            return True
    except Exception:
        pass
    return str(value).strip() == ""


def is_new_format(path):
    df = pd.read_excel(path, sheet_name=0, nrows=1, engine="openpyxl")
    return (
        _has_col(df.columns, ["start"])
        and _has_col(df.columns, ["end"])
        and _has_col(df.columns, ["Dados do morador/Hora Inicio", "Hora_inicio"])
        and _has_col(df.columns, ["Hora Final", "Hora_fim"])
        and _has_col(df.columns, ["Dados do morador/Agentes", "Agentes"])
        and _has_col(df.columns, ["meta/rootUuid", "_uuid", "meta/instanceID"])
    )


def preparar_arquivo(path, aceitar_legado=False):
    estrutura = "nova" if is_new_format(path) else "legada"
    if estrutura != "nova" and not aceitar_legado:
        raise ValidationError("Planilha de esporotricose em formato legado. Use a importacao historica unica.")

    visitas, animais = parse_workbook(path, estrutura)
    return estrutura, visitas, animais


def processar_arquivo(path, conn, logger, agora_iso, dry_run=False,
                      aceitar_legado=False, preparado=None):
    estrutura, visitas, animais = preparado or preparar_arquivo(
        path, aceitar_legado=aceitar_legado
    )
    logger.log(f"  Estrutura: {estrutura} | Visitas: {len(visitas)} | Animais: {len(animais)}")

    inseridas = animais_inseridos = vinculos = duplicadas = 0
    ignoradas = set()
    if visitas and getattr(conn, "backend", "sqlite") == "postgresql":
        conn.execute(f"LOCK TABLE {VISITAS_TABLE} IN SHARE ROW EXCLUSIVE MODE")
    for visita in visitas:
        excluida = conn.execute(
            f"SELECT 1 FROM {VISITAS_EXCLUIDAS_TABLE} WHERE kobo_uuid=? OR id_visita=?",
            (visita["kobo_uuid"], visita["id_visita"]),
        ).fetchone()
        if excluida:
            duplicadas += 1
            ignoradas.add(visita["id_visita"])
            continue
        visita["arquivo_origem"] = _basename(path)
        visita["origem_estrutura"] = estrutura
        nova = _inserir_visita(conn, visita, agora_iso)
        if nova:
            inseridas += 1
        else:
            duplicadas += 1
        vinculos += _inserir_agentes(conn, visita["id_visita"], visita.get("agentes_texto"))
        _sincronizar_acs_visita(conn, visita)
        if visita.get("dados_kobo"):
            armazenar_dados_kobo(conn, visita, somente_ausentes=True)

    for animal in animais:
        if animal["id_visita"] in ignoradas:
            continue
        animal["arquivo_origem"] = _basename(path)
        if _inserir_animal(conn, animal, agora_iso):
            animais_inseridos += 1

    logger.log(
        f"  Visitas novas: {inseridas} | Duplicadas: {duplicadas} | "
        f"Animais novos: {animais_inseridos} | Vinculos agentes: {vinculos}",
        "ok",
    )
    return {
        "ok": True,
        "tipo": "ESPOROTRICOSE",
        "visitas_novas": inseridas,
        "animais_novos": animais_inseridos,
        "coletas_novas": animais_inseridos,
        "resultados_novos": 0,
        "duplicadas": duplicadas,
    }


def _dados_originais(row):
    return {
        str(key): value if isinstance(value, (str, bool, int, float)) else str(value)
        for key, value in row.items() if pd.notna(value)
    }


def armazenar_dados_kobo(conn, visita, *, somente_ausentes=False):
    """Vincula a cópia de origem ao UUID existente, sem mudar os campos editáveis."""
    dados = visita.get("dados_kobo")
    if not dados:
        return 0
    condition = " AND dados_kobo_json IS NULL" if somente_ausentes else ""
    return conn.execute(
        f"UPDATE {VISITAS_TABLE} SET dados_kobo_json=? WHERE kobo_uuid=?{condition}",
        (json.dumps(dados, ensure_ascii=False, allow_nan=False), visita["kobo_uuid"]),
    ).rowcount


def _origens_api(path):
    from app_core import kobo_api

    dados = pd.read_excel(path, sheet_name="Origem Kobo", dtype=object, keep_default_na=False)
    origens = {}
    for uuid, group in dados.groupby("UUID", sort=False):
        try:
            linhas = sorted(zip(group["Parte"], group["Envio JSON"]))
            if [parte for parte, _ in linhas] != list(range(1, len(linhas) + 1)):
                continue
            envio = json.loads("".join(pedaco for _, pedaco in linhas))
            if isinstance(envio, dict) and kobo_api.record_uuid(envio) == uuid:
                origens[uuid] = envio
        except (ValueError, TypeError):
            continue
    return origens


def parse_workbook(path, estrutura=None):
    with pd.ExcelFile(path, engine="openpyxl") as xls:
        sheet_names = list(xls.sheet_names)
    main = pd.read_excel(path, sheet_name=sheet_names[0], engine="openpyxl", dtype=object).dropna(how="all")
    animals_df = pd.read_excel(path, sheet_name=sheet_names[1], engine="openpyxl", dtype=object).dropna(how="all")
    estrutura = estrutura or ("nova" if is_new_format(path) else "legada")

    visitas = []
    uuid_to_id = {}
    index_to_id = {}
    originais_por_visita = {}
    origens_api = _origens_api(path) if "Origem Kobo" in sheet_names else {}
    for _, row in main.iterrows():
        uuid = _uuid(row.get("_uuid"))
        if not uuid:
            continue
        data = _date(_row_get(row, ["Dados do morador/Data", "Data"]))
        if not data:
            continue
        id_visita = _hash("esporotricose:visita", uuid)
        acs_presente, acs_nome, acs_codigos = acs_core.dados_acs(
            _row_get(row, ["acs_presente"]),
            _row_get(row, ["acs_nome", "Qual_quais_ACS"]),
        )
        visita = {
            "id_visita": id_visita,
            "kobo_uuid": uuid,
            "kobo_id": _int(row.get("_id")),
            "data": data,
            "hora_inicio": _time(_row_get(row, ["Dados do morador/Hora Inicio", "Hora_inicio", "Dados do morador/Hora"])),
            "hora_fim": _time(_row_get(row, ["Hora Final", "Hora_fim"])) if estrutura == "nova" else None,
            "inicio_registro": _datetime(row.get("start")) if estrutura == "nova" else None,
            "fim_registro": _datetime(row.get("end")) if estrutura == "nova" else None,
            "agentes_texto": _text(_row_get(row, ["Dados do morador/Agentes", "Dados do morador/Nome do(s) agente(s)", "Agentes"])),
            "localidade": _localidade(_row_get(row, ["Dados do morador/Localidade", "Localidade"])),
            "quarteirao": _int(_row_get(row, ["Dados do morador/Quarteirão", "Quarteirao", "Quarteir_o"])),
            "tipo_imovel": _choice(_row_get(row, ["Dados do morador/Tipo do imóvel", "Tipo_do_im_vel", "Tipo do imovel"])),
            "logradouro": _text(_row_get(row, ["Dados do morador/Logradouro", "Logradouro"])),
            "numero": _text(_row_get(row, NUMERO_KOBO_COLUNAS)),
            "morador": _text(_row_get(row, ["Dados do morador/Morador", "Morador"])),
            "visita": _choice(_row_get(row, ["Dados do morador/Visita:", "Visita"])),
            "telefone": _text(_row_get(row, TELEFONE_KOBO_COLUNAS)),
            "observacoes": _text(_row_get(row, ["Dados do morador/Observações", "Observacoes", "Observa_es"])),
            "deseja_cadastrar_animal": _choice(_row_get(row, ["Deseja cadastrar um animal?", "Deseja_cadastrar_um_animal"])),
            "acs_presente": acs_presente,
            "acs_nome": acs_nome,
            "acs_codigos": acs_codigos,
            "submission_time": _datetime(row.get("_submission_time")),
        }
        visita["dados_kobo"] = {"visita": _dados_originais(row), "animais": []}
        if uuid in origens_api:
            visita["dados_kobo"]["envio_api"] = origens_api[uuid]
        originais_por_visita[id_visita] = visita["dados_kobo"]["animais"]
        visitas.append(visita)
        uuid_to_id[uuid] = id_visita
        idx = _text(row.get("_index"))
        if idx:
            index_to_id[idx] = id_visita

    animais = []
    for _, row in animals_df.iterrows():
        sub_uuid = _uuid(row.get("_submission__uuid"))
        parent_idx = _text(row.get("_parent_index"))
        id_visita = uuid_to_id.get(sub_uuid) or index_to_id.get(parent_idx)
        if not id_visita:
            continue
        originais_por_visita[id_visita].append(_dados_originais(row))
        animal_uuid = f"{sub_uuid or parent_idx}:{_text(row.get('_index')) or len(animais)}"
        animais.append({
            "id_animal": _hash("esporotricose:animal", animal_uuid),
            "id_visita": id_visita,
            "kobo_uuid": animal_uuid,
            "especie": _choice(_row_get(row, ["Dados do animal/Escolha o animal a ser cadastrado:", "Escolha_o_animal_a_ser_cadastr"])),
            "outro_animal": _choice(_row_get(row, ["Dados do animal/Qual animal?", "Qual_animal", "Especie"])),
            "nome": _text(_row_get(row, ["Dados do animal/Nome do animal:", "Nome_do_animal"])),
            "raca": _text(_row_get(row, ["Dados do animal/Raça:", "Raça", "Raca", "Ra_a", "Esp_cie"])),
            "sexo": _choice(_row_get(row, ["Dados do animal/Sexo:", "Sexo"])),
            "ambiente": _choice(_row_get(row, ["Dados do animal/Classificação quanto ao ambiente em que o animal vive:", "Classifica_o_quanto_em_que_o_animal_vive"])),
            "vacinado": _choice(_row_get(row, ["Dados do animal/Vacinado?", "Vacinado"])),
            "castrado": _choice(_row_get(row, ["Dados do animal/Castrado?", "Castrado"])),
            "feridas": _choice(_row_get(row, ["Dados do animal/Apresenta feridas pelo corpo?", "Apresenta_feridas_pelo_corpo"])),
            "regiao_ferida": _text(_row_get(row, ["Dados do animal/Região:", "Regiao", "Regi_o"])),
            "atendimento_veterinario": _choice(_row_get(row, ["Dados do animal/Já passou por atendimento veterinário?", "J_passou_por_atendimento_vete"])),
            "data_atendimento": _date(_row_get(row, ["Dados do animal/Data do atendimento:", "Data_do_atendimento"])),
            "evolucao_caso": _choice(_row_get(row, ["Dados do animal/Evolução do caso:", "Evolu_o_do_caso"])),
        })
    return visitas, animais


def importar_historico(paths, db_path, logger, dry_run=False):
    preparados = [(path, preparar_arquivo(path, aceitar_legado=True)) for path in paths]
    conn = db_core.connect(db_path)
    ensure_schema(conn)
    agora_iso = datetime.now().isoformat(timespec="seconds")
    total = {"visitas": 0, "animais": 0}
    try:
        conn.execute("BEGIN")
        for path, preparado in preparados:
            result = processar_arquivo(
                path, conn, logger, agora_iso, dry_run=dry_run,
                aceitar_legado=True, preparado=preparado
            )
            total["visitas"] += result.get("visitas_novas", 0)
            total["animais"] += result.get("animais_novos", 0)
        if dry_run:
            conn.execute("ROLLBACK")
        else:
            conn.execute("COMMIT")
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        raise
    finally:
        conn.close()
    return total


def resumo(target, filtros=None):
    filtros = filtros or {}
    conn = db_core.connect(target)
    ensure_schema(conn)
    where, params = _where(filtros)
    try:
        totais = dict(conn.execute(
            f"""SELECT
                COUNT(*) AS visitas,
                COUNT(DISTINCT data) AS dias,
                COUNT(DISTINCT localidade) AS localidades,
                SUM(CASE WHEN LOWER(COALESCE(visita,''))='normal' THEN 1 ELSE 0 END) AS normais,
                SUM(CASE WHEN LOWER(COALESCE(visita,''))='fechado' THEN 1 ELSE 0 END) AS fechadas,
                SUM(CASE WHEN LOWER(COALESCE(visita,''))='recusa' THEN 1 ELSE 0 END) AS recusas,
                SUM(CASE WHEN LOWER(COALESCE(visita,''))='recuperado' THEN 1 ELSE 0 END) AS recuperadas
              FROM esporotricose_visitas v {where}""",
            params,
        ).fetchone())
        animais = dict(conn.execute(
            f"""SELECT
                COUNT(a.id_animal) AS total,
                SUM(CASE WHEN substr(LOWER(COALESCE(a.especie,'')),1,1)='c' THEN 1 ELSE 0 END) AS caes,
                SUM(CASE WHEN substr(LOWER(COALESCE(a.especie,'')),1,4)='gato' THEN 1 ELSE 0 END) AS gatos,
                SUM(CASE WHEN LOWER(COALESCE(a.feridas,''))='sim' THEN 1 ELSE 0 END) AS com_feridas
              FROM esporotricose_visitas v
              LEFT JOIN esporotricose_animais a ON a.id_visita=v.id_visita
              {where}""",
            params,
        ).fetchone())
        por_localidade = [dict(r) for r in conn.execute(
            f"""SELECT COALESCE(v.localidade,'-') AS localidade, COUNT(*) AS total
                FROM esporotricose_visitas v {where}
                GROUP BY COALESCE(v.localidade,'-') ORDER BY total DESC, localidade LIMIT 12""",
            params,
        )]
        recentes = [db_core.serialize_row(r) for r in conn.execute(
            f"""SELECT v.id_visita, v.data, v.localidade, v.quarteirao, v.logradouro, v.numero,
                       v.morador, v.telefone, v.visita, COUNT(a.id_animal) AS animais
                FROM esporotricose_visitas v
                LEFT JOIN esporotricose_animais a ON a.id_visita=v.id_visita
                {where}
                GROUP BY v.id_visita
                ORDER BY v.data DESC, v.hora_inicio DESC
                LIMIT 100""",
            params,
        )]
    finally:
        conn.close()
    return {
        "totais": {k: (v or 0) for k, v in totais.items()},
        "animais": {k: (v or 0) for k, v in animais.items()},
        "por_localidade": por_localidade,
        "recentes": recentes,
    }


def _anexar_acs_visitas(conn, registros):
    if not registros:
        return
    ids = sorted({item["id_visita"] for item in registros})
    placeholders = ",".join("?" for _ in ids)
    codigos_por_visita = {id_visita: [] for id_visita in ids}
    for row in conn.execute(
        f"""SELECT id_visita, acs_codigo FROM {VISITA_ACS_TABLE}
             WHERE id_visita IN ({placeholders}) ORDER BY acs_codigo""",
        ids,
    ).fetchall():
        codigos_por_visita[row[0]].append(row[1])
    catalogo = visitas_core.catalogo_acs(conn)
    for registro in registros:
        codigos = codigos_por_visita[registro["id_visita"]]
        registro["acs_codigos"] = ", ".join(codigos)
        registro["acs"] = visitas_core.formatar_acs_codigos(
            registro["acs_codigos"], catalogo
        )


def opcoes_acs_visitas(target):
    conn = db_core.connect(target)
    try:
        ensure_schema(conn)
        catalogo = visitas_core.catalogo_acs(conn)
        opcoes = [
            {"codigo": row[0], "nome": visitas_core.formatar_acs_codigos(row[0], catalogo)}
            for row in conn.execute(
                f"SELECT DISTINCT acs_codigo FROM {VISITA_ACS_TABLE} ORDER BY acs_codigo"
            ).fetchall()
        ]
        return sorted(opcoes, key=lambda item: item["nome"].casefold())
    finally:
        conn.close()


def listar_visitas(target, filtros=None, *, id_visita=None, todos=False):
    filtros = filtros or {}
    conn = db_core.connect(target)
    ensure_schema(conn)
    where, params = _where_visitas(filtros)
    if id_visita is not None:
        where += " AND v.id_visita=?"
        params.append(id_visita)
    completas = todos or id_visita is not None
    colunas_originais = ", v.dados_kobo_json, v.kobo_id, v.origem_estrutura, v.arquivo_origem" if completas else ""
    limite = "" if completas else "LIMIT 500"
    if getattr(conn, "backend", "sqlite") == "postgresql":
        agentes_sql = (
            "string_agg(agentes_unicos.nome, ', ' "
            "ORDER BY agentes_unicos.nome)"
        )
    else:
        agentes_sql = "GROUP_CONCAT(agentes_unicos.nome, ', ')"
    try:
        total = conn.execute(
            f"SELECT COUNT(*) FROM esporotricose_visitas v {where}",
            params,
        ).fetchone()[0]
        registros = [db_core.serialize_row(r) for r in conn.execute(
            f"""SELECT
                    v.id_visita, v.kobo_uuid, v.data, v.hora_inicio, v.hora_fim,
                    v.inicio_registro, v.fim_registro, v.agentes_texto,
                    v.localidade, v.id_localidade, v.quarteirao, v.tipo_imovel,
                    v.logradouro, v.numero, v.morador, v.telefone, v.visita,
                    v.observacoes, v.deseja_cadastrar_animal, v.acs_presente,
                    v.submission_time,
                    v.processado_em,
                    (SELECT COUNT(*)
                       FROM esporotricose_animais a
                      WHERE a.id_visita=v.id_visita) AS animais,
                    COALESCE((
                        SELECT {agentes_sql}
                          FROM (
                                SELECT DISTINCT ag.nome
                                  FROM esporotricose_visita_agentes va
                                  JOIN agentes ag ON ag.id_agente=va.id_agente
                                 WHERE va.id_visita=v.id_visita
                                 ORDER BY ag.nome
                               ) agentes_unicos
                    ), '') AS agentes {colunas_originais}
                FROM esporotricose_visitas v
                {where}
                ORDER BY v.data DESC, v.hora_inicio DESC, v.localidade, v.quarteirao, v.id_visita
                {limite}""",
            params,
        )]
        agentes_por_visita = {}
        if not completas and registros:
            ids = [r["id_visita"] for r in registros]
            placeholders = ",".join("?" for _ in ids)
            for row in conn.execute(
                f"SELECT id_visita, id_agente FROM {VISITA_AGENTES_TABLE} "
                f"WHERE id_visita IN ({placeholders}) ORDER BY id_agente", ids
            ):
                agentes_por_visita.setdefault(row["id_visita"], []).append(row["id_agente"])
        for registro in registros:
            registro["agente_ids"] = agentes_por_visita.get(registro["id_visita"], [])
        for inicio in range(0, len(registros), 400):
            lote = registros[inicio:inicio+400]
            _anexar_acs_visitas(conn, lote)
            if completas:
                _anexar_detalhes_visitas(conn, lote)
    finally:
        conn.close()
    return {"total": total or 0, "registros": registros}


def _anexar_detalhes_visitas(conn, registros):
    visitas = {row["id_visita"]: row for row in registros}
    lacunas = ",".join("?" for _ in visitas)
    for visita in registros:
        origem = visita.pop("dados_kobo_json")
        visita["origem_kobo"] = json.loads(origem) if origem else None
        dados = (visita["origem_kobo"] or {}).get("visita", {})
        if dados:
            for campo, colunas in (("telefone", TELEFONE_KOBO_COLUNAS), ("numero", NUMERO_KOBO_COLUNAS)):
                if not visita.get(campo):
                    visita[campo] = _text(_row_get(pd.Series(dados), colunas))
        visita["animais_detalhes"] = []
    for row in conn.execute(
        f"""SELECT a.*
              FROM {ANIMAIS_TABLE} a
             WHERE a.id_visita IN ({lacunas})
             ORDER BY a.id_visita, a.id_animal""",
        list(visitas),
    ):
        item = db_core.serialize_row(row)
        item["evolucao_caso"] = _choice(item["evolucao_caso"])
        visitas[item["id_visita"]]["animais_detalhes"].append(item)


def excluir_visita(target, id_visita, usuario):
    conn = db_core.connect(target)
    try:
        ensure_schema(conn)
        with conn:
            if getattr(conn, "backend", "sqlite") == "postgresql":
                conn.execute(
                    f"LOCK TABLE {VISITAS_TABLE}, {ANIMAIS_TABLE}, {BUSCAS_FERIDO_TABLE}, "
                    f"{DOENTES_ORIGENS_TABLE} IN SHARE ROW EXCLUSIVE MODE"
                )
            else:
                conn.execute("BEGIN IMMEDIATE")
            visita = conn.execute(f"SELECT * FROM {VISITAS_TABLE} WHERE id_visita=?", (id_visita,)).fetchone()
            if not visita:
                previa = conn.execute(f"SELECT 1 FROM {VISITAS_EXCLUIDAS_TABLE} WHERE id_visita=?", (id_visita,)).fetchone()
                return {"ok": True, "excluida": False} if previa else None
            vinculada = conn.execute(
                f"""SELECT 1 FROM {DOENTES_ORIGENS_TABLE} origem
                     JOIN {ANIMAIS_TABLE} animal ON animal.id_animal=origem.id_animal_visita
                    WHERE animal.id_visita=? LIMIT 1""",
                (id_visita,),
            ).fetchone()
            if vinculada:
                raise ValidationError("Esta visita é origem de uma ficha de animal doente e precisa ser preservada.")

            dados = {"visita": db_core.serialize_row(visita)}
            for chave, tabela in (("animais", ANIMAIS_TABLE), ("agentes", VISITA_AGENTES_TABLE),
                                  ("acs", VISITA_ACS_TABLE), ("imoveis", VISITA_IMOVEIS_TABLE)):
                dados[chave] = [db_core.serialize_row(row) for row in conn.execute(
                    f"SELECT * FROM {tabela} WHERE id_visita=?", (id_visita,),
                )]
            dados["buscas"] = [db_core.serialize_row(row) for row in conn.execute(
                f"""SELECT busca.* FROM {BUSCAS_FERIDO_TABLE} busca
                     JOIN {ANIMAIS_TABLE} animal ON animal.id_animal=busca.id_animal
                    WHERE animal.id_visita=?""",
                (id_visita,),
            )]
            conn.execute(
                f"""INSERT INTO {VISITAS_EXCLUIDAS_TABLE}
                    (id_visita, kobo_uuid, excluida_em, excluida_por, dados_json) VALUES (?,?,?,?,?)""",
                (id_visita, visita["kobo_uuid"], datetime.now().isoformat(timespec="seconds"),
                 usuario, json.dumps(dados, default=str, ensure_ascii=False)),
            )
            conn.execute(f"DELETE FROM {VISITAS_TABLE} WHERE id_visita=?", (id_visita,))
            return {"ok": True, "excluida": True}
    finally:
        conn.close()


def atualizar_visita(target, id_visita, dados):
    campos = []
    params = []
    dados = dict(dados or {})
    if "localidade" in dados:
        dados["localidade"] = normalizadores.normalizar_localidade(dados.get("localidade"))
    for coluna in ("data", "hora_inicio", "hora_fim", "agentes_texto", "localidade",
                     "quarteirao", "tipo_imovel", "logradouro", "numero", "morador",
                     "telefone", "visita", "observacoes", "deseja_cadastrar_animal"):
        if coluna in dados:
            campos.append(f"{coluna} = ?")
            params.append(dados[coluna])
    if not campos and "agente_ids" not in dados:
        raise ValueError("Nenhum campo para atualizar.")
    conn = db_core.connect(target)
    try:
        ensure_schema(conn)
        with conn:
            anterior = conn.execute(
                "SELECT * FROM esporotricose_visitas WHERE id_visita=?", (id_visita,)
            ).fetchone()
            if not anterior:
                raise ValueError("Visita não encontrada.")
            if "agente_ids" in dados:
                raw_ids = dados["agente_ids"]
                if not isinstance(raw_ids, list) or any(
                    isinstance(value, bool) or not str(value).isdigit() or int(value) <= 0
                    for value in raw_ids
                ):
                    raise ValueError("Equipe inválida.")
                agente_ids = sorted({int(value) for value in raw_ids})
                agentes = []
                if agente_ids:
                    placeholders = ",".join("?" for _ in agente_ids)
                    agentes = conn.execute(
                        f"SELECT id_agente, nome FROM agentes WHERE id_agente IN ({placeholders}) ORDER BY nome",
                        agente_ids,
                    ).fetchall()
                if len(agentes) != len(agente_ids):
                    raise ValueError("Agente da equipe não encontrado.")
                dados["agentes_texto"] = ", ".join(row["nome"] for row in agentes)
                # Os IDs selecionados são a fonte oficial do texto exibido.
                for index, campo in enumerate(campos):
                    if campo == "agentes_texto = ?":
                        params[index] = dados["agentes_texto"]
                        break
                else:
                    campos.append("agentes_texto = ?")
                    params.append(dados["agentes_texto"])
            if "localidade" in dados:
                id_localidade = _obter_ou_criar_localidade(conn.cursor(), dados.get("localidade"))
                campos.append("id_localidade = ?")
                params.append(id_localidade)
            conn.execute(
                f"UPDATE esporotricose_visitas SET {', '.join(campos)} WHERE id_visita = ?",
                [*params, id_visita],
            )
            if "agentes_texto" in dados:
                conn.execute(f"DELETE FROM {VISITA_AGENTES_TABLE} WHERE id_visita=?", (id_visita,))
                if "agente_ids" in dados:
                    conn.executemany(
                        f"INSERT INTO {VISITA_AGENTES_TABLE}(id_visita,id_agente) VALUES (?,?)",
                        [(id_visita, value) for value in agente_ids],
                    )
                else:
                    _inserir_agentes(conn, id_visita, dados["agentes_texto"])
    finally:
        conn.close()
    return {"ok": True}


def atualizar_animal(target, id_animal, dados):
    campos = []
    params = []
    for coluna in ("especie", "outro_animal", "nome", "raca", "sexo", "ambiente",
                     "vacinado", "castrado", "feridas", "regiao_ferida",
                     "atendimento_veterinario", "data_atendimento", "evolucao_caso"):
        if coluna in dados:
            campos.append(f"{coluna} = ?")
            params.append(dados[coluna])
    tem_busca = any(
        coluna in dados
        for coluna in ("busca_ferido_data", "busca_ferido_agente", "busca_ferido_observacoes")
    )
    if not campos and not tem_busca:
        raise ValueError("Nenhum campo para atualizar.")
    conn = db_core.connect(target)
    try:
        ensure_schema(conn)
        if campos:
            conn.execute(
                f"UPDATE esporotricose_animais SET {', '.join(campos)} WHERE id_animal = ?",
                [*params, id_animal],
            )
        if tem_busca:
            _inserir_busca_ferido(conn, id_animal, dados)
        conn.commit()
    finally:
        conn.close()
    return {"ok": True}


def _busca_ferido_payload(dados):
    data_busca = _date(dados.get("data_busca", dados.get("busca_ferido_data")))
    agente = _text(dados.get("agente", dados.get("busca_ferido_agente")))
    observacoes = _text(dados.get("observacoes", dados.get("busca_ferido_observacoes")))
    if not data_busca:
        raise ValidationError("Informe a data da busca.")
    if not agente:
        raise ValidationError("Informe o agente responsável pela busca.")
    return {"data_busca": data_busca, "agente": agente, "observacoes": observacoes}


def _inserir_busca_ferido(conn, id_animal, dados):
    existe = conn.execute(
        f"SELECT 1 FROM {ANIMAIS_TABLE} WHERE id_animal=?",
        (id_animal,),
    ).fetchone()
    if not existe:
        raise ValidationError("Animal da visita não encontrado.")
    payload = _busca_ferido_payload(dados)
    agora = datetime.now().isoformat(timespec="seconds")
    sql = f"""INSERT INTO {BUSCAS_FERIDO_TABLE}
                 (id_animal, data_busca, agente, observacoes, origem, criado_em, atualizado_em)
               VALUES (?,?,?,?,?,?,?)"""
    return db_core.insert_and_get_id(
        conn,
        sql,
        (
            id_animal, payload["data_busca"], payload["agente"], payload["observacoes"],
            "sistema", agora, agora,
        ),
        "id_busca",
    )


def salvar_busca_ferido(target, id_animal, dados):
    conn = db_core.connect(target)
    try:
        ensure_schema(conn)
        id_busca = _inserir_busca_ferido(conn, id_animal, dados)
        conn.commit()
        row = conn.execute(
            f"SELECT * FROM {BUSCAS_FERIDO_TABLE} WHERE id_busca=?",
            (id_busca,),
        ).fetchone()
        return db_core.serialize_row(row)
    finally:
        conn.close()


def _anexar_buscas_ferido(conn, registros):
    if not registros:
        return
    ids = [item["id_animal"] for item in registros]
    placeholders = ",".join("?" for _ in ids)
    buscas_por_animal = {id_animal: [] for id_animal in ids}
    rows = conn.execute(
        f"""SELECT id_busca, id_animal, data_busca, agente, observacoes, origem,
                   criado_em, atualizado_em
              FROM {BUSCAS_FERIDO_TABLE}
             WHERE id_animal IN ({placeholders})
             ORDER BY COALESCE(CAST(data_busca AS TEXT), criado_em) DESC,
                      id_busca DESC""",
        ids,
    ).fetchall()
    for row in rows:
        item = db_core.serialize_row(row)
        buscas_por_animal.setdefault(item["id_animal"], []).append(item)
    for registro in registros:
        buscas = buscas_por_animal.get(registro["id_animal"], [])
        registro["buscas_ferido"] = buscas
        ultima = buscas[0] if buscas else {}
        registro["busca_ferido_data"] = ultima.get("data_busca")
        registro["busca_ferido_agente"] = ultima.get("agente")
        registro["busca_ferido_observacoes"] = ultima.get("observacoes")


def listar_animais(target, filtros=None):
    filtros = filtros or {}
    conn = db_core.connect(target)
    try:
        ensure_schema(conn)
        where, params = _where_animais(filtros)
        total = conn.execute(
            f"""SELECT COUNT(*)
                FROM esporotricose_animais a
                JOIN esporotricose_visitas v ON v.id_visita = a.id_visita
                {where}""",
            params,
        ).fetchone()[0]
        registros = [db_core.serialize_row(r) for r in conn.execute(
            f"""SELECT
                    a.id_animal, a.especie, a.outro_animal, a.nome, a.raca, a.sexo,
                    a.ambiente, a.vacinado, a.castrado, a.feridas, a.regiao_ferida,
                    a.atendimento_veterinario, a.data_atendimento, a.evolucao_caso,
                    a.busca_ferido_data, a.busca_ferido_agente, a.busca_ferido_observacoes,
                    origem.id_animal_doente,
                    {MOTIVO_ATENCAO_SQL} AS motivo_atencao,
                    v.id_visita, v.data, v.localidade, v.quarteirao, v.logradouro, v.numero,
                    v.morador, v.telefone, v.visita, v.hora_inicio, v.hora_fim,
                    v.agentes_texto, v.tipo_imovel, v.observacoes,
                    v.deseja_cadastrar_animal, v.acs_presente
                FROM esporotricose_animais a
                JOIN esporotricose_visitas v ON v.id_visita = a.id_visita
                LEFT JOIN esporotricose_doentes_origens origem
                       ON origem.id_animal_visita = a.id_animal
                {where}
                ORDER BY
                    CASE WHEN LOWER(COALESCE(a.feridas,'')) = 'sim' THEN 0 ELSE 1 END,
                    v.data DESC,
                    v.localidade,
                    a.especie,
                    a.nome
                LIMIT 500""",
            params,
        )]
        _anexar_acs_visitas(conn, registros)
        for registro in registros:
            registro["evolucao_caso"] = _choice(registro["evolucao_caso"])
        _anexar_buscas_ferido(conn, registros)
    finally:
        conn.close()
    return {"total": total or 0, "registros": registros}


def eventos_agenda_buscas_ferido(target, inicio, fim):
    conn = db_core.connect(target)
    try:
        _ensure_buscas_ferido_schema(conn)
        conn.commit()
        return [db_core.serialize_row(row) for row in conn.execute(
            f"""SELECT b.id_busca, b.data_busca AS data, b.agente, b.observacoes,
                       a.nome AS animal, a.especie, v.localidade, v.quarteirao,
                       v.logradouro, v.numero
                  FROM {BUSCAS_FERIDO_TABLE} b
                  JOIN {ANIMAIS_TABLE} a ON a.id_animal=b.id_animal
                  JOIN {VISITAS_TABLE} v ON v.id_visita=a.id_visita
                 WHERE b.data_busca BETWEEN ? AND ?
                 ORDER BY b.data_busca, b.id_busca""",
            (str(inicio)[:10], str(fim)[:10]),
        ).fetchall()]
    finally:
        conn.close()


def preparar_doente_de_visita(target, id_animal_visita):
    """Monta o cadastro inicial sem alterar o animal importado do Kobo."""
    conn = db_core.connect(target)
    try:
        ensure_schema(conn)
        row = conn.execute(
            f"""SELECT a.*, v.data, v.hora_inicio, v.hora_fim, v.agentes_texto,
                       v.localidade, v.quarteirao, v.logradouro, v.numero,
                       v.morador, v.telefone, v.visita, v.tipo_imovel,
                       v.observacoes AS observacoes_visita,
                       origem.id_animal_doente
                  FROM {ANIMAIS_TABLE} a
                  JOIN {VISITAS_TABLE} v ON v.id_visita=a.id_visita
                  LEFT JOIN {DOENTES_ORIGENS_TABLE} origem
                         ON origem.id_animal_visita=a.id_animal
                 WHERE a.id_animal=?""",
            (id_animal_visita,),
        ).fetchone()
        if not row:
            return None
        origem = dict(row)
        especie = _normalizar_especie_doente(origem.get("especie")) or "Outros"
        endereco = ", ".join(
            parte for parte in (_text(origem.get("logradouro")), _text(origem.get("numero"))) if parte
        )
        contexto = []
        if origem.get("data"):
            contexto.append(f"Visita de origem: {origem['data']}")
        if origem.get("agentes_texto"):
            contexto.append(f"Agente(s) da visita: {origem['agentes_texto']}")
        if especie == "Outros" and origem.get("outro_animal"):
            contexto.append(f"Espécie informada na visita: {origem['outro_animal']}")
        if origem.get("raca"):
            contexto.append(f"Raça: {origem['raca']}")
        if origem.get("ambiente"):
            contexto.append(f"Ambiente: {origem['ambiente']}")
        if origem.get("vacinado"):
            contexto.append(f"Vacinado: {origem['vacinado']}")
        if origem.get("castrado"):
            contexto.append(f"Castrado: {origem['castrado']}")
        if origem.get("feridas"):
            contexto.append(f"Feridas informadas: {origem['feridas']}")
        if origem.get("regiao_ferida"):
            contexto.append(f"Região da ferida: {origem['regiao_ferida']}")
        if origem.get("atendimento_veterinario"):
            contexto.append(f"Atendimento veterinário: {origem['atendimento_veterinario']}")
        if origem.get("data_atendimento"):
            contexto.append(f"Data do atendimento: {origem['data_atendimento']}")
        if origem.get("evolucao_caso"):
            contexto.append(f"Evolução informada na visita: {origem['evolucao_caso']}")
        if origem.get("observacoes_visita"):
            contexto.append(f"Observações da visita: {origem['observacoes_visita']}")
        observacoes = ". ".join(item.rstrip(". ") for item in contexto if item).strip()
        animal = {
            "id_animal_visita": origem["id_animal"],
            "nome": _text(origem.get("nome")),
            "especie": especie,
            "sexo": _text(origem.get("sexo")),
            "tutor": _text(origem.get("morador")),
            "telefone": _text(origem.get("telefone")),
            "cpf": "",
            "sinan": "",
            "localidade": _text(origem.get("localidade")),
            "quarteirao": _text(origem.get("quarteirao")),
            "endereco": endereco,
            "latitude": None,
            "longitude": None,
            "status": "Aguardando documentos",
            "bloqueio": "",
            "data_bloqueio": "",
            "pedido_zoomed": "",
            "observacoes_entomologica": observacoes + ("." if observacoes else ""),
        }
        return {
            "animal": animal,
            "origem": origem,
            "id_animal_doente": origem.get("id_animal_doente"),
        }
    finally:
        conn.close()


def _localidades_filtradas(conn, where, params):
    registros = [db_core.serialize_row(r) for r in conn.execute(
        f"""SELECT
                COALESCE(v.localidade, '-') AS localidade,
                COUNT(DISTINCT v.id_visita) AS visitas,
                COUNT(a.id_animal) AS animais,
                SUM(CASE WHEN substr(LOWER(COALESCE(a.especie,'')),1,1)='c' THEN 1 ELSE 0 END) AS caes,
                SUM(CASE WHEN substr(LOWER(COALESCE(a.especie,'')),1,4)='gato' THEN 1 ELSE 0 END) AS gatos,
                SUM(CASE WHEN LOWER(COALESCE(a.feridas,'')) = 'sim' THEN 1 ELSE 0 END) AS com_feridas,
                COUNT(DISTINCT CASE WHEN LOWER(COALESCE(v.visita,'')) = 'fechado' THEN v.id_visita END) AS fechadas,
                COUNT(DISTINCT CASE WHEN LOWER(COALESCE(v.visita,'')) = 'recusa' THEN v.id_visita END) AS recusas
            FROM esporotricose_visitas v
            LEFT JOIN esporotricose_animais a ON a.id_visita = v.id_visita
            {where}
            GROUP BY COALESCE(v.localidade, '-')
            ORDER BY visitas DESC, localidade""",
        params,
    )]
    return [{k: (v or 0) if k != "localidade" else v for k, v in row.items()} for row in registros]


def resumo_localidades(target, filtros=None):
    conn = db_core.connect(target)
    ensure_schema(conn)
    try:
        where, params = _where(filtros or {})
        return {"registros": _localidades_filtradas(conn, where, params)}
    finally:
        conn.close()


def dashboard(target, filtros=None):
    filtros = filtros or {}
    conn = db_core.connect(target)
    ensure_schema(conn)
    where, params = _where(filtros)
    mes_expr = db_core.month_expression("v.data")
    try:
        evolucao = _rows(conn, f"""
            SELECT {mes_expr} AS mes, COUNT(*) AS visitas
            FROM esporotricose_visitas v {where}
            GROUP BY {mes_expr}
            ORDER BY mes
        """, params)
        status = _rows(conn, f"""
            SELECT COALESCE(NULLIF(v.visita, ''), 'Sem informação') AS nome, COUNT(*) AS total
            FROM esporotricose_visitas v {where}
            GROUP BY COALESCE(NULLIF(v.visita, ''), 'Sem informação')
            ORDER BY total DESC, nome
        """, params)
        especies = _rows(conn, f"""
            SELECT COALESCE(NULLIF(a.especie, ''), 'Sem informação') AS nome, COUNT(*) AS total
            FROM esporotricose_visitas v
            JOIN esporotricose_animais a ON a.id_visita = v.id_visita
            {where}
            GROUP BY COALESCE(NULLIF(a.especie, ''), 'Sem informação')
            ORDER BY total DESC, nome
        """, params)
        ambiente = _rows(conn, f"""
            SELECT COALESCE(NULLIF(a.ambiente, ''), 'Sem informação') AS nome, COUNT(*) AS total
            FROM esporotricose_visitas v
            JOIN esporotricose_animais a ON a.id_visita = v.id_visita
            {where}
            GROUP BY COALESCE(NULLIF(a.ambiente, ''), 'Sem informação')
            ORDER BY total DESC, nome
        """, params)
        localidades = [dict(item, nome=item["localidade"]) for item in _localidades_filtradas(conn, where, params)]
        saude = _rows(conn, f"""
            SELECT 'Feridas' AS grupo,
                   SUM(CASE WHEN LOWER(COALESCE(a.feridas,'')) = 'sim' THEN 1 ELSE 0 END) AS sim,
                   SUM(CASE WHEN LOWER(COALESCE(a.feridas,'')) = 'não' THEN 1 ELSE 0 END) AS nao,
                   SUM(CASE WHEN a.feridas IS NULL OR LOWER(COALESCE(a.feridas,'')) = 'desconhecido' THEN 1 ELSE 0 END) AS desconhecido
            FROM esporotricose_visitas v JOIN esporotricose_animais a ON a.id_visita = v.id_visita {where}
            UNION ALL
            SELECT 'Vacinados' AS grupo,
                   SUM(CASE WHEN LOWER(COALESCE(a.vacinado,'')) = 'sim' THEN 1 ELSE 0 END),
                   SUM(CASE WHEN LOWER(COALESCE(a.vacinado,'')) = 'não' THEN 1 ELSE 0 END),
                   SUM(CASE WHEN a.vacinado IS NULL OR LOWER(COALESCE(a.vacinado,'')) = 'desconhecido' THEN 1 ELSE 0 END)
            FROM esporotricose_visitas v JOIN esporotricose_animais a ON a.id_visita = v.id_visita {where}
            UNION ALL
            SELECT 'Castrados' AS grupo,
                   SUM(CASE WHEN LOWER(COALESCE(a.castrado,'')) = 'sim' THEN 1 ELSE 0 END),
                   SUM(CASE WHEN LOWER(COALESCE(a.castrado,'')) = 'não' THEN 1 ELSE 0 END),
                   SUM(CASE WHEN a.castrado IS NULL OR LOWER(COALESCE(a.castrado,'')) = 'desconhecido' THEN 1 ELSE 0 END)
            FROM esporotricose_visitas v JOIN esporotricose_animais a ON a.id_visita = v.id_visita {where}
        """, params * 3)
    finally:
        conn.close()
    return {
        "evolucao": evolucao,
        "status": status,
        "especies": especies,
        "ambiente": ambiente,
        "localidades": localidades,
        "saude": saude,
    }


def listar_doentes(target, filtros=None, *, incluir_receitas=False):
    filtros = filtros or {}
    conn = db_core.connect(target)
    try:
        ensure_schema(conn)
        where = []
        params = []
        for chave, operador in (("d_ini", ">="), ("d_fim", "<=")):
            if dia := _date(filtros.get(chave)):
                where.append(f"d.data_notificacao {operador} ?")
                params.append(dia)
        busca = _text(filtros.get("busca"))
        status = _text(filtros.get("status"))
        especie = _text(filtros.get("especie"))
        localidade = _text(filtros.get("localidade"))
        bloqueio = _normalizar_bloqueio_doente(filtros.get("bloqueio"))
        pedido_zoomed = _normalizar_sim_nao(filtros.get("pedido_zoomed"))
        baixa_zoomed = _text(filtros.get("baixa_zoomed"))
        situacao_receita = _text(filtros.get("situacao_receita")) or ""
        if situacao_receita not in ("", "pendente", "regular", "sem_receita", *RECEITA_PENDENCIAS):
            raise ValidationError("Situacao da receita invalida.")
        necessita_medicacao_sql = "LOWER(TRIM(COALESCE(d.status,''))) IN ('em tratamento','ativo','em andamento','aguardando documentos','aguardando medicação','medicação disponível')"
        if situacao_receita == "pendente" or situacao_receita in RECEITA_PENDENCIAS:
            where.append(necessita_medicacao_sql)
            pendencia = """SELECT 1 FROM esporotricose_doentes_receitas rp
                            WHERE rp.id_animal_doente=d.id_animal_doente AND COALESCE(rp.receita_pendente, 0)=1"""
            if situacao_receita in RECEITA_PENDENCIAS:
                pendencia += " AND COALESCE(rp.receita_pendente_origem,'veterinario')=?"
                params.append(situacao_receita)
            where.append("EXISTS (" + pendencia + ")")
        elif situacao_receita == "regular":
            where.append("EXISTS (SELECT 1 FROM esporotricose_doentes_receitas rp WHERE rp.id_animal_doente=d.id_animal_doente)")
            where.append("(NOT (" + necessita_medicacao_sql + ") OR NOT EXISTS (SELECT 1 FROM esporotricose_doentes_receitas rp WHERE rp.id_animal_doente=d.id_animal_doente AND COALESCE(rp.receita_pendente, 0)=1))")
        elif situacao_receita == "sem_receita":
            where.append("NOT EXISTS (SELECT 1 FROM esporotricose_doentes_receitas rp WHERE rp.id_animal_doente=d.id_animal_doente)")
        if status:
            where.append("d.status=?")
            params.append(status)
        if localidade:
            where.append("d.localidade=?")
            params.append(localidade)
        if bloqueio:
            where.append("d.bloqueio=?")
            params.append(bloqueio)
        if pedido_zoomed:
            where.append("d.pedido_zoomed=?")
            params.append(pedido_zoomed)
        if busca:
            termo = f"%{busca.lower()}%"
            where.append(
                """(
                    LOWER(COALESCE(d.tutor, '')) LIKE ?
                    OR LOWER(COALESCE(d.nome, '')) LIKE ?
                    OR LOWER(COALESCE(d.telefone, '')) LIKE ?
                    OR LOWER(COALESCE(d.cpf, '')) LIKE ?
                    OR LOWER(COALESCE(d.endereco, '')) LIKE ?
                    OR LOWER(COALESCE(d.sinan, '')) LIKE ?
                )"""
            )
            params.extend([termo] * 6)
        for chave, expressao in (
            ("entregas", "ultima.id_entrega IS NOT NULL"),
            ("anexos", "EXISTS (SELECT 1 FROM esporotricose_doentes_anexos a WHERE a.id_animal_doente=d.id_animal_doente)"),
        ):
            valor = _text(filtros.get(chave))
            if valor:
                if valor not in {"com", "sem"}:
                    raise ValidationError("Filtro deve ser com ou sem registro.")
                where.append(expressao if valor == "com" else f"NOT ({expressao})")
        fonte_entrega = _text(filtros.get("fonte_entrega"))
        if fonte_entrega:
            if fonte_entrega not in FONTES_MEDICACAO:
                raise ValidationError("Fonte da última entrega inválida.")
            where.append("ultima.fonte_medicacao=?")
            params.append(fonte_entrega)
        for chave, operador in (("entrega_ini", ">="), ("entrega_fim", "<=")):
            if dia := _date(filtros.get(chave)):
                where.append(f"ultima.data_entrega {operador} ?")
                params.append(dia)
        sql = """
            SELECT d.*,
                   (SELECT COUNT(*) FROM esporotricose_doentes_receitas r
                     WHERE r.id_animal_doente=d.id_animal_doente) AS receitas,
                   (SELECT COUNT(*) FROM esporotricose_doentes_anexos an
                     WHERE an.id_animal_doente=d.id_animal_doente) AS anexos,
                   d.data_notificacao AS ultima_notificacao,
                   (SELECT MAX(r.data_receita) FROM esporotricose_doentes_receitas r
                     WHERE r.id_animal_doente=d.id_animal_doente
                       AND COALESCE(r.receita_pendente, 0)=0) AS ultima_receita,
                   (SELECT COUNT(*) FROM esporotricose_doentes_receitas r
                     WHERE r.id_animal_doente=d.id_animal_doente
                       AND COALESCE(r.receita_pendente, 0)=1) AS receitas_pendentes,
                   (SELECT COUNT(*) FROM esporotricose_doentes_receitas r
                     WHERE r.id_animal_doente=d.id_animal_doente AND r.receita_pendente=1
                       AND r.receita_pendente_origem='tutor') AS receitas_pendentes_tutor,
                   ultima.id_entrega AS id_ultima_entrega,
                   ultima.data_entrega AS ultima_entrega,
                   ultima.quantidade AS ultima_entrega_quantidade,
                   ultima.fonte_medicacao AS ultima_entrega_fonte,
                   ultima.baixa_zoomed AS ultima_entrega_baixa,
                   COALESCE(receita_ultima.capsulas_por_dia, 1) AS ultima_entrega_capsulas_por_dia,
                   (SELECT COALESCE(SUM(CASE WHEN COALESCE(r.receita_pendente, 0)=0 THEN r.capsulas_total ELSE 0 END), 0)
                      FROM esporotricose_doentes_receitas r
                     WHERE r.id_animal_doente=d.id_animal_doente) AS capsulas_receitadas,
                   (SELECT COALESCE(SUM(e.quantidade), 0)
                      FROM esporotricose_doentes_entregas e
                      JOIN esporotricose_doentes_receitas r ON r.id_receita=e.id_receita
                     WHERE r.id_animal_doente=d.id_animal_doente) AS capsulas_entregues,
                   (SELECT COUNT(*)
                      FROM esporotricose_doentes_entregas e
                      JOIN esporotricose_doentes_receitas r ON r.id_receita=e.id_receita
                     WHERE r.id_animal_doente=d.id_animal_doente) AS entregas,
                   (SELECT COUNT(*)
                      FROM esporotricose_doentes_entregas e
                      JOIN esporotricose_doentes_receitas r ON r.id_receita=e.id_receita
                     WHERE r.id_animal_doente=d.id_animal_doente
                       AND COALESCE(e.baixa_zoomed, '') NOT IN ('Sim','Não se aplica')) AS entregas_zoomed_pendentes,
                   (SELECT COUNT(*) FROM esporotricose_doentes_entregas e
                      JOIN esporotricose_doentes_receitas r ON r.id_receita=e.id_receita
                     WHERE r.id_animal_doente=d.id_animal_doente
                       AND e.baixa_zoomed='Não se aplica') AS entregas_zoomed_dispensadas
              FROM esporotricose_doentes_animais d
              LEFT JOIN esporotricose_doentes_entregas ultima
                ON ultima.id_entrega = (
                    SELECT e.id_entrega
                      FROM esporotricose_doentes_entregas e
                      JOIN esporotricose_doentes_receitas r ON r.id_receita=e.id_receita
                     WHERE r.id_animal_doente=d.id_animal_doente
                     ORDER BY CASE WHEN e.data_entrega IS NULL THEN 1 ELSE 0 END,
                              e.data_entrega DESC, e.id_entrega DESC
                     LIMIT 1
                )
              LEFT JOIN esporotricose_doentes_receitas receita_ultima ON receita_ultima.id_receita=ultima.id_receita
        """
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += """
                   ORDER BY COALESCE(CAST(d.data_notificacao AS TEXT), '') DESC,
                            d.id_animal_doente DESC"""
        rows = [_doente_row(row) for row in conn.execute(sql, params).fetchall()]
        if baixa_zoomed == "Pendente":
            rows = [row for row in rows if int(row.get("entregas_zoomed_pendentes") or 0) > 0]
        elif baixa_zoomed in ("Sim", BAIXA_ZOOMED_DISPENSADA):
            rows = [row for row in rows if row['baixa_zoomed'] == baixa_zoomed]
        if especie:
            especie_norm = _sem_acentos(especie).strip().casefold()
            rows = [row for row in rows if _sem_acentos(row.get("especie")).strip().casefold() == especie_norm]
        if incluir_receitas:
            _anexar_resumos_receitas(conn, rows)
        return {"registros": rows, "total": len(rows), "totais": _totais_doentes(conn)}
    finally:
        conn.close()


def estoque_medicacao(target):
    doentes = listar_doentes(target, {})["registros"]
    em_tratamento = [item for item in doentes if _doente_em_tratamento(item.get("status"))]
    encerrados = [item for item in doentes if _situacao_medicacao(item.get('status')) == 'encerrado']
    aguardando = [item for item in doentes if _situacao_medicacao(item.get('status')) == 'aguardando']
    revisar = [item for item in doentes if _situacao_medicacao(item.get('status')) == 'revisar']
    conn = db_core.connect(target)
    try:
        ensure_schema(conn)
        movimentos = [db_core.serialize_row(row) for row in conn.execute(
            f"""SELECT id_movimento, data, tipo, quantidade, descricao, origem, fonte_medicacao, observacoes,
                       criado_em, atualizado_em
                  FROM {DOENTES_ESTOQUE_TABLE}
                 ORDER BY COALESCE(CAST(data AS TEXT), criado_em) DESC,
                          id_movimento DESC"""
        ).fetchall()]
        movimentos_automaticos = [db_core.serialize_row(row) for row in conn.execute(
            f"""SELECT
                       e.id_entrega,
                       e.data_entrega AS data,
                       'Saída automática' AS tipo,
                       e.quantidade,
                       e.baixa_zoomed,
                       e.fonte_medicacao,
                       'Entrega registrada na receita' AS descricao,
                       TRIM(COALESCE(d.nome, '') || CASE WHEN COALESCE(d.tutor, '') <> '' THEN ' - tutor ' || d.tutor ELSE '' END) AS origem,
                       e.observacoes,
                       e.criado_em,
                       e.criado_em AS atualizado_em,
                       r.id_receita,
                       d.id_animal_doente,
                       d.status
                  FROM {DOENTES_ENTREGAS_TABLE} e
                  JOIN {DOENTES_RECEITAS_TABLE} r ON r.id_receita = e.id_receita
                  JOIN {DOENTES_TABLE} d ON d.id_animal_doente = r.id_animal_doente
                 ORDER BY COALESCE(CAST(e.data_entrega AS TEXT), e.criado_em) DESC,
                          e.id_entrega DESC"""
        ).fetchall()]
    finally:
        conn.close()

    entradas_sesa = sum(
        abs(int(item.get("quantidade") or 0))
        for item in movimentos
        if _normalizar_tipo_estoque(item.get("tipo")) == "Entrada" and item["fonte_medicacao"] == "SESA"
    )
    entradas_municipio = sum(
        abs(int(item.get("quantidade") or 0)) for item in movimentos
        if _normalizar_tipo_estoque(item.get("tipo")) == "Entrada" and item["fonte_medicacao"] == "Município"
    )
    sobras_lancadas = sum(
        abs(int(item.get("quantidade") or 0))
        for item in movimentos
        if _normalizar_tipo_estoque(item.get("tipo")) == "Sobra"
    )
    ajustes_estoque = sum(
        _estoque_delta(item)
        for item in movimentos
        if _normalizar_tipo_estoque(item.get("tipo")) == "Ajuste"
    )
    saidas_manuais = sum(
        abs(_estoque_delta(item))
        for item in movimentos
        if _normalizar_tipo_estoque(item.get("tipo")) == "Sa\u00edda"
    )
    capsulas_entregues = sum(int(item.get("capsulas_entregues") or 0) for item in doentes)
    saidas_entregas = capsulas_entregues
    saidas = saidas_manuais + saidas_entregas
    entradas = entradas_sesa + entradas_municipio + sobras_lancadas + max(ajustes_estoque, 0)
    saldo_historico_com_entregas = entradas_sesa + entradas_municipio + sobras_lancadas + ajustes_estoque - saidas
    saldo_setor = saldo_historico_com_entregas
    saldos_por_fonte = {}
    for fonte in FONTES_MEDICACAO:
        manuais = sum(_estoque_delta(item) for item in movimentos if item["fonte_medicacao"] == fonte)
        entregas = sum(int(item["quantidade"] or 0) for item in movimentos_automaticos if item["fonte_medicacao"] == fonte)
        saldos_por_fonte[fonte] = manuais - entregas
    capsulas_receitadas = sum(int(item.get("capsulas_receitadas") or 0) for item in doentes)
    necessidade_tratamento = sum(int(item.get("capsulas_restantes") or 0) for item in em_tratamento)
    sem_quantificar = [item for item in em_tratamento if item.get('receita_pendente') or not int(item.get('receitas') or 0)]
    sobra_potencial_encerrados = sum(int(item.get("capsulas_entregues") or 0) for item in encerrados)
    candidatos_sobra = [
        {
            "id_animal_doente": item.get("id_animal_doente"),
            "nome": item.get("nome"),
            "tutor": item.get("tutor"),
            "status": item.get("status"),
            "capsulas_entregues": int(item.get("capsulas_entregues") or 0),
            "ultima_entrega": item.get("ultima_entrega"),
        }
        for item in encerrados
        if int(item.get("capsulas_entregues") or 0) > 0
    ]
    return {
        "totais": {
            "animais": len(doentes),
            "em_tratamento": len(em_tratamento),
            "receitadas": capsulas_receitadas,
            "entregues": capsulas_entregues,
            "faltantes_tratamento": necessidade_tratamento,
            "tratamento_sem_quantificar": len(sem_quantificar),
            "aguardando": len(aguardando),
            "faltantes_aguardando": sum(int(item.get('capsulas_restantes') or 0) for item in aguardando),
            "status_a_revisar": len(revisar),
            "deficit_tratamento": max(necessidade_tratamento - saldo_setor, 0),
            "saldo_setor": saldo_setor,
            "entradas_setor": entradas,
            "entradas_sesa": entradas_sesa,
            "entradas_zoomed": entradas_sesa,  # Chave antiga mantida para consumidores existentes.
            "entradas_municipio": entradas_municipio,
            "saldos_por_fonte": saldos_por_fonte,
            "sobras_retornadas": sobras_lancadas,
            "ajustes_estoque": ajustes_estoque,
            "saidas_setor": saidas,
            "saidas_manuais": saidas_manuais,
            "saidas_entregas": saidas_entregas,
            "entregues_por_fonte": {
                fonte: sum(int(item.get('quantidade') or 0) for item in movimentos_automaticos if item.get('fonte_medicacao') == fonte)
                for fonte in FONTES_MEDICACAO
            },
            "entregues_baixa_zoomed": sum(int(item.get('quantidade') or 0) for item in movimentos_automaticos if item.get('baixa_zoomed') == 'Sim'),
            "entregues_baixa_zoomed_por_fonte": {
                fonte: sum(int(item.get('quantidade') or 0) for item in movimentos_automaticos
                           if item.get('baixa_zoomed') == 'Sim' and item['fonte_medicacao'] == fonte)
                for fonte in FONTES_MEDICACAO
            },
            "entregues_baixa_pendente": sum(int(item.get('quantidade') or 0) for item in movimentos_automaticos if item.get('baixa_zoomed') not in ('Sim', BAIXA_ZOOMED_DISPENSADA)),
            "entregues_baixa_dispensada": sum(int(item.get('quantidade') or 0) for item in movimentos_automaticos if item.get('baixa_zoomed') == BAIXA_ZOOMED_DISPENSADA),
            "entregues_baixa_dispensada_por_fonte": {
                fonte: sum(int(item.get('quantidade') or 0) for item in movimentos_automaticos
                           if item.get('baixa_zoomed') == BAIXA_ZOOMED_DISPENSADA and item['fonte_medicacao'] == fonte)
                for fonte in FONTES_MEDICACAO
            },
            "entregues_baixa_pendente_por_fonte": {
                fonte: sum(int(item.get('quantidade') or 0) for item in movimentos_automaticos
                           if item.get('baixa_zoomed') not in ('Sim', BAIXA_ZOOMED_DISPENSADA) and item['fonte_medicacao'] == fonte)
                for fonte in FONTES_MEDICACAO
            },
            "sobras_lancadas": sobras_lancadas,
            "sobra_potencial_encerrados": sobra_potencial_encerrados,
            "saldo_apos_reserva": saldo_setor - necessidade_tratamento,
            "saldo_historico_com_entregas": saldo_historico_com_entregas,
        },
        "movimentos": movimentos,
        "movimentos_automaticos": movimentos_automaticos,
        "candidatos_sobra": candidatos_sobra,
        "tipos": list(ESTOQUE_MEDICACAO_TIPOS),
        "fontes": list(FONTES_MEDICACAO),
    }


def _totais_doentes(conn):
    row = conn.execute(
        f"""SELECT COALESCE(SUM(CASE WHEN COALESCE(baixa_zoomed, '') = 'Sim' THEN quantidade ELSE 0 END), 0) AS capsulas_baixa_zoomed
              FROM {DOENTES_ENTREGAS_TABLE}"""
    ).fetchone()
    return {"capsulas_baixa_zoomed": int(row["capsulas_baixa_zoomed"] or 0)}


def salvar_estoque_medicacao(target, dados):
    tipo = _normalizar_tipo_estoque(dados.get("tipo"))
    if tipo not in ESTOQUE_MEDICACAO_TIPOS:
        raise ValidationError("Tipo de movimento de estoque invÃ¡lido.")
    quantidade = _int(dados.get("quantidade"))
    if quantidade is None:
        raise ValidationError("Informe a quantidade de cÃ¡psulas.")
    if tipo != "Ajuste" and quantidade < 0:
        raise ValidationError("Use quantidade positiva para entradas, saÃ­das e sobras devolvidas.")
    if tipo == "Ajuste" and quantidade == 0:
        raise ValidationError("O ajuste deve informar uma quantidade diferente de zero.")
    if tipo != "Ajuste" and quantidade == 0:
        raise ValidationError("A quantidade deve ser maior que zero.")
    payload = {
        "data": _date(dados.get("data")),
        "tipo": tipo,
        "quantidade": quantidade,
        "descricao": _text(dados.get("descricao")),
        "origem": _text(dados.get("origem")),
        "fonte_medicacao": _fonte_medicacao(dados.get("fonte_medicacao")),
        "observacoes": _text(dados.get("observacoes")),
    }
    id_movimento = _int(dados.get("id_movimento"))
    agora = datetime.now().isoformat(timespec="seconds")
    conn = db_core.connect(target)
    try:
        ensure_schema(conn)
        if id_movimento:
            cur = conn.execute(
                f"""UPDATE {DOENTES_ESTOQUE_TABLE}
                       SET data=?, tipo=?, quantidade=?, descricao=?, origem=?, fonte_medicacao=?, observacoes=?, atualizado_em=?
                     WHERE id_movimento=?""",
                (
                    payload["data"], payload["tipo"], payload["quantidade"], payload["descricao"],
                    payload["origem"], payload["fonte_medicacao"], payload["observacoes"], agora, id_movimento,
                ),
            )
            if cur.rowcount == 0:
                raise ValidationError("Movimento de estoque nÃ£o encontrado.")
        else:
            id_movimento = db_core.insert_and_get_id(
                conn,
                f"""INSERT INTO {DOENTES_ESTOQUE_TABLE}
                    (data, tipo, quantidade, descricao, origem, fonte_medicacao, observacoes, criado_em, atualizado_em)
                    VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    payload["data"], payload["tipo"], payload["quantidade"], payload["descricao"],
                    payload["origem"], payload["fonte_medicacao"], payload["observacoes"], agora, agora,
                ),
                "id_movimento",
            )
        conn.commit()
        return id_movimento
    finally:
        conn.close()


def excluir_estoque_medicacao(target, id_movimento):
    conn = db_core.connect(target)
    try:
        ensure_schema(conn)
        cur = conn.execute(
            f"DELETE FROM {DOENTES_ESTOQUE_TABLE} WHERE id_movimento=?",
            (id_movimento,),
        )
        conn.commit()
        if cur.rowcount == 0:
            raise ValidationError("Movimento de estoque nÃ£o encontrado.")
    finally:
        conn.close()


def salvar_observacao_movimento_automatico(target, id_entrega, observacoes):
    """Atualiza apenas a observação de uma saída criada por entrega de receita."""
    conn = db_core.connect(target)
    try:
        ensure_schema(conn)
        cur = conn.execute(
            f"UPDATE {DOENTES_ENTREGAS_TABLE} SET observacoes=? WHERE id_entrega=?",
            (_text(observacoes), id_entrega),
        )
        if cur.rowcount == 0:
            raise ValidationError("Entrega vinculada ao estoque não encontrada.")
        conn.commit()
    finally:
        conn.close()


def listar_doentes_csv(target, filtros=None):
    # A lista é a referência do recorte. Conserva os aliases usados pelo CSV/QGIS.
    return [
        {**item, "animal": item["nome"], "primeira_notificacao": item["data_notificacao"],
         "pendencias_receita": " · ".join(item["pendencias_receita"])}
        for item in listar_doentes(target, filtros)["registros"]
    ]


def obter_doente(target, id_animal_doente, *, incluir_anexos=True):
    conn = db_core.connect(target)
    try:
        ensure_schema(conn)
        row = conn.execute(
            "SELECT * FROM esporotricose_doentes_animais WHERE id_animal_doente=?",
            (id_animal_doente,),
        ).fetchone()
        if not row:
            return None
        animal = _doente_row(row)
        animal["estoque_aberto"] = estoque_aberto(conn)
        animal["compensacao_municipio"] = resumo_compensacao_municipio(conn) if animal["estoque_aberto"] else None
        receitas = []
        for receita in conn.execute(
            """SELECT * FROM esporotricose_doentes_receitas
                WHERE id_animal_doente=?
                ORDER BY COALESCE(CAST(data_receita AS TEXT), criado_em) DESC,
                         id_receita DESC""",
            (id_animal_doente,),
        ).fetchall():
            item = db_core.serialize_row(receita)
            item["prazo_receita_dias"] = _dias_desde(item.get("data_receita"))
            item["entregas"] = [
                db_core.serialize_row(e) for e in conn.execute(
                    """SELECT * FROM esporotricose_doentes_entregas
                        WHERE id_receita=?
                        ORDER BY data_entrega, id_entrega""",
                    (item["id_receita"],),
                ).fetchall()
            ]
            _preencher_resumo_receita(item)
            item['pendencia_ativa'] = animal['situacao_medicacao'] in {'em_tratamento', 'aguardando'}
            if not item['pendencia_ativa']:
                item['saldo_observacao'] = f"Histórico: {item['capsulas_entregues']} cápsula(s) entregue(s); sem pendência ativa."
            receitas.append(item)
        animal["receitas"] = receitas
        if incluir_anexos:
            animal["anexos"] = [_anexo_doente_dict(row) for row in conn.execute(
                """SELECT * FROM esporotricose_doentes_anexos
                    WHERE id_animal_doente=?
                    ORDER BY criado_em DESC, id_anexo DESC""",
                (id_animal_doente,),
            ).fetchall()]
        animal["origens_visita"] = [db_core.serialize_row(row) for row in conn.execute(
            f"""SELECT origem.id_animal_visita, origem.vinculado_em,
                       v.data, v.localidade, v.quarteirao, v.logradouro, v.numero,
                       v.agentes_texto
                  FROM {DOENTES_ORIGENS_TABLE} origem
                  JOIN {ANIMAIS_TABLE} a ON a.id_animal=origem.id_animal_visita
                  JOIN {VISITAS_TABLE} v ON v.id_visita=a.id_visita
                 WHERE origem.id_animal_doente=?
                 ORDER BY v.data DESC, origem.vinculado_em DESC""",
            (id_animal_doente,),
        ).fetchall()]
        return animal
    finally:
        conn.close()


def salvar_doente(target, dados):
    conn = db_core.connect(target)
    try:
        ensure_schema(conn)
        agora = datetime.now().isoformat(timespec="seconds")
        payload = _doente_payload(dados)
        id_animal = _int(dados.get("id_animal_doente"))
        id_animal_visita = _text(dados.get("id_animal_visita"))
        if payload.get("status"):
            _salvar_status_doente(conn, payload["status"])
        if id_animal:
            conn.execute(
                """UPDATE esporotricose_doentes_animais
                      SET tutor=?, nome=?, especie=?, sexo=?, telefone=?, cpf=?, localidade=?, quarteirao=?,
                          endereco=?, latitude=?, longitude=?, sinan=?, status=?, bloqueio=?,
                          data_bloqueio=?, observacoes_entomologica=?, pedido_zoomed=?, data_notificacao=COALESCE(?, data_notificacao),
                          atualizado_em=?
                    WHERE id_animal_doente=?""",
                (
                    payload["tutor"], payload["nome"], payload["especie"], payload["sexo"], payload["telefone"],
                    payload["cpf"], payload["localidade"], payload["quarteirao"], payload["endereco"],
                    payload["latitude"], payload["longitude"], payload["sinan"], payload["status"],
                    payload["bloqueio"], payload["data_bloqueio"], payload["observacoes_entomologica"],
                    payload["pedido_zoomed"], payload["data_notificacao"], agora, id_animal,
                ),
            )
        else:
            if id_animal_visita:
                origem_existe = conn.execute(
                    f"SELECT 1 FROM {ANIMAIS_TABLE} WHERE id_animal=?",
                    (id_animal_visita,),
                ).fetchone()
                if not origem_existe:
                    raise ValidationError("O animal de origem da visita não foi encontrado.")
                vinculo = conn.execute(
                    f"SELECT id_animal_doente FROM {DOENTES_ORIGENS_TABLE} WHERE id_animal_visita=?",
                    (id_animal_visita,),
                ).fetchone()
                if vinculo:
                    return vinculo["id_animal_doente"]
            chave = _doente_chave(payload)
            existente = conn.execute(
                f"SELECT id_animal_doente FROM {DOENTES_TABLE} WHERE chave=?",
                (chave,),
            ).fetchone()
            if existente:
                if not id_animal_visita:
                    raise ValidationError("Já existe um animal doente com estes dados.")
                id_animal = existente["id_animal_doente"]
            else:
                id_animal = db_core.insert_and_get_id(
                    conn,
                    """INSERT INTO esporotricose_doentes_animais
                       (chave, tutor, nome, especie, sexo, telefone, cpf, localidade, quarteirao, endereco,
                        latitude, longitude, sinan, status, bloqueio, data_bloqueio,
                        observacoes_entomologica, pedido_zoomed, data_notificacao, criado_em, atualizado_em)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        chave, payload["tutor"], payload["nome"], payload["especie"], payload["sexo"], payload["telefone"],
                        payload["cpf"], payload["localidade"], payload["quarteirao"], payload["endereco"],
                        payload["latitude"], payload["longitude"], payload["sinan"], payload["status"],
                        payload["bloqueio"], payload["data_bloqueio"], payload["observacoes_entomologica"],
                        payload["pedido_zoomed"], payload["data_notificacao"] or agora[:10], agora, agora,
                    ),
                    "id_animal_doente",
                )
            if id_animal_visita:
                conn.execute(
                    f"""INSERT INTO {DOENTES_ORIGENS_TABLE}
                           (id_animal_visita, id_animal_doente, vinculado_em)
                         VALUES (?,?,?)""",
                    (id_animal_visita, id_animal, agora),
                )
        conn.commit()
        return id_animal
    finally:
        conn.close()


def salvar_receita_doente(target, id_animal_doente, dados):
    conn = db_core.connect(target)
    try:
        ensure_schema(conn)
        existe = conn.execute(
            "SELECT 1 FROM esporotricose_doentes_animais WHERE id_animal_doente=?",
            (id_animal_doente,),
        ).fetchone()
        if not existe:
            raise ValidationError("Animal doente não encontrado.")
        agora = datetime.now().isoformat(timespec="seconds")
        id_receita = _int(dados.get("id_receita"))
        origem_anterior = None
        if id_receita and "receita_pendente_origem" not in dados:
            anterior = conn.execute(
                f"SELECT receita_pendente_origem FROM {DOENTES_RECEITAS_TABLE} WHERE id_receita=? AND id_animal_doente=?",
                (id_receita, id_animal_doente),
            ).fetchone()
            if anterior:
                origem_anterior = anterior["receita_pendente_origem"]
        payload = _receita_payload(dados, origem_anterior=origem_anterior)
        if payload.get("capsulas_total") is not None and payload["capsulas_total"] < 0:
            raise ValidationError("O total de capsulas da receita nao pode ser negativo.")
        if payload["capsulas_por_dia"] <= 0:
            raise ValidationError("A posologia deve ser maior que zero capsula por dia.")
        if payload.get("status"):
            _salvar_status_doente(conn, payload["status"])
        if id_receita:
            cur = conn.execute(
                """UPDATE esporotricose_doentes_receitas
                      SET inicio_sintomas=?, data_receita=?,
                          visita_va_veterinario=?, capsulas_total=?, posologia=?, capsulas_por_dia=?,
                          receita_pendente=?, receita_pendente_origem=?, status=?, observacoes=?, atualizado_em=?
                    WHERE id_receita=? AND id_animal_doente=?""",
                (
                    payload["inicio_sintomas"], payload["data_receita"],
                    payload["visita_va_veterinario"], payload["capsulas_total"], payload["posologia"],
                    payload["capsulas_por_dia"], payload["receita_pendente"], payload["receita_pendente_origem"], payload["status"],
                    payload["observacoes"], agora, id_receita, id_animal_doente,
                ),
            )
            if cur.rowcount == 0:
                raise ValidationError("Receita não encontrada.")
        else:
            id_receita = db_core.insert_and_get_id(
                conn,
                """INSERT INTO esporotricose_doentes_receitas
                   (id_animal_doente, inicio_sintomas, data_receita,
                    visita_va_veterinario, capsulas_total, posologia, capsulas_por_dia,
                    receita_pendente, receita_pendente_origem, status, observacoes, origem_linha, criado_em, atualizado_em)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    id_animal_doente, payload["inicio_sintomas"], payload["data_receita"],
                    payload["visita_va_veterinario"], payload["capsulas_total"],
                    payload["posologia"], payload["capsulas_por_dia"], payload["receita_pendente"], payload["receita_pendente_origem"], payload["status"],
                    payload["observacoes"], None, agora, agora,
                ),
                "id_receita",
            )
        conn.execute(
            "UPDATE esporotricose_doentes_animais SET atualizado_em=? WHERE id_animal_doente=?",
            (agora, id_animal_doente),
        )
        conn.commit()
        return id_receita
    finally:
        conn.close()


def atualizar_receita_doente(target, id_receita, dados):
    conn = db_core.connect(target)
    try:
        ensure_schema(conn)
        receita = conn.execute(
            "SELECT id_animal_doente FROM esporotricose_doentes_receitas WHERE id_receita=?",
            (id_receita,),
        ).fetchone()
        if not receita:
            raise ValidationError("Receita não encontrada.")
        payload = dict(dados or {})
        payload["id_receita"] = id_receita
        id_animal = receita["id_animal_doente"]
    finally:
        conn.close()
    salvar_receita_doente(target, id_animal, payload)
    return id_animal


def estoque_aberto(conn):
    return conn.execute(f"SELECT COUNT(*) FROM {ESTOQUE_ABERTURA_TABLE}").fetchone()[0] == len(FONTES_MEDICACAO)


def resumo_compensacao_municipio(conn):
    row = conn.execute("""SELECT limite,
                              (SELECT COALESCE(SUM(compensacao_municipio), 0)
                                 FROM esporotricose_doentes_entregas) AS aplicada
                            FROM esporotricose_estoque_compensacao_municipio WHERE id=1""").fetchone()
    if row is None:
        return None
    return {"limite": row["limite"], "aplicada": row["aplicada"],
            "restante": max(0, row["limite"] - row["aplicada"])}


def _calcular_compensacao_municipio(conn, aberto, fonte, quantidade):
    if not aberto or fonte != "SESA":
        raise ValidationError("A compensação está disponível para entregas SESA do estoque atual.")
    compensacao = resumo_compensacao_municipio(conn)
    if not compensacao or not compensacao["restante"]:
        raise ValidationError("A compensação municipal foi concluída ou está indisponível. Atualize a ficha.")
    transferencia = min(quantidade, compensacao["restante"])
    saldo_antes_compensacao = conn.execute(
        """SELECT a.quantidade
                  + COALESCE((SELECT SUM(quantidade) FROM esporotricose_estoque_medicacao
                               WHERE tipo='Entrada' AND fonte_medicacao=a.fonte_medicacao), 0)
                  - COALESCE((SELECT SUM(quantidade) FROM esporotricose_doentes_entregas
                               WHERE estoque_novo=1 AND fonte_medicacao=a.fonte_medicacao), 0)
             FROM esporotricose_estoque_abertura a WHERE a.fonte_medicacao='Município'"""
    ).fetchone()[0]
    if transferencia > saldo_antes_compensacao - compensacao["aplicada"]:
        raise ValidationError("O saldo municipal é insuficiente para esta compensação.")
    return transferencia


def _travar_escrita_entrega(conn):
    # Serializa as operações que verificam estoque, receitas e entregas no mesmo banco.
    if conn.backend == "postgresql":
        conn.execute(f"LOCK TABLE {DOENTES_ENTREGAS_TABLE} IN SHARE ROW EXCLUSIVE MODE")
    else:
        conn.execute("BEGIN IMMEDIATE")


def _entrega_preservada(conn, id_receita):
    return estoque_aberto(conn) and conn.execute(
        f"SELECT 1 FROM {DOENTES_ENTREGAS_TABLE} WHERE id_receita=? LIMIT 1", (id_receita,)
    ).fetchone()


def _validar_saida_periodo(conn, fonte, data_entrega, quantidade):
    corte = conn.execute(
        f"SELECT corte FROM {ESTOQUE_ABERTURA_TABLE} WHERE fonte_medicacao=?", (fonte,)
    ).fetchone()[0]
    if not data_entrega or data_entrega < corte[:10]:
        raise ValidationError("Informe uma data de entrega a partir da abertura do estoque.")
    if quantidade > 2_147_483_647:
        raise ValidationError("A quantidade de cápsulas excede o limite permitido.")


def _validar_exclusao_entrega(conn, entrega):
    if estoque_aberto(conn) and (not entrega["estoque_novo"] or entrega["baixa_zoomed"] == "Sim"):
        raise ValidationError("A exclusão de entrega histórica ou confirmada no ZooMed não está disponível.")


def salvar_entrega_doente(target, id_receita, dados, *, registrado_por=None, exigir_abertura=False):
    conn = db_core.connect(target)
    try:
        ensure_schema(conn)
        _travar_escrita_entrega(conn)
        receita = conn.execute(
            "SELECT id_animal_doente FROM esporotricose_doentes_receitas WHERE id_receita=?",
            (id_receita,),
        ).fetchone()
        if not receita:
            raise ValidationError("Receita não encontrada.")
        quantidade = _int(dados.get("quantidade"))
        if not quantidade or quantidade <= 0:
            raise ValidationError("Informe a quantidade de cápsulas.")
        fonte_medicacao = _fonte_medicacao(dados.get("fonte_medicacao"))
        data_entrega = _date(dados.get('data_entrega'))
        aberto = estoque_aberto(conn)
        if exigir_abertura and not aberto:
            raise ValidationError("O estoque aguarda a abertura conferida.")
        if aberto:
            if dados.get("fonte_medicacao") not in FONTES_MEDICACAO:
                raise ValidationError("Selecione a fonte da medicação.")
            _validar_saida_periodo(conn, fonte_medicacao, data_entrega, quantidade)
        compensacao = 0
        if dados.get("usar_compensacao_municipio") is True:
            compensacao = _calcular_compensacao_municipio(conn, aberto, fonte_medicacao, quantidade)
        baixa_zoomed = "Não" if aberto else _baixa_zoomed_entrega(dados.get('baixa_zoomed'), fonte_medicacao, data_entrega)
        agora = datetime.now().isoformat(timespec="seconds")
        id_entrega = db_core.insert_and_get_id(
            conn,
            """INSERT INTO esporotricose_doentes_entregas
               (id_receita, quantidade, data_entrega, baixa_zoomed, fonte_medicacao, observacoes,
                criado_em, estoque_novo, registrado_por, compensacao_municipio)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (id_receita, quantidade, data_entrega, baixa_zoomed, fonte_medicacao,
             _text(dados.get("observacoes")), agora, int(aberto), registrado_por, compensacao),
            "id_entrega",
        )
        conn.execute(
            "UPDATE esporotricose_doentes_animais SET atualizado_em=? WHERE id_animal_doente=?",
            (agora, receita["id_animal_doente"]),
        )
        if compensacao and has_request_context():
            audit.registrar_evento(None, "esporotricose_compensacao_municipio_aplicada",
                                  entidade="esporotricose_entrega", entidade_id=id_entrega, conn=conn,
                                  detalhes={"quantidade": compensacao, "origem": "Município", "destino": "SESA"})
        conn.commit()
        return id_entrega
    finally:
        conn.close()


def _baixa_edicao_entrega(conn, row, dados, fonte, dia):
    valor = dados.get("baixa_zoomed", row["baixa_zoomed"])
    if not estoque_aberto(conn):
        return _baixa_zoomed_entrega(valor, fonte, dia)
    baixa = _normalizar_baixa_zoomed(valor)
    if not baixa:
        raise ValidationError("Selecione a situação da baixa ZooMed.")
    if baixa == BAIXA_ZOOMED_DISPENSADA:
        if row["estoque_novo"]:
            raise ValidationError("Selecione baixa confirmada ou pendente para uma entrega do estoque atual.")
        _baixa_zoomed_entrega(baixa, fonte, dia)
    return baixa


def _confirmacao_baixa(entrega, baixa, usuario):
    if baixa == entrega["baixa_zoomed"]:
        return entrega["baixa_confirmada_por"], entrega["baixa_confirmada_em"]
    if baixa == "Sim":
        return usuario, datetime.now(timezone.utc).isoformat(timespec="seconds")
    return None, None


def _dados_auditoria_entrega(row):
    return {"data_entrega": _date(row["data_entrega"]), "quantidade": row["quantidade"],
            "origem": row["fonte_medicacao"], "status_baixa": row["baixa_zoomed"],
            "compensacao_municipio": row["compensacao_municipio"],
            "confirmacao": {"usuario": row["baixa_confirmada_por"], "data": row["baixa_confirmada_em"]}}


def atualizar_entrega_doente(target, id_entrega, dados, *, usuario=None):
    conn = db_core.connect(target)
    try:
        ensure_schema(conn)
        _travar_escrita_entrega(conn)
        row = conn.execute(
            """SELECT e.*, r.id_animal_doente
                 FROM esporotricose_doentes_entregas e
                 JOIN esporotricose_doentes_receitas r ON r.id_receita=e.id_receita
                WHERE e.id_entrega=?""",
            (id_entrega,),
        ).fetchone()
        if not row:
            raise ValidationError("Entrega não encontrada.")
        quantidade = _int(dados.get("quantidade", row["quantidade"]))
        if not quantidade or quantidade <= 0:
            raise ValidationError("Informe a quantidade de cápsulas.")
        if quantidade > 2_147_483_647:
            raise ValidationError("A quantidade de cápsulas excede o limite permitido.")
        fonte_medicacao = _fonte_medicacao(dados.get("fonte_medicacao", row['fonte_medicacao']))
        data_informada = dados.get("data_entrega", row["data_entrega"])
        data_entrega = _date(data_informada)
        if _text(data_informada) and not data_entrega:
            raise ValidationError("Informe uma data de entrega válida.")
        dia_regra = data_entrega or str(row['criado_em'] or '')[:10] or None
        if row["estoque_novo"]:
            _validar_saida_periodo(conn, fonte_medicacao, data_entrega, quantidade)
        baixa_zoomed = _baixa_edicao_entrega(conn, row, dados, fonte_medicacao, dia_regra)
        confirmador, confirmada_em = _confirmacao_baixa(row, baixa_zoomed, usuario)
        observacoes = _text(dados["observacoes"]) if "observacoes" in dados else row["observacoes"]
        compensacao = min(row["compensacao_municipio"], quantidade) if fonte_medicacao == "SESA" else 0
        antes = _dados_auditoria_entrega(row)
        depois = _dados_auditoria_entrega({
            "data_entrega": data_entrega, "quantidade": quantidade, "fonte_medicacao": fonte_medicacao,
            "baixa_zoomed": baixa_zoomed, "baixa_confirmada_por": confirmador, "baixa_confirmada_em": confirmada_em,
            "compensacao_municipio": compensacao,
        })
        mudou_observacoes = observacoes != row["observacoes"]
        if antes == depois and not mudou_observacoes:
            return
        conn.execute(
            """UPDATE esporotricose_doentes_entregas
                  SET quantidade=?, data_entrega=?, baixa_zoomed=?, fonte_medicacao=?, observacoes=?,
                      baixa_confirmada_por=?, baixa_confirmada_em=?, compensacao_municipio=?
                WHERE id_entrega=?""",
            (quantidade, data_entrega, baixa_zoomed, fonte_medicacao, observacoes,
             confirmador, confirmada_em, compensacao, id_entrega),
        )
        conn.execute(
            "UPDATE esporotricose_doentes_animais SET atualizado_em=? WHERE id_animal_doente=?",
            (datetime.now().isoformat(timespec="seconds"), row["id_animal_doente"]),
        )
        if has_request_context():
            audit.registrar_evento(None, "esporotricose_entrega_editada", entidade="esporotricose_entrega",
                                  entidade_id=id_entrega, conn=conn,
                                  detalhes={"antes": antes, "depois": depois, "nota_alterada": mudou_observacoes})
        conn.commit()
    finally:
        conn.close()


def excluir_doente(target, id_animal_doente):
    conn = db_core.connect(target)
    try:
        ensure_schema(conn)
        _travar_escrita_entrega(conn)
        animal = conn.execute(
            f"SELECT * FROM {DOENTES_TABLE} WHERE id_animal_doente=?",
            (id_animal_doente,),
        ).fetchone()
        if not animal:
            raise ValidationError("Animal doente não encontrado.")
        anexos = conn.execute(
            f"SELECT * FROM {DOENTES_ANEXOS_TABLE} WHERE id_animal_doente=?",
            (id_animal_doente,),
        ).fetchall()
        receitas = conn.execute(
            f"SELECT id_receita FROM {DOENTES_RECEITAS_TABLE} WHERE id_animal_doente=?",
            (id_animal_doente,),
        ).fetchall()
        receita_ids = [row["id_receita"] for row in receitas]
        if any(_entrega_preservada(conn, receita) for receita in receita_ids):
            raise ValidationError("O cadastro tem entregas vinculadas. Preserve a ficha e atualize sua situação.")
        if receita_ids:
            placeholders = ",".join("?" for _ in receita_ids)
            conn.execute(
                f"DELETE FROM {DOENTES_ENTREGAS_TABLE} WHERE id_receita IN ({placeholders})",
                receita_ids,
            )
        conn.execute(
            f"DELETE FROM {DOENTES_ANEXOS_TABLE} WHERE id_animal_doente=?",
            (id_animal_doente,),
        )
        conn.execute(
            f"DELETE FROM {DOENTES_RECEITAS_TABLE} WHERE id_animal_doente=?",
            (id_animal_doente,),
        )
        conn.execute(
            f"DELETE FROM {DOENTES_TABLE} WHERE id_animal_doente=?",
            (id_animal_doente,),
        )
        conn.commit()
        return {
            "animal": _doente_row(animal),
            "anexos": [db_core.serialize_row(row) for row in anexos],
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def excluir_receita_doente(target, id_receita):
    conn = db_core.connect(target)
    try:
        ensure_schema(conn)
        _travar_escrita_entrega(conn)
        row = conn.execute(
            f"SELECT id_animal_doente FROM {DOENTES_RECEITAS_TABLE} WHERE id_receita=?",
            (id_receita,),
        ).fetchone()
        if not row:
            raise ValidationError("Receita não encontrada.")
        if _entrega_preservada(conn, id_receita):
            raise ValidationError("A receita tem entregas vinculadas. Preserve a receita no histórico.")
        id_animal_doente = row["id_animal_doente"]
        conn.execute(
            f"DELETE FROM {DOENTES_RECEITAS_TABLE} WHERE id_receita=?",
            (id_receita,),
        )
        conn.execute(
            f"UPDATE {DOENTES_TABLE} SET atualizado_em=? WHERE id_animal_doente=?",
            (datetime.now().isoformat(timespec="seconds"), id_animal_doente),
        )
        conn.commit()
        return id_animal_doente
    finally:
        conn.close()


def excluir_entrega_doente(target, id_entrega):
    conn = db_core.connect(target)
    try:
        ensure_schema(conn)
        _travar_escrita_entrega(conn)
        entrega = conn.execute(
            """SELECT e.quantidade, e.fonte_medicacao, e.baixa_zoomed, e.estoque_novo,
                      e.compensacao_municipio, r.id_animal_doente
                 FROM esporotricose_doentes_entregas e
                 JOIN esporotricose_doentes_receitas r ON r.id_receita=e.id_receita
                WHERE e.id_entrega=?""",
            (id_entrega,),
        ).fetchone()
        if not entrega:
            raise ValidationError("Entrega não encontrada.")
        _validar_exclusao_entrega(conn, entrega)
        excluida = conn.execute(
            "DELETE FROM esporotricose_doentes_entregas WHERE id_entrega=?", (id_entrega,)
        )
        if excluida.rowcount != 1:
            raise ValidationError("Entrega não encontrada.")
        conn.execute(
            "UPDATE esporotricose_doentes_animais SET atualizado_em=? WHERE id_animal_doente=?",
            (datetime.now().isoformat(timespec="seconds"), entrega["id_animal_doente"]),
        )
        if entrega["compensacao_municipio"] and has_request_context():
            audit.registrar_evento(None, "esporotricose_compensacao_municipio_estornada",
                                  entidade="esporotricose_entrega", entidade_id=id_entrega, conn=conn,
                                  detalhes={"quantidade": entrega["compensacao_municipio"], "origem": "SESA", "destino": "Município"})
        conn.commit()
        return {
            "id_animal_doente": entrega["id_animal_doente"],
            "quantidade_restaurada": entrega["quantidade"],
            "fonte_medicacao": entrega["fonte_medicacao"],
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def status_doentes(target):
    conn = db_core.connect(target)
    try:
        ensure_schema(conn)
        rows = [db_core.serialize_row(row) for row in conn.execute(
            "SELECT id_status, nome, ativo FROM esporotricose_doentes_status WHERE ativo=1"
        )]
        ordem = {nome: i for i, nome in enumerate(DOENTES_STATUS_PADRAO)}
        return sorted(rows, key=lambda row: ordem.get(row["nome"], 999))
    finally:
        conn.close()


def salvar_status_doente(target, nome):
    conn = db_core.connect(target)
    try:
        ensure_schema(conn)
        _salvar_status_doente(conn, nome)
        conn.commit()
    finally:
        conn.close()


def salvar_anexos_doente(target, id_animal_doente, anexos, criado_por):
    conn = db_core.connect(target)
    try:
        ensure_schema(conn)
        existe = conn.execute(
            f"SELECT 1 FROM {DOENTES_TABLE} WHERE id_animal_doente=?",
            (id_animal_doente,),
        ).fetchone()
        if not existe:
            raise ValidationError("Animal doente não encontrado.")
        ids = []
        agora = datetime.now().isoformat(timespec="seconds")
        for anexo in anexos:
            ids.append(
                db_core.insert_and_get_id(
                    conn,
                    f"""INSERT INTO {DOENTES_ANEXOS_TABLE}
                           (id_animal_doente, id_receita, nome_original,
                            nome_arquivo, caminho_rel, mime_type, tamanho,
                            criado_por, criado_em)
                         VALUES (?,?,?,?,?,?,?,?,?)""",
                    (
                        id_animal_doente,
                        _int(anexo.get("id_receita")),
                        _text(anexo.get("nome_original")),
                        _text(anexo.get("nome_arquivo")),
                        _text(anexo.get("caminho_rel")),
                        _text(anexo.get("mime_type")),
                        int(anexo.get("tamanho") or 0),
                        _text(criado_por) or "sistema",
                        agora,
                    ),
                    "id_anexo",
                )
            )
        conn.commit()
        return ids
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def obter_anexo_doente(target, id_anexo):
    conn = db_core.connect(target)
    try:
        row = conn.execute(
            f"SELECT * FROM {DOENTES_ANEXOS_TABLE} WHERE id_anexo=?",
            (id_anexo,),
        ).fetchone()
        return db_core.serialize_row(row) if row else None
    finally:
        conn.close()


def excluir_anexo_doente(target, id_anexo):
    conn = db_core.connect(target)
    try:
        row = conn.execute(
            f"SELECT * FROM {DOENTES_ANEXOS_TABLE} WHERE id_anexo=?",
            (id_anexo,),
        ).fetchone()
        if not row:
            raise ValidationError("Anexo não encontrado.")
        conn.execute(
            f"DELETE FROM {DOENTES_ANEXOS_TABLE} WHERE id_anexo=?",
            (id_anexo,),
        )
        conn.commit()
        return db_core.serialize_row(row)
    finally:
        conn.close()


def importar_doentes_planilha(db_path, caminho):
    df = pd.read_excel(caminho, dtype=object, engine="openpyxl")
    conn = db_core.connect(db_path)
    try:
        ensure_schema(conn)
        existentes = 0
        animais_novos = 0
        receitas_novas = 0
        entregas_novas = 0
        for idx, row in df.iterrows():
            animal_payload = {
                "tutor": _text(row.get("TUTOR")),
                "nome": _text(row.get("NOME")),
                "especie": _normalizar_especie_doente(row.get("ESPECIE") or row.get("ESPÉCIE")) or "Gato",
                "sexo": _choice(row.get("SEXO")) or _text(row.get("SEXO")),
                "telefone": _telefone(row.get("TELEFONE")),
                "localidade": normalizadores.normalizar_localidade(row.get("LOCALIDADE")),
                "quarteirao": _text(row.get("QUARTEIRÃO")),
                "endereco": _text(row.get("ENDEREÇO")),
                "latitude": _real(row.get("LATITUDE")),
                "longitude": _real(row.get("LONGITUDE")),
                "sinan": _text(row.get("SINAN")),
                "status": _status_planilha(row.get("STATUS")),
                "bloqueio": _text(row.get("BLOQUEIO")),
                "data_bloqueio": _date(row.get("DATA BLOQUEIO")),
                "observacoes_entomologica": _text(row.get("OBSERVAÇÕES ENTOMOLOGICA")),
                "pedido_zoomed": _text(row.get("PEDIDO ZOOMED")),
                "data_notificacao": _date(row.get("DATA NOTIFICAÇÃO")),
            }
            if not animal_payload["nome"] or not animal_payload["tutor"]:
                continue
            chave = _doente_chave(animal_payload)
            agora = datetime.now().isoformat(timespec="seconds")
            animal = conn.execute(
                "SELECT id_animal_doente FROM esporotricose_doentes_animais WHERE chave=?",
                (chave,),
            ).fetchone()
            if animal:
                id_animal = animal["id_animal_doente"]
                existentes += 1
                conn.execute(
                    """UPDATE esporotricose_doentes_animais
                          SET telefone=COALESCE(?, telefone), sinan=COALESCE(?, sinan),
                              status=COALESCE(?, status),
                              data_notificacao=COALESCE(?, data_notificacao), atualizado_em=?
                        WHERE id_animal_doente=?""",
                    (
                        animal_payload["telefone"], animal_payload["sinan"], animal_payload["status"],
                        animal_payload["data_notificacao"], agora, id_animal,
                    ),
                )
            else:
                cur = conn.execute(
                    """INSERT INTO esporotricose_doentes_animais
                       (chave, tutor, nome, especie, sexo, telefone, localidade, quarteirao, endereco,
                        latitude, longitude, sinan, status, bloqueio, data_bloqueio,
                        observacoes_entomologica, pedido_zoomed, data_notificacao, criado_em, atualizado_em)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        chave, animal_payload["tutor"], animal_payload["nome"], animal_payload["especie"], animal_payload["sexo"],
                        animal_payload["telefone"], animal_payload["localidade"], animal_payload["quarteirao"],
                        animal_payload["endereco"], animal_payload["latitude"], animal_payload["longitude"],
                        animal_payload["sinan"], animal_payload["status"], animal_payload["bloqueio"],
                        animal_payload["data_bloqueio"], animal_payload["observacoes_entomologica"],
                        animal_payload["pedido_zoomed"], animal_payload["data_notificacao"] or agora[:10], agora, agora,
                    ),
                )
                id_animal = cur.lastrowid
                animais_novos += 1
            if animal_payload.get("status"):
                _salvar_status_doente(conn, animal_payload["status"])
            receita_payload = _receita_payload({
                "inicio_sintomas": _date(row.get("INICIO DOS SINTOMAS")),
                "data_receita": _date(row.get("RECEITA ")),
                "visita_va_veterinario": _date(row.get("Visita  VA + Veterinario")),
                "capsulas_total": _int(row.get("Cápsulas total da receita")),
                "posologia": _text(row.get("Posologia")),
                "status": animal_payload["status"],
                "observacoes": _text(row.get("OBSERVAÇÕES ENTOMOLOGICA")),
            })
            cur = conn.execute(
                """INSERT INTO esporotricose_doentes_receitas
                   (id_animal_doente, inicio_sintomas, data_receita,
                    visita_va_veterinario, capsulas_total, posologia, capsulas_por_dia,
                    receita_pendente, receita_pendente_origem, status, observacoes, origem_linha, criado_em, atualizado_em)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    id_animal, receita_payload["inicio_sintomas"], receita_payload["data_receita"],
                    receita_payload["visita_va_veterinario"],
                    receita_payload["capsulas_total"], receita_payload["posologia"], receita_payload["capsulas_por_dia"],
                    receita_payload["receita_pendente"], receita_payload["receita_pendente_origem"], receita_payload["status"],
                    receita_payload["observacoes"], int(idx) + 2, agora, agora,
                ),
            )
            id_receita = cur.lastrowid
            receitas_novas += 1
            acumulado_anterior = 0
            for qtd, col in ((10, "Entregue/data\n10"), (30, "Entregue/data\n30"), (60, "Entregue/data\n60"), (90, "Entregue/data\n90")):
                data_entrega = _date(row.get(col))
                if data_entrega:
                    quantidade_entrega = _quantidade_entrega_historica(qtd, acumulado_anterior)
                    conn.execute(
                        """INSERT INTO esporotricose_doentes_entregas
                           (id_receita, quantidade, data_entrega, baixa_zoomed, observacoes, criado_em)
                           VALUES (?,?,?,?,?,?)""",
                        (id_receita, quantidade_entrega, data_entrega, "Sim", None, agora),
                    )
                    entregas_novas += 1
                    acumulado_anterior = max(acumulado_anterior, qtd)
        conn.commit()
        return {
            "animais_novos": animais_novos,
            "animais_existentes": existentes,
            "receitas_novas": receitas_novas,
            "entregas_novas": entregas_novas,
        }
    finally:
        conn.close()


def _resumir_quantidades_receita(item, entregue):
    total = int(item.get("capsulas_total") or 0)
    pendente = bool(_receita_pendente_flag(item))
    origem = (item.get("receita_pendente_origem") or "veterinario") if pendente else None
    item["receita_pendente_origem"] = origem
    item["receita_pendente_rotulo"] = RECEITA_PENDENCIAS.get(origem, "")
    item["receita_pendente"] = int(pendente)
    item["capsulas_entregues"] = entregue
    item["capsulas_restantes"] = max(total - entregue, 0) if total and not pendente else 0
    item["capsulas_excedentes"] = max(entregue - total, 0) if total and not pendente else 0


def _anexar_resumos_receitas(conn, animais):
    por_id = {animal["id_animal_doente"]: animal for animal in animais}
    ids = list(por_id)
    for animal in animais:
        animal["resumo_receitas"] = []
    for inicio in range(0, len(ids), 500):
        lote = ids[inicio:inicio + 500]
        parametros = ",".join("?" for _ in lote)
        receitas = conn.execute(
            f"""SELECT r.id_receita, r.id_animal_doente, r.data_receita, r.capsulas_total,
                       r.receita_pendente, r.receita_pendente_origem, r.capsulas_por_dia,
                       COALESCE((SELECT SUM(e.quantidade) FROM esporotricose_doentes_entregas e
                                  WHERE e.id_receita=r.id_receita), 0) AS entregues,
                       ultima.data_entrega, ultima.quantidade AS ultima_quantidade
                  FROM esporotricose_doentes_receitas r
             LEFT JOIN esporotricose_doentes_entregas ultima ON ultima.id_entrega=(
                        SELECT e.id_entrega FROM esporotricose_doentes_entregas e
                         WHERE e.id_receita=r.id_receita AND e.data_entrega IS NOT NULL
                      ORDER BY e.data_entrega DESC, e.id_entrega DESC LIMIT 1)
                 WHERE r.id_animal_doente IN ({parametros})
              ORDER BY COALESCE(CAST(r.data_receita AS TEXT), r.criado_em) DESC, r.id_receita DESC""",
            lote,
        ).fetchall()
        for row in receitas:
            receita = db_core.serialize_row(row)
            animal = por_id[receita.pop("id_animal_doente")]
            _resumir_quantidades_receita(receita, int(receita.pop("entregues")))
            data_entrega = receita.pop("data_entrega")
            quantidade = receita.pop("ultima_quantidade")
            capsulas_por_dia = receita.pop("capsulas_por_dia")
            if _doente_em_tratamento(animal.get("status")) and (receita["capsulas_restantes"] or receita["receita_pendente"]):
                receita["proxima_entrega"] = _previsao_a_partir_entrega(data_entrega, quantidade, capsulas_por_dia)
            animal["resumo_receitas"].append(receita)


def _preencher_resumo_receita(item):
    total = int(item.get("capsulas_total") or 0)
    entregas = item.get("entregas") or []
    entregue = sum(int(entrega.get("quantidade") or 0) for entrega in entregas)
    _resumir_quantidades_receita(item, entregue)
    pendente = item["receita_pendente"]
    restante = item["capsulas_restantes"]
    excedente = item["capsulas_excedentes"]
    count = len(entregas)
    if count == 0:
        entregas_texto = "Nenhuma entrega feita"
    elif count == 1:
        entregas_texto = "Uma entrega feita"
    elif count == 2:
        entregas_texto = "Duas entregas feitas"
    else:
        entregas_texto = f"{count} entregas feitas"
    if pendente:
        saldo_texto = f"{entregue} cápsula(s) entregue(s) · {item['receita_pendente_rotulo']}"
    elif not total:
        saldo_texto = f"{entregue} capsula(s) entregue(s); total da receita nao informado"
    elif excedente:
        saldo_texto = f"{entregue} de {total} capsula(s) entregue(s); excedente de {excedente}"
    elif restante:
        saldo_texto = f"{entregue} de {total} capsula(s) entregue(s); faltam {restante}"
    else:
        saldo_texto = f"{entregue} de {total} capsula(s) entregue(s); receita completa"
    item["entregas_count"] = count
    item["entregas_observacao"] = entregas_texto
    item["saldo_observacao"] = saldo_texto
    return item


def _quantidade_entrega_historica(acumulado, acumulado_anterior):
    acumulado = int(acumulado or 0)
    acumulado_anterior = int(acumulado_anterior or 0)
    if acumulado > 30 and acumulado_anterior > 0 and acumulado > acumulado_anterior:
        return acumulado - acumulado_anterior
    return acumulado


def _doente_row(row):
    item = db_core.serialize_row(row)
    item["especie"] = _especie_doente(item)
    item["receita_pendente"] = int(item.get("receitas_pendentes") or 0) > 0
    item["capsulas_restantes"] = max(
        int(item.get("capsulas_receitadas") or 0) - int(item.get("capsulas_entregues") or 0),
        0,
    )
    item["capsulas_excedentes"] = 0 if item["receita_pendente"] else max(
        int(item.get("capsulas_entregues") or 0) - int(item.get("capsulas_receitadas") or 0),
        0,
    )
    _aplicar_situacao_medicacao(item)
    item["pendencias_receita"] = []
    if item["receita_pendente"]:
        pendentes = int(item.get("receitas_pendentes") or 0)
        tutor = int(item.get("receitas_pendentes_tutor") or 0)
        if tutor:
            item["pendencias_receita"].append(RECEITA_PENDENCIAS["tutor"])
        if pendentes > tutor:
            item["pendencias_receita"].append(RECEITA_PENDENCIAS["veterinario"])
    item["proxima_entrega"] = _proxima_entrega_doente(item)
    _resumir_baixa_doente(item)
    item["prazo_receita_dias"] = _dias_desde(item.get("ultima_receita"))
    item["whatsapp_documentos"] = whatsapp_documentos_url(item)
    item["whatsapp_retirada"] = whatsapp_retirada_url(item)
    return item


def _proxima_entrega_doente(item):
    if not _doente_em_tratamento(item.get("status")):
        return None
    if int(item.get("capsulas_restantes") or 0) <= 0 and not item.get("receita_pendente"):
        return None
    return _previsao_a_partir_entrega(item.get("ultima_entrega"), item.get("ultima_entrega_quantidade"),
                                     item.get("ultima_entrega_capsulas_por_dia"))


def _previsao_a_partir_entrega(data, quantidade, capsulas_por_dia):
    ultima_entrega = _date(data)
    if not ultima_entrega:
        return None
    quantidade = int(quantidade or 0)
    capsulas_por_dia = _capsulas_por_dia(capsulas_por_dia)
    if quantidade <= 0 or capsulas_por_dia <= 0:
        return None
    dias_cobertos = max(1, math.ceil(quantidade / capsulas_por_dia))
    try:
        return (datetime.fromisoformat(ultima_entrega) + timedelta(days=dias_cobertos)).date().isoformat()
    except ValueError:
        return None


def _capsulas_por_dia(valor=None, posologia=None):
    numero = _real(valor)
    if numero and numero > 0:
        return numero
    texto = _text(posologia)
    if texto:
        match = re.search(r"(\d+(?:[,.]\d+)?)", texto)
        if match:
            numero = _real(match.group(1))
            if numero and numero > 0:
                return numero
    return 1.0


def _receita_pendente_flag(item):
    valor = _item_get(item, "receita_pendente")
    if str(valor).lower() in {"1", "true", "sim", "s", "yes"}:
        return 1
    capsulas_total = _int(_item_get(item, "capsulas_total"))
    if capsulas_total is None or capsulas_total <= 0:
        return 1
    return 0


def _receita_pendente_payload(valor, capsulas_total, data_receita):
    texto = str(valor).strip().lower()
    if texto in {"1", "true", "sim", "s", "yes", "on"}:
        return 1
    if capsulas_total is None or capsulas_total <= 0:
        return 1
    return 0


def _item_get(item, key, default=None):
    if hasattr(item, "get"):
        return item.get(key, default)
    try:
        return item[key]
    except Exception:
        return default


def _posologia_padrao(capsulas_por_dia=1):
    numero = _capsulas_por_dia(capsulas_por_dia)
    if float(numero).is_integer():
        numero_txt = str(int(numero))
    else:
        numero_txt = str(numero).replace(".", ",")
    unidade = "cápsula" if numero == 1 else "cápsulas"
    return f"{numero_txt} {unidade}/dia"


def _doente_em_tratamento(status):
    return _situacao_medicacao(status) == 'em_tratamento'


def _situacao_medicacao(status):
    low = re.sub(r'[^a-z0-9]+', ' ', _sem_acentos(status).lower()).strip()
    if low in {'em tratamento', 'ativo', 'em andamento'}:
        return 'em_tratamento'
    if low in {'aguardando documentos', 'aguardando medicacao', 'medicacao disponivel'}:
        return 'aguardando'
    if any(term in low for term in ('faleceu', 'obito', 'eutanasia', 'nao e esporotricose', 'acabou', 'finalizado', 'concluido')) or low in {'curado', 'cura', 'alta', 'tratamento encerrado'}:
        return 'encerrado'
    return 'revisar'


def _aplicar_situacao_medicacao(item):
    item['situacao_medicacao'] = _situacao_medicacao(item.get('status'))
    item['capsulas_restantes_historico'] = int(item.get('capsulas_restantes') or 0)
    item['receita_pendente_historica'] = bool(item.get('receita_pendente'))
    if item['situacao_medicacao'] not in {'em_tratamento', 'aguardando'}:
        item['capsulas_restantes'] = 0
        item['receita_pendente'] = False
    return item


def _normalizar_tipo_estoque(value):
    text = _text(value)
    if not text:
        return ""
    low = _sem_acentos(text).strip().casefold()
    if low in {"entrada", "entradas"}:
        return "Entrada"
    if low in {"saida", "saidas", "retirada"}:
        return "Sa\u00edda"
    if low in {"sobra devolvida", "sobra", "devolucao", "devolucao sobra", "devolvido"}:
        return "Sobra"
    if low in {"ajuste", "ajustes"}:
        return "Ajuste"
    return text


def _estoque_delta(item):
    tipo = _normalizar_tipo_estoque(item.get("tipo"))
    quantidade = int(item.get("quantidade") or 0)
    if tipo == "Sa\u00edda":
        return -abs(quantidade)
    if tipo == "Ajuste":
        return quantidade
    return abs(quantidade)


def _especie_doente(item):
    especie = _normalizar_especie_doente(item.get("especie"))
    if especie:
        return especie
    nome = _sem_acentos(item.get("nome") or item.get("animal")).strip().casefold()
    tutor = _sem_acentos(item.get("tutor")).strip().casefold()
    if nome == "belinha" and tutor == "jose altair natel":
        return "Cão"
    return "Gato"


def _normalizar_especie_doente(value):
    text = _text(value)
    if not text:
        return ""
    low = _sem_acentos(text).strip().casefold()
    if low in {"gato", "gata", "felino", "felina", "felino a"}:
        return "Gato"
    if low in {"cao", "caes", "cachorro", "cachorra", "canino", "canina"}:
        return "Cão"
    if low in {"outro", "outros", "outra", "outras"}:
        return "Outros"
    return text


def _anexo_doente_dict(row):
    item = db_core.serialize_row(row)
    item["url_download"] = f"/esporotricose/doentes/anexos/{item['id_anexo']}/download"
    item["url_visualizar"] = f"/esporotricose/doentes/anexos/{item['id_anexo']}/download?inline=1"
    item["url_miniatura"] = f"/esporotricose/doentes/anexos/{item['id_anexo']}/miniatura"
    item["eh_previa"] = (item.get("mime_type") or "").startswith("image/") or item.get("mime_type") == "application/pdf"
    return item


def whatsapp_documentos_url(item):
    telefone = _telefone(item.get("telefone"))
    if not telefone:
        return ""
    nome = item.get("nome") or "felino(a)"
    msg = (
        "Olá! Tudo bem? Aqui é da Vigilância Ambiental da Prefeitura Municipal de Almirante Tamandaré-PR. "
        f"Recebemos uma notificação do(a) felino(a) {nome}. Por gentileza, para dar andamento do pedido da medicação ao SUS, "
        "precisamos que nos envie a cópia da receita, do comprovante de endereço atualizado e documento com CPF. "
        "Obrigado, ficamos à disposição para qualquer dúvida."
    )
    return _wa_url(telefone, msg)


def whatsapp_retirada_url(item):
    telefone = _telefone(item.get("telefone"))
    if not telefone:
        return ""
    nome = item.get("nome") or "felino(a)"
    msg = (
        f"Olá! Tudo bem? Estamos retornando para informar que chegou a medicação do(a) felino(a) {nome}! "
        "Local para retirada: Rua Bertholina Kendrick de Oliveira, 681 – Centro – Almirante Tamandaré – PR – CEP 83501-150 - em cima Detran"
    )
    return _wa_url(telefone, msg)


def _wa_url(telefone, msg):
    from urllib.parse import quote
    return f"https://wa.me/{telefone}?text={quote(msg)}"


def _normalizar_status_doente(value):
    text = _text(value)
    if not text:
        return "Em tratamento"
    low = _sem_acentos(text).lower()
    low = re.sub(r"[^a-z0-9]+", " ", low).strip()
    if "nao e esporotricose" in low or "nao esporotricose" in low or "nao eh esporotricose" in low:
        return "Não é esporotricose"
    if "faleceu" in low or "obito" in low or "morreu" in low or "eutanasia" in low:
        return "Faleceu"
    if "document" in low or "nao mandou" in low or "nao enviou" in low or low == "aguardando":
        return "Aguardando documentos"
    if "aguardando medic" in low or "pedido zoomed" in low or "sus" in low:
        return "Aguardando medicação"
    if "medicacao disponivel" in low or "retirada" in low or "chegou" in low or "buscar medicacao" in low:
        return "Medicação disponível"
    if "acabou" in low or "final" in low or "conclu" in low or "alta" in low or low in {'curado', 'cura', 'tratamento encerrado'}:
        return "Acabou tratamento"
    if "tratamento" in low or low in {"ativo", "em andamento"}:
        return "Em tratamento"
    for status in DOENTES_STATUS_PADRAO:
        if _sem_acentos(status).lower() == low:
            return status
    return "Outro"


def _normalizar_sim_nao(value):
    text = _text(value)
    if not text:
        return ""
    low = _sem_acentos(text).lower()
    if low in {"sim", "s", "1", "true", "positivo"}:
        return "Sim"
    if low in {"nao", "n", "0", "false", "negativo"}:
        return "Não"
    return "Sim" if low.startswith("s") else "Não" if low.startswith("n") else ""


def _normalizar_bloqueio_doente(value):
    text = _text(value)
    if not text:
        return ""
    low = _sem_acentos(text).lower()
    low = re.sub(r"[^a-z0-9]+", " ", low).strip()
    if low in {"sim", "s", "1", "realizado", "feito", "concluido"}:
        return "Realizado"
    if low in {"nao", "n", "0", "nao realizado", "pendente", "aguardando"}:
        return "Não realizado"
    if low in {"nao necessario", "desnecessario", "dispensado"}:
        return "Não necessário"
    for opcao in BLOQUEIO_DOENTE_OPCOES:
        if _sem_acentos(opcao).lower() == low:
            return opcao
    return text


def _doente_payload(dados):
    nome = _text(dados.get("nome"))
    tutor = _text(dados.get("tutor"))
    if not nome:
        raise ValidationError("Informe o nome do animal.")
    if not tutor:
        raise ValidationError("Informe o tutor.")
    status = _normalizar_status_doente(dados.get("status"))
    return {
        "tutor": tutor,
        "nome": nome,
        "especie": _normalizar_especie_doente(dados.get("especie")) or "Gato",
        "sexo": _text(dados.get("sexo")),
        "telefone": _telefone(dados.get("telefone")),
        "cpf": _cpf(dados.get("cpf")),
        "localidade": normalizadores.normalizar_localidade(dados.get("localidade")),
        "quarteirao": _text(dados.get("quarteirao")),
        "endereco": _text(dados.get("endereco")),
        "latitude": _real(dados.get("latitude")),
        "longitude": _real(dados.get("longitude")),
        "sinan": _text(dados.get("sinan")),
        "status": status,
        "bloqueio": _normalizar_bloqueio_doente(dados.get("bloqueio")),
        "data_bloqueio": _date(dados.get("data_bloqueio")),
        "observacoes_entomologica": _text(dados.get("observacoes_entomologica")),
        "pedido_zoomed": _normalizar_sim_nao(dados.get("pedido_zoomed")),
        "data_notificacao": _date(dados.get("data_notificacao")),
    }


def _receita_payload(dados, *, origem_anterior=None):
    capsulas_por_dia = _capsulas_por_dia(dados.get("capsulas_por_dia"), dados.get("posologia"))
    capsulas_total = _int(dados.get("capsulas_total"))
    data_receita = _date(dados.get("data_receita"))
    origem = _text(dados.get("receita_pendente_origem"))
    if origem and origem not in RECEITA_PENDENCIAS:
        raise ValidationError("Informe se a receita é aguardada do tutor ou do veterinário.")
    receita_pendente = 1 if origem else _receita_pendente_payload(dados.get("receita_pendente"), capsulas_total, data_receita)
    if not origem and receita_pendente and "receita_pendente_origem" in dados:
        raise ValidationError("Informe a quantidade prescrita ou escolha quem deve entregar a receita.")
    origem_pendente = (origem or origem_anterior or "veterinario") if receita_pendente else None
    return {
        "inicio_sintomas": _date(dados.get("inicio_sintomas")),
        "data_receita": data_receita,
        "visita_va_veterinario": _date(dados.get("visita_va_veterinario")),
        "capsulas_total": capsulas_total,
        "posologia": _text(dados.get("posologia")) or _posologia_padrao(capsulas_por_dia),
        "capsulas_por_dia": capsulas_por_dia,
        "receita_pendente": receita_pendente,
        "receita_pendente_origem": origem_pendente,
        "status": _normalizar_status_doente(dados.get("status")) if _text(dados.get("status")) else "",
        "observacoes": _text(dados.get("observacoes")),
    }


def _doente_chave(payload):
    partes = [
        payload.get("tutor") or "",
        payload.get("nome") or "",
        payload.get("telefone") or "",
        payload.get("endereco") or "",
    ]
    text = "|".join(_norm_col(p) for p in partes)
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def _salvar_status_doente(conn, nome):
    nome = _normalizar_status_doente(nome)
    if not nome:
        return
    if nome not in DOENTES_STATUS_PADRAO:
        nome = "Outro"
    conn.execute(
        f"""INSERT INTO {DOENTES_STATUS_TABLE}(nome, ativo, criado_em)
            VALUES (?,1,?)
            ON CONFLICT(nome) DO UPDATE SET ativo=1""",
        (nome, datetime.now().isoformat(timespec="seconds")),
    )


def _status_planilha(value):
    return _normalizar_status_doente(value)
    text = _text(value)
    if not text:
        return "Em tratamento"
    low = _sem_acentos(text).lower()
    if "faleceu" in low or "obito" in low:
        return "Faleceu"
    if "acabou" in low or "final" in low:
        return "Acabou tratamento"
    if "retirada" in low or "chegou" in low:
        return "Medicação disponível"
    return text.title() if text.isupper() or text.islower() else text


def _dias_desde(value):
    data = _date(value)
    if not data:
        return None
    try:
        return (datetime.now().date() - datetime.fromisoformat(data).date()).days
    except ValueError:
        return None


def _telefone(value):
    text = _text(value)
    if not text:
        return None
    digits = re.sub(r"\D+", "", text)
    if not digits:
        return None
    if len(digits) in (10, 11):
        digits = "55" + digits
    if len(digits) == 12 and digits.startswith("5541") and digits[4] != "9":
        pass
    return digits


def _cpf(value):
    text = _text(value)
    if not text:
        return None
    digits = re.sub(r"\D+", "", text)
    return digits or None


def _real(value):
    text = _text(value)
    if not text:
        return None
    try:
        return float(text.replace(",", "."))
    except ValueError:
        return None


def _sem_acentos(value):
    text = unicodedata.normalize("NFKD", str(value or ""))
    return "".join(ch for ch in text if not unicodedata.combining(ch))


def _rows(conn, sql, params):
    return [{k: (v or 0) if k not in {"nome", "mes", "grupo"} else v for k, v in dict(r).items()} for r in conn.execute(sql, params)]


def _where(filtros):
    clauses = ["1=1"]
    params = []
    if filtros.get("d_ini"):
        clauses.append("v.data >= ?")
        params.append(filtros["d_ini"])
    if filtros.get("d_fim"):
        clauses.append("v.data <= ?")
        params.append(filtros["d_fim"])
    localidade = filtros.get("localidade")
    if localidade:
        if isinstance(localidade, (list, tuple)):
            valores = [v for v in localidade if v]
            if valores:
                clauses.append(f"v.localidade IN ({','.join('?' * len(valores))})")
                params.extend(valores)
        else:
            clauses.append("v.localidade = ?")
            params.append(localidade)
    if filtros.get("visita"):
        clauses.append("v.visita = ?")
        params.append(filtros["visita"])
    agente = filtros.get("agente")
    if agente:
        if isinstance(agente, (list, tuple)):
            valores = [v for v in agente if v]
            if valores:
                clauses.append(
                    f"""EXISTS (
                        SELECT 1 FROM esporotricose_visita_agentes va
                        JOIN agentes ag ON ag.id_agente = va.id_agente
                        WHERE va.id_visita = v.id_visita AND ag.nome IN ({','.join('?' * len(valores))})
                    )"""
                )
                params.extend(valores)
        else:
            clauses.append(
                """EXISTS (
                    SELECT 1 FROM esporotricose_visita_agentes va
                    JOIN agentes ag ON ag.id_agente = va.id_agente
                    WHERE va.id_visita = v.id_visita AND ag.nome = ?
                )"""
            )
            params.append(agente)
    return "WHERE " + " AND ".join(clauses), params


def _where_visitas(filtros):
    where, params = _where(filtros)
    clauses = [where[6:]]
    busca = _text(filtros.get("busca"))
    if busca:
        like = f"%{busca.lower()}%"
        clauses.append(
            """(
                LOWER(COALESCE(v.localidade,'')) LIKE ?
                OR LOWER(COALESCE(v.logradouro,'')) LIKE ?
                OR LOWER(COALESCE(v.numero,'')) LIKE ?
                OR LOWER(COALESCE(v.morador,'')) LIKE ?
                OR LOWER(COALESCE(v.telefone,'')) LIKE ?
                OR LOWER(COALESCE(CAST(v.data AS TEXT),'')) LIKE ?
                OR LOWER(COALESCE(CAST(v.quarteirao AS TEXT),'')) LIKE ?
                OR LOWER(COALESCE(v.visita,'')) LIKE ?
            )"""
        )
        params.extend([like] * 8)
    acs = _valores_filtro(filtros.get("acs"))
    if acs:
        clauses.append(
            f"""EXISTS (
                SELECT 1 FROM {VISITA_ACS_TABLE} va
                 WHERE va.id_visita=v.id_visita
                   AND va.acs_codigo IN ({','.join('?' for _ in acs)})
            )"""
        )
        params.extend(acs)
    return "WHERE " + " AND ".join(clauses), params


def _where_animais(filtros):
    where, params = _where(filtros)
    clauses = [where[6:]]
    busca = _text(filtros.get("busca"))
    if busca:
        like = f"%{busca.lower()}%"
        clauses.append(
            """(
                LOWER(COALESCE(v.localidade,'')) LIKE ?
                OR LOWER(COALESCE(v.logradouro,'')) LIKE ?
                OR LOWER(COALESCE(v.numero,'')) LIKE ?
                OR LOWER(COALESCE(v.morador,'')) LIKE ?
                OR LOWER(COALESCE(v.telefone,'')) LIKE ?
                OR LOWER(COALESCE(CAST(v.data AS TEXT),'')) LIKE ?
                OR LOWER(COALESCE(a.nome,'')) LIKE ?
                OR LOWER(COALESCE(a.raca,'')) LIKE ?
                OR LOWER(COALESCE(a.especie,'')) LIKE ?
            )"""
        )
        params.extend([like] * 9)
    _add_valores_filtro(clauses, params, "a.especie", filtros.get("especie"))
    _add_valores_filtro(clauses, params, "a.feridas", filtros.get("feridas"))
    _add_valores_filtro(clauses, params, "a.vacinado", filtros.get("vacinado"))
    _add_valores_filtro(clauses, params, "a.castrado", filtros.get("castrado"))
    _add_valores_filtro(clauses, params, "a.ambiente", filtros.get("ambiente"))
    _add_valores_filtro(clauses, params, f"({MOTIVO_ATENCAO_SQL})", filtros.get("motivo_atencao"))
    evolucoes = _valores_filtro(filtros.get("evolucao"))
    if any(_choice(valor) == "Óbito/Eutanásia" for valor in evolucoes):
        evolucoes.extend(chave for chave, rotulo in CHOICE_LABELS.items() if rotulo == "Óbito/Eutanásia")
        evolucoes.append("Óbito/Eutanásia")
    _add_valores_filtro(
        clauses, params, "REPLACE(COALESCE(a.evolucao_caso, ''), 'Ó', 'ó')", evolucoes, nocase=True
    )
    if filtros.get("prioritarios"):
        clauses.append(f"({MOTIVO_ATENCAO_SQL}) <> ''")
    return "WHERE " + " AND ".join(clauses), params


def _valores_filtro(valor):
    if valor is None:
        return []
    if isinstance(valor, (list, tuple, set)):
        brutos = valor
    else:
        brutos = str(valor).split(",")
    return [v for v in (_text(item) for item in brutos) if v]


def _add_valores_filtro(clauses, params, coluna, valor, nocase=False):
    valores = _valores_filtro(valor)
    if not valores:
        return
    marcadores = ",".join("?" for _ in valores)
    if nocase:
        clauses.append(f"LOWER({coluna}) IN ({marcadores})")
        params.extend(v.lower() for v in valores)
    else:
        clauses.append(f"{coluna} IN ({marcadores})")
        params.extend(valores)


def _insert_ignore_sql(conn_or_cursor, statement):
    statement = statement.strip()
    if getattr(conn_or_cursor, "backend", "sqlite") == "postgresql":
        return statement + " ON CONFLICT DO NOTHING"
    return statement.replace("INSERT INTO", "INSERT OR IGNORE INTO", 1)


def _logradouro_chave_imovel(value):
    """Chave de comparação restrita ao vínculo de imóveis, sem alterar a visita."""
    texto = _sem_acentos(_text(value) or "").casefold()
    texto = re.sub(r"\b(r|r\.)\s+", "rua ", texto)
    texto = re.sub(r"\b(av|av\.)\s+", "avenida ", texto)
    return re.sub(r"[^a-z0-9]+", "", texto)


def _numero_chave_imovel(value):
    return re.sub(r"[^a-z0-9]+", "", _sem_acentos(_text(value) or "").casefold())


def _quarteirao_chave_imovel(value):
    texto = _text(value)
    if not texto:
        return ""
    if re.fullmatch(r"\d+\.0+", texto):
        return str(int(float(texto)))
    return texto.casefold()


def _dados_chave_imovel(conn, visita):
    """Retorna a chave somente se o endereço da visita for suficientemente completo."""
    id_localidade = visita.get("id_localidade")
    localidade = normalizadores.normalizar_localidade(visita.get("localidade"))
    if not id_localidade and localidade:
        row = conn.execute("SELECT id_localidade FROM localidades WHERE nome=?", (localidade,)).fetchone()
        id_localidade = row["id_localidade"] if row else None
    quarteirao = _quarteirao_chave_imovel(visita.get("quarteirao"))
    logradouro = _logradouro_chave_imovel(visita.get("logradouro"))
    numero = _numero_chave_imovel(visita.get("numero"))
    if not (id_localidade and quarteirao and logradouro and numero):
        return None
    return {
        "id_localidade": int(id_localidade),
        "localidade": localidade or str(visita.get("localidade") or "").strip(),
        "quarteirao": quarteirao,
        "logradouro_chave": logradouro,
        "numero_chave": numero,
        "chave": f"{int(id_localidade)}|{quarteirao}|{logradouro}|{numero}",
    }


def _vincular_visita_exatamente(conn, id_visita, origem="automatico"):
    """Cria ou reutiliza o imóvel correspondente e mantém a visita original intacta."""
    ja_vinculada = conn.execute(
        f"SELECT id_imovel FROM {VISITA_IMOVEIS_TABLE} WHERE id_visita=?", (id_visita,)
    ).fetchone()
    if ja_vinculada:
        return {"vinculada": False, "motivo": "ja_vinculada", "id_imovel": ja_vinculada["id_imovel"]}
    visita = conn.execute(f"SELECT * FROM {VISITAS_TABLE} WHERE id_visita=?", (id_visita,)).fetchone()
    if not visita:
        raise ValidationError("Visita de esporotricose não encontrada.")
    dados = _dados_chave_imovel(conn, db_core.serialize_row(visita))
    if not dados:
        return {"vinculada": False, "motivo": "endereco_incompleto"}
    agora = datetime.now().isoformat(timespec="seconds")
    imovel = conn.execute(
        f"SELECT id_imovel FROM {IMOVEIS_TABLE} WHERE chave=?", (dados["chave"],)
    ).fetchone()
    if imovel:
        id_imovel = imovel["id_imovel"]
        conn.execute(f"UPDATE {IMOVEIS_TABLE} SET atualizado_em=? WHERE id_imovel=?", (agora, id_imovel))
    else:
        id_imovel = db_core.insert_and_get_id(
            conn,
            f"""INSERT INTO {IMOVEIS_TABLE}
                    (id_localidade, localidade, quarteirao, logradouro_chave, numero_chave, chave, criado_em, atualizado_em)
                 VALUES (?,?,?,?,?,?,?,?)""",
            (
                dados["id_localidade"], dados["localidade"], dados["quarteirao"],
                dados["logradouro_chave"], dados["numero_chave"], dados["chave"], agora, agora,
            ),
            "id_imovel",
        )
    conn.execute(
        f"""INSERT INTO {VISITA_IMOVEIS_TABLE}
                (id_visita, id_imovel, origem, confianca, vinculado_em)
             VALUES (?,?,?,?,?)""",
        (id_visita, id_imovel, origem, 100 if origem == "automatico" else 0, agora),
    )
    return {"vinculada": True, "id_imovel": id_imovel}


def previsualizar_vinculos_imoveis(target):
    conn = db_core.connect(target)
    ensure_schema(conn)
    try:
        visitas = [db_core.serialize_row(row) for row in conn.execute(
            f"""SELECT v.* FROM {VISITAS_TABLE} v
                  LEFT JOIN {VISITA_IMOVEIS_TABLE} vi ON vi.id_visita=v.id_visita
                 WHERE vi.id_visita IS NULL
                 ORDER BY v.data, v.hora_inicio, v.id_visita"""
        )]
        aptas, sem_endereco, grupos = [], [], {}
        for visita in visitas:
            dados = _dados_chave_imovel(conn, visita)
            if not dados:
                sem_endereco.append(visita)
                continue
            aptas.append(visita)
            grupos.setdefault(dados["chave"], []).append(visita)
        repetidas = [grupo for grupo in grupos.values() if len(grupo) > 1]
        amostra = []
        for grupo in repetidas[:20]:
            primeira = grupo[0]
            amostra.append({
                "localidade": primeira.get("localidade"), "quarteirao": primeira.get("quarteirao"),
                "logradouro": primeira.get("logradouro"), "numero": primeira.get("numero"),
                "visitas": [{"id_visita": item["id_visita"], "data": item.get("data"), "morador": item.get("morador")} for item in grupo],
            })
        return {
            "pendentes": len(visitas), "aptas": len(aptas), "sem_endereco": len(sem_endereco),
            "grupos_com_historico": len(repetidas), "amostra": amostra,
        }
    finally:
        conn.close()


def controle_entregas_medicacao(target, filtros=None):
    """Consulta as entregas reais por animal e fonte, sem duplicar o estoque."""
    filtros = filtros or {}
    fonte = _text(filtros.get("fonte"))
    if fonte and fonte not in ("SESA", "Município"):
        raise ValidationError("Fonte da medicação inválida.")
    inicio = _text(filtros.get("inicio"))
    fim = _text(filtros.get("fim"))
    for valor in (inicio, fim):
        if valor:
            try:
                if datetime.strptime(valor, "%Y-%m-%d").strftime("%Y-%m-%d") != valor:
                    raise ValueError("Data não canônica")
            except ValueError as exc:
                raise ValidationError("Informe datas no formato AAAA-MM-DD.") from exc
    if inicio and fim and inicio > fim:
        raise ValidationError("A data inicial não pode ser posterior à final.")
    try:
        pagina = max(1, int(filtros.get("pagina") or 1))
    except (TypeError, ValueError):
        pagina = 1
    por_pagina = 50
    where = []
    params = []
    fonte_sql = "CASE WHEN e.fonte_medicacao='Município' THEN 'Município' ELSE 'SESA' END"
    baixa_sql = "COALESCE(e.baixa_zoomed, 'Não')"
    ordem = _text(filtros.get("ordem")) or "data"
    direcao = (_text(filtros.get("direcao")) or "desc").lower()
    textos = {
        "animal": "d.nome", "tutor": "d.tutor", "localidade": "d.localidade",
        "fonte": fonte_sql, "baixa_zoomed": baixa_sql, "observacoes": "e.observacoes",
    }
    numeros_datas = {"data": "e.data_entrega", "capsulas": "e.quantidade", "receita": "r.data_receita"}
    if (ordem not in textos and ordem not in numeros_datas) or direcao not in ("asc", "desc"):
        raise ValidationError("Ordenação das entregas inválida.")
    if inicio:
        where.append("e.data_entrega >= ?")
        params.append(inicio)
    if fim:
        where.append("e.data_entrega <= ?")
        params.append(fim)
    if fonte:
        where.append(f"{fonte_sql} = ?")
        params.append(fonte)
    localidade = _text(filtros.get("localidade"))
    if localidade:
        where.append("d.localidade = ?")
        params.append(localidade)
    baixa = _text(filtros.get("baixa_zoomed"))
    if baixa:
        if baixa not in ("Sim", "Não", BAIXA_ZOOMED_DISPENSADA):
            raise ValidationError("Filtro de baixa Zoomed inválido.")
        where.append(f"{baixa_sql} = ?")
        params.append(baixa)
    busca = _text(filtros.get("busca"))
    if busca:
        termo = f"%{busca.casefold()}%"
        where.append("(LOWER(COALESCE(d.nome,'')) LIKE ? OR LOWER(COALESCE(d.tutor,'')) LIKE ? OR LOWER(COALESCE(d.endereco,'')) LIKE ? OR LOWER(COALESCE(d.sinan,'')) LIKE ?)")
        params.extend([termo] * 4)
    base = f"""FROM {DOENTES_ENTREGAS_TABLE} e
               JOIN {DOENTES_RECEITAS_TABLE} r ON r.id_receita=e.id_receita
               JOIN {DOENTES_TABLE} d ON d.id_animal_doente=r.id_animal_doente"""
    conn = db_core.connect(target)
    try:
        ensure_schema(conn)
        postgres = getattr(conn, "backend", "sqlite") == "postgresql"
        acentos = "áàâãäéèêëíìîïóòôõöúùûüçÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇ"
        sem_acentos = "aaaaaeeeeiiiiooooouuuuc" * 2
        normalizar = str.maketrans(acentos, sem_acentos)
        if not postgres:
            conn.create_function("esporo_texto_ordem", 1, lambda valor: valor.translate(normalizar).casefold())

        def texto_sql(coluna):
            texto = f"COALESCE(CAST({coluna} AS TEXT), '')"
            if postgres:
                return f"LOWER(TRANSLATE({texto}, '{acentos}', '{sem_acentos}'))"
            return f"esporo_texto_ordem({texto})"

        filtros_texto = {
            "animal": ("d.nome", "d.especie", "d.status"),
            "tutor": ("d.tutor",),
            "endereco": ("d.endereco", "d.quarteirao"),
            "receita": ("r.id_receita", "r.data_receita"),
            "observacoes": ("e.observacoes",),
        }
        for campo, colunas in filtros_texto.items():
            valor = _text(filtros.get(campo))
            if valor:
                termo = valor.translate(normalizar).casefold().replace("!", "!!").replace("%", "!%").replace("_", "!_")
                where.append("(" + " OR ".join(f"{texto_sql(c)} LIKE ? ESCAPE '!'" for c in colunas) + ")")
                params.extend([f"%{termo}%"] * len(colunas))
        capsulas = _text(filtros.get("capsulas"))
        if capsulas:
            if not re.fullmatch(r"[0-9]{1,10}", capsulas) or int(capsulas) > 2147483647:
                raise ValidationError("Informe uma quantidade inteira de cápsulas.")
            where.append("e.quantidade = ?")
            params.append(int(capsulas))
        if where:
            base += " WHERE " + " AND ".join(where)
        coluna = f"NULLIF({texto_sql(textos[ordem])}, '')" if ordem in textos else numeros_datas[ordem]
        criterio = f"{coluna} {direcao.upper()} NULLS LAST"
        if ordem == "localidade":
            criterio += f", NULLIF({texto_sql('d.endereco')}, '') {direcao.upper()} NULLS LAST"
        if ordem == "receita":
            criterio += f", r.id_receita {direcao.upper()}"
        agrupados = [db_core.serialize_row(row) for row in conn.execute(
            f"""SELECT {fonte_sql} AS fonte_medicacao,
                       COUNT(*) AS entregas,
                       COUNT(DISTINCT d.id_animal_doente) AS animais,
                       COALESCE(SUM(e.quantidade),0) AS capsulas,
                       SUM(CASE WHEN e.data_entrega IS NULL THEN 1 ELSE 0 END) AS sem_data
                  {base}
                 GROUP BY {fonte_sql}""", params,
        ).fetchall()]
        por_fonte = {
            fonte_nome: next((item for item in agrupados if item["fonte_medicacao"] == fonte_nome),
                             {"fonte_medicacao": fonte_nome, "entregas": 0, "animais": 0, "capsulas": 0, "sem_data": 0})
            for fonte_nome in ("SESA", "Município")
        }
        total = sum(item["entregas"] for item in agrupados)
        pagina = min(pagina, max(1, (total + por_pagina - 1) // por_pagina))
        registros = [db_core.serialize_row(row) for row in conn.execute(
            f"""SELECT e.id_entrega, e.id_receita, e.data_entrega,
                       e.quantidade, {fonte_sql} AS fonte_medicacao,
                       e.baixa_zoomed, e.observacoes AS observacoes_entrega,
                       r.data_receita, d.id_animal_doente, d.nome AS animal,
                       d.especie, d.tutor, d.localidade, d.quarteirao,
                       d.endereco, d.status, d.sinan
                  {base}
                 ORDER BY {criterio}, e.id_entrega DESC
                 LIMIT ? OFFSET ?""", params + [por_pagina, (pagina - 1) * por_pagina],
        ).fetchall()]
        return {"registros": registros, "total": total, "pagina": pagina,
                "por_pagina": por_pagina, "por_fonte": por_fonte}
    finally:
        conn.close()


def vincular_visitas_exatas(target):
    conn = db_core.connect(target)
    ensure_schema(conn)
    try:
        ids = [row["id_visita"] for row in conn.execute(
            f"""SELECT v.id_visita FROM {VISITAS_TABLE} v
                  LEFT JOIN {VISITA_IMOVEIS_TABLE} vi ON vi.id_visita=v.id_visita
                 WHERE vi.id_visita IS NULL ORDER BY v.data, v.id_visita"""
        )]
        vinculadas = incompletas = 0
        with conn:
            for id_visita in ids:
                resultado = _vincular_visita_exatamente(conn, id_visita)
                if resultado.get("vinculada"):
                    vinculadas += 1
                elif resultado.get("motivo") == "endereco_incompleto":
                    incompletas += 1
        return {"pendentes": len(ids), "vinculadas": vinculadas, "sem_endereco": incompletas}
    finally:
        conn.close()


def vincular_visitas_manual(target, ids_visitas):
    """Vincula visitas escolhidas pelo administrador a um único imóvel.

    A primeira visita precisa ter endereço completo; as demais podem conter
    grafias incompletas. Nenhuma visita já vinculada a outro imóvel é movida
    silenciosamente.
    """
    ids = []
    for valor in ids_visitas or []:
        texto = str(valor or "").strip()
        if texto and texto not in ids:
            ids.append(texto)
    if len(ids) < 2:
        raise ValidationError("Selecione ao menos duas visitas para formar um histórico de imóvel.")
    conn = db_core.connect(target)
    ensure_schema(conn)
    try:
        marcadores = ",".join("?" for _ in ids)
        visitas = [db_core.serialize_row(row) for row in conn.execute(
            f"SELECT * FROM {VISITAS_TABLE} WHERE id_visita IN ({marcadores})", ids
        )]
        if len(visitas) != len(ids):
            raise ValidationError("Uma das visitas selecionadas não existe mais.")
        existentes = [row for row in conn.execute(
            f"SELECT id_visita, id_imovel FROM {VISITA_IMOVEIS_TABLE} WHERE id_visita IN ({marcadores})", ids
        )]
        if existentes:
            raise ValidationError("Uma das visitas já está vinculada a um imóvel. Desfaça ou revise esse vínculo antes.")
        dados = next((item for item in (_dados_chave_imovel(conn, visita) for visita in visitas) if item), None)
        if not dados:
            raise ValidationError("Selecione ao menos uma visita com localidade, quarteirão, rua e número informados.")
        agora = datetime.now().isoformat(timespec="seconds")
        with conn:
            imovel = conn.execute(f"SELECT id_imovel FROM {IMOVEIS_TABLE} WHERE chave=?", (dados["chave"],)).fetchone()
            if imovel:
                id_imovel = imovel["id_imovel"]
            else:
                id_imovel = db_core.insert_and_get_id(
                    conn,
                    f"""INSERT INTO {IMOVEIS_TABLE}
                            (id_localidade, localidade, quarteirao, logradouro_chave, numero_chave, chave, criado_em, atualizado_em)
                         VALUES (?,?,?,?,?,?,?,?)""",
                    (dados["id_localidade"], dados["localidade"], dados["quarteirao"],
                     dados["logradouro_chave"], dados["numero_chave"], dados["chave"], agora, agora),
                    "id_imovel",
                )
            conn.executemany(
                f"""INSERT INTO {VISITA_IMOVEIS_TABLE}
                        (id_visita, id_imovel, origem, confianca, vinculado_em)
                     VALUES (?,?,?,?,?)""",
                [(id_visita, id_imovel, "manual", 0, agora) for id_visita in ids],
            )
            conn.execute(f"UPDATE {IMOVEIS_TABLE} SET atualizado_em=? WHERE id_imovel=?", (agora, id_imovel))
        return {"id_imovel": id_imovel, "vinculadas": len(ids)}
    finally:
        conn.close()


def _where_imoveis(filtros):
    """Filtros de visitas usados para selecionar imóveis acompanhados."""
    filtros = filtros or {}
    where, params = _where(filtros)
    clauses = [where[6:]]
    busca = _text(filtros.get("busca"))
    if busca:
        like = f"%{busca.lower()}%"
        clauses.append(
            """(
                LOWER(COALESCE(v.localidade,'')) LIKE ?
                OR LOWER(COALESCE(v.logradouro,'')) LIKE ?
                OR LOWER(COALESCE(v.numero,'')) LIKE ?
                OR LOWER(COALESCE(v.morador,'')) LIKE ?
                OR LOWER(COALESCE(CAST(v.quarteirao AS TEXT),'')) LIKE ?
                OR LOWER(COALESCE(v.visita,'')) LIKE ?
                OR LOWER(COALESCE(v.tipo_imovel,'')) LIKE ?
            )"""
        )
        params.extend([like] * 7)
    quarteirao = _text(filtros.get("quarteirao"))
    if quarteirao:
        clauses.append("CAST(v.quarteirao AS TEXT) = ?")
        params.append(quarteirao)
    tipo_imovel = _text(filtros.get("tipo_imovel"))
    if tipo_imovel:
        clauses.append("LOWER(COALESCE(v.tipo_imovel,'')) LIKE ?")
        params.append(f"%{tipo_imovel.lower()}%")
    return "WHERE " + " AND ".join(clauses), params


def _paginacao_imoveis(filtros):
    filtros = filtros or {}
    try:
        pagina = max(1, int(filtros.get("pagina") or 1))
    except (TypeError, ValueError):
        pagina = 1
    try:
        por_pagina = int(filtros.get("por_pagina") or 50)
    except (TypeError, ValueError):
        por_pagina = 50
    return pagina, max(1, min(por_pagina, 100))


def listar_imoveis(target, filtros=None):
    conn = db_core.connect(target)
    ensure_schema(conn)
    try:
        filtros = filtros or {}
        where_visitas, params = _where_imoveis(filtros)
        where_imoveis = f"""WHERE EXISTS (
                SELECT 1
                  FROM {VISITA_IMOVEIS_TABLE} vi_filtro
                  JOIN {VISITAS_TABLE} v ON v.id_visita=vi_filtro.id_visita
                  {where_visitas} AND vi_filtro.id_imovel=i.id_imovel
            )"""
        total = conn.execute(
            f"SELECT COUNT(*) FROM {IMOVEIS_TABLE} i {where_imoveis}", params,
        ).fetchone()[0] or 0
        pagina, por_pagina = _paginacao_imoveis(filtros)
        paginas = max(1, (total + por_pagina - 1) // por_pagina)
        pagina = min(pagina, paginas)
        offset = (pagina - 1) * por_pagina
        rows = [db_core.serialize_row(row) for row in conn.execute(
            f"""SELECT i.id_imovel, i.localidade, i.quarteirao, i.logradouro_chave, i.numero_chave,
                       MIN(v.logradouro) AS logradouro, MIN(v.numero) AS numero,
                       COUNT(DISTINCT vi.id_visita) AS visitas,
                       COUNT(a.id_animal) AS animais,
                       MIN(v.data) AS primeira_visita, MAX(v.data) AS ultima_visita,
                       (SELECT v_ultima.visita
                          FROM {VISITA_IMOVEIS_TABLE} vi_ultima
                          JOIN {VISITAS_TABLE} v_ultima ON v_ultima.id_visita=vi_ultima.id_visita
                         WHERE vi_ultima.id_imovel=i.id_imovel
                         ORDER BY v_ultima.data DESC, v_ultima.hora_inicio DESC
                         LIMIT 1) AS ultima_situacao
                  FROM {IMOVEIS_TABLE} i
                  JOIN {VISITA_IMOVEIS_TABLE} vi ON vi.id_imovel=i.id_imovel
                  JOIN {VISITAS_TABLE} v ON v.id_visita=vi.id_visita
             LEFT JOIN {ANIMAIS_TABLE} a ON a.id_visita=v.id_visita
                  {where_imoveis}
                 GROUP BY i.id_imovel, i.localidade, i.quarteirao, i.logradouro_chave, i.numero_chave
                 ORDER BY ultima_visita DESC, i.localidade, i.quarteirao
                 LIMIT ? OFFSET ?""",
            [*params, por_pagina, offset],
        )]
        return {
            "total": total,
            "pagina": pagina,
            "por_pagina": por_pagina,
            "paginas": paginas,
            "registros": rows,
        }
    finally:
        conn.close()


def detalhe_imovel(target, id_imovel):
    conn = db_core.connect(target)
    ensure_schema(conn)
    try:
        imovel = conn.execute(f"SELECT * FROM {IMOVEIS_TABLE} WHERE id_imovel=?", (id_imovel,)).fetchone()
        if not imovel:
            return None
        if getattr(conn, "backend", "sqlite") == "postgresql":
            agentes_sql = "string_agg(agentes_unicos.nome, ', ' ORDER BY agentes_unicos.nome)"
        else:
            agentes_sql = "GROUP_CONCAT(agentes_unicos.nome, ', ')"
        visitas = [db_core.serialize_row(row) for row in conn.execute(
            f"""SELECT v.*, vi.origem AS vinculo_origem,
                       COUNT(a.id_animal) AS total_animais,
                       COALESCE((
                           SELECT {agentes_sql}
                             FROM (
                                   SELECT DISTINCT ag.nome
                                     FROM esporotricose_visita_agentes va
                                     JOIN agentes ag ON ag.id_agente=va.id_agente
                                    WHERE va.id_visita=v.id_visita
                                    ORDER BY ag.nome
                                  ) agentes_unicos
                       ), '') AS agentes
                  FROM {VISITA_IMOVEIS_TABLE} vi
                  JOIN {VISITAS_TABLE} v ON v.id_visita=vi.id_visita
             LEFT JOIN {ANIMAIS_TABLE} a ON a.id_visita=v.id_visita
                 WHERE vi.id_imovel=?
                 GROUP BY v.id_visita, vi.origem
                 ORDER BY v.data DESC, v.hora_inicio DESC""",
            (id_imovel,),
        )]
        _anexar_acs_visitas(conn, visitas)
        animais = [db_core.serialize_row(row) for row in conn.execute(
            f"""SELECT a.id_animal, a.nome, a.especie, a.feridas, a.evolucao_caso, v.data, v.id_visita
                  FROM {ANIMAIS_TABLE} a JOIN {VISITAS_TABLE} v ON v.id_visita=a.id_visita
                  JOIN {VISITA_IMOVEIS_TABLE} vi ON vi.id_visita=v.id_visita
                 WHERE vi.id_imovel=? ORDER BY v.data DESC, a.nome""",
            (id_imovel,),
        )]
        tutores = []
        vistos = set()
        for visita in visitas:
            chave = (_norm_col(visita.get("morador")), _numero_chave_imovel(visita.get("telefone")))
            if chave not in vistos and any(chave):
                vistos.add(chave)
                tutores.append({"morador": visita.get("morador"), "telefone": visita.get("telefone")})
        return {"imovel": db_core.serialize_row(imovel), "visitas": visitas, "animais": animais, "tutores": tutores}
    finally:
        conn.close()


def sugestoes_vinculo_imoveis(target, limite=50):
    """Sugere pares não vinculados; nunca cria vínculo a partir de similaridade."""
    conn = db_core.connect(target)
    ensure_schema(conn)
    try:
        visitas = [db_core.serialize_row(row) for row in conn.execute(
            f"""SELECT v.* FROM {VISITAS_TABLE} v
                  LEFT JOIN {VISITA_IMOVEIS_TABLE} vi ON vi.id_visita=v.id_visita
                 WHERE vi.id_visita IS NULL ORDER BY v.data DESC, v.id_visita"""
        )]
        candidatos = []
        for indice, visita in enumerate(visitas):
            dados = _dados_chave_imovel(conn, visita)
            if not dados:
                continue
            for outra in visitas[indice + 1:]:
                outros = _dados_chave_imovel(conn, outra)
                if not outros or dados["id_localidade"] != outros["id_localidade"] or dados["quarteirao"] != outros["quarteirao"]:
                    continue
                rua = round(SequenceMatcher(None, dados["logradouro_chave"], outros["logradouro_chave"]).ratio() * 55)
                numero = 35 if dados["numero_chave"] == outros["numero_chave"] else 0
                pontuacao = 10 + rua + numero
                if pontuacao < 75 or dados["chave"] == outros["chave"]:
                    continue
                candidatos.append({"pontuacao": pontuacao, "visitas": [visita, outra]})
        candidatos.sort(key=lambda item: (-item["pontuacao"], str(item["visitas"][0].get("data") or "")), reverse=False)
        return {"total": len(candidatos), "registros": candidatos[:max(1, min(int(limite or 50), 100))]}
    finally:
        conn.close()


def _inserir_visita(conn, visita, agora_iso):
    cur = conn.cursor()
    id_localidade = _obter_ou_criar_localidade(cur, visita.get("localidade"))
    cur.execute(
        _insert_ignore_sql(cur, """INSERT INTO esporotricose_visitas (
            id_visita, kobo_uuid, kobo_id, data, hora_inicio, hora_fim, inicio_registro,
            fim_registro, agentes_texto, localidade, id_localidade, quarteirao, tipo_imovel,
            logradouro, numero, morador, visita, telefone, observacoes, deseja_cadastrar_animal,
            acs_presente, acs_nome,
            origem_estrutura, arquivo_origem, submission_time, processado_em
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"""),
        (
            visita["id_visita"], visita["kobo_uuid"], visita.get("kobo_id"), visita["data"],
            visita.get("hora_inicio"), visita.get("hora_fim"), visita.get("inicio_registro"),
            visita.get("fim_registro"), visita.get("agentes_texto"), visita.get("localidade"),
            id_localidade, visita.get("quarteirao"), visita.get("tipo_imovel"), visita.get("logradouro"),
            visita.get("numero"), visita.get("morador"), visita.get("visita"), visita.get("telefone"),
            visita.get("observacoes"), visita.get("deseja_cadastrar_animal"),
            visita.get("acs_presente"), visita.get("acs_nome"), visita.get("origem_estrutura"),
            visita.get("arquivo_origem"), visita.get("submission_time"), agora_iso,
        ),
    )
    return cur.rowcount > 0


def _sincronizar_acs_visita(conn, visita):
    """Reimportações só atualizam ACS quando a pergunta está no formulário."""
    presente = visita.get("acs_presente")
    if presente is None:
        return
    id_visita = visita["id_visita"]
    codigos = set(visita.get("acs_codigos") or []) if presente == 1 else set()
    acs_nome = visita.get("acs_nome") if presente == 1 else None
    atual = conn.execute(
        f"SELECT acs_presente, acs_nome FROM {VISITAS_TABLE} WHERE id_visita=?",
        (id_visita,),
    ).fetchone()
    if not atual:
        return
    if (atual[0], atual[1]) != (presente, acs_nome):
        conn.execute(
            f"UPDATE {VISITAS_TABLE} SET acs_presente=?, acs_nome=? WHERE id_visita=?",
            (presente, acs_nome, id_visita),
        )
    existentes = {
        row[0] for row in conn.execute(
            f"SELECT acs_codigo FROM {VISITA_ACS_TABLE} WHERE id_visita=?", (id_visita,)
        ).fetchall()
    }
    if existentes != codigos:
        conn.execute(f"DELETE FROM {VISITA_ACS_TABLE} WHERE id_visita=?", (id_visita,))
        conn.executemany(
            f"INSERT INTO {VISITA_ACS_TABLE}(id_visita, acs_codigo) VALUES (?,?)",
            [(id_visita, codigo) for codigo in sorted(codigos)],
        )


def _inserir_agentes(conn, id_visita, agentes_texto):
    nomes = _split_agentes(conn, agentes_texto)
    count = 0
    cur = conn.cursor()
    for nome in nomes:
        id_agente = _obter_ou_criar_agente(cur, nome)
        cur.execute(
            _insert_ignore_sql(
                cur,
                "INSERT INTO esporotricose_visita_agentes(id_visita, id_agente) VALUES (?,?)",
            ),
            (id_visita, id_agente),
        )
        count += cur.rowcount
    return count


def _inserir_animal(conn, animal, agora_iso):
    cur = conn.cursor()
    cur.execute(
        _insert_ignore_sql(cur, """INSERT INTO esporotricose_animais (
            id_animal, id_visita, kobo_uuid, especie, outro_animal, nome, raca, sexo,
            ambiente, vacinado, castrado, feridas, regiao_ferida, atendimento_veterinario,
            data_atendimento, evolucao_caso, arquivo_origem, processado_em
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"""),
        (
            animal["id_animal"], animal["id_visita"], animal.get("kobo_uuid"),
            animal.get("especie"), animal.get("outro_animal"), animal.get("nome"),
            animal.get("raca"), animal.get("sexo"), animal.get("ambiente"), animal.get("vacinado"),
            animal.get("castrado"), animal.get("feridas"), animal.get("regiao_ferida"),
            animal.get("atendimento_veterinario"), animal.get("data_atendimento"),
            animal.get("evolucao_caso"), animal.get("arquivo_origem"), agora_iso,
        ),
    )
    return cur.rowcount > 0


def _obter_ou_criar_localidade(cur, nome):
    nome = normalizadores.normalizar_localidade(nome)
    if not nome:
        return None
    cur.execute("SELECT id_localidade FROM localidades WHERE nome=?", (nome,))
    row = cur.fetchone()
    if row:
        return row[0]
    return db_core.insert_and_get_id(
        cur,
        "INSERT INTO localidades(nome, cod_localidade) VALUES (?,NULL)",
        (nome,),
        "id_localidade",
    )


def _obter_ou_criar_agente(cur, nome):
    nome = _normalizar_agente_nome(nome)
    return agentes_db.obter_ou_criar(cur, nome)


def _split_agentes(conn, texto):
    texto = _text(texto)
    if not texto:
        return []
    texto = _normalizar_agentes_texto(texto)
    cur = conn.cursor()
    conhecidos = [r[0] for r in cur.execute("SELECT nome FROM agentes ORDER BY LENGTH(nome) DESC, nome")]
    restantes = texto
    nomes = []
    for nome in conhecidos:
        padrao = re.compile(rf"(^|\s){re.escape(nome)}(?=\s|$)", re.I)
        if padrao.search(restantes):
            nomes.append(nome)
            restantes = padrao.sub(" ", restantes).strip()
    for original, normalizado in AGENTE_COMPOSTO.items():
        if re.search(rf"(^|\s){re.escape(original)}(?=\s|$)", restantes, re.I) and normalizado not in nomes:
            nomes.append(normalizado)
            restantes = re.sub(rf"(^|\s){re.escape(original)}(?=\s|$)", " ", restantes, flags=re.I).strip()
    for parte in re.split(r"[,;/]|\s{2,}", restantes):
        parte = _normalizar_agente_nome(parte.strip())
        if parte and parte not in nomes:
            nomes.append(parte)
    return nomes


def _normalizar_agentes_texto(texto):
    normalizado = texto
    for original, correto in AGENTE_ALIASES.items():
        normalizado = re.sub(rf"(^|\s){re.escape(original)}(?=\s|$)", rf"\1{correto}", normalizado, flags=re.I)
    return normalizado


def _normalizar_agente_nome(nome):
    texto = _text(nome)
    if not texto:
        return None
    chave = _sem_acentos(texto).lower()
    chave = re.sub(r"[^a-z0-9_]+", " ", chave).strip()
    if texto.lower() in AGENTE_ALIASES:
        return AGENTE_ALIASES[texto.lower()]
    if chave in AGENTE_ALIASES:
        return AGENTE_ALIASES[chave]
    return texto


def _localidade(valor):
    texto = _text(valor)
    if not texto:
        return None
    return normalizadores.normalizar_localidade(texto)


def _choice(valor):
    texto = _text(valor)
    if not texto:
        return None
    return CHOICE_LABELS.get(texto.lower(), texto)


def _text(valor):
    if valor is None:
        return None
    try:
        if pd.isna(valor):
            return None
    except Exception:
        pass
    texto = str(valor).strip()
    if texto.lower() in {"nan", "nat", "none"}:
        return None
    if texto.endswith(".0") and texto[:-2].isdigit():
        texto = texto[:-2]
    return texto or None


def _int(valor):
    texto = _text(valor)
    if not texto:
        return None
    try:
        return int(float(texto.replace(",", ".")))
    except Exception:
        return None


def _date(valor):
    if valor is None:
        return None
    if not _text(valor):
        return None
    try:
        if pd.isna(valor):
            return None
    except Exception:
        pass
    if isinstance(valor, datetime):
        return valor.date().isoformat()
    try:
        return pd.to_datetime(valor).date().isoformat()
    except Exception:
        return None


def _time(valor):
    texto = _text(valor)
    if not texto:
        return None
    match = re.search(r"(\d{1,2}):(\d{2})", texto)
    if match:
        return f"{int(match.group(1)):02d}:{match.group(2)}"
    try:
        parsed = pd.to_datetime(texto, errors="coerce")
        return None if pd.isna(parsed) else parsed.strftime("%H:%M")
    except Exception:
        return None


def _datetime(valor):
    if valor is None:
        return None
    try:
        if pd.isna(valor):
            return None
    except Exception:
        pass
    try:
        return pd.to_datetime(valor).isoformat()
    except Exception:
        return None


def _uuid(valor):
    texto = _text(valor)
    if texto and texto.startswith("uuid:"):
        return texto[5:]
    return texto


def _hash(prefix, value):
    return hashlib.md5(f"{prefix}:{value}".encode("utf-8")).hexdigest()


def _basename(path):
    return str(path).replace("\\", "/").split("/")[-1]
