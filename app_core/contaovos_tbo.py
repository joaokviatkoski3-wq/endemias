"""Consulta de grupos TBO para a futura fila de envio ao Conta Ovos.

Esta etapa apenas consulta visitas locais. Nenhum status e alterado e nenhuma
informacao e transmitida a servicos externos.
"""

from app_core import db as db_core


DATA_INICIAL = "2026-12-01"


def grupos(db_target):
    conn = db_core.connect(db_target)
    try:
        rows = conn.execute(
            """SELECT v.data, v.id_localidade, MAX(v.localidade) AS localidade, v.quarteirao,
                      COUNT(*) AS visitas,
                      SUM(CASE WHEN v.CONTAOVOS_STATUS = 0 THEN 1 ELSE 0 END) AS pendentes,
                      SUM(CASE WHEN v.CONTAOVOS_STATUS IS NULL THEN 1 ELSE 0 END) AS sem_status
                 FROM visitas v
                WHERE v.tipo = 'TBO' AND v.data >= ?
                GROUP BY v.data, v.id_localidade, v.quarteirao
                ORDER BY v.data, v.id_localidade, v.quarteirao""",
            (DATA_INICIAL,),
        ).fetchall()
        return [db_core.serialize_row(row) for row in rows]
    finally:
        conn.close()
