# =============================================================================
#  ETL — PROCESSAMENTO DE PLANILHAS KOBO
#  Setor de Endemias — Almirante Tamandaré/PR
#
#  Chamado pelo app.py via rota /processar.
#  Não tem interface gráfica — retorna lista de eventos de log.
# =============================================================================

import os, json, hashlib, re, traceback
import pandas as pd
from datetime import date, datetime, time
from openpyxl.utils import column_index_from_string

from app_core import esporotricose as esporotricose_core
from app_core import acs as acs_core
from app_core import focos_positivos as focos_core
from app_core import amostras_animais as amostras_animais_core
from app_core import agentes as agentes_core
from app_core import bri as bri_core
from app_core import db as db_core
from app_core import normalizadores
from app_core import larvas as larvas_core
from app_core import pontos_estrategicos as pe_core
from app_core import recolhimentos as recolhimentos_core
from app_core import work_types

# =============================================================================
#  LOGGER (lista de eventos para SSE)
# =============================================================================

class Logger:
    def __init__(self, callback=None):
        """callback(msg, tag) é chamado a cada linha de log (para SSE)."""
        self.callback = callback
        self.linhas   = []

    def log(self, texto, tag="normal"):
        self.linhas.append((texto, tag))
        if self.callback:
            self.callback(texto, tag)


# =============================================================================
#  CARREGAMENTO DE CONFIG
# =============================================================================

def carregar_config(base_dir):
    caminho = os.path.join(base_dir, "config.json")
    with open(caminho, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    errors = work_types.validate_config_work_types(cfg)
    if errors:
        raise ValueError("; ".join(errors))
    return cfg, cfg["tipos_trabalho"]


# =============================================================================
#  FUNÇÕES AUXILIARES
# =============================================================================

def identificar_tipo(nome_arquivo, tipos):
    base   = os.path.basename(nome_arquivo)
    prefix = base.split("_")[0].upper()
    return prefix if prefix in tipos else None


def gerar_id_visita(kobo_uuid, seq_val):
    chave = "visita:" + str(kobo_uuid) + ":" + (seq_val or "")
    return hashlib.md5(chave.encode("utf-8")).hexdigest()


def gerar_id_coleta(kobo_uuid, num_tubo, index_coleta):
    chave = str(kobo_uuid) + str(num_tubo) + str(index_coleta)
    return hashlib.md5(chave.encode("utf-8")).hexdigest()


def normalizar_data(valor):
    if valor is None: return None
    try:
        if pd.isna(valor): return None
    except Exception: pass
    if isinstance(valor, datetime): return valor.date().isoformat()
    try: return pd.to_datetime(valor).date().isoformat()
    except Exception: return None


def normalizar_hora(valor):
    if valor is None: return None
    try:
        if pd.isna(valor): return None
    except Exception: pass
    try:
        dt = pd.to_datetime(str(valor), errors="coerce")
        return None if pd.isna(dt) else dt.strftime("%H:%M")
    except Exception: return None


def val_int(val):
    try:
        v = int(float(str(val).replace(",", ".")))
        return v if v >= 0 else None
    except Exception: return None


def val_real(val):
    try:
        v = float(str(val).replace(",", "."))
        return None if pd.isna(v) else v
    except Exception:
        return None


def val_bool(val):
    if val is None: return None
    s = str(val).strip().lower()
    if s in ("sim", "yes", "1", "true", "s"): return 1
    if s in ("não", "nao", "n_o", "no", "0", "false", "n"): return 0
    return None


def val_deposito_eliminado(val):
    if normalizadores.morador_assumiu_eliminacao(val):
        return 0
    return val_bool(val)


def normalizar_acs_presente(valor):
    return acs_core.normalizar_acs_presente(valor)


def extrair_codigos_acs(valor):
    return acs_core.extrair_codigos_acs(valor)


def dados_acs_pve(acs_presente_valor, acs_nome_valor):
    """Normaliza a resposta ACS da PVE para as duas estruturas locais."""
    return acs_core.dados_acs(acs_presente_valor, acs_nome_valor)


def valor_campo_kobo(row, *nomes):
    for nome in nomes:
        valor = row.get(nome)
        if val_str(valor) is not None:
            return valor
        alvo = nome.casefold()
        for coluna in row.index:
            if str(coluna).rsplit("/", 1)[-1].strip().casefold() == alvo:
                valor = row.get(coluna)
                if val_str(valor) is not None:
                    return valor
    return None


def val_str(val):
    if val is None: return None
    try:
        if pd.isna(val): return None
    except Exception: pass
    s = str(val).strip()
    return s if s and s.lower() not in ("nan", "none", "") else None


def _is_postgresql(conn_or_cursor):
    return getattr(conn_or_cursor, "backend", "sqlite") == "postgresql"


def _date_order(expression):
    return f"COALESCE(CAST({expression} AS TEXT), '')"


def _comparable_db_value(value):
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, time):
        return value.strftime("%H:%M")
    return value


def auditar_larvas_sem_coleta(conn, larvas_origens, logger, limite=80):
    """Confere se cada resultado de larvas tem coleta/visita correspondente no banco."""
    if not larvas_origens:
        return []

    vistos = set()
    pendentes = []
    chaves = {
        (str(item.get("tubo") or "").strip(), item.get("data"))
        for item in larvas_origens
        if str(item.get("tubo") or "").strip() and item.get("data")
    }
    resolvidas = larvas_core.resolver_coletas(conn, chaves)
    for item in larvas_origens:
        tubo = str(item.get("tubo") or "").strip()
        data = item.get("data")
        if not tubo or not data:
            continue
        chave = (tubo, data)
        if chave in vistos:
            continue
        vistos.add(chave)
        if chave not in resolvidas:
            pendentes.append(item)

    if not pendentes:
        logger.log("  Auditoria de larvas: todos os tubos conferidos possuem visita/coleta no banco.", "ok")
        return []

    logger.log(
        f"  [AVISO] {len(pendentes)} resultado(s) de larvas sem visita/coleta correspondente no banco.",
        "aviso",
    )
    logger.log("  Tubos sem vinculo encontrado:", "aviso")
    for item in pendentes[:limite]:
        logger.log(
            f"    - Tubo {item['tubo']} | coleta {item['data']} | arquivo {item['arquivo']}",
            "aviso",
        )
    if len(pendentes) > limite:
        logger.log(f"    ... mais {len(pendentes) - limite} tubo(s) nao exibido(s).", "aviso")
    return pendentes


# =============================================================================
#  NORMALIZAÇÃO DE LOCALIDADE
# =============================================================================

MAPA_LOCALIDADE = {
    "centro": "Sede", "sede": "Sede",
    "cachoeira": "Cachoeira", "graziela": "Graziela", "grasiela": "Graziela",
    "lamenha": "Lamenha",
    "paraiso": "Paraíso", "paraíso": "Paraíso",
    "roma": "Roma", "rosana": "Rosana",
    "santa maria": "Santa Maria",
    "são francisco": "São Francisco", "sao francisco": "São Francisco",
    "são joão batista": "São João Batista", "sao joao batista": "São João Batista",
    "são venâncio": "São Venâncio", "sao venancio": "São Venâncio",
    "tamboara": "Tamboara",
    "tanguá": "Tanguá", "tangua": "Tanguá",
    "tranqueira": "Tranqueira",
    "capivara dos manfron": "Capivara dos Manfron",
}


def normalizar_localidade(nome):
    return normalizadores.normalizar_localidade(nome)


