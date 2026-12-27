"""Histórico pessoal dos diários e das visitas oficiais vinculadas ao agente."""
from collections import defaultdict
from datetime import date, datetime
import json
import re

from app_core import db, escopo_agente, formulario_revisao, formularios, formularios_kobo, setores
from app_core import visitas_integradas, work_types
from app_core.formulario_campo import chave


POR_PAGINA = 20
LIMITE_OFFLINE = 100
RG = "rg_atualizacao"
SITUACOES = {
    "rascunho": "Rascunho",
    "fila": "Na fila deste aparelho",
    "corrigir": "Falha no envio",
    "enviado": "Enviado para revisão",
    "em_revisao": "Em revisão",
    "aprovado": "Aprovado",
    "oficializado": "Registrado",
}
TIPOS_OFICIAIS = (*work_types.WORK_TYPE_CODES, "LIRA")
EM_ANDAMENTO = ("enviado", "em_revisao", "aprovado")
ATIVIDADES_VISITA = {"kobo_" + codigo for codigo in (*work_types.WORK_TYPE_CODES, "BRI", "RECOLHIMENTO", "ESPOROTRICOSE")}
TUBO = re.compile(r"(?:(?:numero|nmero|num|n)(?:do|de)?)?(?:tubo|tubito)[0-9]*$")
CAMPOS_DIARIO = {
    "morador": {"morador", "nomedomorador", "nomemorador", "nomedoresponsavel"},
    "situacao_imovel": {"visita", "situacaodavisita", "situacaodoimovel"},
    "tipo_imovel": {"tipodoimovel", "tipoimovel", "imovel"},
    "observacoes": {"observacoes", "observacao", "obs"},
    "hora_inicio": {"hora", "horainicio", "horadeinicio", "digiteahora"},
    "hora_fim": {"horafim", "horadefim"},
    "sequencia": {"sequencia"},
    "lado": {"lado", "ladodoquarteirao"},
    "ciclo": {"ciclo"},
}


def _opcao(valor, options):
    return next((opt["label"] for opt in options if opt["value"] == str(valor)), valor)


def _detalhes_diario(payload, definicao):
    valores = payload.get("values") or {}
    campos = {}
    for path, valor in valores.items():
        if valor in (None, ""):
            continue
        nome = chave(path.rsplit("/", 1)[-1])
        for campo, aliases in CAMPOS_DIARIO.items():
            if nome in aliases:
                campos[campo] = _opcao(valor, definicao.get(path, {}).get("options", []))
    grupos = [[valores], *(payload.get("repeats") or {}).values()]
    tubos = [str(valor) for grupo in grupos for row in grupo if isinstance(row, dict)
             for path, valor in row.items() if valor and TUBO.fullmatch(chave(path.rsplit("/", 1)[-1]))]
    campos["coletas"] = [{"num_tubo": tubo} for tubo in tubos]
    return campos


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
    if status == "revisao":
        where = " AND status IN (?,?,?)"
        params.extend(EM_ANDAMENTO)
    elif status:
        where = " AND status=?"
        params.append(status)
    rows = conn.execute(
        f"""SELECT id_formulario, tipo_formulario, status, criado_em, enviado_em,
                   payload_json, uuid_cliente
            FROM formularios
            WHERE usuario_id=? AND tipo_formulario IN ({marcas}){where}
            ORDER BY id_formulario DESC""", params)
    definicoes = {}
    agentes = ({row["id_agente"]: row["nome"] for row in conn.execute("SELECT id_agente, nome FROM agentes")}
               if db.table_exists(conn, "agentes") else {})
    for row in rows:
        tipo = row["tipo_formulario"]
        payload = json.loads(row["payload_json"])
        resumo = formulario_revisao.resumir(payload, tipo, definicoes, agentes)
        logradouro = resumo.get("logradouro")
        if tipo == RG:
            ruas = (linha["logradouro"] for linha in payload.get("linhas", []) if linha.get("logradouro"))
            logradouro = " · ".join(dict.fromkeys(ruas))
        ident_form = row["id_formulario"]
        href = ("/formularios/rg-campo?aba=envios" if tipo == RG else
                f"/formularios/kobo/{tipo.removeprefix(formularios_kobo.KIND_PREFIX)}?envio={ident_form}")
        detalhes = _detalhes_diario(payload, definicoes.get(
            (tipo.removeprefix(formularios_kobo.KIND_PREFIX), payload.get("versao")), {}))
        yield {
            **detalhes,
            "_uuid": "vsatt-" + str(row["uuid_cliente"]),
            "equipe": resumo["equipe"],
            "id": ident_form,
            "tipo": tipo,
            "status": row["status"],
            "data": _data(resumo.get("data") or row["enviado_em"] or row["criado_em"]),
            "localidade": resumo.get("localidade"),
            "quarteirao": resumo.get("quadra"),
            "logradouro": logradouro,
            "endereco": resumo.get("endereco"),
            "href": href,
        }


