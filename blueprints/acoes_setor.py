from collections import Counter, defaultdict
from datetime import datetime
import io
import json
import mimetypes
import os
from pathlib import Path
import shutil
import unicodedata
import uuid
import zipfile
from contextlib import closing

from flask import Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, send_file, url_for
from werkzeug.utils import secure_filename

from app_core import audit, acoes_instituicoes as instituicoes
from app_core import auth as auth_core
from app_core import blueprint_helpers as bh
from app_core import db as db_core


bp = Blueprint("acoes_setor", __name__)
login_required = auth_core.login_required
nivel_min = bh.nivel_min

TIPOS_ACAO = {
    "educativa": "Ação educativa / palestra",
    "limpeza": "Ação de limpeza / mutirão",
    "vistoria": "Vistoria / atendimento técnico",
    "reuniao": "Reunião / planejamento",
    "outro": "Outro",
}
PERIODOS_ACAO = {
    "manha": "Manhã",
    "tarde": "Tarde",
    "integral": "Dia inteiro",
    "nao_informado": "Não informado",
}
SITUACOES_ACAO = {
    "realizada": "Realizada",
    "em_acompanhamento": "Em acompanhamento",
    "planejada": "Planejada",
    "cancelada": "Cancelada",
}
TIPOS_ATIVIDADE_REALIZADA = {
    "palestra": "Palestra",
    "teatro_educativo": "Teatro Educativo",
    "exposicao": "Exposição",
    "oficina": "Oficina",
    "conversa_educativa": "Conversa Educativa",
    "outro": "Outro",
}
PUBLICOS_ALVO = {
    "educacao_infantil": "Educação Infantil",
    "funcionarios": "Funcionários",
    "ensino_fundamental": "Ensino Fundamental",
    "comunidade_escolar": "Comunidade Escolar",
    "professores": "Professores",
    "outro": "Outro",
}
RECURSOS_UTILIZADOS = {
    "banner": "Banner",
    "fantasias": "Fantasias",
    "cartazes": "Cartazes",
    "material_trabalho_demonstrativo": "Material de trabalho demonstrativo",
    "videos_imagens_midia_digital": "Vídeos/Imagens/Mídia digital",
    "maquete": "Maquete",
    "outros": "Outros",
}
ANEXO_EXTENSOES = {
    ".jpg", ".jpeg", ".png", ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".txt",
    ".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v", ".3gp",
}
ANEXO_VIDEO_EXTENSOES = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v", ".3gp"}
ANEXO_MAX_BYTES = 200 * 1024 * 1024

ACOES_SETOR_COLUNAS = (
    "id_acao", "tipo", "situacao", "data", "data_fim", "periodo",
    "hora_inicio", "hora_fim", "caso", "localidade", "endereco", "local",
    "publico_aproximado", "tipo_atividade_realizada", "publico_alvo",
    "recurso_utilizado", "tema", "contexto", "resultados", "parceiros",
    "coordenadas", "observacoes", "criado_por", "criado_em", "atualizado_em",
)


def _acoes_setor_table_sql(nome="acoes_setor", if_not_exists=True):
    prefixo = "CREATE TABLE IF NOT EXISTS" if if_not_exists else "CREATE TABLE"
    tipos = ",".join(f"'{codigo}'" for codigo in TIPOS_ACAO)
    situacoes = ",".join(f"'{codigo}'" for codigo in SITUACOES_ACAO)
    return f"""
        {prefixo} {nome} (
            id_acao INTEGER PRIMARY KEY AUTOINCREMENT,
            tipo TEXT NOT NULL CHECK(tipo IN ({tipos})),
            situacao TEXT NOT NULL DEFAULT 'realizada'
                CHECK(situacao IN ({situacoes})),
            data TEXT NOT NULL,
            data_fim TEXT,
            periodo TEXT,
            hora_inicio TEXT,
            hora_fim TEXT,
            caso TEXT,
            localidade TEXT,
            endereco TEXT,
            local TEXT,
            publico_aproximado INTEGER,
            tipo_atividade_realizada TEXT,
            publico_alvo TEXT,
            recurso_utilizado TEXT,
            tema TEXT,
            contexto TEXT,
            resultados TEXT,
            parceiros TEXT,
            coordenadas TEXT,
            observacoes TEXT,
            criado_por TEXT,
            criado_em TEXT NOT NULL,
            atualizado_em TEXT
        )
    """


