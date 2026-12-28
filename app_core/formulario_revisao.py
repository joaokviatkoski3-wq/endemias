"""Fila de revisão administrativa, limitada aos formulários do setor ativo."""
from datetime import date
import json

from app_core import db, formularios as forms, formularios_kobo as kobo
from app_core import formulario_campo, formulario_piloto, setores
from app_core.formularios import versao

SITUACOES = {
    "pendentes": "Pendentes", "enviado": "Enviado",
    "em_revisao": "Em revisão", "aprovado": "Aprovado",
    "oficializado": "Registrado", "todos": "Todos os envios",
}
POR_PAGINA = 30


def tipos(usuario):
    allowed = {kobo.KIND_PREFIX+code: title for code, title in kobo.TITULOS.items()
               if kobo.permitido(code, usuario)}
    if setores.atual() != "ambiental":
        allowed = {forms.FORMULARIOS[0]["tipo"]: forms.FORMULARIOS[0]["titulo"], **allowed}
    return allowed


def resumir(payload, tipo, definicoes, agentes):
    if tipo == "rg_atualizacao":
        return dict(localidade=payload.get("localidade"), quadra=payload.get("quarteirao"),
                    data=payload.get("data_atualizacao"), endereco="",
                    equipe=[agentes.get(i,str(i)) for i in (payload.get("agentes_ids") or [])],
                    complemento=f'{len(payload.get("linhas") or [])} imóvel(is)')
    code = tipo[len(kobo.KIND_PREFIX):]
    key = (code, payload.get("versao"))
    if key not in definicoes:
        try:
            original = kobo.carregar("PE" if code=="PE_CADASTRO" else code)
            schema = kobo.compilar(original)
            if code == "LIRAA" or code in formulario_piloto.TIPOS and (code=="PE_CADASTRO" or schema["versao"]!=key[1]):
                schema = kobo.esquema_campo(original, code, key[1])
            definicoes[key] = {
                node["path"]: {**node, "_resumo": (
                    formulario_campo.chave(node["path"].rsplit("/", 1)[-1]),
                    node.get("kind"), formulario_campo.equipe(node),
                    {c["value"]: c["label"] for c in node.get("options", [])},
                )}
                for node in kobo.percorrer(schema["nodes"])
            }
        except (KeyError, ValueError, OSError):
            definicoes[key] = {}
    reference = payload.get("referencia_campo") or {}
    result = dict(localidade=reference.get("localidade"), quadra=reference.get("quarteirao"),
                  endereco=reference.get("logradouro"), numero=reference.get("numero"),
                  data=None, equipe=[], complemento=reference.get("nome"))
    for path, value in (payload.get("values") or {}).items():
        if not value:
            continue
        campo = definicoes[key].get(path, {}).get("_resumo")
        if campo is None:
            campo = (formulario_campo.chave(path.rsplit("/", 1)[-1]), None, False, {})
        name, kind, equipe, options = campo
        if equipe:
            picks=[str(value)] if kind=="select_one" else str(value).split()
            result["equipe"].extend(options.get(v,v) for v in picks)
        elif ((name in {"data","digiteadata","datavisita","datadavisita","datadacoleta"})
              or kind=="date") and not result["data"]:
            result["data"]=str(value)[:10]
        elif name.startswith(("localidade","vsattlocalidade")) and not result["localidade"]:
            result["localidade"]=options.get(str(value),value)
        elif name.startswith(("quarteir","vsattquarteirao")) and not result["quadra"]:
            result["quadra"]=value
        elif name.startswith(("logradouro","vsattlogradouro")) and not result["endereco"]:
            result["endereco"]=options.get(str(value),value)
        elif name in {"numero","nmero","vsattnumero"} and not result["numero"]:
            result["numero"]=value
    result["equipe"]=list(dict.fromkeys(result["equipe"]))
    result["logradouro"] = result["endereco"]
    if result["endereco"] and result["numero"]:
        result["endereco"]=f'{result["endereco"]}, {result["numero"]}'
    return result