def normalizar_categoria(valor):
    texto = val_str(valor)
    if not texto:
        return None
    aliases = {
        "normal": "Normal",
        "fechado": "Fechado",
        "recusa": "Recusa",
        "recuperado": "Recuperado",
        "resid_ncia": "Residência",
        "residencia": "Residência",
        "residência": "Residência",
        "residencial": "Residência",
        "com_rcio": "Comércio",
        "comercio": "Comércio",
        "comércio": "Comércio",
        "terreno_baldio": "Terreno Baldio",
        "terrenobaldio": "Terreno Baldio",
        "outros": "Outros",
    }
    return aliases.get(texto.strip().lower(), texto)


def obter_ou_criar_localidade(cur, nome_bruto):
    if not nome_bruto: return None
    nome = normalizar_localidade(nome_bruto)
    cur.execute("SELECT id_localidade FROM localidades WHERE nome=?", (nome,))
    row = cur.fetchone()
    if row: return row[0]
    return db_core.insert_and_get_id(
        cur,
        "INSERT INTO localidades (nome, cod_localidade) VALUES (?,NULL)",
        (nome,),
        "id_localidade",
    )


# =============================================================================
#  LEITURA DE PLANILHAS
# =============================================================================

def ler_planilha_trabalho(caminho, tipo, cfg_tipo):
    # FIX ETL-04: engine='openpyxl' explícito evita falhas silenciosas de encoding
    df_visitas = pd.read_excel(
        caminho, sheet_name=0, dtype=str, engine="openpyxl"
    ).dropna(how="all")

    if "_uuid" in df_visitas.columns:
        df_visitas["__uuid__"] = (
            df_visitas["_uuid"].astype(str).str.strip().str.removeprefix("uuid:")
        )
    else:
        col_idx = column_index_from_string(cfg_tipo["col_id_visita_letra"]) - 1
        df_visitas["__uuid__"] = (
            df_visitas.iloc[:, col_idx].astype(str).str.strip().str.removeprefix("uuid:")
        )

    try:
        df_coletas = pd.read_excel(
            caminho, sheet_name=1, dtype=str, engine="openpyxl"
        ).dropna(how="all")
        uuid_col = next(
            (c for c in df_coletas.columns
             if "uuid" in c.lower() and ("submission__uuid" in c.lower() or c.lower() == "_uuid")),
            None
        )
        if not uuid_col:
            uuid_col = next((c for c in df_coletas.columns if "uuid" in c.lower()), None)

        if uuid_col:
            df_coletas["__uuid__"] = (
                df_coletas[uuid_col].astype(str).str.strip().str.removeprefix("uuid:")
            )
        else:
            col_q = cfg_tipo["col_id_coletas_idx"]
            df_coletas["__uuid__"] = (
                df_coletas.iloc[:, col_q].astype(str).str.strip().str.removeprefix("uuid:")
            )
    except Exception:
        df_coletas = pd.DataFrame()

    return df_visitas, df_coletas




# =============================================================================
#  EXPANSÃO DE SEQUÊNCIAS
# =============================================================================

def expandir_sequencia(df_visitas, cfg_tipo, logger):
    col_seq = cfg_tipo.get("col_sequencia")
    if not col_seq or col_seq not in df_visitas.columns:
        return df_visitas

    col_seq_letra = cfg_tipo.get("col_sequencia_letra")
    cols_extra    = cfg_tipo.get("cols_duplicar_extra", [])
    todas_colunas = list(df_visitas.columns)

    if col_seq in todas_colunas:
        seq_idx = todas_colunas.index(col_seq)
    elif col_seq_letra:
        seq_idx = column_index_from_string(col_seq_letra) - 1
    else:
        return df_visitas

    cols_duplicar = set(todas_colunas[:seq_idx + 1])
    for c in cols_extra:
        if c in df_visitas.columns:
            cols_duplicar.add(c)
    cols_nulificar = [c for c in todas_colunas if c not in cols_duplicar and c != col_seq]

    novos, extras = [], 0

    for _, visita in df_visitas.iterrows():
        valor_seq = str(visita.get(col_seq, "") or "").strip()
        if not valor_seq or "," not in valor_seq:
            novo = dict(visita); novo["__eh_mae__"] = True; novos.append(novo); continue
        partes = [p.strip() for p in valor_seq.split(",") if p.strip()]
        if len(partes) <= 1 or any(len(p) > 20 for p in partes):
            novo = dict(visita); novo["__eh_mae__"] = True; novos.append(novo); continue
        # FIX ETL-06: limite de segurança para evitar explosão de linhas
        MAX_PARTES = 50
        if len(partes) > MAX_PARTES:
            logger.log(
                f"  [AVISO] Sequência com {len(partes)} partes excede o limite de {MAX_PARTES}. "
                f"Truncando.", "aviso"
            )
            partes = partes[:MAX_PARTES]
        extras += len(partes) - 1
        uuid_original = visita.get("__uuid__")
        for i, parte in enumerate(partes):
            novo = dict(visita)
            novo[col_seq]       = parte
            novo["__eh_mae__"]  = (i == 0)
            if i > 0:
                for c in cols_nulificar:
                    novo[c] = None
                novo["__uuid__"] = uuid_original
            novos.append(novo)

    if extras:
        logger.log(f"  Sequências expandidas: {extras} registro(s) adicional(is).", "ok")

    return pd.DataFrame(novos, columns=todas_colunas + ["__eh_mae__"])


# =============================================================================
#  EXTRAÇÃO DE DADOS
# =============================================================================

TIPOS_DEPOSITO = ["A1", "A2", "B", "C", "D1", "D2", "E"]


def extrair_agentes(row, cfg_tipo):
    pref = cfg_tipo["prefixo_agente"]
    nomes = [
        agentes_core.normalizar_nome(col.replace(pref, "").strip())
        for col in row.index
        if col.startswith(pref) and val_str(row[col]) == "1"
    ]
    return [nome for nome in nomes if nome]


def normalizar_tipo_tratamento(tipo):
    if not tipo: return tipo
    normalizado = tipo.lower().replace("_", " ")
    if "natular" in normalizado: return "Natular DT"
    if "bti" in normalizado: return "BTI (pó)"
    return tipo


def extrair_depositos(row, tipo):
    deps = []
    fields = work_types.etl_fields_for(tipo)
    if fields.get("tratamentos_em_depositos"):
        for dep in TIPOS_DEPOSITO:
            insp  = val_int(row.get(f"Inspecionado {dep}"))
            elim  = val_int(row.get(f"Eliminado {dep}"))
            trat  = val_int(row.get(f"Tratado {dep}"))
            t_tip = val_str(row.get(f"Tipo de tratamento {dep}"))
            carga = val_real(row.get(f"Quantidade de carga usada {dep}"))
            if any(v is not None for v in [insp, elim, trat]):
                deps.append({
                    "tipo_deposito": dep, "inspecionado": insp,
                    "eliminado": elim, "tratado": trat,
                    "tipo_tratamento": t_tip, "qtd_carga": carga,
                })
    else:
        col_elim = fields.get("depositos_eliminados_col", "Depósitos eliminados")
        elim_total = val_int(row.get(col_elim))

        eliminados_atribuidos = False
        for dep in TIPOS_DEPOSITO:
            insp = val_int(row.get(dep))
            if insp is not None and insp > 0:
                eliminado = None
                if elim_total is not None and not eliminados_atribuidos:
                    eliminado = elim_total
                    eliminados_atribuidos = True
                deps.append({
                    "tipo_deposito": dep,
                    "inspecionado": insp,
                    # O formulario so informa o total eliminado, sem detalhar o tipo.
                    "eliminado": eliminado,
                    "tratado": None, "tipo_tratamento": None, "qtd_carga": None,
                })
    return deps