def _migrar_tabela_acoes_setor(conn):
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='acoes_setor'"
    ).fetchone()
    if not row:
        conn.execute(_acoes_setor_table_sql())
        return

    sql_atual = (row["sql"] if hasattr(row, "keys") else row[0]) or ""
    colunas_atuais = _table_cols(conn, "acoes_setor")
    precisa_recriar = (
        "'vistoria'" not in sql_atual
        or "'reuniao'" not in sql_atual
        or "'outro'" not in sql_atual
        or "'em_acompanhamento'" not in sql_atual
    )
    if not precisa_recriar:
        return

    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DROP TABLE IF EXISTS acoes_setor_nova")
        conn.execute(_acoes_setor_table_sql("acoes_setor_nova", if_not_exists=False))
        comuns = [coluna for coluna in ACOES_SETOR_COLUNAS if coluna in colunas_atuais]
        colunas_sql = ", ".join(comuns)
        conn.execute(
            f"INSERT INTO acoes_setor_nova ({colunas_sql}) "
            f"SELECT {colunas_sql} FROM acoes_setor"
        )
        conn.execute("DROP TABLE acoes_setor")
        conn.execute("ALTER TABLE acoes_setor_nova RENAME TO acoes_setor")
        erros_fk = conn.execute("PRAGMA foreign_key_check").fetchall()
        if erros_fk:
            raise RuntimeError(
                "A migração de ações e atendimentos deixaria vínculos inválidos."
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def _table_cols(conn, table):
    return {
        row["name"] if hasattr(row, "keys") else row[1]
        for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
    }


def ensure_schema(conn=None):
    fechar = False
    if conn is None:
        if not db_core.is_sqlite(bh.db_target()):
            return
        conn = bh.get_db()
        fechar = True
    elif getattr(conn, "backend", "sqlite") != "sqlite":
        return
    try:
        _migrar_tabela_acoes_setor(conn)
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS acoes_setor_agentes (
            id_acao INTEGER NOT NULL REFERENCES acoes_setor(id_acao) ON DELETE CASCADE,
            id_agente INTEGER NOT NULL REFERENCES agentes(id_agente),
            PRIMARY KEY (id_acao, id_agente)
        );
        CREATE TABLE IF NOT EXISTS acoes_setor_anexos (
            id_anexo INTEGER PRIMARY KEY AUTOINCREMENT,
            id_acao INTEGER NOT NULL REFERENCES acoes_setor(id_acao) ON DELETE CASCADE,
            nome_original TEXT NOT NULL,
            nome_arquivo TEXT NOT NULL,
            caminho_rel TEXT NOT NULL,
            mime_type TEXT,
            tamanho INTEGER NOT NULL DEFAULT 0,
            restrito INTEGER NOT NULL DEFAULT 0 CHECK(restrito IN (0,1)),
            criado_por TEXT,
            criado_em TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_acoes_setor_data ON acoes_setor(data);
        CREATE INDEX IF NOT EXISTS idx_acoes_setor_tipo ON acoes_setor(tipo);
        CREATE INDEX IF NOT EXISTS idx_acoes_setor_situacao ON acoes_setor(situacao);
        CREATE INDEX IF NOT EXISTS idx_acoes_setor_caso ON acoes_setor(caso);
        CREATE INDEX IF NOT EXISTS idx_acoes_setor_localidade ON acoes_setor(localidade);
        CREATE INDEX IF NOT EXISTS idx_acoes_setor_agente ON acoes_setor_agentes(id_agente);
        CREATE INDEX IF NOT EXISTS idx_acoes_setor_anexo_acao ON acoes_setor_anexos(id_acao);
        """)
        cols = _table_cols(conn, "acoes_setor")
        colunas_texto = (
            "data_fim", "periodo", "caso", "tipo_atividade_realizada",
            "publico_alvo", "recurso_utilizado", "resultados", "parceiros",
            "equipamento_uid", "responsavel_nome", "responsavel_cargo",
        )
        for coluna in colunas_texto:
            if coluna not in cols:
                conn.execute(f"ALTER TABLE acoes_setor ADD COLUMN {coluna} TEXT")
        if "situacao" not in cols:
            conn.execute(
                "ALTER TABLE acoes_setor ADD COLUMN situacao TEXT "
                "NOT NULL DEFAULT 'realizada'"
            )
        anexos_cols = _table_cols(conn, "acoes_setor_anexos")
        if "restrito" not in anexos_cols:
            conn.execute(
                "ALTER TABLE acoes_setor_anexos ADD COLUMN restrito INTEGER "
                "NOT NULL DEFAULT 0 CHECK(restrito IN (0,1))"
            )
        conn.execute(
            """CREATE INDEX IF NOT EXISTS idx_acoes_setor_anexo_restrito
               ON acoes_setor_anexos(restrito, id_acao)"""
        )
        conn.execute("""CREATE TABLE IF NOT EXISTS acs_catalogo (
            acs_codigo TEXT PRIMARY KEY,nome TEXT NOT NULL,atualizado_em TEXT NOT NULL)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS acoes_setor_acs (
            id_acao INTEGER NOT NULL REFERENCES acoes_setor(id_acao) ON DELETE CASCADE,
            acs_codigo TEXT NOT NULL REFERENCES acs_catalogo(acs_codigo),
            PRIMARY KEY(id_acao,acs_codigo))""")
        conn.commit()
    finally:
        if fechar:
            conn.close()


def _normaliza_busca(value):
    texto = unicodedata.normalize("NFD", str(value or ""))
    return "".join(ch for ch in texto if unicodedata.category(ch) != "Mn").casefold()


def _parse_data(value):
    texto = str(value or "").strip()
    if not texto:
        raise ValueError("Informe a data inicial do registro.")
    try:
        datetime.strptime(texto[:10], "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError("Data inválida.") from exc
    return texto[:10]


def _parse_data_fim(value, data_inicio):
    texto = str(value or "").strip()
    if not texto:
        return None
    data_fim = _parse_data(texto)
    if data_fim < data_inicio:
        raise ValueError("A data final não pode ser anterior à data inicial.")
    return data_fim


def _parse_hora(value):
    texto = str(value or "").strip()
    if not texto:
        return None
    try:
        datetime.strptime(texto[:5], "%H:%M")
    except ValueError as exc:
        raise ValueError("Horário inválido.") from exc
    return texto[:5]


def _parse_periodo(value):
    periodo = str(value or "").strip().lower()
    if periodo not in PERIODOS_ACAO:
        raise ValueError("Informe o período do registro.")
    return periodo


def _parse_situacao(value):
    situacao = str(value or "realizada").strip().lower()
    if situacao not in SITUACOES_ACAO:
        raise ValueError("Situação do registro inválida.")
    return situacao


def _parse_publico(value):
    if value in (None, ""):
        return None
    try:
        numero = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Público aproximado inválido.") from exc
    if numero < 0:
        raise ValueError("Público aproximado não pode ser negativo.")
    return numero


def _parse_agentes(value):
    ids = []
    for item in value or []:
        try:
            id_agente = int(item)
        except (TypeError, ValueError):
            continue
        if id_agente > 0 and id_agente not in ids:
            ids.append(id_agente)
    return ids


def _parse_multi(value, opcoes, label):
    if value in (None, ""):
        return []
    if isinstance(value, str):
        raw = [item.strip() for item in value.split(",")]
    else:
        raw = value
    selecionados = []
    for item in raw or []:
        codigo = str(item or "").strip()
        if not codigo:
            continue
        if codigo not in opcoes:
            raise ValueError(f"{label} inválido.")
        if codigo not in selecionados:
            selecionados.append(codigo)
    return selecionados


def _multi_db(value):
    return json.dumps(value or [], ensure_ascii=False)


def _multi_from_db(value):
    if not value:
        return []
    try:
        dados = json.loads(value)
    except (TypeError, ValueError):
        dados = [item.strip() for item in str(value).split(",")]
    return [str(item) for item in dados if str(item or "").strip()]


def _labels(codigos, opcoes):
    return [opcoes.get(codigo, codigo) for codigo in codigos if codigo in opcoes or codigo]


def _usuario_admin():
    usuario = bh.usuario_atual() or {}
    return usuario.get("nivel") in {"admin", "superadmin"}


def _restrito_form_value(value):
    return str(value or "").strip().lower() in {"1", "true", "yes", "on", "sim"}


def _acao_payload(dados):
    tipo = (dados.get("tipo") or "").strip()
    if tipo not in TIPOS_ACAO:
        raise ValueError("Tipo de registro inválido.")
    educativa = tipo == "educativa"
    data_inicio = _parse_data(dados.get("data"))
    payload = {
        "tipo": tipo,
        "situacao": _parse_situacao(dados.get("situacao")),
        "data": data_inicio,
        "data_fim": _parse_data_fim(dados.get("data_fim"), data_inicio),
        "periodo": _parse_periodo(dados.get("periodo")),
        "hora_inicio": _parse_hora(dados.get("hora_inicio")),
        "hora_fim": _parse_hora(dados.get("hora_fim")),
        "caso": (dados.get("caso") or "").strip() or None,
        "localidade": (dados.get("localidade") or "").strip() or None,
        "endereco": (dados.get("endereco") or "").strip() or None,
        "local": (dados.get("local") or "").strip() or None,
        "publico_aproximado": _parse_publico(dados.get("publico_aproximado")),
        "tipo_atividade_realizada": (
            _parse_multi(dados.get("tipo_atividade_realizada"), TIPOS_ATIVIDADE_REALIZADA, "Tipo de atividade realizada")
            if educativa else []
        ),
        "publico_alvo": _parse_multi(dados.get("publico_alvo"), PUBLICOS_ALVO, "Público alvo") if educativa else [],
        "recurso_utilizado": _parse_multi(dados.get("recurso_utilizado"), RECURSOS_UTILIZADOS, "Recurso utilizado") if educativa else [],
        "tema": (dados.get("tema") or "").strip() or None,
        "contexto": (dados.get("contexto") or "").strip() or None,
        "resultados": (dados.get("resultados") or "").strip() or None,
        "parceiros": (dados.get("parceiros") or "").strip() or None,
        "coordenadas": (dados.get("coordenadas") or "").strip() or None,
        "observacoes": (dados.get("observacoes") or "").strip() or None,
        "agentes": _parse_agentes(dados.get("agentes")),
    }
    for campo in ("equipamento_uid", "responsavel_nome", "responsavel_cargo"):
        if campo in dados:
            valor = dados[campo]
            if valor is not None and not isinstance(valor, str):
                raise ValueError("Informe um valor de texto para a instituição.")
            valor = (valor or "").strip()
            if len(valor) > 160:
                raise ValueError("O campo da instituição excede 160 caracteres.")
            payload[campo] = valor or None
    if "acs" in dados:
        acs = dados["acs"]
        if not isinstance(acs, list) or len(acs) > 500 or any(not isinstance(c, str) or len(c) > 120 for c in acs):
            raise ValueError("Selecione ACS válidos do catálogo.")
        payload["acs"] = sorted(set(acs))
    if payload["hora_inicio"] and payload["hora_fim"]:
        inicio = datetime.fromisoformat(f"{payload['data']}T{payload['hora_inicio']}")
        fim = datetime.fromisoformat(f"{payload['data_fim'] or payload['data']}T{payload['hora_fim']}")
        if fim < inicio:
            raise ValueError("O término não pode ser anterior ao início. Informe a data final se a atividade terminar em outro dia.")
    return payload


def _acao_dict(row):
    item = db_core.serialize_row(row)
    item["tipo_label"] = TIPOS_ACAO.get(item.get("tipo"), item.get("tipo") or "")
    item["situacao_label"] = SITUACOES_ACAO.get(
        item.get("situacao") or "realizada",
        item.get("situacao") or "",
    )
    item["periodo_label"] = PERIODOS_ACAO.get(item.get("periodo") or "", item.get("periodo") or "")
    item["tipo_atividade_realizada"] = _multi_from_db(item.get("tipo_atividade_realizada"))
    item["publico_alvo"] = _multi_from_db(item.get("publico_alvo"))
    item["recurso_utilizado"] = _multi_from_db(item.get("recurso_utilizado"))
    item["tipo_atividade_realizada_labels"] = _labels(item["tipo_atividade_realizada"], TIPOS_ATIVIDADE_REALIZADA)
    item["publico_alvo_labels"] = _labels(item["publico_alvo"], PUBLICOS_ALVO)
    item["recurso_utilizado_labels"] = _labels(item["recurso_utilizado"], RECURSOS_UTILIZADOS)
    item["agentes"] = [
        {"id_agente": int(x.split(":", 1)[0]), "nome": x.split(":", 1)[1]}
        for x in (item.pop("agentes_raw") or "").split("|")
        if ":" in x
    ]
    item["agentes"].sort(
        key=lambda agente: (
            _normaliza_busca(agente["nome"]),
            agente["id_agente"],
        )
    )
    item["agentes_nomes"] = ", ".join(a["nome"] for a in item["agentes"])
    return item


def _agentes_aggregate_sql():
    expression = "CAST(ag.id_agente AS TEXT) || ':' || ag.nome"
    if db_core.is_sqlite(bh.db_target()):
        return f"GROUP_CONCAT({expression}, '|')"
    return f"string_agg({expression}, '|' ORDER BY ag.nome, ag.id_agente)"


def _base_query():
    filtro_anexos = "" if _usuario_admin() else " AND COALESCE(ax.restrito,0)=0"
    agentes_aggregate = _agentes_aggregate_sql()
    return f"""
        SELECT a.*,
               (SELECT COUNT(*)
                  FROM acoes_setor_anexos ax
                 WHERE ax.id_acao=a.id_acao{filtro_anexos}) AS total_anexos,
               {agentes_aggregate} AS agentes_raw
          FROM acoes_setor a
          LEFT JOIN acoes_setor_agentes aa ON aa.id_acao = a.id_acao
          LEFT JOIN agentes ag ON ag.id_agente = aa.id_agente
    """


def _consultar_acoes(args):
    params = []
    where = []
    tipo = (args.get("tipo") or "").strip()
    situacao = (args.get("situacao") or "").strip()
    periodo = (args.get("periodo") or "").strip()
    localidade = (args.get("localidade") or "").strip()
    caso = (args.get("caso") or "").strip()
    id_agente = (args.get("id_agente") or "").strip()
    data_inicio = (args.get("data_inicio") or "").strip()[:10]
    data_fim = (args.get("data_fim") or "").strip()[:10]
    ano = (args.get("ano") or "").strip()
    busca = (args.get("busca") or "").strip()
    ordem = (args.get("ordem") or "recentes").strip()

    if tipo in TIPOS_ACAO:
        where.append("a.tipo=?")
        params.append(tipo)
    if situacao in SITUACOES_ACAO:
        where.append("a.situacao=?")
        params.append(situacao)
    if periodo in PERIODOS_ACAO:
        where.append("a.periodo=?")
        params.append(periodo)
    if localidade:
        where.append("a.localidade=?")
        params.append(localidade)
    if caso:
        where.append("a.caso=?")
        params.append(caso)
    if id_agente.isdigit():
        where.append(
            """EXISTS (
                SELECT 1 FROM acoes_setor_agentes af
                 WHERE af.id_acao=a.id_acao AND af.id_agente=?
            )"""
        )
        params.append(int(id_agente))
    if data_inicio:
        where.append("substr(COALESCE(a.data_fim,a.data),1,10)>=?")
        params.append(data_inicio)
    if data_fim:
        where.append("substr(a.data,1,10)<=?")
        params.append(data_fim)
    if ano:
        where.append("substr(a.data, 1, 4)=?")
        params.append(ano[:4])

    sql = _base_query()
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " GROUP BY a.id_acao"
    if ordem == "antigas":
        sql += " ORDER BY a.data, COALESCE(a.hora_inicio,''), a.id_acao"
    elif ordem == "localidade":
        sql += " ORDER BY COALESCE(a.localidade,''), a.data DESC, a.id_acao DESC"
    elif ordem == "tipo":
        sql += " ORDER BY a.tipo, a.data DESC, a.id_acao DESC"
    elif ordem == "publico":
        sql += " ORDER BY COALESCE(a.publico_aproximado,0) DESC, a.data DESC"
    else:
        sql += " ORDER BY a.data DESC, COALESCE(a.hora_inicio,'') DESC, a.id_acao DESC"

    registros = _carregar_acs([_acao_dict(row) for row in bh.q(sql, params)])
    if busca:
        termos = [_normaliza_busca(t) for t in busca.split() if t.strip()]
        registros = [
            registro for registro in registros
            if all(
                termo in _normaliza_busca(
                    " ".join(str(registro.get(campo) or "") for campo in (
                        "tipo_label", "data", "localidade", "endereco", "local",
                        "tema", "caso", "contexto", "resultados", "parceiros",
                        "coordenadas", "observacoes", "agentes_nomes",
                        "situacao_label", "periodo_label",
                        "tipo_atividade_realizada_labels",
                        "publico_alvo_labels", "recurso_utilizado_labels",
                    ))
                )
                for termo in termos
            )
        ]
    return registros


def _data_br(valor):
    try:
        return datetime.strptime(str(valor or "")[:10], "%Y-%m-%d").strftime("%d/%m/%Y")
    except ValueError:
        return str(valor or "")


def _anexos_relatorio(ids_acoes):
    ids = sorted({int(item) for item in ids_acoes if int(item) > 0})
    agrupados = defaultdict(list)
    if not ids:
        return agrupados
    admin = _usuario_admin()
    placeholders = ",".join("?" for _ in ids)
    restricao = "" if admin else " AND COALESCE(restrito,0)=0"
    rows = bh.q(
        f"""SELECT *
              FROM acoes_setor_anexos
             WHERE id_acao IN ({placeholders}){restricao}
             ORDER BY id_acao, criado_em, id_anexo""",
        ids,
    )
    base = _anexos_base_dir()
    for row in rows:
        item = _anexo_dict(row, admin)
        caminho = (base / item["caminho_rel"]).resolve()
        if (base not in caminho.parents and caminho != base) or not caminho.is_file():
            continue
        item["eh_imagem"] = (item.get("mime_type") or "").startswith("image/")
        agrupados[int(item["id_acao"])].append(item)
    return agrupados


def _resumo_relatorio(registros):
    por_tipo = Counter(item.get("tipo") or "outro" for item in registros)
    publico_tipo = Counter()
    por_situacao = Counter(item.get("situacao") or "realizada" for item in registros)
    por_localidade = Counter(item.get("localidade") or "Não informada" for item in registros)
    localidades_informadas = {
        item["localidade"] for item in registros if item.get("localidade")
    }
    por_mes = Counter()
    servidores = set()
    for item in registros:
        publico_tipo[item.get("tipo") or "outro"] += int(item.get("publico_aproximado") or 0)
        data = str(item.get("data") or "")
        if len(data) >= 7:
            por_mes[f"{data[5:7]}/{data[:4]}"] += 1
        servidores.update(agente["nome"] for agente in item.get("agentes") or [])
    return {
        "total": len(registros),
        "publico": sum(int(item.get("publico_aproximado") or 0) for item in registros),
        "anexos": sum(len(item.get("anexos_relatorio") or []) for item in registros),
        "imagens": sum(len(item.get("imagens_relatorio") or []) for item in registros),
        "localidades": len(localidades_informadas),
        "servidores": len(servidores),
        "por_tipo": [
            {
                "codigo": codigo,
                "label": TIPOS_ACAO[codigo],
                "total": por_tipo[codigo],
                "publico": publico_tipo[codigo],
            }
            for codigo in TIPOS_ACAO if por_tipo[codigo]
        ],
        "por_situacao": [
            {"label": SITUACOES_ACAO[codigo], "total": por_situacao[codigo]}
            for codigo in SITUACOES_ACAO if por_situacao[codigo]
        ],
        "por_localidade": [
            {"label": label, "total": total}
            for label, total in sorted(
                por_localidade.items(),
                key=lambda item: (-item[1], item[0].casefold()),
            )
        ],
        "por_mes": [
            {"label": label, "total": total}
            for label, total in sorted(
                por_mes.items(),
                key=lambda item: (item[0][3:], item[0][:2]),
            )
        ],
    }


def _filtros_relatorio(args):
    itens = []
    mapas = (
        ("tipo", "Tipo", TIPOS_ACAO),
        ("situacao", "Situação", SITUACOES_ACAO),
        ("periodo", "Período", PERIODOS_ACAO),
    )
    for campo, label, opcoes in mapas:
        valor = (args.get(campo) or "").strip()
        if valor in opcoes:
            itens.append(f"{label}: {opcoes[valor]}")
    campos_texto = (
        ("localidade", "Localidade"),
        ("caso", "Caso / acompanhamento"),
        ("busca", "Pesquisa"),
    )
    for campo, label in campos_texto:
        valor = (args.get(campo) or "").strip()
        if valor:
            itens.append(f"{label}: {valor}")
    data_inicio = (args.get("data_inicio") or "").strip()[:10]
    data_fim = (args.get("data_fim") or "").strip()[:10]
    if data_inicio:
        itens.append(f"Data inicial: {_data_br(data_inicio)}")
    if data_fim:
        itens.append(f"Data final: {_data_br(data_fim)}")
    id_agente = (args.get("id_agente") or "").strip()
    if id_agente.isdigit():
        agente = bh.q1("SELECT nome FROM agentes WHERE id_agente=?", (int(id_agente),))
        if agente:
            itens.append(f"Servidor: {agente['nome']}")
    return itens or ["Todos os registros"]


def _salvar_agentes(conn, id_acao, agentes):
    conn.execute("DELETE FROM acoes_setor_agentes WHERE id_acao=?", (id_acao,))
    for id_agente in agentes:
        conn.execute(
            """INSERT INTO acoes_setor_agentes (id_acao, id_agente)
               VALUES (?, ?) ON CONFLICT DO NOTHING""",
            (id_acao, id_agente),
        )


def _carregar_acs(registros):
    por_id = {item["id_acao"]: item for item in registros if "equipamento_uid" in item}
    for item in por_id.values():
        item["acs"] = []
    ids = list(por_id)
    for inicio in range(0, len(ids), 500):
        lote = ids[inicio:inicio + 500]
        for row in bh.q(f"""SELECT v.id_acao,c.acs_codigo,c.nome FROM acoes_setor_acs v
                            JOIN acs_catalogo c ON c.acs_codigo=v.acs_codigo
                            WHERE v.id_acao IN ({','.join('?' for _ in lote)}) ORDER BY c.nome,c.acs_codigo""", lote):
            por_id[row["id_acao"]]["acs"].append({"acs_codigo":row["acs_codigo"], "nome":row["nome"]})
    return registros


def _salvar_instituicao(conn, id_acao, payload):
    if "equipamento_uid" in payload and payload["equipamento_uid"]:
        equipamentos, aliases = instituicoes.catalogo(bh.db_target(), current_app.config["BASE_DIR"])
        uid = payload["equipamento_uid"]
        item = equipamentos.get(aliases.get(uid, uid))
        if not item:
            raise ValueError("Equipamento indisponível.")
        instituicoes.registrar_equipamento(conn, item)
        payload["equipamento_uid"] = item["uid"]
    campos = [c for c in ("equipamento_uid", "responsavel_nome", "responsavel_cargo") if c in payload]
    if campos:
        conn.execute(f"UPDATE acoes_setor SET {','.join(c+'=?' for c in campos)} WHERE id_acao=?",
                     (*[payload[c] for c in campos], id_acao))
    if "acs" in payload:
        for codigo in payload["acs"]:
            if not conn.execute("SELECT 1 FROM acs_catalogo WHERE acs_codigo=?", (codigo,)).fetchone():
                raise ValueError("ACS indisponível no catálogo.")
        conn.execute("DELETE FROM acoes_setor_acs WHERE id_acao=?", (id_acao,))
        conn.executemany("INSERT INTO acoes_setor_acs(id_acao,acs_codigo) VALUES (?,?)",
                         [(id_acao, codigo) for codigo in payload["acs"]])


def _criar_acao(conn, payload, usuario_nome):
    agora = datetime.now().isoformat(timespec="seconds")
    id_acao = db_core.insert_and_get_id(
        conn,
        """INSERT INTO acoes_setor
           (tipo, situacao, data, data_fim, periodo, hora_inicio, hora_fim,
            caso, localidade, endereco, local,
            publico_aproximado, tipo_atividade_realizada, publico_alvo, recurso_utilizado,
            tema, contexto, resultados, parceiros, coordenadas, observacoes,
            criado_por, criado_em, atualizado_em)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            payload["tipo"],
            payload["situacao"],
            payload["data"],
            payload["data_fim"],
            payload["periodo"],
            payload["hora_inicio"],
            payload["hora_fim"],
            payload["caso"],
            payload["localidade"],
            payload["endereco"],
            payload["local"],
            payload["publico_aproximado"],
            _multi_db(payload["tipo_atividade_realizada"]),
            _multi_db(payload["publico_alvo"]),
            _multi_db(payload["recurso_utilizado"]),
            payload["tema"],
            payload["contexto"],
            payload["resultados"],
            payload["parceiros"],
            payload["coordenadas"],
            payload["observacoes"],
            usuario_nome,
            agora,
            agora,
        ),
        "id_acao",
    )
    _salvar_agentes(conn, id_acao, payload["agentes"])
    _salvar_instituicao(conn, id_acao, payload)
    return id_acao


