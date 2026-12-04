"""Histórico pessoal dos diários e das visitas oficiais vinculadas ao agente."""
from datetime import date, datetime
import json

from app_core import db, escopo_agente, formulario_revisao, formularios, formularios_kobo, setores
from app_core import visitas_integradas, work_types


POR_PAGINA = 20
LIMITE_OFFLINE = 100
RG = "rg_atualizacao"
SITUACOES = {
    "rascunho": "Rascunho",
    "fila": "Na fila deste aparelho",
    "corrigir": "Falha no envio",
    "enviado": "Enviado para revisão",
    "em_revisao": "Em revisão",
    "devolvido": "Devolvido",
    "aprovado": "Aprovado",
    "oficializado": "Registrado",
}
TIPOS_OFICIAIS = (*work_types.WORK_TYPE_CODES, "LIRA")


def atividades(usuario):
    catalogo = {item["tipo"]: item["titulo"] for item in formularios_kobo.catalogo(usuario)}
    if "kobo_TBO" in catalogo:
        catalogo["kobo_TBO"] = "Bloqueio de Ovitrampa"
    if setores.atual() != "ambiental":
        catalogo[RG] = "Registro Geográfico (RG)"
    return catalogo


def _data(valor):
    return str(valor or "")[:10]


def _diarios(conn, ident, tipos, status):
    if not db.table_exists(conn, "formularios"):
        return
    marcas = ",".join("?" for _ in tipos)
    params = [ident, *tipos]
    where = ""
    if status:
        where = " AND status=?"
        params.append(status)
    rows = conn.execute(
        f"""SELECT id_formulario, tipo_formulario, status, criado_em, enviado_em,
                   motivo_devolucao, payload_json
            FROM formularios
            WHERE usuario_id=? AND tipo_formulario IN ({marcas}){where}
            ORDER BY id_formulario DESC""", params)
    definicoes = {}
    for row in rows:
        tipo = row["tipo_formulario"]
        resumo = formulario_revisao.resumir(json.loads(row["payload_json"]), tipo, definicoes, {})
        ident_form = row["id_formulario"]
        href = ("/formularios/rg-campo?aba=envios" if tipo == RG else
                f"/formularios/kobo/{tipo.removeprefix(formularios_kobo.KIND_PREFIX)}?envio={ident_form}")
        yield {
            "id": ident_form,
            "tipo": tipo,
            "status": row["status"],
            "data": _data(resumo.get("data") or row["enviado_em"] or row["criado_em"]),
            "localidade": resumo.get("localidade"),
            "quarteirao": resumo.get("quadra"),
            "motivo": row["motivo_devolucao"] if row["status"] == "devolvido" else None,
            "href": href,
        }


def _oficiais(conn, target, usuario, tipos, inicio, fim):
    if setores.atual() == "ambiental":
        return
    codigos = [codigo for codigo in TIPOS_OFICIAIS
               if "kobo_" + ("LIRAA" if codigo == "LIRA" else codigo) in tipos]
    if not codigos or not all(db.table_exists(conn, tabela) for tabela in ("visitas", "visita_agentes")):
        return
    agente = escopo_agente.agente_proprio(target, usuario)
    if not agente:
        return
    marcas = ",".join("?" for _ in codigos)
    params = [agente["id_agente"], *codigos]
    where = [f"UPPER(TRIM(v.tipo)) IN ({marcas})"]
    if inicio:
        where.append("SUBSTR(CAST(v.data AS TEXT),1,10)>=?")
        params.append(inicio)
    if fim:
        where.append("SUBSTR(CAST(v.data AS TEXT),1,10)<=?")
        params.append(fim)
    if db.table_exists(conn, "formularios"):
        where.append("""NOT EXISTS (
            SELECT 1 FROM formularios f WHERE f.usuario_id=? AND f.status='oficializado'
            AND v.kobo_uuid='vsatt-' || f.uuid_cliente
        )""")
        params.append(usuario["id_usuario"])
    rows = visitas_integradas.integrar(conn).execute(f"""
        SELECT v.id_visita, v.tipo, v.data, v.localidade, v.quarteirao
        FROM visitas v
        WHERE EXISTS (SELECT 1 FROM visita_agentes a WHERE a.id_visita=v.id_visita AND a.id_agente=?)
          AND {" AND ".join(where)}
    """, params)
    for row in rows:
        codigo = row["tipo"].strip().upper()
        yield {
            "id": str(row["id_visita"]),
            "tipo": "kobo_" + ("LIRAA" if codigo == "LIRA" else codigo),
            "status": "oficializado",
            "data": _data(row["data"]),
            "localidade": row["localidade"],
            "quarteirao": row["quarteirao"],
            "origem": "cadastro",
        }


def pesquisar(target, usuario, args, *, copia=False):
    catalogo = atividades(usuario)
    tipo, status = args.get("tipo", ""), args.get("status", "")
    if tipo and tipo not in catalogo:
        raise ValueError("Selecione uma atividade disponível para esta conta.")
    if status and status not in SITUACOES:
        raise ValueError("Selecione uma situação válida.")
    try:
        inicio, fim = (date.fromisoformat(args[key]).isoformat() if args.get(key) else ""
                       for key in ("inicio", "fim"))
        pagina = max(1, int(args.get("pagina") or 1))
    except ValueError:
        raise ValueError("Confira as datas e a página da consulta.") from None
    if inicio and fim and inicio > fim:
        raise ValueError("A data inicial deve ser anterior ou igual à data final.")
    tipos = [tipo] if tipo else list(catalogo)
    itens = []
    if tipos:
        conn = db.connect(target)
        try:
            itens = [item for item in _diarios(conn, usuario["id_usuario"], tipos, status)
                     if (not inicio or item["data"] >= inicio) and (not fim or item["data"] <= fim)]
            if not status or status == "oficializado":
                itens.extend(_oficiais(conn, target, usuario, tipos, inicio, fim))
        finally:
            conn.close()
    itens.sort(key=lambda item: (item["data"], "origem" not in item,
                                 item["id"] if "origem" not in item else str(item["id"])), reverse=True)
    tamanho = LIMITE_OFFLINE if copia else POR_PAGINA
    inicio_pagina = (pagina - 1) * tamanho
    visiveis = itens[inicio_pagina:inicio_pagina + tamanho]
    if copia:
        for item in visiveis:
            item.pop("motivo", None)
            item.pop("href", None)
    return {"itens": visiveis, "total": len(itens), "pagina": pagina, "por_pagina": tamanho}


def pacote(target, usuario):
    return {**pesquisar(target, usuario, {}, copia=True),
            "baixado_em": datetime.now().astimezone().isoformat(timespec="seconds")}
