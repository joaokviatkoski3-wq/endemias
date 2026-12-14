"""Estoque de itraconazol a partir da abertura física conferida."""

from contextlib import closing
from datetime import date, datetime, timezone

from flask import has_request_context

from app_core import audit, db
from app_core import esporotricose as core


def _abrir_conexao(target):
    conn = db.connect(target)
    try:
        core.ensure_schema(conn)
    except Exception:
        conn.close()
        raise
    return conn


def _fonte(valor):
    if valor not in core.FONTES_MEDICACAO:
        raise core.ValidationError("Selecione Município ou SESA.")
    return valor


def _cobertura_tratamentos(conn, saldo):
    gatos = set()
    com_necessidade = set()
    sem_total_definido = set()
    necessarias = 0
    for row in conn.execute(
        """SELECT d.id_animal_doente, d.especie, d.status, r.id_receita, r.capsulas_total,
                  r.receita_pendente, COALESCE(e.entregues, 0) AS entregues
             FROM esporotricose_doentes_animais d
        LEFT JOIN esporotricose_doentes_receitas r ON r.id_animal_doente=d.id_animal_doente
        LEFT JOIN (
                   SELECT id_receita, SUM(quantidade) AS entregues
                     FROM esporotricose_doentes_entregas GROUP BY id_receita
                  ) e ON e.id_receita=r.id_receita"""
    ):
        if core._normalizar_especie_doente(row["especie"]) != "Gato" or not core._doente_em_tratamento(row["status"]):
            continue
        gato = row["id_animal_doente"]
        gatos.add(gato)
        if row["id_receita"] is None or core._receita_pendente_flag(row):
            sem_total_definido.add(gato)
            continue
        # Excedente em uma receita não abate o saldo de outra.
        restante = max(int(row["capsulas_total"]) - int(row["entregues"]), 0)
        if restante:
            necessarias += restante
            com_necessidade.add(gato)
    return {
        "capsulas_necessarias": necessarias,
        "saldo_disponivel": saldo,
        "diferenca": saldo - necessarias,
        "gatos_em_tratamento": len(gatos),
        "gatos_com_necessidade": len(com_necessidade),
        "gatos_sem_total_definido": len(sem_total_definido),
    }


def resumo(target):
    with closing(_abrir_conexao(target)) as conn:
        if conn.backend == "postgresql":
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        else:
            conn.execute("BEGIN")
        fontes = [dict(row) for row in conn.execute(
            """SELECT a.fonte_medicacao AS fonte, a.quantidade AS abertura, a.corte,
                      COALESCE(i.quantidade, 0) AS entradas,
                      COALESCE(e.periodo, 0) AS saidas,
                      COALESCE(e.historico_zoomed, 0) AS historico_zoomed,
                      COALESCE(e.historico_vsatt, 0) AS historico_vsatt
                 FROM esporotricose_estoque_abertura a
            LEFT JOIN (
                       SELECT fonte_medicacao, SUM(quantidade) AS quantidade
                         FROM esporotricose_estoque_medicacao WHERE tipo='Entrada'
                     GROUP BY fonte_medicacao
                      ) i ON i.fonte_medicacao=a.fonte_medicacao
            LEFT JOIN (
                       SELECT fonte_medicacao,
                              SUM(CASE WHEN estoque_novo=1 THEN quantidade ELSE 0 END) AS periodo,
                              SUM(CASE WHEN estoque_novo=0 AND baixa_zoomed='Sim' THEN quantidade ELSE 0 END) AS historico_zoomed,
                              SUM(CASE WHEN estoque_novo=0 AND baixa_zoomed<>'Sim' THEN quantidade ELSE 0 END) AS historico_vsatt
                         FROM esporotricose_doentes_entregas
                     GROUP BY fonte_medicacao
                      ) e ON e.fonte_medicacao=a.fonte_medicacao
             ORDER BY a.fonte_medicacao"""
        )]
        if len(fontes) != len(core.FONTES_MEDICACAO):
            return {"aberto": False, "fontes": [], "pendentes": []}
        compensacao = core.resumo_compensacao_municipio(conn)
        aplicada = compensacao["aplicada"] if compensacao else 0
        for fonte in fontes:
            fonte["compensacao"] = aplicada if fonte["fonte"] == "SESA" else -aplicada
            fonte["saldo"] = fonte["abertura"] + fonte["entradas"] - fonte["saidas"] + fonte["compensacao"]
            fonte["saidas_registradas"] = fonte["saidas"] + fonte["historico_zoomed"] + fonte["historico_vsatt"]

        pendentes = [db.serialize_row(row) for row in conn.execute(
            """SELECT e.id_entrega, e.data_entrega AS data, e.fonte_medicacao AS fonte,
                      e.quantidade, e.registrado_por, d.id_animal_doente, d.nome AS animal
                 FROM esporotricose_doentes_entregas e
                 JOIN esporotricose_doentes_receitas r ON r.id_receita=e.id_receita
                 JOIN esporotricose_doentes_animais d ON d.id_animal_doente=r.id_animal_doente
                WHERE e.estoque_novo=1 AND e.baixa_zoomed='Não'
             ORDER BY e.data_entrega, e.id_entrega"""
        )]
        cobertura = _cobertura_tratamentos(conn, sum(int(fonte["saldo"]) for fonte in fontes))
        return {"aberto": True, "fontes": fontes, "pendentes": pendentes,
                "compensacao_municipio": compensacao, "cobertura_tratamentos": cobertura}