def _anexos_base_dir():
    base = Path(current_app.config["ANEXOS_DIR"]).resolve()
    base.mkdir(parents=True, exist_ok=True)
    return base


def _acao_anexos_dir(id_acao, data=None):
    ano = str(data or datetime.now().year)[:4]
    caminho = _anexos_base_dir() / "acoes_setor" / ano / str(id_acao).zfill(6)
    caminho.mkdir(parents=True, exist_ok=True)
    return caminho


def _path_anexo(caminho_rel):
    base = _anexos_base_dir()
    caminho = (base / caminho_rel).resolve()
    if base not in caminho.parents and caminho != base:
        abort(404)
    return caminho


def _anexo_dict(row, pode_gerenciar_restritos=None):
    item = db_core.serialize_row(row)
    item["restrito"] = bool(item.get("restrito"))
    if pode_gerenciar_restritos is None:
        pode_gerenciar_restritos = _usuario_admin()
    item["pode_gerenciar_restritos"] = pode_gerenciar_restritos
    item["url_download"] = f"/acoes-setor/anexos/{item['id_anexo']}/download"
    item["url_visualizar"] = f"/acoes-setor/anexos/{item['id_anexo']}/download?inline=1"
    mime_type = item.get("mime_type") or ""
    item["eh_previa"] = mime_type.startswith("image/") or mime_type.startswith("video/") or mime_type == "application/pdf"
    tipo_acao = item.get("acao_tipo")
    if tipo_acao:
        item["acao_tipo_label"] = TIPOS_ACAO.get(tipo_acao, tipo_acao)
    if item.get("acao_periodo"):
        item["acao_periodo_label"] = PERIODOS_ACAO.get(
            item["acao_periodo"], item["acao_periodo"]
        )
    if (
        item.get("acao_tema")
        or item.get("acao_caso")
        or item.get("acao_local")
        or item.get("acao_localidade")
    ):
        item["acao_titulo"] = (
            item.get("acao_tema")
            or item.get("acao_caso")
            or item.get("acao_local")
            or item.get("acao_localidade")
        )
    return item