def _oficiais(conn, target, usuario, tipos, inicio, fim):
    agente = escopo_agente.agente_proprio(target, usuario)
    if not agente:
        return
    agente_id = agente["id_agente"]
    yield from _atividades_registradas(conn, agente_id, tipos, inicio, fim)
    if setores.atual() == "ambiental":
        return
    codigos = [codigo for codigo in TIPOS_OFICIAIS
               if "kobo_" + ("LIRAA" if codigo == "LIRA" else codigo) in tipos]
    if not codigos or not all(db.table_exists(conn, tabela) for tabela in ("visitas", "visita_agentes")):
        return
    marcas = ",".join("?" for _ in codigos)
    params = [agente_id, *codigos]
    where = [f"UPPER(TRIM(v.tipo)) IN ({marcas})"]
    if inicio:
        where.append("SUBSTR(CAST(v.data AS TEXT),1,10)>=?")
        params.append(inicio)
    if fim:
        where.append("SUBSTR(CAST(v.data AS TEXT),1,10)<=?")
        params.append(fim)
    consulta = visitas_integradas.integrar(conn)
    rows = consulta.execute(f"""
        SELECT v.id_visita, v.kobo_uuid, v.tipo, v.data, v.localidade, v.quarteirao, v.logradouro, v.numero,
               v.visita, v.morador, v.tipo_imovel, v.observacoes, v.hora_inicio, v.hora_fim, v.ciclo, v.sequencia, v.lado
        FROM visitas v
        WHERE EXISTS (SELECT 1 FROM visita_agentes a WHERE a.id_visita=v.id_visita AND a.id_agente=?)
          AND {" AND ".join(where)}
    """, params).fetchall()
    ids = [row["id_visita"] for row in rows]
    equipes, coletas = defaultdict(list), defaultdict(list)
    # Estes nomes vêm apenas das visitas em que a conta tem vínculo como participante.
    for pos in range(0, len(ids), 800):
        lote = ids[pos:pos + 800]
        lista = ",".join("?" for _ in lote)
        for registro in consulta.execute(f"""
            SELECT va.id_visita, a.nome FROM visita_agentes va JOIN agentes a ON a.id_agente=va.id_agente
             WHERE va.id_visita IN ({lista}) ORDER BY a.nome""", lote):
            equipes[registro["id_visita"]].append(registro["nome"])
        if db.table_exists(conn, "coletas"):
            for registro in consulta.execute(f"""
                SELECT id_visita, num_tubo, codigo_deposito, tipo_deposito, deposito_eliminado
                  FROM coletas WHERE id_visita IN ({lista}) ORDER BY num_tubo, id_coleta""", lote):
                coleta = dict(registro)
                coletas[coleta.pop("id_visita")].append(coleta)
    for row in rows:
        codigo = row["tipo"].strip().upper()
        ident = row["id_visita"]
        yield {
            "id": str(ident),
            "_uuid": row["kobo_uuid"],
            "tipo": "kobo_" + ("LIRAA" if codigo == "LIRA" else codigo),
            "status": "oficializado",
            "data": _data(row["data"]),
            "localidade": row["localidade"],
            "quarteirao": row["quarteirao"],
            "logradouro": row["logradouro"],
            "endereco": ", ".join(str(valor) for valor in (row["logradouro"], row["numero"]) if valor),
            "situacao_imovel": row["visita"],
            "equipe": equipes[ident],
            "coletas": coletas[ident],
            **{campo: str(row[campo]) if row[campo] is not None else None
               for campo in ("morador", "tipo_imovel", "observacoes", "hora_inicio", "hora_fim", "ciclo", "sequencia", "lado")},
            "origem": "cadastro",
        }