def extrato(target, fonte):
    fonte = _fonte(fonte)
    with closing(_abrir_conexao(target)) as conn:
        abertura = conn.execute(
            """SELECT quantidade, corte, responsavel
                 FROM esporotricose_estoque_abertura WHERE fonte_medicacao=?""",
            (fonte,),
        ).fetchone()
        if not abertura or not core.estoque_aberto(conn):
            raise core.ValidationError("O estoque aguarda a abertura conferida.")
        movimentos = [db.serialize_row(row) for row in conn.execute(
            """SELECT data, quantidade, origem AS referencia, 'Entrada' AS tipo,
                      NULL AS baixa_zoomed, NULL AS id_animal_doente, NULL AS id_entrega,
                      NULL AS registrado_por
                 FROM esporotricose_estoque_medicacao WHERE fonte_medicacao=? AND tipo='Entrada'
                UNION ALL
               SELECT e.data_entrega, e.quantidade, d.nome, 'Saída',
                      e.baixa_zoomed, d.id_animal_doente, e.id_entrega, e.registrado_por
                 FROM esporotricose_doentes_entregas e
                 JOIN esporotricose_doentes_receitas r ON r.id_receita=e.id_receita
                 JOIN esporotricose_doentes_animais d ON d.id_animal_doente=r.id_animal_doente
                WHERE e.fonte_medicacao=? AND e.estoque_novo=1
                UNION ALL
               SELECT e.data_entrega,
                      CASE WHEN ?='Município' THEN -e.compensacao_municipio ELSE e.compensacao_municipio END,
                      d.nome, CASE WHEN ?='Município' THEN 'Compensação para a SESA' ELSE 'Compensação do Município' END,
                      NULL, d.id_animal_doente, e.id_entrega, e.registrado_por
                 FROM esporotricose_doentes_entregas e
                 JOIN esporotricose_doentes_receitas r ON r.id_receita=e.id_receita
                 JOIN esporotricose_doentes_animais d ON d.id_animal_doente=r.id_animal_doente
                WHERE e.compensacao_municipio>0
             ORDER BY data DESC, tipo, referencia""",
            (fonte, fonte, fonte, fonte),
        )]
        historico = [db.serialize_row(row) for row in conn.execute(
            """SELECT e.data_entrega AS data, e.quantidade, d.nome AS animal, d.id_animal_doente,
                      e.id_entrega, e.baixa_zoomed, e.registrado_por
                 FROM esporotricose_doentes_entregas e
                 JOIN esporotricose_doentes_receitas r ON r.id_receita=e.id_receita
                 JOIN esporotricose_doentes_animais d ON d.id_animal_doente=r.id_animal_doente
                WHERE e.fonte_medicacao=? AND e.estoque_novo=0
             ORDER BY CASE WHEN e.data_entrega IS NULL THEN 1 ELSE 0 END, e.data_entrega DESC, e.id_entrega DESC""",
            (fonte,),
        )]
        return {"abertura": dict(abertura), "movimentos": movimentos, "historico": historico,
                "quantidade_historica": sum(item["quantidade"] for item in historico)}