def _listar_anexos(id_acao):
    admin = _usuario_admin()
    restricao = "" if admin else " AND COALESCE(restrito,0)=0"
    return [
        _anexo_dict(row, admin) for row in bh.q(
            f"""SELECT * FROM acoes_setor_anexos
                WHERE id_acao=?{restricao}
                ORDER BY criado_em DESC, id_anexo DESC""",
            (id_acao,),
        )
    ]


def _listar_anexos_galeria():
    params = []
    where = []
    tipo_acao = (request.args.get("tipo_acao") or "").strip()
    ano = (request.args.get("ano") or "").strip()
    tipo_arquivo = (request.args.get("tipo_arquivo") or "").strip()
    localidade = (request.args.get("localidade") or "").strip()
    caso = (request.args.get("caso") or "").strip()
    id_agente = (request.args.get("id_agente") or "").strip()
    data_inicio = (request.args.get("data_inicio") or "").strip()[:10]
    data_fim = (request.args.get("data_fim") or "").strip()[:10]
    busca = (request.args.get("busca") or "").strip()
    admin = _usuario_admin()
    if not admin:
        where.append("COALESCE(an.restrito,0)=0")
    if tipo_acao in TIPOS_ACAO:
        where.append("a.tipo=?")
        params.append(tipo_acao)
    if ano:
        where.append("substr(a.data, 1, 4)=?")
        params.append(ano[:4])
    if localidade:
        where.append("a.localidade=?")
        params.append(localidade)
    if caso:
        where.append("a.caso=?")
        params.append(caso)
    if id_agente.isdigit():
        where.append(
            """EXISTS (
                SELECT 1 FROM acoes_setor_agentes af
                 WHERE af.id_acao=a.id_acao AND af.id_agente=?
            )"""
        )
        params.append(int(id_agente))
    if data_inicio:
        where.append("substr(COALESCE(a.data_fim,a.data),1,10)>=?")
        params.append(data_inicio)
    if data_fim:
        where.append("substr(a.data,1,10)<=?")
        params.append(data_fim)
    if tipo_arquivo == "imagem":
        where.append("an.mime_type LIKE 'image/%'")
    elif tipo_arquivo == "video":
        video_like = " OR ".join(["lower(an.nome_original) LIKE ?"] * len(ANEXO_VIDEO_EXTENSOES))
        where.append(f"(an.mime_type LIKE 'video/%' OR {video_like})")
        params.extend([f"%{ext}" for ext in sorted(ANEXO_VIDEO_EXTENSOES)])
    elif tipo_arquivo == "pdf":
        where.append("an.mime_type='application/pdf'")
    elif tipo_arquivo == "documento":
        where.append("an.mime_type NOT LIKE 'image/%' AND an.mime_type NOT LIKE 'video/%' AND an.mime_type<>'application/pdf'")
    sql = """
        SELECT an.*,
               a.data AS acao_data,
               a.tipo AS acao_tipo,
               a.localidade AS acao_localidade,
               a.local AS acao_local,
               a.tema AS acao_tema,
               a.caso AS acao_caso,
               a.observacoes AS acao_observacoes,
               a.periodo AS acao_periodo
          FROM acoes_setor_anexos an
          JOIN acoes_setor a ON a.id_acao=an.id_acao
    """
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY a.data DESC, an.criado_em DESC, an.id_anexo DESC"
    anexos = [_anexo_dict(row, admin) for row in bh.q(sql, params)]
    if busca:
        termos = [_normaliza_busca(t) for t in busca.split() if t.strip()]
        anexos = [
            item for item in anexos
            if all(
                termo in _normaliza_busca(" ".join(str(item.get(c) or "") for c in (
                    "nome_original", "mime_type", "acao_tipo_label", "acao_data",
                    "acao_localidade", "acao_local", "acao_tema", "acao_caso",
                    "acao_observacoes",
                )))
                for termo in termos
            )
        ]
    return anexos


