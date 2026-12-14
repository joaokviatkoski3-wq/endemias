"""Consolida uma contagem física sem relançar entradas e entregas."""

import hashlib
import json
import os

from app_core import esporotricose as core, esporotricose_estoque as estoque


def _assinatura_entregas(conn):
    linhas = []
    for row in conn.execute("SELECT * FROM esporotricose_doentes_entregas ORDER BY id_entrega"):
        entrega = dict(row)
        entrega.pop("compensacao_municipio")
        linhas.append(entrega)
    conteudo = json.dumps(linhas, default=str, sort_keys=True).encode("utf-8")
    return len(linhas), hashlib.sha256(conteudo).hexdigest()


def aplicar(conn, *, esperados, fisico, instante, arquivo):
    """Executa dentro da transação do operador, com arquivo em diretório protegido."""
    core._travar_escrita_entrega(conn)
    if conn.backend == "postgresql":
        conn.execute("""LOCK TABLE esporotricose_estoque_abertura, esporotricose_estoque_medicacao,
                                 esporotricose_estoque_compensacao_municipio, auditoria_eventos
                          IN SHARE ROW EXCLUSIVE MODE""")
    antes = {f["fonte"]: f for f in estoque._saldos_por_fonte(conn)}
    quantidade_entregas, assinatura = _assinatura_entregas(conn)
    saldos = {fonte: int(item["saldo"]) for fonte, item in antes.items()}
    if (set(saldos) != set(fisico) or saldos != esperados
            or any(type(saldo) is not int or saldo < 0 for saldo in fisico.values())):
        raise ValueError("Os saldos mudaram desde a conferência.")

    regra = conn.execute("SELECT * FROM esporotricose_estoque_compensacao_municipio WHERE id=1").fetchone()
    entregas = [dict(row) for row in conn.execute(
        """SELECT id_entrega, compensacao_municipio FROM esporotricose_doentes_entregas
            WHERE compensacao_municipio<>0 ORDER BY id_entrega"""
    )]
    legado = sum(row["compensacao_municipio"] for row in entregas)
    if not regra or regra["limite"] <= 0 or legado != regra["limite"]:
        raise ValueError("A etapa anterior ainda não atingiu o limite autorizado.")

    eventos_exclusivos = [dict(row) for row in conn.execute(
        """SELECT * FROM auditoria_eventos WHERE acao IN
           ('esporotricose_compensacao_municipio_aplicada', 'esporotricose_compensacao_municipio_estornada')
           ORDER BY id_evento"""
    )]
    edicoes = [dict(row) for row in conn.execute(
        """SELECT * FROM auditoria_eventos WHERE acao='esporotricose_entrega_editada'
            AND detalhes_json LIKE '%compensacao_municipio%' ORDER BY id_evento"""
    )]
    ajustes = {
        fonte: fisico[fonte] - saldo + (legado if fonte == "SESA" else -legado)
        for fonte, saldo in saldos.items()
    }
    acervo = {"instante": instante, "antes": antes, "fisico": fisico, "ajustes": ajustes,
              "regra_anterior": dict(regra), "entregas": entregas,
              "eventos_exclusivos": eventos_exclusivos, "edicoes_originais": edicoes}
    conteudo = json.dumps(acervo, default=str, ensure_ascii=False, indent=2).encode("utf-8")
    with arquivo.open("xb") as destino:
        destino.write(conteudo)
        destino.flush()
        os.fsync(destino.fileno())

    for fonte, delta in ajustes.items():
        referencia = f"Contagem física · saldo conferido de {fisico[fonte]} cápsulas"
        conn.execute(
            """INSERT INTO esporotricose_estoque_medicacao
                 (data, tipo, quantidade, origem, fonte_medicacao, criado_em, atualizado_em)
               VALUES (?, 'Acerto de saldo', ?, ?, ?, ?, ?)""",
            (instante[:10], delta, referencia, fonte, instante, instante),
        )
    conn.execute("UPDATE esporotricose_doentes_entregas SET compensacao_municipio=0 WHERE compensacao_municipio<>0")
    conn.execute("DELETE FROM esporotricose_estoque_compensacao_municipio WHERE id=1")
    for evento in eventos_exclusivos:
        conn.execute("DELETE FROM auditoria_eventos WHERE id_evento=?", (evento["id_evento"],))
    for evento in edicoes:
        detalhes = json.loads(evento["detalhes_json"])
        for estado in ("antes", "depois"):
            if isinstance(detalhes.get(estado), dict):
                detalhes[estado].pop("compensacao_municipio", None)
        conn.execute("UPDATE auditoria_eventos SET detalhes_json=? WHERE id_evento=?",
                     (json.dumps(detalhes, ensure_ascii=False), evento["id_evento"]))

    depois = {f["fonte"]: f for f in estoque._saldos_por_fonte(conn)}
    if depois != {fonte: {**item, "saldo": fisico[fonte]} for fonte, item in antes.items()}:
        raise RuntimeError("A conferência alterou outros totais ou produziu um saldo incorreto.")
    if _assinatura_entregas(conn) != (quantidade_entregas, assinatura):
        raise RuntimeError("Os dados das entregas foram alterados.")
    return {"antes": saldos, "depois": fisico, "capsulas_consolidadas": legado,
            "entregas_preservadas": quantidade_entregas,
            "eventos_arquivados": len(eventos_exclusivos) + len(edicoes),
            "arquivo_sha256": hashlib.sha256(conteudo).hexdigest()}
