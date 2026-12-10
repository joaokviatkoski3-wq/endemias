import re
import unicodedata
from datetime import date, datetime

from app_core import db as db_core
from app_core import ovitrampas as ovitrampas_core
from app_core import contaovos_cadastro


LOTES_TABLE = "ovitrampas_laboratorio_lotes"
ITENS_TABLE = "ovitrampas_laboratorio_itens"
ATIVO_DESDE = "2026-07-21"
STATUS_EDITAVEIS = ("pendente", "em_preenchimento", "concluido")
OCORRENCIAS = {
    1: "Intervalo maior que 7 dias",
    2: "Armadilha ou palheta desaparecida",
    3: "Armadilha ou palheta danificada",
    4: "Armadilha ou palheta removida",
    5: "Armadilha seca",
    6: "Casa Fechada",
    7: "Ovitrampa cheia de \u00e1gua",
    8: "Pouca \u00e1gua",
}
OCORRENCIAS_SEM_CONTAGEM = (2, 3, 4, 5, 6)


def ensure_schema(db_path):
    conn = db_core.connect(db_path)
    try:
        ovitrampas_core.ensure_schema(conn)
        _ensure_schema_conn(conn)
        conn.commit()
    finally:
        conn.close()


def gerar_lotes_pendentes(db_path, hoje=None):
    hoje = _data(hoje or date.today().isoformat())
    if hoje < ATIVO_DESDE:
        return 0
    conn = db_core.connect(db_path)
    try:
        ovitrampas_core.ensure_schema(conn)
        _ensure_schema_conn(conn)
        eventos = conn.execute(
            """SELECT e.id_evento, e.data, e.movimento, e.ciclo,
                      g.localidades AS grupo_localidades, g.nome AS grupo_nome
                 FROM ovitrampas_calendario_eventos e
                 JOIN ovitrampas_calendario_grupos g ON g.id_grupo=e.id_grupo
                WHERE e.movimento IN ('troca','retirada')
                  AND e.data BETWEEN ? AND ?
                ORDER BY e.data, e.id_evento""",
            (ATIVO_DESDE, hoje),
        ).fetchall()
        diarios = _diarios_com_armadilhas(conn)
        agora = datetime.now().isoformat(timespec="seconds")
        criados = 0
        for evento in eventos:
            localidades = _localidades(evento["grupo_localidades"])
            if not localidades:
                localidades = _localidades(evento["grupo_nome"])
            for diario in diarios:
                if not localidades.intersection(diario["localidades"]):
                    continue
                cur = conn.execute(
                    f"""INSERT INTO {LOTES_TABLE}
                        (id_evento, id_diario, diario_nome, data_movimento, movimento,
                         ciclo, status, criado_em, atualizado_em)
                        VALUES (?,?,?,?,?,?,'pendente',?,?)
                        ON CONFLICT (id_evento, id_diario) DO NOTHING""",
                    (
                        evento["id_evento"], diario["id_diario"], diario["nome"],
                        evento["data"], evento["movimento"], evento["ciclo"], agora, agora,
                    ),
                )
                if cur.rowcount:
                    criados += 1
                else:
                    # Lotes existentes representam o diário no momento da coleta.
                    continue
                lote = conn.execute(
                    f"SELECT id_lote FROM {LOTES_TABLE} WHERE id_evento=? AND id_diario=?",
                    (evento["id_evento"], diario["id_diario"]),
                ).fetchone()
                for armadilha in diario["armadilhas"]:
                    conn.execute(
                        f"""INSERT INTO {ITENS_TABLE}
                            (id_lote, ovitrampa_id, complemento, localidade, ovos)
                            VALUES (?,?,?,?,0)
                            ON CONFLICT (id_lote, ovitrampa_id) DO NOTHING""",
                        (
                            lote["id_lote"], armadilha["ovitrampa_id"],
                            armadilha["complemento"], armadilha["localidade"],
                        ),
                    )
        conn.commit()
        return criados
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def listar_para_laboratorista(db_path, historico=False, hoje=None):
    gerar_lotes_pendentes(db_path, hoje=hoje)
    conn = db_core.connect(db_path)
    try:
        _ensure_schema_conn(conn)
        statuses = ("concluido", "enviado_conta_ovos") if historico else ("pendente", "em_preenchimento")
        placeholders = ",".join("?" for _ in statuses)
        dias_sql = _dias_desde_movimento_sql(conn)
        name_order = ovitrampas_core._nocase_order(conn, "l.diario_nome")
        rows = conn.execute(
            f"""SELECT l.*,
                       COUNT(i.id_item) AS armadilhas,
                       COALESCE(SUM(i.ovos),0) AS ovos,
                       {dias_sql} AS dias_desde_movimento
                  FROM {LOTES_TABLE} l
                  LEFT JOIN {ITENS_TABLE} i ON i.id_lote=l.id_lote
                 WHERE l.status IN ({placeholders})
                 GROUP BY l.id_lote
                 ORDER BY l.data_movimento {'DESC' if historico else 'ASC'}, {name_order}""",
            (_data(hoje or date.today().isoformat()), *statuses),
        ).fetchall()
        registros = [_lote_dict(row) for row in rows]
        return {"registros": registros, "total": len(registros)}
    finally:
        conn.close()