def _zip_anexos(id_acao, rows):
    buffer = io.BytesIO()
    usados = set()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for row in rows:
            caminho = _path_anexo(row["caminho_rel"])
            if not caminho.exists() or not caminho.is_file():
                continue
            nome = secure_filename(row["nome_original"] or row["nome_arquivo"] or caminho.name) or caminho.name
            base, ext = os.path.splitext(nome)
            candidato = nome
            idx = 2
            while candidato.casefold() in usados:
                candidato = f"{base}_{idx}{ext}"
                idx += 1
            usados.add(candidato.casefold())
            zf.write(caminho, candidato)
    if not usados:
        return None
    buffer.seek(0)
    return send_file(
        buffer,
        mimetype="application/zip",
        as_attachment=True,
        download_name=f"acao_{str(id_acao).zfill(6)}_anexos.zip",
        max_age=0,
    )


def _validar_upload_anexo(arquivo):
    nome_original = arquivo.filename or ""
    nome_seguro = secure_filename(nome_original)
    if not nome_seguro:
        return None, "Nome de arquivo inválido."
    ext = Path(nome_seguro).suffix.lower()
    if ext not in ANEXO_EXTENSOES:
        return None, "Tipo de arquivo não permitido."
    pos = arquivo.stream.tell()
    arquivo.stream.seek(0, os.SEEK_END)
    tamanho = arquivo.stream.tell()
    arquivo.stream.seek(pos)
    if tamanho <= 0:
        return None, "Arquivo vazio."
    if tamanho > ANEXO_MAX_BYTES:
        return None, "Arquivo maior que 200 MB."
    return {"nome_original": nome_original, "nome_seguro": nome_seguro, "ext": ext, "tamanho": tamanho}, ""