def _salvar_deposito_inspecionado(cur, id_visita, deposito):
    cur.execute("""
        INSERT INTO depositos_inspecionados
            (id_visita,tipo_deposito,inspecionado,eliminado,tratado,tipo_tratamento,qtd_carga)
        VALUES (?,?,?,?,?,?,?)
        ON CONFLICT(id_visita,tipo_deposito) DO UPDATE SET
            inspecionado = COALESCE(excluded.inspecionado, depositos_inspecionados.inspecionado),
            eliminado = CASE
                WHEN excluded.eliminado IS NOT NULL
                 AND COALESCE(depositos_inspecionados.eliminado, 0) = 0
                THEN excluded.eliminado
                ELSE depositos_inspecionados.eliminado
            END,
            tratado = COALESCE(excluded.tratado, depositos_inspecionados.tratado),
            tipo_tratamento = COALESCE(excluded.tipo_tratamento, depositos_inspecionados.tipo_tratamento),
            qtd_carga = COALESCE(excluded.qtd_carga, depositos_inspecionados.qtd_carga)
    """, (
        id_visita,
        deposito["tipo_deposito"],
        deposito["inspecionado"],
        deposito["eliminado"],
        deposito["tratado"],
        normalizar_tipo_tratamento(deposito["tipo_tratamento"]),
        deposito["qtd_carga"],
    ))


def extrair_tratamentos(row, tipo):
    fields = work_types.etl_fields_for(tipo)
    if fields.get("tratamentos_em_depositos"):
        return []  # tratamentos do TBO ficam nos depósitos

    col_houve = fields.get("tratamento_houve_col")
    houve = val_str(row.get(col_houve, "")) if col_houve else None
    if houve and houve.lower() in ("não", "nao", "no"):
        return []

    trats = []
    for tratamento in fields.get("tratamentos", ()):
        tipo_t = val_str(row.get(tratamento["tipo_col"]))
        carga = val_real(row.get(tratamento["carga_col"]))
        qtd_col = tratamento.get("qtd_depositos_col")
        qtd_d = val_int(row.get(qtd_col)) if qtd_col else None
        if tipo_t or carga:
            trats.append({
                "tipo": tipo_t,
                "quantidade_carga": carga,
                "qtd_depositos_tratados": qtd_d,
            })
    return trats


# =============================================================================
#  INSERÇÕES NO BANCO
# =============================================================================

def obter_ou_criar_agente(cur, nome):
    return agentes_core.obter_ou_criar(cur, nome)


def salvar_visita(cur, id_visita, kobo_uuid, row, tipo, cfg_tipo, agora_iso, conn=None):
    col_data      = cfg_tipo["col_data"]
    col_hora_letra = cfg_tipo.get("col_hora_inicio_letra")
    col_hora_fim   = cfg_tipo.get("col_hora_fim_letra")

    # Nomes canonicos do adaptador API nao seguem as posicoes do XLSX legado.
    nome_hora = work_types.etl_fields_for(tipo).get("hora_inicio_col")
    hora_val = valor_campo_kobo(row, nome_hora or "Hora", "Hora_inicio")
    if not normalizar_hora(hora_val) and col_hora_letra:
        idx = column_index_from_string(col_hora_letra) - 1
        hora_val = row.iloc[idx] if idx < len(row) else None

    hora_fim_val = valor_campo_kobo(row, "Hora final", "Hora_fim")
    if not normalizar_hora(hora_fim_val) and col_hora_fim:
        idx = column_index_from_string(col_hora_fim) - 1
        hora_fim_val = row.iloc[idx] if idx < len(row) else None

    col_seq = cfg_tipo.get("col_sequencia")
    loc_bruto = val_str(row.get(cfg_tipo["col_localidade"]))
    loc_nome = normalizar_localidade(loc_bruto) if loc_bruto else None
    logradouro = val_str(row.get("Logradouro") or row.get("logradouro"))
    pe_conn = conn if conn is not None else cur.connection
    pe_vinculo = pe_core.resolver_alias_visita(pe_conn, logradouro, loc_bruto) if tipo == "PE" else None
    acs_presente, acs_nome, acs_codigos = (
        dados_acs_pve(
            valor_campo_kobo(row, "acs_presente"),
            valor_campo_kobo(row, "acs_nome"),
        )
        if tipo == "PVE" else (None, None, [])
    )
    # A tabela relacional e a fonte para consultas. A coluna antiga conserva
    # uma representacao legivel e retrocompativel da resposta recebida.
    acs_valores = (acs_presente, acs_nome)
    situacao = normalizar_categoria(row.get("Visita") or row.get("visita"))
    if tipo == "TBO":
        situacao = normalizar_categoria(valor_campo_kobo(row, "Visita", "Situação da visita"))
        if (situacao or "").casefold() not in work_types.SITUACOES_TBO:
            situacao = None

    valores = (
        val_str(kobo_uuid), val_int(row.get("_id")), tipo,
        normalizar_data(row.get(col_data)),
        normalizar_hora(hora_val), normalizar_hora(hora_fim_val),
        val_int(row.get("Ciclo") or row.get("ciclo")),
        loc_nome,
        obter_ou_criar_localidade(cur, loc_nome),
        logradouro,
        val_str(row.get("Número") or row.get("numero")),
        val_int(row.get("Quarteirão") or row.get("quarteirao")),
        val_str(row.get(col_seq)) if col_seq else None,
        val_str(row.get("Morador")),
        normalizar_categoria(row.get("Tipo do imóvel") or row.get("Imóvel")),
        situacao,
        val_str(row.get("Lado") or row.get("lado")),
        val_bool(row.get("O imóvel possui água encanada fornecida pela Sanepar?")),
        val_str(row.get("Observações") or row.get("observacoes")),
        val_str(row.get("_submission_time")),
        pe_vinculo.get("id_pe") if pe_vinculo else None,
        pe_vinculo.get("codigo_pe") if pe_vinculo else None,
    )

    campos_existentes = """id_visita, kobo_uuid, kobo_id, tipo, data, hora_inicio,
        hora_fim, ciclo, localidade, id_localidade, logradouro, numero, quarteirao,
        sequencia, morador, tipo_imovel, visita, lado, agua_sanepar, observacoes,
        submission_time, id_pe, codigo_pe, acs_presente, acs_nome"""
    cur.execute(f"SELECT {campos_existentes} FROM visitas WHERE id_visita=?", (id_visita,))
    existente = cur.fetchone()
    kobo_id = valores[1]
    if existente is None and tipo == "PE" and kobo_id is not None:
        cur.execute(
            f"SELECT {campos_existentes} FROM visitas "
            "WHERE tipo='PE' AND kobo_id=? ORDER BY processado_em LIMIT 1",
            (kobo_id,),
        )
        existente = cur.fetchone()

    if existente is not None:
        id_existente = existente[0]
        existentes_comparaveis = tuple(
            _comparable_db_value(value) for value in existente[1:]
        )
        if existentes_comparaveis == valores + acs_valores:
            return {
                "id_visita": id_existente,
                "inserida": False,
                "atualizada": False,
                "acs_codigos": acs_codigos,
            }
        cur.execute("""
            UPDATE visitas SET
                kobo_uuid=?, kobo_id=?, tipo=?, data=?, hora_inicio=?, hora_fim=?,
                ciclo=?, localidade=?, id_localidade=?, logradouro=?, numero=?,
                quarteirao=?, sequencia=?, morador=?, tipo_imovel=?, visita=?, lado=?,
                agua_sanepar=?, observacoes=?, submission_time=?, processado_em=?,
                id_pe=?, codigo_pe=?, acs_presente=?, acs_nome=?
            WHERE id_visita=?
        """, valores[:20] + (agora_iso,) + valores[20:] + acs_valores + (id_existente,))
        return {
            "id_visita": id_existente,
            "inserida": False,
            "atualizada": True,
            "acs_codigos": acs_codigos,
        }

    cur.execute("""
        INSERT INTO visitas (
            id_visita, kobo_uuid, kobo_id, tipo, data,
            hora_inicio, hora_fim, ciclo, localidade, id_localidade, logradouro,
            numero, quarteirao, sequencia, morador, tipo_imovel,
            visita, lado, agua_sanepar, observacoes, submission_time, processado_em,
            id_pe, codigo_pe, acs_presente, acs_nome
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
    """, (id_visita,) + valores[:20] + (agora_iso,) + valores[20:] + acs_valores)
    return {
        "id_visita": id_visita,
        "inserida": True,
        "atualizada": False,
        "acs_codigos": acs_codigos,
    }