def _atividades_registradas(conn, agente_id, tipos, inicio, fim):
    if setores.atual() == "ambiental":
        fontes = [("ESPOROTRICOSE", "esporotricose_visitas", "esporotricose_visita_agentes", "id_visita",
                   "v.logradouro,v.numero,v.quarteirao,v.hora_inicio,v.hora_fim,v.visita AS situacao_imovel,"
                   "v.tipo_imovel,v.morador,v.observacoes")]
    else:
        fontes = [
            ("BRI", "bri_registros", "bri_agentes", "id_bri",
             "v.logradouro,v.numero,v.quarteirao,v.hora AS hora_inicio,v.local_tratamento,v.destino_tratamento,"
             "v.quantidade_carga,v.numero_ovitrampa"),
            ("RECOLHIMENTO", "recolhimentos", "recolhimento_agentes", "id_recolhimento",
             "v.hora AS hora_inicio,v.pneu,v.louca_sanitaria,v.tv,v.parachoque,v.outros,v.total_materiais"),
        ]
    for codigo, tabela, vinculos, pk, campos in fontes:
        tipo = "kobo_" + codigo
        if tipo not in tipos or not all(db.table_exists(conn, t) for t in (tabela, vinculos)):
            continue
        # Base legada pode anteceder algum dos campos complementares.
        cols = [campo for campo in campos.split(",")
                if db.column_exists(conn, tabela, campo.split()[0].removeprefix("v."))]
        selecao = ", " + ", ".join(cols) if cols else ""
        params = [agente_id]
        recorte = ""
        for limite, operador in ((inicio, ">="), (fim, "<=")):
            if limite:
                recorte += f" AND SUBSTR(CAST(v.data AS TEXT),1,10){operador}?"
                params.append(limite)
        rows = conn.execute(f"""
            SELECT v.{pk} AS ident,v.kobo_uuid,v.data,v.localidade,{vinculos}.id_agente,a.nome{selecao}
            FROM {tabela} v JOIN {vinculos} ON {vinculos}.{pk}=v.{pk}
            JOIN agentes a ON a.id_agente={vinculos}.id_agente
            WHERE EXISTS (SELECT 1 FROM {vinculos} alvo WHERE alvo.{pk}=v.{pk} AND alvo.id_agente=?)
            {recorte} ORDER BY v.{pk},a.nome""", params)
        registros = {}
        for row in rows:
            dados = dict(row)
            ident = str(dados.pop("ident"))
            nome = dados.pop("nome")
            dados.pop("id_agente")
            if ident not in registros:
                dados["data"] = _data(dados["data"])
                dados["endereco"] = ", ".join(str(dados[k]) for k in ("logradouro", "numero") if dados.get(k))
                if dados.get("hora_inicio") is not None:
                    dados["hora_inicio"] = str(dados["hora_inicio"])
                if dados.get("hora_fim") is not None:
                    dados["hora_fim"] = str(dados["hora_fim"])
                dados["_uuid"] = dados.pop("kobo_uuid")
                registros[ident] = {**dados, "id": ident, "tipo": tipo, "status": "oficializado",
                                    "origem": "cadastro", "coletas": [], "equipe": []}
            registros[ident]["equipe"].append(nome)
        yield from registros.values()


def _corresponde(item, termo):
    if not termo:
        return True
    numero = re.fullmatch(r"(quarteirao|quadra|envio)?([0-9]+)", termo)
    if numero:
        categoria, valor = numero.groups()
        campos = []
        if categoria != "envio":
            campos.append(item.get("quarteirao"))
        if categoria not in {"quarteirao", "quadra"} and not item.get("origem"):
            campos.append(item["id"])
        return any(str(campo).isdigit() and str(campo).lstrip("0") == valor.lstrip("0")
                   for campo in campos)
    return any(termo in chave(item.get(campo)) for campo in ("logradouro", "endereco", "localidade", "id"))