def listar(target, usuario, args, *, lote=None):
    catalogo=tipos(usuario)
    filtros={k:str(args.get(k,"")).strip()[:150] for k in ("tipo","agente","autor","localidade","busca","inicio","fim")}
    filtros["status"]=args.get("status","pendentes")
    if filtros["status"] not in SITUACOES:
        filtros["status"]="pendentes"
    if filtros["tipo"] and filtros["tipo"] not in catalogo:
        raise ValueError("Tipo de formulário indisponível.")
    for k in ("inicio","fim"):
        if filtros[k]:
            filtros[k]=date.fromisoformat(filtros[k]).isoformat()
    pagina=max(args.get("pagina",1,type=int),1)
    tipos_sql=[filtros["tipo"]] if filtros["tipo"] in catalogo else list(catalogo)
    itens, definicoes = [], {}
    if not tipos_sql:
        return itens, filtros, 0, pagina
    conn=db.connect(target)
    try:
        if not db.table_exists(conn,"formularios"):
            return itens,filtros,0,pagina
        agentes={r[0]: r[1] for r in conn.execute("SELECT id_agente,nome FROM agentes")}
        where=["tipo_formulario IN ("+",".join("?" for _ in tipos_sql)+")","status<>'rascunho'"]
        params=list(tipos_sql)
        if filtros["status"]=="pendentes":
            where.append("""(status IN ('enviado','em_revisao') OR
                            (status='aprovado' AND tipo_formulario<>'kobo_PE_CADASTRO'))""")
        elif filtros["status"]!="todos":
            where.append("status=?")
            params.append(filtros["status"])
        rows=conn.execute("SELECT id_formulario,tipo_formulario,status,agente_nome,enviado_em,payload_json"
            " FROM formularios WHERE "+" AND ".join(where)+" ORDER BY id_formulario DESC",params)
        primeiro = (pagina - 1) * POR_PAGINA
        filtrar = any(filtros[k] for k in ("inicio", "fim", "agente", "autor", "localidade", "busca"))
        total=0
        for row in rows:
            id_form = row["id_formulario"]
            titulo = catalogo[row["tipo_formulario"]]
            # O aceite abrange todas as páginas. Sem filtros de conteúdo,
            # basta calcular a versão das fichas que ficam fora da página.
            if filtrar or primeiro <= total < primeiro + POR_PAGINA:
                resumo=resumir(json.loads(row["payload_json"]),row["tipo_formulario"],definicoes,agentes)
                dia=resumo.get("data") or (row["enviado_em"] or "")[:10]
                if ((filtros["inicio"] and dia<filtros["inicio"]) or
                    (filtros["fim"] and dia>filtros["fim"])):
                    continue
                checks={"agente": " ".join(resumo["equipe"]), "autor": row["agente_nome"],
                        "localidade": resumo["localidade"]}
                checks["busca"]=" ".join(str(part or "") for part in (*checks.values(),id_form,titulo,
                    resumo["quadra"],resumo["endereco"],resumo["complemento"]))
                if any(formulario_campo.chave(filtros[k]) not in formulario_campo.chave(value)
                       for k,value in checks.items() if filtros[k]):
                    continue
            total+=1
            if (lote is not None and row["tipo_formulario"].startswith("kobo_")
                    and row["status"] in ("enviado", "em_revisao", "aprovado")
                    and not (row["tipo_formulario"] == "kobo_PE_CADASTRO" and row["status"] == "aprovado")):
                lote.append(dict(id=id_form, tipo=row["tipo_formulario"][5:], etag=versao(row)))
            if primeiro < total <= primeiro + POR_PAGINA:
                itens.append({**resumo, "tipo":row["tipo_formulario"],"id":id_form,"titulo":titulo,
                              "status":row["status"],"autor":row["agente_nome"],"data":dia,
                              "etag":versao(row)})
        return itens,filtros,total,pagina
    finally:
        conn.close()
