"""Fila de grupos TBO. Cada envio conserva a prévia e seu resultado."""

import hashlib
import json
import unicodedata
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

from app_core import contaovos_client, db as db_core, sispncd


DATA_INICIAL = "2026-12-01"
SCHEMA = Path(__file__).resolve().parents[1] / "migrations/postgresql/0060_contaovos_tbo.sql"
CATEGORIAS = {
    "residencia": "residence", "comercio": "commercial", "terreno baldio": "empty",
    "ponto estrategico": "strategy", "imovel especial": "special",
    "outros": "another", "outro": "another", "tb": "empty", "pe": "strategy",
}
SITUACOES = {"normal", "recuperado", "fechado", "recusa"}


def _agora():
    return datetime.now(timezone.utc).isoformat()


def _normalizar(value):
    return "".join(
        char for char in unicodedata.normalize("NFKD", str(value or "").strip().lower().replace("_", " "))
        if not unicodedata.combining(char)
    )


def _conectar(target):
    conn = db_core.connect(target)
    if conn.backend == "sqlite":
        try:
            conn.executescript(SCHEMA.read_text(encoding="utf-8").replace(
                "CREATE TABLE ", "CREATE TABLE IF NOT EXISTS "
            ))
        except Exception:
            conn.close()
            raise
    return conn


def _chave(data, localidade, quarteirao):
    return (
        sispncd.parse_iso_date(data),
        sispncd.parse_int(localidade, "localidade", 1),
        sispncd.parse_int(quarteirao, "quarteirão", 1),
    )


def _inicio(conn):
    return conn.execute("SELECT * FROM contaovos_tbo_inicio WHERE unico=1").fetchone()


def _envio(conn, chave):
    return conn.execute(
        """SELECT * FROM contaovos_tbo_envios
           WHERE data=? AND id_localidade=? AND quarteirao=?""", chave,
    ).fetchone()


def grupos(db_target):
    conn = _conectar(db_target)
    try:
        inicio = _inicio(conn)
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
        return [_apresentar(conn, db_core.serialize_row(row), inicio) for row in rows]
    finally:
        conn.close()


def _apresentar(conn, grupo, inicio):
    chave = (grupo["data"], grupo["id_localidade"], grupo["quarteirao"])
    grupo["status"] = "aguardando_inicio"
    if chave[1] is None or not chave[2]:
        grupo["status"] = "territorio_incompleto"
        return grupo
    envio = _envio(conn, chave)
    if envio:
        destino = str(envio["bloco_remoto"])
        grupo.update(status=envio["status"], http=envio["http"])
        if destino.startswith("codigo:"):
            grupo["codigo_remoto"] = destino.removeprefix("codigo:")
        else:
            grupo["bloco_remoto"] = destino
        try:
            mudou = json.loads(envio["snapshot"])["hash"] != _previa(conn, chave)["hash"]
        except ValueError:
            mudou = True
        grupo["alterado"] = mudou
    elif grupo["visitas"] == grupo["pendentes"] + grupo["sem_status"]:
        if inicio:
            manual = chave[0] == DATA_INICIAL and chave[1:] != (
                inicio["id_localidade"], inicio["quarteirao"],
            )
            grupo["status"] = "historico" if manual else "pendente"
    else:
        grupo["status"] = "historico" if not (grupo["pendentes"] + grupo["sem_status"]) else "misto"
    return grupo


def iniciar(target, localidade, quarteirao, operador):
    chave = _chave(DATA_INICIAL, localidade, quarteirao)
    conn = _conectar(target)
    try:
        grupo = _previa(conn, chave)
        if any(item["enviado_manual"] for item in grupo["visitas"]):
            raise ValueError("O primeiro grupo precisa estar integralmente pendente.")
        cursor = conn.execute(
            """INSERT INTO contaovos_tbo_inicio VALUES (1,?,?,?,?)
               ON CONFLICT (unico) DO NOTHING""", (*chave[1:], operador, _agora()),
        )
        if not cursor.rowcount:
            raise ValueError("O primeiro grupo já foi definido.")
        conn.commit()
    finally:
        conn.close()


def previa(target, data, localidade, quarteirao):
    conn = _conectar(target)
    try:
        chave = _chave(data, localidade, quarteirao)
        grupo = _previa(conn, chave)
        envio = _envio(conn, chave)
        if envio:
            grupo["enviado"] = json.loads(envio["snapshot"])
            grupo["registrado_em"] = envio["registrado_em"]
            grupo["revisao"] = json.loads(envio["revisao"]) if envio["revisao"] else None
            grupo["recusas_anteriores"] = json.loads(envio["recusas_anteriores"])
        return grupo
    finally:
        conn.close()