def sincronizar_acs_visita(cur, id_visita, tipo, codigos_acs):
    """Substitui, de forma idempotente, os ACS selecionados em uma visita PVE."""
    if tipo != "PVE":
        return
    selecionados = set(codigos_acs)
    cur.execute("SELECT acs_codigo FROM visita_acs WHERE id_visita=?", (id_visita,))
    atuais = {row[0] for row in cur.fetchall()}
    if selecionados == atuais:
        return
    cur.execute("DELETE FROM visita_acs WHERE id_visita=?", (id_visita,))
    cur.executemany(
        "INSERT INTO visita_acs(id_visita,acs_codigo) VALUES(?,?)",
        [(id_visita, codigo) for codigo in sorted(selecionados)],
    )


def reconciliar_acs_visita(cur, id_visita, acs_presente_valor, acs_nome_valor):
    """Atualiza somente os dados ACS de uma PVE ja importada.

    Uma resposta ACS ausente e preservada: nao ha base segura para limpar um
    vinculo que possa ter sido registrado por uma versao anterior do formulario.
    """
    acs_presente, acs_nome, acs_codigos = dados_acs_pve(
        acs_presente_valor, acs_nome_valor
    )
    if acs_presente is None:
        return {"encontrada": True, "ignorou_sem_resposta": True, "alterada": False}

    cur.execute(
        "SELECT tipo, acs_presente, acs_nome FROM visitas WHERE id_visita=?",
        (id_visita,),
    )
    visita = cur.fetchone()
    if visita is None or visita[0] != "PVE":
        return None

    cur.execute("SELECT acs_codigo FROM visita_acs WHERE id_visita=?", (id_visita,))
    atuais = {row[0] for row in cur.fetchall()}
    selecionados = set(acs_codigos)
    campos_alterados = (visita[1], visita[2]) != (acs_presente, acs_nome)
    vinculos_alterados = atuais != selecionados
    if campos_alterados:
        cur.execute(
            "UPDATE visitas SET acs_presente=?, acs_nome=? WHERE id_visita=?",
            (acs_presente, acs_nome, id_visita),
        )
    if vinculos_alterados:
        sincronizar_acs_visita(cur, id_visita, "PVE", acs_codigos)
    return {
        "encontrada": True,
        "ignorou_sem_resposta": False,
        "alterada": campos_alterados or vinculos_alterados,
        "acs_codigos": acs_codigos,
    }


def reconciliar_acs_pve_registros(conn, registros):
    """Reconcilia uma lista ``(uuid, presente, nomes)`` sem reimportar visitas."""
    preparados = [
        (str(uuid).strip(), presente, nomes)
        for uuid, presente, nomes in registros
        if str(uuid or "").strip() and presente not in (None, "")
    ]
    por_uuid = {}
    for inicio in range(0, len(preparados), 500):
        lote = preparados[inicio:inicio + 500]
        placeholders = ",".join("?" for _ in lote)
        rows = conn.execute(
            f"""SELECT id_visita, kobo_uuid
                   FROM visitas
                  WHERE tipo='PVE' AND kobo_uuid IN ({placeholders})""",
            [item[0] for item in lote],
        ).fetchall()
        por_uuid.update({row[1]: row[0] for row in rows})

    resumo = {
        "com_resposta_acs": len(preparados),
        "sem_visita_local": 0,
        "alteradas": 0,
        "sem_alteracao": 0,
    }
    cur = conn.cursor()
    for uuid, presente, nomes in preparados:
        id_visita = por_uuid.get(uuid)
        if not id_visita:
            resumo["sem_visita_local"] += 1
            continue
        resultado = reconciliar_acs_visita(cur, id_visita, presente, nomes)
        if resultado is None:
            resumo["sem_visita_local"] += 1
        elif resultado["alterada"]:
            resumo["alteradas"] += 1
        else:
            resumo["sem_alteracao"] += 1
    return resumo


def inserir_foco_visita(cur, id_visita, positivos, visita_row, tipo, cfg_tipo, agora_iso):
    """Compatibilidade do ETL com a regra unica de focos/notificacoes.

    Os argumentos de resultados e configuracao ja foram usados para montar o
    foco nesta camada. A rotina comum consulta a visita e todos os seus tubos,
    para que importacoes e lancamentos manuais gerem exatamente o mesmo foco.
    """
    return focos_core.sincronizar_foco_visita(cur, id_visita, agora_iso)


def get_lab_val(row_larva, nome):
    v = row_larva.get("[LAB] " + nome, row_larva.get(nome))
    return val_int(v) or 0


def inserir_resultado_larva(cur, id_coleta, row_larva):
    from app_core import visitas_integradas, liraa_integracao
    tubo_liraa = visitas_integradas.id_liraa(id_coleta, visitas_integradas.TUBO_PREFIXO)
    if tubo_liraa is not None:
        from decimal import Decimal, InvalidOperation
        def quantidade(nome):
            texto=val_str(row_larva.get('[LAB] '+nome,row_larva.get(nome)))
            if not texto:return 0
            try:valor=Decimal(texto.replace(',','.'))
            except InvalidOperation:raise ValueError('Quantidade LIRAa inválida: '+nome) from None
            if not valor.is_finite() or valor!=valor.to_integral_value() or not 0<=valor<=1000000:
                raise ValueError('Informe uma quantidade inteira LIRAa entre zero e 1.000.000: '+nome)
            return int(valor)
        counts = {f"{s}_{f}":quantidade(f"{label} {forma}") for s,label in (("aegypt","Aegypt"),("albopictus","Albopictus"),("outra","Outra Espécie")) for f,forma in (("larvas","Larvas"),("pupas","Pupas"))}
        if any(quantidade(f"{especie} {forma}") for especie in ("Aegypt","Albopictus","Outra Espécie") for forma in ("Exúvias","Adulto")):
            raise ValueError("Resultado LIRAa deve conter somente larvas e pupas.")
        return liraa_integracao.importar_leitura(cur, tubo_liraa, counts,
            val_str(row_larva.get("Nome do laboratorista")), normalizar_data(row_larva.get("Data da leitura")),
            val_str(row_larva.get("_uuid")))
    cur.execute("""
        INSERT INTO resultados_laboratorio (
            id_coleta, num_tubo, data_coleta, laboratorista, data_leitura,
            aegypt_larvas, aegypt_pupas, aegypt_exuvias, aegypt_adulto,
            albopictus_larvas, albopictus_pupas, albopictus_exuvias, albopictus_adulto,
            outra_larvas, outra_pupas, outra_exuvias, outra_adulto, kobo_uuid
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT DO NOTHING
    """, (
        id_coleta, val_str(row_larva.get("Número do tubito")),
        normalizar_data(row_larva.get("Data da coleta")),
        val_str(row_larva.get("Nome do laboratorista")),
        normalizar_data(row_larva.get("Data da leitura")),
        get_lab_val(row_larva, "Aegypt Larvas"), get_lab_val(row_larva, "Aegypt Pupas"),
        get_lab_val(row_larva, "Aegypt Exúvias"), get_lab_val(row_larva, "Aegypt Adulto"),
        get_lab_val(row_larva, "Albopictus Larvas"), get_lab_val(row_larva, "Albopictus Pupas"),
        get_lab_val(row_larva, "Albopictus Exúvias"), get_lab_val(row_larva, "Albopictus Adulto"),
        get_lab_val(row_larva, "Outra Espécie Larvas"), get_lab_val(row_larva, "Outra Espécie Pupas"),
        get_lab_val(row_larva, "Outra Espécie Exúvias"), get_lab_val(row_larva, "Outra Espécie Adulto"),
        val_str(row_larva.get("_uuid")),
    ))
    inserido = cur.rowcount > 0
    if inserido and db_core.table_exists(cur, "laboratorio_coletas_status"):
        cur.execute(
            "DELETE FROM laboratorio_coletas_status WHERE id_coleta=?", (id_coleta,)
        )
    cur.execute("""
        SELECT id_resultado,
               aegypt_larvas+aegypt_pupas+aegypt_exuvias+aegypt_adulto AS total_aegypti
          FROM resultados_laboratorio
         WHERE id_coleta=?
         ORDER BY id_resultado DESC
         LIMIT 1
    """, (id_coleta,))
    return inserido, cur.fetchone()