def _remover_arquivos_anexos(rows):
    for row in rows:
        try:
            caminho = _path_anexo(row["caminho_rel"])
            if caminho.exists() and caminho.is_file():
                caminho.unlink()
        except Exception:
            pass


def _remover_caminhos(caminhos):
    for caminho in caminhos:
        try:
            if caminho.exists() and caminho.is_file():
                caminho.unlink()
        except OSError:
            pass


def _erro_banco(exc, operacao):
    if db_core.is_concurrency_error(exc):
        return jsonify({"erro": "Banco de dados ocupado. Tente novamente."}), 503
    if isinstance(exc, ValueError):
        return jsonify({"erro": str(exc)}), 400
    current_app.logger.exception("Erro ao %s em Acoes do Setor", operacao)
    return jsonify({"erro": "Nao foi possivel concluir a operacao."}), 500


def _auditar(conn, acao, entidade_id, detalhes=None):
    audit.registrar_evento(
        bh.get_db,
        acao,
        entidade="acoes_setor",
        entidade_id=entidade_id,
        detalhes=detalhes or {},
        conn=conn,
    )


def _catalogo_acs(target):
    with closing(db_core.connect(target)) as conn:
        acs = [db_core.serialize_row(r) for r in conn.execute(
            "SELECT acs_codigo,nome FROM acs_catalogo ORDER BY nome,acs_codigo")]
        if not db_core.table_exists(conn, "territorializacao_microareas"):
            return acs
        por_codigo = defaultdict(list)
        for row in conn.execute("""SELECT DISTINCT m.acs_codigo,l.nome
             FROM territorializacao_microareas m JOIN localidades l ON l.id_localidade=m.id_localidade
             WHERE m.acs_codigo IS NOT NULL"""):
            por_codigo[row["acs_codigo"]].append(row["nome"])
        return [r | {"localidades": por_codigo[r["acs_codigo"]]} for r in acs]


@bp.get("/api/acoes-setor/equipamentos")
@login_required
@nivel_min("operador")
def api_equipamentos():
    ensure_schema()
    target = bh.db_target()
    equipamentos, _ = instituicoes.catalogo(target, current_app.config["BASE_DIR"])
    return jsonify({"equipamentos": [item for item in equipamentos.values() if item["ativo"]],
                    "acs": _catalogo_acs(target)})


def pagina_instituicoes(modo):
    if modo == "bri":
        from app_core import bri, formulario_equipamentos
        target = bh.db_target()
        if db_core.is_sqlite(target):
            bri.ensure_schema(target)
            with closing(db_core.connect(target)) as conn:
                formulario_equipamentos.ensure_sqlite(conn)
                conn.commit()
    try:
        dados = instituicoes.painel(bh.db_target(), current_app.config["BASE_DIR"], modo, request.args)
    except ValueError as exc:
        return render_template("instituicoes_endemias.html", modo=modo, erro=str(exc)), 400
    return render_template("instituicoes_endemias.html", modo=modo, pode_vincular=_usuario_admin(), **dados)


@bp.post("/acoes-setor/instituicoes/<modo>/vincular")
@login_required
@nivel_min("admin")
def vincular_instituicao(modo):
    if modo not in {"acoes", "bri"}:
        abort(404)
    destino = "acoes_setor.page" if modo == "acoes" else "bri.page"
    filtros = {campo: request.form.get(campo, "") for campo in ("inicio", "fim", "tipo", "situacao", "localidade")}
    target, pasta = bh.db_target(), current_app.config["BASE_DIR"]
    try:
        painel = instituicoes.painel(target, pasta, modo, filtros)
        registro = next((r for r in painel["duvidas"] if str(r["id"]) == request.form.get("id")), None)
        item = painel["alvos"].get(request.form.get("uid")) if registro else None
        if not item:
            raise ValueError("A sugestão mudou. Consulte o registro novamente.")
        tabela, coluna = ("acoes_setor", "id_acao") if modo == "acoes" else ("bri_registros", "id_bri")
        with closing(bh.get_db()) as conn, conn:
            instituicoes.registrar_equipamento(conn, item)
            atualizado = conn.execute(f"""UPDATE {tabela} SET equipamento_uid=?
                 WHERE {coluna}=? AND equipamento_uid IS NULL""", (item["uid"], registro["id"]))
            if atualizado.rowcount != 1:
                raise ValueError("O vínculo já foi alterado.")
            audit.registrar_evento(bh.get_db, "instituicao_confirmada", entidade=tabela,
                entidade_id=registro["id"], detalhes={"equipamento_uid": item["uid"]}, conn=conn)
    except ValueError as exc:
        flash(str(exc), "error")
    else:
        flash("Instituição vinculada.", "success")
    return redirect(url_for(destino, aba="instituicoes", **filtros), code=303)



@bp.post("/acoes-setor/instituicoes/<modo>/aplicar")
@login_required
@nivel_min("admin")
def aplicar_instituicoes(modo):
    if modo not in {"acoes", "bri"}:
        abort(404)
    destino = "acoes_setor.page" if modo == "acoes" else "bri.page"
    filtros = {campo: request.form.get(campo, "") for campo in ("inicio", "fim", "tipo", "situacao", "localidade")}
    target, pasta = bh.db_target(), current_app.config["BASE_DIR"]
    try:
        dados = instituicoes.painel(target, pasta, modo, filtros)
        equipamentos, aliases = instituicoes.catalogo(target, pasta)
        registros = instituicoes.registros(target, modo, dados["inicio"].isoformat(), dados["fim"].isoformat())
        permitidos = {linha["uid"] for linha in dados["linhas"]}
        with closing(bh.get_db()) as conn, conn:
            total = instituicoes.vincular_historico(conn, (modo,), equipamentos, aliases, {modo: registros},
                                                    permitidos=permitidos)[modo]
            audit.registrar_evento(bh.get_db, "instituicoes_historico_vinculado", entidade=modo,
                                   detalhes={"total": total}, conn=conn)
    except ValueError as exc:
        flash(str(exc), "error")
    else:
        flash(f"{total} vínculo(s) registrado(s).", "success")
    return redirect(url_for(destino, aba="instituicoes", **filtros), code=303)


@bp.route("/acoes-setor")
@login_required
@nivel_min("operador")
def page():
    ensure_schema()
    if request.args.get("aba") == "instituicoes":
        return pagina_instituicoes("acoes")
    agentes = bh.q(
        "SELECT id_agente, nome FROM agentes WHERE COALESCE(ativo,1)=1 ORDER BY nome"
    )
    localidades = bh.q("SELECT nome FROM localidades ORDER BY nome")
    casos = bh.q(
        """SELECT DISTINCT caso
             FROM acoes_setor
            WHERE caso IS NOT NULL AND TRIM(caso)<>''
            ORDER BY caso"""
    )
    return render_template(
        "acoes_setor.html",
        tipos_acao=TIPOS_ACAO,
        periodos_acao=PERIODOS_ACAO,
        situacoes_acao=SITUACOES_ACAO,
        tipos_atividade_realizada=TIPOS_ATIVIDADE_REALIZADA,
        publicos_alvo=PUBLICOS_ALVO,
        recursos_utilizados=RECURSOS_UTILIZADOS,
        agentes=agentes,
        localidades=[row["nome"] for row in localidades],
        casos=[row["caso"] for row in casos],
        pode_gerenciar_restritos=_usuario_admin(),
    )