def listar_saidas(target, *, fonte="", recorte="", pagina=1):
    if fonte:
        _fonte(fonte)
    if recorte not in {"", "periodo", "historico"}:
        raise core.ValidationError("Selecione o período das saídas.")
    tamanho = 25
    condicoes, params = [], []
    if fonte:
        condicoes.append("e.fonte_medicacao=?")
        params.append(fonte)
    if recorte:
        condicoes.append("e.estoque_novo=?")
        params.append(int(recorte == "periodo"))
    where = "WHERE " + " AND ".join(condicoes) if condicoes else ""
    with closing(_abrir_conexao(target)) as conn:
        if not core.estoque_aberto(conn):
            raise core.ValidationError("O estoque aguarda a abertura conferida.")
        total = conn.execute(
            f"SELECT COUNT(*) FROM esporotricose_doentes_entregas e {where}", params,
        ).fetchone()[0]
        paginas = max(1, (total + tamanho - 1) // tamanho)
        pagina = max(1, min(pagina, paginas))
        registros = [db.serialize_row(row) for row in conn.execute(
            f"""SELECT e.id_entrega, e.data_entrega AS data, e.quantidade,
                       e.fonte_medicacao AS fonte, e.estoque_novo, e.baixa_zoomed,
                       e.registrado_por, e.baixa_confirmada_por, e.compensacao_municipio,
                       d.nome AS animal, d.id_animal_doente
                  FROM esporotricose_doentes_entregas e
                  JOIN esporotricose_doentes_receitas r ON r.id_receita=e.id_receita
                  JOIN esporotricose_doentes_animais d ON d.id_animal_doente=r.id_animal_doente
                  {where}
              ORDER BY CASE WHEN e.data_entrega IS NULL THEN 1 ELSE 0 END,
                       e.data_entrega DESC, e.id_entrega DESC
                 LIMIT ? OFFSET ?""",
            [*params, tamanho, (pagina - 1) * tamanho],
        )]
    return {"registros": registros, "total": total, "pagina": pagina, "paginas": paginas}


def registrar_entrada(target, dados):
    fonte = _fonte(dados.get("fonte"))
    referencia = str(dados.get("referencia") or "").strip()
    quantidade = dados.get("quantidade")
    if type(quantidade) is not int or not 0 < quantidade <= 2_147_483_647:
        raise core.ValidationError("Informe uma quantidade inteira e positiva de cápsulas.")
    if not referencia:
        raise core.ValidationError("Informe a referência do recebimento.")
    try:
        dia = date.fromisoformat(dados.get("data") or "").isoformat()
    except (ValueError, TypeError) as exc:
        raise core.ValidationError("Informe a data do recebimento.") from exc
    agora = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with closing(_abrir_conexao(target)) as conn, conn:
        if not core.estoque_aberto(conn):
            raise core.ValidationError("O estoque aguarda a abertura conferida.")
        corte = conn.execute(
            "SELECT corte FROM esporotricose_estoque_abertura WHERE fonte_medicacao=?", (fonte,)
        ).fetchone()[0]
        if dia < corte[:10]:
            raise core.ValidationError("A entrada deve ser do período iniciado na abertura do estoque.")
        return db.insert_and_get_id(
            conn,
            """INSERT INTO esporotricose_estoque_medicacao
                         (data, tipo, quantidade, origem, fonte_medicacao, criado_em, atualizado_em)
                 VALUES (?, 'Entrada', ?, ?, ?, ?, ?)""",
            (dia, quantidade, referencia, fonte, agora, agora),
            "id_movimento",
        )


def confirmar_baixa(target, id_entrega, usuario):
    resultado = alterar_baixa(target, id_entrega, "Sim", usuario)
    resultado["confirmada_agora"] = resultado.pop("alterada_agora")
    return resultado


def alterar_baixa(target, id_entrega, baixa, usuario):
    if baixa not in ("Sim", "Não"):
        raise core.ValidationError("Selecione baixa confirmada ou pendente.")
    with closing(_abrir_conexao(target)) as conn, conn:
        core._travar_escrita_entrega(conn)
        if not core.estoque_aberto(conn):
            raise core.ValidationError("O estoque aguarda a abertura conferida.")
        entrega = conn.execute(
            """SELECT baixa_zoomed, baixa_confirmada_por, baixa_confirmada_em
                 FROM esporotricose_doentes_entregas WHERE id_entrega=? AND estoque_novo=1""",
            (id_entrega,),
        ).fetchone()
        if entrega is None or entrega["baixa_zoomed"] not in ("Sim", "Não"):
            raise core.ValidationError("A baixa só pode ser alterada em entregas do estoque atual.")
        if entrega["baixa_zoomed"] == baixa:
            return {**dict(entrega), "alterada_agora": False}

        confirmador, confirmada_em = core._confirmacao_baixa(entrega, baixa, usuario)
        conn.execute(
            """UPDATE esporotricose_doentes_entregas
                  SET baixa_zoomed=?, baixa_confirmada_por=?, baixa_confirmada_em=?
                WHERE id_entrega=?""",
            (baixa, confirmador, confirmada_em, id_entrega),
        )
        if has_request_context():
            audit.registrar_evento(
                None, "esporotricose_baixa_zoomed_alterada", entidade="esporotricose_entrega",
                entidade_id=id_entrega, conn=conn,
                detalhes={
                    "status_anterior": entrega["baixa_zoomed"],
                    "status_novo": baixa,
                    "confirmacao_anterior": {
                        "usuario": entrega["baixa_confirmada_por"], "data": entrega["baixa_confirmada_em"],
                    },
                },
            )
        return {"baixa_zoomed": baixa, "baixa_confirmada_por": confirmador,
                "baixa_confirmada_em": confirmada_em, "alterada_agora": True}