def pesquisar(target, usuario, args, *, copia=False):
    catalogo = atividades(usuario)
    tipo, status = args.get("tipo", ""), args.get("status", "")
    if tipo and tipo not in catalogo:
        raise ValueError("Selecione uma atividade disponível para esta conta.")
    if status and status not in SITUACOES and status != "revisao":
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
    termo = chave(str(args.get("busca") or "")[:120])
    filtros = {k: chave(str(args.get(k) or "")[:120])
               for k in ("localidade", "equipe", "morador", "imovel", "situacao_imovel", "tubo")}
    coleta = args.get("coleta", "")
    if coleta not in {"", "com", "sem"}:
        raise ValueError("Selecione uma opção de coleta válida.")

    def corresponde(item):
        return (not (inicio and item["data"] < inicio or fim and item["data"] > fim)
                and _corresponde(item, termo)
                and all(filtros[k] in chave(item.get(campo)) for k, campo in (
                    ("localidade", "localidade"), ("morador", "morador"), ("imovel", "tipo_imovel")))
                and (not filtros["situacao_imovel"] or chave(item.get("situacao_imovel")) == filtros["situacao_imovel"])
                and (not filtros["equipe"] or any(filtros["equipe"] in chave(nome) for nome in item["equipe"]))
                and (not coleta or bool(item["coletas"]) == (coleta == "com"))
                and (not filtros["tubo"] or any(chave(row.get("num_tubo")) == filtros["tubo"] for row in item["coletas"])))

    itens = []
    if tipos:
        conn = db.connect(target)
        try:
            diarios = list(_diarios(conn, usuario["id_usuario"], tipos, status))
            registrados = {(item["tipo"], item["_uuid"]): item for item in diarios if item["status"] == "oficializado"}
            if not status or status == "oficializado":
                for item in _oficiais(conn, target, usuario, tipos, inicio, fim):
                    diario = registrados.get((item["tipo"], item["_uuid"]))
                    if diario:
                        for campo, valor in item.items():
                            if campo not in {"id", "origem", "tipo", "status"} and valor not in (None, "", []):
                                diario[campo] = valor
                        diario["id_visita"] = item["id"]
                    else:
                        diarios.append(item)
            itens = [item for item in diarios if corresponde(item)]
        finally:
            conn.close()
    if status:
        aceitos = EM_ANDAMENTO if status == "revisao" else (status,)
        itens = [item for item in itens if item["status"] in aceitos]
    totais = {
        "visitas": sum(item["status"] == "oficializado" and item["tipo"] in ATIVIDADES_VISITA for item in itens),
        "revisao": sum(item["status"] in {"enviado","em_revisao","devolvido","aprovado"}
                      and item["tipo"] in ATIVIDADES_VISITA for item in itens),
        "coletas": sum(len(item["coletas"]) for item in itens if item["status"] == "oficializado"),
    }
    itens.sort(key=lambda item: (item["data"], "origem" not in item,
                                 item["id"] if "origem" not in item else str(item["id"])), reverse=True)
    tamanho = LIMITE_OFFLINE if copia else POR_PAGINA
    inicio_pagina = (pagina - 1) * tamanho
    visiveis = itens[inicio_pagina:inicio_pagina + tamanho]
    for item in visiveis:
        item.pop("_uuid", None)
        item["quantidade_coletas"] = len(item["coletas"])
        if copia:
            for campo in ("motivo", "href", "endereco", "situacao_imovel", "morador", "observacoes", "coletas"):
                item.pop(campo, None)
    return {"itens": visiveis, "total": len(itens), "totais": totais,
            "pagina": pagina, "por_pagina": tamanho}


def pacote(target, usuario):
    return {**pesquisar(target, usuario, {}, copia=True),
            "baixado_em": datetime.now().astimezone().isoformat(timespec="seconds")}