@bp.route("/acoes-setor/relatorio/pdf")
@login_required
@nivel_min("operador")
def relatorio_pdf():
    ensure_schema()
    registros = _consultar_acoes(request.args)
    anexos_por_acao = _anexos_relatorio(
        item["id_acao"] for item in registros
    )
    incluir_imagens = str(request.args.get("imagens", "1")).strip().lower() not in {
        "0", "false", "nao", "não",
    }
    for item in registros:
        anexos = anexos_por_acao.get(int(item["id_acao"]), [])
        item["anexos_relatorio"] = anexos
        item["imagens_relatorio"] = (
            [anexo for anexo in anexos if anexo["eh_imagem"]]
            if incluir_imagens else []
        )
        item["documentos_relatorio"] = [
            anexo for anexo in anexos if not anexo["eh_imagem"]
        ]

    datas_inicio = [item["data"] for item in registros if item.get("data")]
    datas_fim = [
        item.get("data_fim") or item.get("data")
        for item in registros if item.get("data_fim") or item.get("data")
    ]
    data_inicio = (
        (request.args.get("data_inicio") or "").strip()[:10]
        or (min(datas_inicio) if datas_inicio else "")
    )
    data_fim = (
        (request.args.get("data_fim") or "").strip()[:10]
        or (max(datas_fim) if datas_fim else "")
    )
    periodo_label = (
        f"{_data_br(data_inicio)} a {_data_br(data_fim)}"
        if data_inicio and data_fim
        else "Período não delimitado"
    )
    ordem = (request.args.get("ordem") or "recentes").strip()
    ordem_label = {
        "recentes": "Mais recentes primeiro",
        "antigas": "Mais antigas primeiro",
        "localidade": "Localidade",
        "tipo": "Tipo de registro",
        "publico": "Maior público",
    }.get(ordem, "Mais recentes primeiro")
    usuario = bh.usuario_atual() or {}
    return render_template(
        "acoes_setor_relatorio.html",
        registros=registros,
        resumo=_resumo_relatorio(registros),
        filtros=_filtros_relatorio(request.args),
        periodo_label=periodo_label,
        ordem_label=ordem_label,
        incluir_imagens=incluir_imagens,
        gerado_por=usuario.get("nome") or "Sistema",
        gerado_em=datetime.now().strftime("%d/%m/%Y às %H:%M"),
        data_br=_data_br,
    )


@bp.route("/api/acoes-setor", methods=["GET", "POST"])
@login_required
@nivel_min("operador")
def api_acoes():
    ensure_schema()
    if request.method == "POST":
        try:
            payload = _acao_payload(request.json or {})
        except ValueError as exc:
            return jsonify({"erro": str(exc)}), 400

        usuario = bh.usuario_atual() or {}
        conn = None
        try:
            conn = bh.get_db()
            id_acao = _criar_acao(
                conn,
                payload,
                usuario.get("nome") or "sistema",
            )
            _auditar(
                conn,
                "acoes_setor_criou",
                id_acao,
                {
                    "tipo": payload["tipo"],
                    "situacao": payload["situacao"],
                    "data": payload["data"],
                    "agentes": len(payload["agentes"]),
                },
            )
            conn.commit()
        except Exception as exc:
            if conn:
                conn.rollback()
            return _erro_banco(exc, "criar registro")
        finally:
            if conn:
                conn.close()
        return jsonify({"ok": True, "id_acao": id_acao}), 201

    registros = _consultar_acoes(request.args)
    return jsonify({"registros": registros, "total": len(registros), "tipos": TIPOS_ACAO})


@bp.route("/api/acoes-setor/<int:id_acao>", methods=["GET", "PUT", "DELETE"])
@login_required
@nivel_min("operador")
def api_acao(id_acao):
    ensure_schema()
    if request.method == "GET":
        row = bh.q1(_base_query() + " WHERE a.id_acao=? GROUP BY a.id_acao", (id_acao,))
        if not row:
            return jsonify({"erro": "Registro não encontrado."}), 404
        return jsonify(_carregar_acs([_acao_dict(row)])[0])

    conn = None
    try:
        conn = bh.get_db()
        existe = conn.execute(
            "SELECT tipo, situacao, data FROM acoes_setor WHERE id_acao=?",
            (id_acao,),
        ).fetchone()
        if not existe:
            return jsonify({"erro": "Registro não encontrado."}), 404
        if request.method == "DELETE":
            if not _usuario_admin():
                tem_restrito = conn.execute(
                    """SELECT 1 FROM acoes_setor_anexos
                        WHERE id_acao=? AND COALESCE(restrito,0)=1
                        LIMIT 1""",
                    (id_acao,),
                ).fetchone()
                if tem_restrito:
                    return jsonify({
                        "erro": "Este registro possui anexos restritos e só pode ser excluído pela administração."
                    }), 403
            anexos = conn.execute(
                "SELECT caminho_rel FROM acoes_setor_anexos WHERE id_acao=?",
                (id_acao,),
            ).fetchall()
            conn.execute("DELETE FROM acoes_setor WHERE id_acao=?", (id_acao,))
            _auditar(
                conn,
                "acoes_setor_excluiu",
                id_acao,
                {
                    "tipo": existe["tipo"],
                    "situacao": existe["situacao"],
                    "data": existe["data"],
                    "anexos": len(anexos),
                },
            )
            conn.commit()
            _remover_arquivos_anexos(anexos)
            try:
                shutil.rmtree(_acao_anexos_dir(id_acao), ignore_errors=True)
            except Exception:
                pass
            return jsonify({"ok": True})

        try:
            payload = _acao_payload(request.json or {})
        except ValueError as exc:
            return jsonify({"erro": str(exc)}), 400
        conn.execute(
            """UPDATE acoes_setor
                  SET tipo=?, situacao=?, data=?, data_fim=?, periodo=?,
                      hora_inicio=?, hora_fim=?, caso=?, localidade=?,
                      endereco=?, local=?, publico_aproximado=?,
                      tipo_atividade_realizada=?, publico_alvo=?, recurso_utilizado=?,
                      tema=?, contexto=?, resultados=?, parceiros=?, coordenadas=?,
                      observacoes=?, atualizado_em=?
                WHERE id_acao=?""",
            (
                payload["tipo"],
                payload["situacao"],
                payload["data"],
                payload["data_fim"],
                payload["periodo"],
                payload["hora_inicio"],
                payload["hora_fim"],
                payload["caso"],
                payload["localidade"],
                payload["endereco"],
                payload["local"],
                payload["publico_aproximado"],
                _multi_db(payload["tipo_atividade_realizada"]),
                _multi_db(payload["publico_alvo"]),
                _multi_db(payload["recurso_utilizado"]),
                payload["tema"],
                payload["contexto"],
                payload["resultados"],
                payload["parceiros"],
                payload["coordenadas"],
                payload["observacoes"],
                datetime.now().isoformat(timespec="seconds"),
                id_acao,
            ),
        )
        _salvar_agentes(conn, id_acao, payload["agentes"])
        _salvar_instituicao(conn, id_acao, payload)
        _auditar(
            conn,
            "acoes_setor_atualizou",
            id_acao,
            {
                "tipo": payload["tipo"],
                "situacao": payload["situacao"],
                "data": payload["data"],
                "agentes": len(payload["agentes"]),
            },
        )
        conn.commit()
    except Exception as exc:
        if conn:
            conn.rollback()
        return _erro_banco(exc, "alterar registro")
    finally:
        if conn:
            conn.close()
    return jsonify({"ok": True, "id_acao": id_acao})