def listar_para_administracao(db_path, status="pendente", hoje=None):
    gerar_lotes_pendentes(db_path, hoje=hoje)
    conn = db_core.connect(db_path)
    try:
        _ensure_schema_conn(conn)
        params = [_data(hoje or date.today().isoformat())]
        where = "l.status IN ('concluido','enviado_conta_ovos')"
        if status == "pendente":
            where = "l.status='concluido'"
        elif status == "enviado":
            where = "l.status='enviado_conta_ovos'"
        dias_sql = _dias_desde_movimento_sql(conn)
        name_order = ovitrampas_core._nocase_order(conn, "l.diario_nome")
        rows = conn.execute(
            f"""SELECT l.*,
                       COUNT(i.id_item) AS armadilhas,
                       COALESCE(SUM(i.ovos),0) AS ovos,
                       SUM(CASE WHEN i.ovos > 0 THEN 1 ELSE 0 END) AS positivas,
                       {dias_sql} AS dias_desde_movimento
                  FROM {LOTES_TABLE} l
                  LEFT JOIN {ITENS_TABLE} i ON i.id_lote=l.id_lote
                 WHERE {where}
                 GROUP BY l.id_lote
                 ORDER BY l.data_movimento DESC, {name_order}""",
            params,
        ).fetchall()
        registros = [_lote_dict(row) for row in rows]
        return {"registros": registros, "total": len(registros)}
    finally:
        conn.close()


def obter_lote(db_path, id_lote):
    conn = db_core.connect(db_path)
    try:
        _ensure_schema_conn(conn)
        lote = conn.execute(
            f"SELECT * FROM {LOTES_TABLE} WHERE id_lote=?", (_int(id_lote),),
        ).fetchone()
        if not lote:
            raise ValueError("Lote de leitura não encontrado.")
        id_order = ovitrampas_core._numeric_text_order(conn, "i.ovitrampa_id")
        name_order = ovitrampas_core._nocase_order(conn, "i.ovitrampa_id")
        contaovos_cadastro.ensure_schema_connection(conn)
        itens = [db_core.serialize_row(row) for row in conn.execute(
            f"""SELECT i.id_item, i.ovitrampa_id, i.complemento, i.localidade, i.ovos, i.ocorrencia,
                       i.atualizado_em,
                       a.rua, a.numero, a.localizacao, a.bairro, a.responsavel,
                       a.telefone_responsavel, a.quarteirao, a.latitude, a.longitude,
                       q.status AS cadastro_conta_ovos_status, q.erro_sanitizado AS cadastro_conta_ovos_erro
                  FROM {ITENS_TABLE} i
                  LEFT JOIN {ovitrampas_core.ARMADILHAS_TABLE} a ON a.ovitrampa_id=i.ovitrampa_id
                  LEFT JOIN {contaovos_cadastro.QUEUE_TABLE} q ON q.id_item=i.id_item
                 WHERE i.id_lote=?
                 ORDER BY {id_order}, {name_order}""",
            (lote["id_lote"],),
        ).fetchall()]
        for item in itens:
            item["ocorrencia_label"] = OCORRENCIAS.get(item.get("ocorrencia"))
            sem_contagem = (
                item["ocorrencia"] in OCORRENCIAS_SEM_CONTAGEM
                and not item["atualizado_em"] and not item["ovos"]
            )
            item["ovos_informados"] = bool(
                item["atualizado_em"] or item["ovos"]
                or (lote["status"] in ("concluido", "enviado_conta_ovos") and not sem_contagem)
            )
            item["leitura_informada"] = item["ovos_informados"] or sem_contagem
        registro = _lote_dict(lote)
        registro["itens"] = itens
        registro["armadilhas"] = len(itens)
        registro["ovos"] = sum(int(item["ovos"] or 0) for item in itens)
        registro["editavel"] = lote["status"] in STATUS_EDITAVEIS
        return registro
    finally:
        conn.close()