def _previa(conn, chave):
    rows = conn.execute(
        """SELECT v.id_visita, v.logradouro, v.numero, v.visita, v.tipo_imovel,
                  v.CONTAOVOS_STATUS AS status_antigo,
                  CASE WHEN EXISTS (SELECT 1 FROM coletas c WHERE c.id_visita=v.id_visita)
                       THEN 1 ELSE 0 END AS positiva,
                  di.tipo_deposito, di.inspecionado, di.eliminado, di.tratado, di.qtd_carga
             FROM visitas v LEFT JOIN depositos_inspecionados di ON di.id_visita=v.id_visita
            WHERE v.tipo='TBO' AND v.data=? AND v.id_localidade=? AND v.quarteirao=?
            ORDER BY v.id_visita, di.tipo_deposito""", chave,
    ).fetchall()
    if not rows or chave[0] < DATA_INICIAL:
        raise ValueError("Grupo TBO não encontrado no período de integração.")

    visitas = {}
    depositos = {code.lower(): [0, 0, 0, Decimal(0)] for code in sispncd.DEPOSIT_TYPES}
    erros = set()
    for row in rows:
        item = visitas.setdefault(row["id_visita"], {
            "id": row["id_visita"], "logradouro": row["logradouro"], "numero": row["numero"],
            "situacao": row["visita"], "tipo": row["tipo_imovel"], "positiva": bool(row["positiva"]),
            "tratada": False, "enviado_manual": row["status_antigo"] == 1,
        })
        if row["tipo_deposito"] is None:
            continue
        code = str(row["tipo_deposito"]).lower()
        if code not in depositos:
            erros.add("Há depósito sem categoria reconhecida.")
            continue
        numeros = [int(row[name] or 0) for name in ("inspecionado", "eliminado", "tratado")]
        carga = Decimal(str(row["qtd_carga"] or 0))
        if not carga.is_finite() or carga < 0 or min(numeros) < 0:
            erros.add("Há quantidade de depósito ou larvicida inválida.")
            continue
        for index, valor in enumerate([*numeros, carga]):
            depositos[code][index] += valor
        item["tratada"] |= numeros[2] > 0

    imoveis = {kind: [0, 0, 0, 0] for kind in CATEGORIAS.values()}
    for item in visitas.values():
        categoria = CATEGORIAS.get(_normalizar(item["tipo"]))
        situacao = _normalizar(item["situacao"])
        if categoria is None or situacao not in SITUACOES:
            erros.add("Há imóvel com tipo ou situação não reconhecidos.")
            continue
        pendente = situacao in {"fechado", "recusa"}
        if pendente and (item["positiva"] or item["tratada"]):
            erros.add("Há imóvel fechado ou recusado com coleta ou tratamento.")
        totais = imoveis[categoria]
        totais[0] += not pendente
        totais[1] += pendente
        totais[2] += item["positiva"]
        totais[3] += item["tratada"]

    payload = {"date": chave[0]}
    for categoria, (visitados, pendentes, positivos, tratados) in imoveis.items():
        payload[f"block_land_{categoria}"] = visitados
        for campo, valor in zip(("out", "breedings", "treated"), (pendentes, positivos, tratados)):
            payload[f"action_land_{categoria}_{campo}"] = valor
    for categoria, (quantidade, eliminado, tratado, carga) in depositos.items():
        if carga >= 500:
            erros.add("Há categoria com 500 g ou mais. O Conta Ovos converteria o valor automaticamente.")
        for campo, valor in zip(
            ("quantity", "eliminated", "treated", "larvicid"),
            (quantidade, eliminado, tratado, format(carga.normalize(), "f")),
        ):
            payload[f"action_deposit_{categoria}_{campo}"] = valor

    conteudo = {"payload": payload, "visitas": list(visitas.values()), "erros": sorted(erros)}
    canonico = json.dumps(
        {"linhas": [dict(row) for row in rows], "payload": payload},
        ensure_ascii=False, sort_keys=True, default=str,
    )
    conteudo["hash"] = hashlib.sha256(canonico.encode()).hexdigest()
    return conteudo


def consultar_bloco(key, block_id):
    """Consulta o identificador interno, sempre no escopo municipal."""
    block_id = sispncd.parse_int(block_id, "ID remoto", 1, 2147483647)
    for page in range(1, contaovos_client.MAX_PAGE + 1):
        rows = contaovos_client.private_blocks_page(key, page)
        if not rows:
            break
        for row in rows:
            if not isinstance(row, dict) or str(row.get("block_id")) != str(block_id):
                continue
            if (
                str(row.get("municipality_code")) != contaovos_client.EXPECTED_MUNICIPALITY_CODE
                or row.get("state_code") != contaovos_client.EXPECTED_STATE_CODE
            ):
                raise ValueError("O quarteirão remoto não pertence ao município esperado.")
            return {name: row.get(name) for name in (
                "block_id", "block_group_id", "action_address_district",
                "action_address_sector", "latitude", "longitude",
            )}
    raise ValueError("O ID não foi localizado no histórico remoto do município.")