@bp.route("/api/acoes-setor/<int:id_acao>/anexos", methods=["GET", "POST"])
@login_required
@nivel_min("operador")
def api_anexos(id_acao):
    ensure_schema()
    acao = bh.q1("SELECT id_acao, data FROM acoes_setor WHERE id_acao=?", (id_acao,))
    if not acao:
        return jsonify({"erro": "Registro não encontrado."}), 404
    if request.method == "GET":
        return jsonify({"anexos": _listar_anexos(id_acao)})

    arquivos = request.files.getlist("arquivos")
    if not arquivos:
        return jsonify({"erro": "Nenhum arquivo enviado."}), 400
    restrito = _restrito_form_value(request.form.get("restrito"))
    if restrito and not _usuario_admin():
        return jsonify({"erro": "Somente administradores podem adicionar anexos restritos."}), 403
    arquivos_validados = []
    for arquivo in arquivos:
        meta, erro = _validar_upload_anexo(arquivo)
        if erro:
            return jsonify({"erro": erro}), 400
        arquivos_validados.append((arquivo, meta))
    usuario = bh.usuario_atual() or {}
    destino_dir = _acao_anexos_dir(id_acao, acao.get("data"))
    salvos = []
    caminhos_salvos = []
    conn = None
    try:
        conn = bh.get_db()
        for arquivo, meta in arquivos_validados:
            nome_arquivo = f"{uuid.uuid4().hex}{meta['ext']}"
            caminho = destino_dir / nome_arquivo
            arquivo.save(caminho)
            caminhos_salvos.append(caminho)
            mime_type = mimetypes.guess_type(meta["nome_seguro"])[0] or "application/octet-stream"
            caminho_rel = str(caminho.relative_to(_anexos_base_dir())).replace("\\", "/")
            id_anexo = db_core.insert_and_get_id(
                conn,
                """INSERT INTO acoes_setor_anexos
                   (id_acao, nome_original, nome_arquivo, caminho_rel, mime_type,
                    tamanho, restrito, criado_por, criado_em)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    id_acao,
                    meta["nome_original"],
                    nome_arquivo,
                    caminho_rel,
                    mime_type,
                    meta["tamanho"],
                    1 if restrito else 0,
                    usuario.get("nome") or "sistema",
                    datetime.now().isoformat(timespec="seconds"),
                ),
                "id_anexo",
            )
            salvos.append(id_anexo)
        _auditar(
            conn,
            "acoes_setor_anexos_adicionou",
            id_acao,
            {"quantidade": len(salvos), "restrito": restrito},
        )
        conn.commit()
    except Exception as exc:
        if conn:
            conn.rollback()
        _remover_caminhos(caminhos_salvos)
        return _erro_banco(exc, "salvar anexos")
    finally:
        if conn:
            conn.close()
    return jsonify({"ok": True, "ids": salvos, "anexos": _listar_anexos(id_acao)}), 201


@bp.route("/api/acoes-setor/<int:id_acao>/anexos/baixar-todos")
@login_required
@nivel_min("operador")
def baixar_todos_anexos(id_acao):
    ensure_schema()
    acao = bh.q1("SELECT id_acao FROM acoes_setor WHERE id_acao=?", (id_acao,))
    if not acao:
        return jsonify({"erro": "Registro não encontrado."}), 404
    restricao = "" if _usuario_admin() else " AND COALESCE(restrito,0)=0"
    rows = bh.q(
        f"""SELECT * FROM acoes_setor_anexos
            WHERE id_acao=?{restricao}
            ORDER BY criado_em DESC, id_anexo DESC""",
        (id_acao,),
    )
    resposta = _zip_anexos(id_acao, rows)
    if resposta is None:
        return jsonify({"erro": "Nenhum anexo disponível para download."}), 404
    return resposta


@bp.route("/api/acoes-setor/anexos")
@login_required
@nivel_min("operador")
def api_galeria_anexos():
    ensure_schema()
    anexos = _listar_anexos_galeria()
    return jsonify({"anexos": anexos, "total": len(anexos), "tipos_acao": TIPOS_ACAO})


@bp.route("/api/acoes-setor/anexos/<int:id_anexo>", methods=["PUT", "DELETE"])
@login_required
@nivel_min("operador")
def api_excluir_anexo(id_anexo):
    ensure_schema()
    conn = None
    row = None
    try:
        conn = bh.get_db()
        row = conn.execute(
            "SELECT * FROM acoes_setor_anexos WHERE id_anexo=?",
            (id_anexo,),
        ).fetchone()
        if not row:
            return jsonify({"erro": "Anexo não encontrado."}), 404
        if row["restrito"] and not _usuario_admin():
            return jsonify({"erro": "Anexo restrito à administração."}), 403
        if request.method == "PUT":
            if not _usuario_admin():
                return jsonify({"erro": "Somente administradores podem alterar a restrição."}), 403
            restrito = bool((request.get_json(silent=True) or {}).get("restrito"))
            conn.execute(
                "UPDATE acoes_setor_anexos SET restrito=? WHERE id_anexo=?",
                (1 if restrito else 0, id_anexo),
            )
            _auditar(
                conn,
                "acoes_setor_anexo_restricao_atualizou",
                row["id_acao"],
                {"id_anexo": id_anexo, "restrito": restrito},
            )
            conn.commit()
            atualizado = conn.execute(
                "SELECT * FROM acoes_setor_anexos WHERE id_anexo=?",
                (id_anexo,),
            ).fetchone()
            return jsonify({"ok": True, "anexo": _anexo_dict(atualizado)})
        conn.execute("DELETE FROM acoes_setor_anexos WHERE id_anexo=?", (id_anexo,))
        _auditar(
            conn,
            "acoes_setor_anexo_excluiu",
            row["id_acao"],
            {
                "id_anexo": id_anexo,
                "nome_original": row["nome_original"],
                "restrito": bool(row["restrito"]),
            },
        )
        conn.commit()
    except Exception as exc:
        if conn:
            conn.rollback()
        return _erro_banco(exc, "alterar anexo")
    finally:
        if conn:
            conn.close()
    _remover_arquivos_anexos([row])
    return jsonify({"ok": True})


@bp.route("/acoes-setor/anexos/<int:id_anexo>/download")
@login_required
@nivel_min("operador")
def baixar_anexo(id_anexo):
    ensure_schema()
    row = bh.q1("SELECT * FROM acoes_setor_anexos WHERE id_anexo=?", (id_anexo,))
    if not row:
        abort(404)
    if row["restrito"] and not _usuario_admin():
        abort(403)
    caminho = _path_anexo(row["caminho_rel"])
    if not caminho.exists() or not caminho.is_file():
        abort(404)
    inline = request.args.get("inline") == "1"
    return send_file(
        caminho,
        mimetype=row.get("mime_type") or None,
        as_attachment=not inline,
        download_name=row["nome_original"],
        max_age=0,
    )