def salvar_rascunho(db_path, id_lote, leituras, usuario):
    conn = db_core.connect(db_path)
    try:
        _ensure_schema_conn(conn)
        lote = _lote_editavel(conn, id_lote)
        agora = datetime.now().isoformat(timespec="seconds")
        _salvar_itens(
            conn, lote["id_lote"], leituras, agora,
            exigir_resolvidas=lote["status"] == "concluido",
        )
        novo_status = "em_preenchimento" if lote["status"] == "pendente" else lote["status"]
        conn.execute(
            f"""UPDATE {LOTES_TABLE}
                   SET status=?, id_laboratorista=?, laboratorista_nome=?,
                       iniciado_em=COALESCE(iniciado_em,?), atualizado_em=?
                 WHERE id_lote=?""",
            (
                novo_status, _usuario_id(usuario), _usuario_nome(usuario),
                agora, agora, lote["id_lote"],
            ),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return obter_lote(db_path, id_lote)


def concluir_lote(db_path, id_lote, leituras, usuario):
    conn = db_core.connect(db_path)
    try:
        _ensure_schema_conn(conn)
        lote = _lote_editavel(conn, id_lote)
        agora = datetime.now().isoformat(timespec="seconds")
        _salvar_itens(conn, lote["id_lote"], leituras, agora, completo=True)
        conn.execute(
            f"""UPDATE {LOTES_TABLE}
                   SET status='concluido', id_laboratorista=?, laboratorista_nome=?,
                       iniciado_em=COALESCE(iniciado_em,?), concluido_em=?, atualizado_em=?
                 WHERE id_lote=?""",
            (
                _usuario_id(usuario), _usuario_nome(usuario), agora, agora, agora,
                lote["id_lote"],
            ),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return obter_lote(db_path, id_lote)


def atualizar_laboratorista(db_path, id_lote, id_laboratorista):
    try:
        id_usuario = int(id_laboratorista)
    except (TypeError, ValueError) as exc:
        raise ValueError("Selecione um laboratorista ativo.") from exc
    conn = db_core.connect(db_path)
    try:
        _ensure_schema_conn(conn)
        lote = conn.execute(
            f"""SELECT id_lote, id_laboratorista, laboratorista_nome
                  FROM {LOTES_TABLE}
                 WHERE id_lote=?""",
            (_int(id_lote),),
        ).fetchone()
        if not lote:
            raise ValueError("Lote de leitura não encontrado.")
        usuario = conn.execute(
            """SELECT id_usuario, nome FROM usuarios
                 WHERE id_usuario=? AND ativo=1
                   AND (nivel IN ('admin','superadmin') OR COALESCE(acesso_laboratorio,0)=1)""",
            (id_usuario,),
        ).fetchone()
        if not usuario:
            raise ValueError("Selecione um laboratorista ativo.")
        agora = datetime.now().isoformat(timespec="seconds")
        conn.execute(
            f"""UPDATE {LOTES_TABLE}
                   SET id_laboratorista=?, laboratorista_nome=?, atualizado_em=?
                 WHERE id_lote=?""",
            (usuario["id_usuario"], usuario["nome"], agora, lote["id_lote"]),
        )
        conn.commit()
        anterior = lote["laboratorista_nome"] or None
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {"anterior": anterior, "lote": obter_lote(db_path, id_lote)}


def marcar_enviado_conta_ovos(db_path, id_lote, usuario):
    conn = db_core.connect(db_path)
    try:
        _ensure_schema_conn(conn)
        lote = conn.execute(
            f"SELECT status FROM {LOTES_TABLE} WHERE id_lote=?", (_int(id_lote),),
        ).fetchone()
        if not lote:
            raise ValueError("Lote de leitura não encontrado.")
        if lote["status"] == "enviado_conta_ovos":
            return obter_lote(db_path, id_lote)
        if lote["status"] != "concluido":
            raise ValueError("O lote precisa estar concluído pelo laboratório.")
        agora = datetime.now().isoformat(timespec="seconds")
        conn.execute(
            f"""UPDATE {LOTES_TABLE}
                   SET status='enviado_conta_ovos', enviado_conta_ovos_em=?,
                       enviado_conta_ovos_por=?, enviado_por_nome=?, atualizado_em=?
                 WHERE id_lote=?""",
            (agora, _usuario_id(usuario), _usuario_nome(usuario), agora, _int(id_lote)),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return obter_lote(db_path, id_lote)


def _ensure_schema_conn(conn):
    if getattr(conn, "backend", "sqlite") == "postgresql":
        return
    conn.executescript(f"""
        CREATE TABLE IF NOT EXISTS {LOTES_TABLE} (
            id_lote INTEGER PRIMARY KEY AUTOINCREMENT,
            id_evento INTEGER NOT NULL REFERENCES ovitrampas_calendario_eventos(id_evento) ON DELETE CASCADE,
            id_diario INTEGER NOT NULL REFERENCES ovitrampas_diarios(id_diario),
            diario_nome TEXT NOT NULL,
            data_movimento DATE NOT NULL,
            movimento TEXT NOT NULL CHECK(movimento IN ('troca','retirada')),
            ciclo TEXT,
            status TEXT NOT NULL DEFAULT 'pendente' CHECK(status IN ('pendente','em_preenchimento','concluido','enviado_conta_ovos')),
            id_laboratorista INTEGER REFERENCES usuarios(id_usuario),
            laboratorista_nome TEXT,
            iniciado_em TEXT,
            concluido_em TEXT,
            enviado_conta_ovos_em TEXT,
            enviado_conta_ovos_por INTEGER REFERENCES usuarios(id_usuario),
            enviado_por_nome TEXT,
            criado_em TEXT NOT NULL,
            atualizado_em TEXT NOT NULL,
            UNIQUE(id_evento, id_diario)
        );
        CREATE TABLE IF NOT EXISTS {ITENS_TABLE} (
            id_item INTEGER PRIMARY KEY AUTOINCREMENT,
            id_lote INTEGER NOT NULL REFERENCES {LOTES_TABLE}(id_lote) ON DELETE CASCADE,
            ovitrampa_id TEXT NOT NULL,
            complemento TEXT,
            localidade TEXT,
            ovos INTEGER NOT NULL DEFAULT 0 CHECK(ovos >= 0),
            ocorrencia INTEGER CHECK(ocorrencia BETWEEN 1 AND 8),
            atualizado_em TEXT,
            UNIQUE(id_lote, ovitrampa_id)
        );
        CREATE INDEX IF NOT EXISTS idx_ovi_lab_lotes_status ON {LOTES_TABLE}(status, data_movimento DESC);
        CREATE INDEX IF NOT EXISTS idx_ovi_lab_lotes_evento ON {LOTES_TABLE}(id_evento, id_diario);
        CREATE INDEX IF NOT EXISTS idx_ovi_lab_itens_lote ON {ITENS_TABLE}(id_lote, ovitrampa_id);
    """)
    colunas_itens = {
        row[1] for row in conn.execute(f"PRAGMA table_info({ITENS_TABLE})").fetchall()
    }
    if "ocorrencia" not in colunas_itens:
        conn.execute(
            f"""ALTER TABLE {ITENS_TABLE}
                ADD COLUMN ocorrencia INTEGER CHECK(ocorrencia BETWEEN 1 AND 8)"""
        )


def _diarios_com_armadilhas(conn):
    diario_order = ovitrampas_core._nocase_order(conn, "d.nome")
    id_order = ovitrampas_core._numeric_text_order(conn, "a.ovitrampa_id")
    name_order = ovitrampas_core._nocase_order(conn, "a.ovitrampa_id")
    rows = conn.execute(
        f"""SELECT d.id_diario, d.nome, a.ovitrampa_id, a.complemento, a.localidade,
                  a.rua, a.numero, a.localizacao, a.bairro, a.responsavel
             FROM ovitrampas_diarios d
             JOIN ovitrampas_diario_armadilhas da ON da.id_diario=d.id_diario
            JOIN ovitrampas_armadilhas a ON a.ovitrampa_id=da.ovitrampa_id
            WHERE d.ativo=1 AND COALESCE(a.ativo,1)=1
            ORDER BY {diario_order}, da.ordem, {id_order}, {name_order}"""
    ).fetchall()
    diarios = {}
    for raw in rows:
        row = dict(raw)
        if _realocar(row):
            continue
        diario = diarios.setdefault(row["id_diario"], {
            "id_diario": row["id_diario"], "nome": row["nome"],
            "localidades": set(), "armadilhas": [],
        })
        localidade = _chave(row["localidade"])
        if localidade:
            diario["localidades"].add(localidade)
        diario["armadilhas"].append({
            "ovitrampa_id": row["ovitrampa_id"],
            "complemento": row["complemento"],
            "localidade": row["localidade"],
        })
    return list(diarios.values())


def _salvar_itens(conn, id_lote, leituras, agora, completo=False, exigir_resolvidas=False):
    if not isinstance(leituras, list):
        raise ValueError("Informe as leituras das armadilhas.")
    armadilhas = {
        row["id_item"]: row["ovitrampa_id"] for row in conn.execute(
            f"SELECT id_item, ovitrampa_id FROM {ITENS_TABLE} WHERE id_lote=?", (id_lote,),
        )
    }
    vistos = set()
    valores = []
    for leitura in leituras:
        if not isinstance(leitura, dict):
            raise ValueError("Leitura de armadilha inválida.")
        id_item = _int(leitura.get("id_item"))
        if id_item not in armadilhas or id_item in vistos:
            raise ValueError("Leitura de armadilha inválida.")
        vistos.add(id_item)
        ocorrencia_raw = leitura.get("ocorrencia")
        ocorrencia = None
        if ocorrencia_raw not in (None, ""):
            ocorrencia = _int(ocorrencia_raw, default=None)
            if ocorrencia not in OCORRENCIAS:
                raise ValueError("A ocorr\u00eancia deve estar entre 1 e 8.")
        if "ovos" not in leitura:
            raise ValueError(f"Informe a quantidade de ovos da armadilha {armadilhas[id_item]}.")
        ovos_raw = leitura["ovos"]
        if ovos_raw is None:
            if (completo or exigir_resolvidas) and ocorrencia not in OCORRENCIAS_SEM_CONTAGEM:
                raise ValueError(f"Informe a quantidade de ovos da armadilha {armadilhas[id_item]}.")
            # O Conta Ovos exige um número. A data do item distingue zero lido
            # de uma ocorrência registrada sem contagem no laboratório.
            valores.append((0, ocorrencia, None, id_item, id_lote))
            continue
        ovos = _int(ovos_raw, default=None)
        if ovos is None or ovos > 100000 or not re.fullmatch(r"[0-9]+", str(ovos_raw).strip()):
            raise ValueError("A quantidade de ovos deve ser um inteiro entre 0 e 100000.")
        valores.append((ovos, ocorrencia, agora, id_item, id_lote))
    if completo and (not armadilhas or vistos != armadilhas.keys()):
        raise ValueError("Informe a leitura de todas as armadilhas, incluindo zero quando não houver ovos.")
    for valor in valores:
        conn.execute(
            f"""UPDATE {ITENS_TABLE}
                   SET ovos=?, ocorrencia=?, atualizado_em=?
                 WHERE id_item=? AND id_lote=?""",
            valor,
        )


def _lote_editavel(conn, id_lote):
    lote = conn.execute(
        f"SELECT id_lote, status FROM {LOTES_TABLE} WHERE id_lote=?", (_int(id_lote),),
    ).fetchone()
    if not lote:
        raise ValueError("Lote de leitura não encontrado.")
    if lote["status"] not in STATUS_EDITAVEIS:
        raise ValueError("Este lote já foi enviado ao Conta Ovos e não pode mais ser alterado.")
    return lote


def _lote_dict(row):
    item = db_core.serialize_row(row)
    item["movimento_label"] = "Troca" if item.get("movimento") == "troca" else "Retirada"
    dias = int(item.get("dias_desde_movimento") or 0)
    item["alerta"] = dias > 2 and item.get("status") in ("pendente", "em_preenchimento")
    item["editavel"] = item.get("status") in STATUS_EDITAVEIS
    return item


def _dias_desde_movimento_sql(conn):
    if getattr(conn, "backend", "sqlite") == "postgresql":
        return "CAST(? AS DATE) - l.data_movimento"
    return "CAST(julianday(?) - julianday(l.data_movimento) AS INTEGER)"


def _localidades(value):
    return {_chave(item) for item in re.split(r"\s*(?:,|;|/|\be\b)\s*", str(value or ""), flags=re.I) if _chave(item)}


def _chave(value):
    texto = unicodedata.normalize("NFKD", str(value or ""))
    return " ".join("".join(c for c in texto if not unicodedata.combining(c)).casefold().split())


def _realocar(row):
    texto = " ".join(str(row.get(campo) or "") for campo in (
        "localidade", "rua", "numero", "complemento", "localizacao", "bairro", "responsavel",
    ))
    return "REALOCAR" in texto.upper()


def _data(value):
    texto = str(value or "")[:10]
    try:
        return date.fromisoformat(texto).isoformat()
    except ValueError as exc:
        raise ValueError("Data inválida.") from exc


def _int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _usuario_id(usuario):
    return _int((usuario or {}).get("id_usuario")) or None


def _usuario_nome(usuario):
    return str((usuario or {}).get("nome") or "Sistema").strip() or "Sistema"