def enviar(target, data, localidade, quarteirao, block_id, hash_previa, operador, key, *, cadastro=None):
    chave = _chave(data, localidade, quarteirao)
    if chave[0] > date.today().isoformat():
        raise ValueError("A data da visita não pode ser futura.")
    if cadastro is None:
        bloco = consultar_bloco(key, block_id)
        campos_destino = {"block_id": int(bloco["block_id"])}
        destino = str(bloco["block_id"])
    else:
        if block_id is not None or cadastro.get("block_group_id") != str(chave[2]):
            raise ValueError("O código do destino diverge do quarteirão conferido.")
        contaovos_client.validate_private_access(key)
        campos_destino = cadastro
        destino = "codigo:" + cadastro["block_group_id"]
    conn = _conectar(target)
    try:
        inicio = _inicio(conn)
        if not inicio or (chave[0] == DATA_INICIAL and chave[1:] != (
            inicio["id_localidade"], inicio["quarteirao"],
        )):
            raise ValueError("Grupo fora do recorte autorizado para envio.")
        grupo = _previa(conn, chave)
        if grupo["hash"] != hash_previa:
            raise ValueError("As visitas mudaram. Abra a prévia novamente.")
        if grupo["erros"] or any(item["enviado_manual"] for item in grupo["visitas"]):
            raise ValueError("O grupo tem inconsistências ou visitas lançadas manualmente.")
        grupo["payload"].update(campos_destino)
        # A reserva fica gravada mesmo se o servidor parar durante o POST.
        cursor = conn.execute(
            """INSERT INTO contaovos_tbo_envios
               (data,id_localidade,quarteirao,bloco_remoto,status,snapshot,operador,registrado_em)
               VALUES (?,?,?,?,'enviando',?,?,?) ON CONFLICT DO NOTHING""",
            (*chave, destino, json.dumps(grupo, ensure_ascii=False), operador, _agora()),
        )
        if not cursor.rowcount:
            anterior = _envio(conn, chave)
            if not anterior or anterior["status"] != "recusado" or str(anterior["bloco_remoto"]) != destino:
                raise ValueError("Já existe um envio para este grupo ou para este bloco remoto nessa data.")
            recusas = json.loads(anterior["recusas_anteriores"])
            recusas.append({campo: anterior[campo] for campo in (
                "snapshot", "http", "registrado_em", "operador",
            )})
            cursor = conn.execute(
                """UPDATE contaovos_tbo_envios
                     SET status='enviando', snapshot=?, operador=?, registrado_em=?,
                         http=NULL, recusas_anteriores=?
                   WHERE data=? AND id_localidade=? AND quarteirao=?
                     AND status='recusado' AND recusas_anteriores=?""",
                (json.dumps(grupo, ensure_ascii=False), operador, _agora(),
                 json.dumps(recusas), *chave, anterior["recusas_anteriores"]),
            )
            if not cursor.rowcount:
                raise ValueError("A tentativa anterior já foi atualizada. Reabra o grupo.")
        conn.commit()
        resultado = contaovos_client.send_action(key, grupo["payload"])
        http = resultado["status_code"]
        if resultado["ok"]:
            status = "aceito"
        elif http == 409:
            status = "conflito"
        elif http in {400, 401, 403, 404, 422}:
            status = "recusado"
        else:
            status = "incerto"
        conn.execute(
            """UPDATE contaovos_tbo_envios SET status=?, http=?
               WHERE data=? AND id_localidade=? AND quarteirao=? AND status='enviando'""",
            (status, http, *chave),
        )
        conn.commit()
        return {"status": status, "http": http}
    finally:
        conn.close()


def conciliar(target, data, localidade, quarteirao, referencia, operador):
    """A confirmação humana documenta o registro remoto já conferido."""
    chave = _chave(data, localidade, quarteirao)
    referencia = str(referencia or "").strip()
    if not referencia or len(referencia) > 300:
        raise ValueError("Informe a referência da ação conferida no Conta Ovos (até 300 caracteres).")
    conn = _conectar(target)
    try:
        envio = _envio(conn, chave)
        if not envio or envio["status"] not in {"aceito", "conflito", "incerto", "enviando", "recusado"}:
            raise ValueError("O grupo não está aguardando conciliação.")
        if json.loads(envio["snapshot"])["hash"] != _previa(conn, chave)["hash"]:
            raise ValueError("As visitas mudaram desde o envio. Confira a versão enviada antes de qualquer ajuste.")
        revisao = json.dumps({"referencia": referencia, "operador": operador, "data": _agora()})
        cursor = conn.execute(
            """UPDATE contaovos_tbo_envios SET status='confirmado', revisao=?
               WHERE data=? AND id_localidade=? AND quarteirao=? AND status=?""",
            (revisao, *chave, envio["status"]),
        )
        if not cursor.rowcount:
            raise ValueError("O estado mudou. Atualize a lista e confira novamente.")
        conn.commit()
    finally:
        conn.close()