def _visita_row_para_foco(row):
    return {
        "Data": row["data"],
        "Localidade": row["localidade"],
        "Quarteirão": row["quarteirao"],
        "Logradouro": row["logradouro"],
        "Número": row["numero"],
        "Morador": row["morador"],
        "Tipo do imóvel": row["tipo_imovel"],
        "Observações": row["observacoes"],
    }


def processar_larvas_em_coletas_existentes(larvas, conn, logger, agora_iso):
    if not larvas:
        return {"ok": True, "resultados_novos": 0, "duplicados": 0, "pendentes": 0, "focos": 0}

    cur = conn.cursor()
    resultados_novos = duplicados = pendentes = 0
    positivos_por_visita = {}
    coletas_resolvidas = larvas_core.resolver_coletas(conn, larvas.keys())

    for (tubo, data_coleta), row_larva in larvas.items():
        row = coletas_resolvidas.get((tubo, data_coleta))
        if not row:
            pendentes += 1
            continue

        inserido, res_row = inserir_resultado_larva(cur, row["id_coleta"], row_larva)
        if inserido:
            resultados_novos += 1
        else:
            duplicados += 1
        if res_row and (res_row[1] or 0) > 0:
            item = {
                "id_resultado": res_row[0],
                "id_coleta": row["id_coleta"],
                "num_tubo": row["num_tubo"],
                "tipo_deposito": row["tipo_deposito"],
            }
            positivos_por_visita.setdefault(row["id_visita"], {"row": row, "positivos": []})["positivos"].append(item)

    focos = 0
    for id_visita, dados in positivos_por_visita.items():
        row = dados["row"]
        cfg_tipo = {
            "col_data": "Data",
            "col_localidade": "Localidade",
            "col_quarteirao": "Quarteirão",
            "col_logradouro": "Logradouro",
            "col_numero": "Número",
        }
        inserir_foco_visita(
            cur,
            id_visita,
            dados["positivos"],
            _visita_row_para_foco(row),
            row["tipo"],
            cfg_tipo,
            agora_iso,
        )
        focos += 1

    if resultados_novos or duplicados or pendentes:
        logger.log(
            f"  Larvas em coletas existentes: {resultados_novos} resultado(s) novo(s), "
            f"{duplicados} duplicado(s), {pendentes} sem coleta.",
            "ok" if not pendentes else "aviso",
        )
    if focos:
        logger.log(f"  Focos/notificações atualizados por larvas positivas: {focos}", "ok")
    return {
        "ok": True,
        "resultados_novos": resultados_novos,
        "duplicados": duplicados,
        "pendentes": pendentes,
        "focos": focos,
    }


# =============================================================================
#  PROCESSAMENTO DE UM ARQUIVO
# =============================================================================

def preparar_arquivo(caminho, tipo, cfg_tipo, logger):
    df_visitas, df_coletas = ler_planilha_trabalho(caminho, tipo, cfg_tipo)
    col_data = cfg_tipo["col_data"]
    if col_data not in df_visitas.columns:
        logger.log(f"  [ERRO] Coluna de data '{col_data}' não encontrada. Verifique config.json.", "erro")
        return None

    df_visitas = expandir_sequencia(df_visitas, cfg_tipo, logger)
    coletas_por_uuid = {}
    for _, row in df_coletas.iterrows():
        uuid = str(row.get("__uuid__", "")).strip()
        coletas_por_uuid.setdefault(uuid, []).append(row)
    return {
        "df_visitas": df_visitas,
        "df_coletas": df_coletas,
        "coletas_por_uuid": coletas_por_uuid,
    }


def processar_arquivo(caminho, tipo, cfg_tipo, cfg_larvas, larvas, conn, logger,
                      agora_iso, dry_run=False, preparado=None):
    preparado = preparado or preparar_arquivo(caminho, tipo, cfg_tipo, logger)
    if preparado is None:
        return False
    df_visitas = preparado["df_visitas"]
    df_coletas = preparado["df_coletas"]
    coletas_por_uuid = preparado["coletas_por_uuid"]
    logger.log(f"  Visitas: {len(df_visitas)} | Coletas: {len(df_coletas)}")

    cur = conn.cursor()
    col_data = cfg_tipo["col_data"]
    col_tubo = cfg_tipo["col_numero_tubo_coletas"]

    visitas_novas = visitas_atualizadas = coletas_novas = resultados_novos = 0
    tubos_sem_resultado = []
    ids_visitas_processadas = []

    # ── Transação única por arquivo ──────────────────────────────────────────
    for _, visita in df_visitas.iterrows():
        kobo_uuid = str(visita.get("__uuid__", "") or "").strip()
        if not kobo_uuid or kobo_uuid.lower() in ("nan", "none", ""):
            continue

        col_seq = cfg_tipo.get("col_sequencia")
        seq_val = val_str(visita.get(col_seq)) if col_seq else None
        id_visita = gerar_id_visita(kobo_uuid, seq_val)
        resultado_visita = salvar_visita(
            cur, id_visita, kobo_uuid, visita, tipo, cfg_tipo, agora_iso, conn
        )
        id_visita = resultado_visita["id_visita"]
        ids_visitas_processadas.append(id_visita)

        if resultado_visita["inserida"]:
            visitas_novas += 1
        elif resultado_visita["atualizada"]:
            visitas_atualizadas += 1

        sincronizar_acs_visita(
            cur, id_visita, tipo, resultado_visita["acs_codigos"]
        )

        # Agentes
        nomes_agentes = [nome for nome in extrair_agentes(visita, cfg_tipo) if nome]
        ids_agentes = {obter_ou_criar_agente(cur, nome) for nome in nomes_agentes}
        if resultado_visita["inserida"]:
            ids_agentes_atuais = set()
        else:
            cur.execute("SELECT id_agente FROM visita_agentes WHERE id_visita=?", (id_visita,))
            ids_agentes_atuais = {row[0] for row in cur.fetchall()}
        if ids_agentes and ids_agentes != ids_agentes_atuais:
            cur.execute("DELETE FROM visita_agentes WHERE id_visita=?", (id_visita,))
            cur.executemany(
                "INSERT INTO visita_agentes(id_visita,id_agente) VALUES(?,?)",
                [(id_visita, id_ag) for id_ag in sorted(ids_agentes)],
            )

        eh_mae = visita.get("__eh_mae__", seq_val is None or seq_val == "1")
        if eh_mae:
            for d in extrair_depositos(visita, tipo):
                _salvar_deposito_inspecionado(cur, id_visita, d)

            for t in extrair_tratamentos(visita, tipo):
                # A chave UNIQUE(id_visita, tipo) no schema previne duplicatas.
                cur.execute("""
                    INSERT INTO tratamentos (id_visita,tipo,quantidade_carga,qtd_depositos_tratados)
                    VALUES (?,?,?,?)
                    ON CONFLICT DO NOTHING
                """, (id_visita, normalizar_tipo_tratamento(t["tipo"]),
                      t["quantidade_carga"], t["qtd_depositos_tratados"]))

            data_visita = normalizar_data(visita.get(col_data))
            positivos_visita = []  # acumula coletas positivas desta visita

            for i, coleta in enumerate(coletas_por_uuid.get(kobo_uuid, [])):
                num_tubo  = val_str(coleta.get(col_tubo)) or ""
                id_coleta = gerar_id_coleta(kobo_uuid, num_tubo, i)
                tipo_dep  = val_str(coleta.get(cfg_tipo.get("col_nome_deposito_coletas", "Depósito")))
                cur.execute("""
                    INSERT INTO coletas
                        (id_coleta,id_visita,num_tubo,codigo_deposito,tipo_deposito,deposito_eliminado)
                    VALUES (?,?,?,?,?,?)
                    ON CONFLICT DO NOTHING
                """, (
                    id_coleta, id_visita, val_str(coleta.get(col_tubo)),
                    val_str(coleta.get(cfg_tipo.get("col_codigo_deposito_coletas", "Código do depósito"))),
                    tipo_dep,
                    val_deposito_eliminado(coleta.get(cfg_tipo.get("col_deposito_eliminado_coletas",
                                                      "O Depósito onde foi feita a coleta foi eliminado?"))),
                ))
                if cur.rowcount:
                    coletas_novas += 1

                row_larva = larvas.get((num_tubo, data_visita))
                if row_larva is not None:
                    inserido, res_row = inserir_resultado_larva(cur, id_coleta, row_larva)
                    if inserido:
                        resultados_novos += 1
                    if res_row and (res_row[1] or 0) > 0:
                        positivos_visita.append({
                            "id_resultado": res_row[0],
                            "id_coleta":    id_coleta,
                            "num_tubo":     num_tubo,
                            "tipo_deposito": tipo_dep,
                        })
                elif num_tubo:
                    tubos_sem_resultado.append(num_tubo)

            # Um foco por visita, agrupando todos os tubos positivos
            if positivos_visita:
                inserir_foco_visita(cur, id_visita, positivos_visita,
                                    visita, tipo, cfg_tipo, agora_iso)

    if not dry_run:
        pass  # commit é feito pelo chamador (processar_upload), em transação única

    logger.log(
        f"  Visitas inseridas: {visitas_novas} | Atualizadas: {visitas_atualizadas} | "
        f"Coletas: {coletas_novas} | Resultados: {resultados_novos}",
        "ok"
    )
    if tubos_sem_resultado:
        logger.log(
            "  [AVISO] Tubos sem resultado de laboratório: " + ", ".join(set(tubos_sem_resultado)),
            "aviso"
        )
    # FIX ETL-02: retornar dict com contadores reais para o sumário do dry-run
    return {
        "ok": True,
        "visitas_novas": visitas_novas,
        "visitas_atualizadas": visitas_atualizadas,
        "coletas_novas": coletas_novas,
        "resultados_novos": resultados_novos,
        "ids_visitas_processadas": ids_visitas_processadas,
    }


def auditar_pendencias_importacao(conn, logger, ids_visitas=None):
    filtrar_visitas = ids_visitas is not None
    ids_visitas = list(dict.fromkeys(ids_visitas or []))
    if filtrar_visitas and not ids_visitas:
        return []
    placeholders = ",".join("?" * len(ids_visitas))
    filtro_visita = f" AND v.id_visita IN ({placeholders})" if ids_visitas else ""
    filtro_visita_sem_alias = f" AND id_visita IN ({placeholders})" if ids_visitas else ""
    params = tuple(ids_visitas)
    avisos = []
    data_visita_ordem = _date_order("v.data")
    data_ordem = _date_order("data")
    checks = (
        (
            "Visitas sem agente vinculado",
            f"""SELECT v.data, v.tipo, COALESCE(l.nome, v.localidade, '') AS localidade, v.quarteirao
                 FROM visitas v
                 LEFT JOIN localidades l ON l.id_localidade=v.id_localidade
                WHERE NOT EXISTS (
                      SELECT 1 FROM visita_agentes va WHERE va.id_visita=v.id_visita
                )
                {filtro_visita}
                ORDER BY {data_visita_ordem} DESC, v.tipo, v.quarteirao
                LIMIT 5""",
            f"""SELECT COUNT(*) FROM visitas v
                WHERE NOT EXISTS (
                      SELECT 1 FROM visita_agentes va WHERE va.id_visita=v.id_visita
                )
                {filtro_visita}""",
        ),
        (
            "Visitas sem localidade",
            f"""SELECT data, tipo, localidade, quarteirao
                 FROM visitas
                WHERE TRIM(COALESCE(localidade,''))='' AND id_localidade IS NULL
                {filtro_visita_sem_alias}
                ORDER BY {data_ordem} DESC, tipo, quarteirao
                LIMIT 5""",
            f"""SELECT COUNT(*) FROM visitas
                WHERE TRIM(COALESCE(localidade,''))='' AND id_localidade IS NULL
                {filtro_visita_sem_alias}""",
        ),
        (
            "Tratamentos com deposito tratado, mas sem carga",
            f"""SELECT v.data, v.tipo, COALESCE(l.nome, v.localidade, '') AS localidade,
                      v.quarteirao, t.tipo AS tratamento, t.qtd_depositos_tratados
                 FROM tratamentos t
                 LEFT JOIN visitas v ON v.id_visita=t.id_visita
                 LEFT JOIN localidades l ON l.id_localidade=v.id_localidade
                WHERE COALESCE(t.qtd_depositos_tratados,0)>0
                  AND (t.quantidade_carga IS NULL OR t.quantidade_carga=0)
                  {filtro_visita}
                ORDER BY {data_visita_ordem} DESC, t.id DESC
                LIMIT 5""",
            f"""SELECT COUNT(*) FROM tratamentos t
                 LEFT JOIN visitas v ON v.id_visita=t.id_visita
                WHERE COALESCE(t.qtd_depositos_tratados,0)>0
                  AND (t.quantidade_carga IS NULL OR t.quantidade_carga=0)
                  {filtro_visita}""",
        ),
        (
            "Depositos tratados sem carga informada",
            f"""SELECT v.data, v.tipo, COALESCE(l.nome, v.localidade, '') AS localidade,
                      v.quarteirao, d.tipo_deposito, d.tratado
                 FROM depositos_inspecionados d
                 LEFT JOIN visitas v ON v.id_visita=d.id_visita
                 LEFT JOIN localidades l ON l.id_localidade=v.id_localidade
                WHERE COALESCE(d.tratado,0)>0
                  AND (d.qtd_carga IS NULL OR d.qtd_carga=0)
                  {filtro_visita}
                ORDER BY {data_visita_ordem} DESC, d.id DESC
                LIMIT 5""",
            f"""SELECT COUNT(*) FROM depositos_inspecionados d
                 LEFT JOIN visitas v ON v.id_visita=d.id_visita
                WHERE COALESCE(d.tratado,0)>0
                  AND (d.qtd_carga IS NULL OR d.qtd_carga=0)
                  {filtro_visita}""",
        ),
    )
    for titulo, exemplos_sql, total_sql in checks:
        total = conn.execute(total_sql, params).fetchone()[0]
        if not total:
            continue
        exemplos = []
        for row in conn.execute(exemplos_sql, params).fetchall():
            exemplos.append(_formatar_pendencia(row))
        detalhe = "; ".join(exemplos)
        if detalhe:
            detalhe = f" Exemplos: {detalhe}"
        logger.log(f"  [AVISO OPERACIONAL] {titulo}: {total}.{detalhe}", "aviso")
        avisos.append({"titulo": titulo, "total": total, "exemplos": exemplos})
    return avisos


def _formatar_pendencia(row):
    data = row["data"] if "data" in row.keys() else ""
    partes = [
        normalizar_data(data) or data,
        row["tipo"] if "tipo" in row.keys() else "",
        row["localidade"] if "localidade" in row.keys() else "",
        f"Q{row['quarteirao']}" if "quarteirao" in row.keys() and row["quarteirao"] not in (None, "") else "",
        row["tratamento"] if "tratamento" in row.keys() else "",
        row["tipo_deposito"] if "tipo_deposito" in row.keys() else "",
    ]
    return " / ".join(str(parte) for parte in partes if parte)


# =============================================================================
#  ENTRY POINT — chamado pelo app.py
# =============================================================================

def processar_upload(arquivos_trabalho, arquivos_larvas, banco_path, config_path,
                     logger, dry_run=False, backup_confirmado=False, tipos_permitidos=None,
                     antes_processar=None, antes_confirmar=None):
    """
    arquivos_trabalho: lista de caminhos de arquivos .xlsx com prefixos em config.json
    arquivos_larvas:   lista de caminhos de arquivos .xlsx (LARVAS_)
    banco_path:        destino SQLite ou PostgreSQL aceito por app_core.db
    config_path:       caminho do config.json
    logger:            instância de Logger
    """
    agora     = datetime.now()
    agora_iso = agora.isoformat()

    logger.log("=" * 54, "titulo")
    logger.log("  PROCESSAMENTO DE PLANILHAS", "titulo")
    logger.log(f"  {agora.strftime('%d/%m/%Y %H:%M')}", "titulo")
    logger.log("=" * 54, "titulo")

    # Carregar config
    try:
        base_dir = os.path.dirname(config_path)
        with open(config_path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        validation_errors = work_types.validate_config_work_types(cfg)
        if validation_errors:
            raise ValueError("; ".join(validation_errors))
        TIPOS      = cfg["tipos_trabalho"]
        cfg_larvas = cfg["larvas"]
        logger.log(f"\nConfig carregada: {len(TIPOS)} tipo(s) de trabalho.", "ok")
    except Exception as e:
        logger.log(f"\n[ERRO] Falha ao carregar config.json: {e}", "erro")
        return False, []

    if tipos_permitidos is not None and arquivos_larvas and 'LARVAS' not in tipos_permitidos:
        logger.log('Planilhas de outro setor recusadas.','erro')
        return False,[]

    # O backup consistente é criado pela rota de confirmação usando a API do SQLite.
    logger.log("\n[1/5] Segurança do banco...", "titulo")
    if dry_run:
        logger.log("  Simulação sem alterações no banco.", "ok")
    elif backup_confirmado:
        logger.log("  Backup de segurança confirmado antes da importação.", "ok")
    else:
        logger.log("  [AVISO] Importação direta sem confirmação de backup.", "aviso")

    # Carregar larvas
    logger.log("\n[2/5] Carregando resultados de larvas...", "titulo")
    larvas = {}
    larvas_origens = []
    for caminho in arquivos_larvas:
        try:
            df = pd.read_excel(
                caminho,
                dtype={cfg_larvas["col_numero_tubo"]: str},
                engine="openpyxl"  # FIX ETL-04
            ).dropna(how="all")
            registros_arquivo = 0
            for _, row in df.iterrows():
                tubo = str(row.get(cfg_larvas["col_numero_tubo"], "")).strip()
                data = normalizar_data(row.get(cfg_larvas["col_data_coleta"]))
                if tubo and data:
                    larvas[(tubo, data)] = row
                    larvas_origens.append({
                        "tubo": tubo,
                        "data": data,
                        "arquivo": os.path.basename(caminho),
                    })
                    registros_arquivo += 1
            logger.log(f"  '{os.path.basename(caminho)}' - {registros_arquivo} registro(s).", "ok")
        except Exception as e:
            logger.log(f"  [ERRO] '{os.path.basename(caminho)}': {e}", "erro")

    # Preparar planilhas antes de abrir a transação de escrita.
    logger.log("\n[3/5] Preparando planilhas...", "titulo")
    if not arquivos_trabalho:
        logger.log("  [AVISO] Nenhuma planilha de trabalho enviada.", "aviso")

    houve_erro = False
    arquivos_preparados = []
    for caminho in arquivos_trabalho:
        nome = os.path.basename(caminho)
        tipo = identificar_tipo(nome, TIPOS)
        if nome.upper().startswith("ESPOROTRICOSE"):
            tipo = "ESPOROTRICOSE"
        if nome.upper().startswith("RECOLHIMENTO"):
            tipo = "RECOLHIMENTO"
        if nome.upper().startswith("AMOSTRA_ANIMAIS"):
            tipo = "AMOSTRA_ANIMAIS"
        if nome.upper().startswith("BRI"):
            tipo = "BRI"
        if nome.upper().startswith("LIRAA_"):
            tipo = "LIRAA"
        if tipos_permitidos is not None and tipo not in tipos_permitidos:
            logger.log('Lote recusado: planilha não pertence ao setor.','erro')
            return False,[]
        if tipo is None:
            logger.log(f"\n  [IGNORADO] '{nome}' — prefixo não reconhecido.", "aviso")
            continue
        logger.log(f"\n  → {nome} ({tipo})")
        try:
            if tipo == "ESPOROTRICOSE":
                preparado = esporotricose_core.preparar_arquivo(
                    caminho, aceitar_legado=False
                )
            elif tipo == "RECOLHIMENTO":
                preparado = recolhimentos_core.preparar_arquivo(caminho)
            elif tipo == "AMOSTRA_ANIMAIS":
                preparado = amostras_animais_core.preparar_arquivo(caminho)
            elif tipo == "BRI":
                preparado = bri_core.preparar_arquivo(caminho)
            elif tipo == "LIRAA":
                from app_core import liraa_integracao
                preparado = liraa_integracao.ler_arquivo(caminho)
            else:
                preparado = preparar_arquivo(caminho, tipo, TIPOS[tipo], logger)
            if preparado is None:
                houve_erro = True
            else:
                arquivos_preparados.append((caminho, nome, tipo, preparado))
        except Exception as e:
            logger.log(f"  [ERRO] {nome}: {e}", "erro")
            logger.log(traceback.format_exc(), "erro")
            houve_erro = True

    conn = db_core.connect(banco_path)
    if tipos_permitidos is None or "LARVAS" in tipos_permitidos:
        auditar_larvas_sem_coleta(conn, larvas_origens, logger)

    sumario = []  # preview para tela de confirmação
    ids_visitas_auditadas = []
    esporotricose_core.ensure_schema(conn)
    amostras_animais_core.ensure_schema(conn)
    bri_core.ensure_schema(conn)
    pe_core.ensure_schema(conn)
    recolhimentos_core.ensure_schema(conn)

    if any(item[2] == "LIRAA" for item in arquivos_preparados):
        from app_core import liraa_laboratorio, liraa_integracao
        liraa_laboratorio.ensure_schema(conn)
        liraa_integracao.ensure_schema(conn)

    # FIX ETL-01: UMA transação para todos os arquivos — garante atomicidade total
    postgresql = _is_postgresql(conn)
    if postgresql:
        conn.rollback()
    conn.execute("BEGIN")
    if postgresql:
        livre = conn.execute("SELECT pg_try_advisory_xact_lock(?)", (1840364292,)).fetchone()[0]
        if not livre:
            conn.rollback()
            conn.close()
            logger.log("Outra importação Kobo está em andamento; tente novamente mais tarde.", "erro")
            return False, []
    transacao_abortada = False

    if antes_processar:
        try:
            antes_processar(conn)
        except Exception:
            conn.rollback();conn.close()
            logger.log('Envio alterado ou indisponível. Reabra e confira antes de aplicar.','erro')
            return False, []

    for caminho, nome, tipo, preparado in arquivos_preparados:
        try:
            # FIX ETL-02: processar_arquivo agora retorna contadores reais de inserção
            if tipo == "ESPOROTRICOSE":
                resultado = esporotricose_core.processar_arquivo(
                    caminho, conn, logger, agora_iso, dry_run=dry_run,
                    aceitar_legado=False, preparado=preparado
                )
            elif tipo == "RECOLHIMENTO":
                resultado = recolhimentos_core.processar_arquivo(
                    caminho, conn, logger, agora_iso, dry_run=dry_run,
                    preparado=preparado, schema_ready=True
                )
            elif tipo == "AMOSTRA_ANIMAIS":
                resultado = amostras_animais_core.processar_arquivo(
                    caminho, conn, logger, agora_iso, dry_run=dry_run,
                    preparado=preparado, schema_ready=True
                )
            elif tipo == "BRI":
                resultado = bri_core.processar_arquivo(
                    caminho, conn, logger, agora_iso, dry_run=dry_run,
                    preparado=preparado, schema_ready=True
                )
            elif tipo == "LIRAA":
                from app_core import liraa_integracao
                resultado = liraa_integracao.importar_lote(conn, preparado)
            else:
                resultado = processar_arquivo(
                    caminho, tipo, TIPOS[tipo], cfg_larvas, larvas, conn,
                    logger, agora_iso, dry_run=dry_run, preparado=preparado
                )
            if isinstance(resultado, dict):
                ok = resultado.get("ok", False)
                ids_visitas_auditadas.extend(resultado.get("ids_visitas_processadas") or [])
                if ok:
                    sumario.append({
                        "arquivo": nome,
                        "tipo": tipo,
                        "visitas_novas": resultado.get("visitas_novas", 0),
                        "visitas_atualizadas": resultado.get("visitas_atualizadas", 0),
                        "coletas_novas": resultado.get("coletas_novas", 0),
                        "animais_novos": resultado.get("animais_novos", 0),
                        "materiais_novos": resultado.get("materiais_novos", 0),
                        "resultados_novos": resultado.get("resultados_novos", 0),
                        **({campo: resultado.get(campo, 0) for campo in
                            ("edicoes_para_revisao", "pendencias_identidade", "reenvios_ignorados")}
                           if tipo == "LIRAA" else {}),
                    })
            else:
                ok = bool(resultado)
            if not ok:
                houve_erro = True
        except Exception as e:
            logger.log(f"  [ERRO] {nome}: {e}", "erro")
            logger.log(traceback.format_exc(), "erro")
            houve_erro = True
            if postgresql:
                conn.rollback()
                transacao_abortada = True
                break

    if larvas and not transacao_abortada:
        try:
            resultado_larvas = processar_larvas_em_coletas_existentes(larvas, conn, logger, agora_iso)
            if resultado_larvas.get("resultados_novos", 0) or (arquivos_larvas and not arquivos_trabalho):
                sumario.append({
                    "arquivo": ", ".join(os.path.basename(c) for c in arquivos_larvas) or "LARVAS",
                    "tipo": "LARVAS",
                    "visitas_novas": 0,
                    "coletas_novas": 0,
                    "animais_novos": 0,
                    "materiais_novos": 0,
                    "resultados_novos": resultado_larvas.get("resultados_novos", 0),
                })
        except Exception as e:
            logger.log(f"  [ERRO] LARVAS: {e}", "erro")
            logger.log(traceback.format_exc(), "erro")
            houve_erro = True
            if postgresql:
                conn.rollback()
                transacao_abortada = True

    # Verificar banco dentro da transação (mostra contagens reais mesmo no dry-run)
    if not transacao_abortada:
        logger.log("\n[4/5] Checando pendencias operacionais...", "titulo")
        if tipos_permitidos is None or "TB" in tipos_permitidos:
            auditar_pendencias_importacao(conn, logger, ids_visitas_auditadas)

        logger.log("\n[5/5] Verificando banco...", "titulo")
        cur = conn.cursor()
        for tabela in ["visitas", "visita_agentes", "depositos_inspecionados",
                       "tratamentos", "coletas", "resultados_laboratorio", "focos_positivos",
                       "esporotricose_visitas", "esporotricose_animais", "recolhimentos",
                       "amostras_animais", "bri_registros"]:
            ambiental=tabela in {'esporotricose_visitas','esporotricose_animais','amostras_animais'}
            if tipos_permitidos is not None and ambiental != ('ESPOROTRICOSE' in tipos_permitidos):continue
            cur.execute(f'SELECT COUNT(*) FROM "{tabela}"')
            qtd = cur.fetchone()[0]
            logger.log(f"  {tabela:<35} {qtd} registro(s)", "ok")
    else:
        logger.log(
            "\n[4/5] Lote interrompido e transacao PostgreSQL revertida.",
            "aviso",
        )

    # FIX ETL-01: commit ou rollback único — nunca ficam dados parciais
    if dry_run or houve_erro:
        if not transacao_abortada:
            conn.rollback()
        if dry_run:
            logger.log("\n[DRY-RUN] Simulação concluída. Banco não foi alterado.", "aviso")
        else:
            logger.log("\n[ATENÇÃO] Erros detectados. Rollback executado — banco não alterado.", "erro")
    else:
        if antes_confirmar:
            try:
                antes_confirmar(conn, sumario)
            except Exception:
                conn.rollback();conn.close()
                logger.log('Não foi possível confirmar o formulário e sua auditoria. Nada foi gravado.','erro')
                return False, []
        conn.commit()
        logger.log("\n✓ Dados gravados com sucesso.", "ok")

    conn.close()

    if houve_erro:
        logger.log("\n[ATENÇÃO] Um ou mais arquivos tiveram erros.", "aviso")
    else:
        logger.log("\n✓ Processamento concluído sem erros.", "ok")

    if not dry_run and not houve_erro:
        logger.log("\nConsolidados Excel não foram gerados automaticamente.", "aviso")
        logger.log("Use a opção 'Gerar consolidados' quando quiser atualizar os arquivos.", "aviso")
        logger.log("\n" + "=" * 54, "titulo")
        logger.log("  CONCLUÍDO", "titulo")
        logger.log("=" * 54, "titulo")

    return (not houve_erro), sumario
