"""Consulta ao RG oficial e cópia de campo por quarteirão."""

from contextlib import closing

from app_core import db, formulario_piloto, registro_geografico as rg, setores


def permitido(usuario):
    return setores.atual() in (None, "endemias") and formulario_piloto.habilitado(usuario)


def _blocos(conn, ident=None):
    where = "WHERE q.id_quarteirao=?" if ident is not None else ""
    params = (ident,) if ident is not None else ()
    ordem = rg._numeric_text_order(conn, "q.quarteirao")
    rows = conn.execute(f"""
        SELECT q.id_quarteirao, q.id_localidade, COALESCE(l.nome,q.localidade) AS localidade,
               q.quarteirao, COUNT(CASE WHEN COALESCE(i.tipo,'')<>'REF' THEN i.id_imovel END) AS imoveis
        FROM registro_geografico_quarteiroes q
        LEFT JOIN localidades l ON l.id_localidade=q.id_localidade
        LEFT JOIN registro_geografico_imoveis i ON i.id_quarteirao=q.id_quarteirao
        {where}
        GROUP BY q.id_quarteirao, q.id_localidade, l.nome, q.localidade, q.quarteirao
        ORDER BY localidade, {ordem}, q.quarteirao, q.id_quarteirao
    """, params)
    return [{"id": row["id_quarteirao"], "id_localidade": row["id_localidade"],
             "localidade": row["localidade"], "quarteirao": rg._quarteirao_display(row["quarteirao"]),
             "imoveis": row["imoveis"]} for row in rows]


def _linhas(conn, ident=None, *, ids=None):
    where = "WHERE i.id_quarteirao=?" if ident is not None else ""
    params = (ident,) if ident is not None else ()
    if ids is not None:
        if not ids:
            return
        where = "WHERE i.id_quarteirao = ANY(?)"
        params = (ids,)
    agentes = rg._string_aggregate(conn, "a.nome")
    rows = conn.execute(f"""
        SELECT i.id_quarteirao, i.quarteirao, i.lado, i.logradouro, i.numero, i.sequencia,
               i.tipo, i.condominio, i.observacao, i.data_atualizacao, i.agentes_texto,
               {agentes} AS agentes
        FROM registro_geografico_imoveis i
        LEFT JOIN registro_geografico_imovel_agentes ia ON ia.id_imovel=i.id_imovel
        LEFT JOIN agentes a ON a.id_agente=ia.id_agente
        {where}
        GROUP BY i.id_imovel
        ORDER BY i.id_quarteirao, COALESCE(i.ordem,i.id_imovel), i.id_imovel
    """, params)
    campos = ("lado", "logradouro", "numero", "sequencia", "tipo", "tipo_label",
              "condominio", "observacao", "data_atualizacao", "agentes")
    for row in rows:
        dados = rg._formatar(dict(row))
        yield row["id_quarteirao"], {campo: dados[campo] for campo in campos}


def indice(target):
    with closing(db.connect(target)) as conn:
        return _blocos(conn)


def detalhe(target, ident):
    with closing(db.connect(target)) as conn:
        blocos = _blocos(conn, ident)
        if not blocos:
            return None
        return {**blocos[0], "linhas": [linha for _, linha in _linhas(conn, ident)]}


# Apenas duas assinaturas por quarteirão, nunca endereços ou dados do usuário.
# Substituir o conjunto inteiro permite leituras concorrentes sem mutação.
_ultimas = {}


def _marcas(conn):
    # Cobrir também mudanças de ordem, vínculos e nomes sem depender de timestamps.
    rows = conn.execute("""
        SELECT i.id_quarteirao,
               sha256(convert_to(string_agg(ROW(
                   i.id_imovel, i.ordem, i.quarteirao, i.lado, i.logradouro, i.numero,
                   i.sequencia, i.tipo, i.condominio, i.observacao, i.data_atualizacao,
                   i.agentes_texto, ia.id_agente, a.nome
               )::text, '' ORDER BY i.id_imovel, ia.id_agente), 'UTF8')) AS marca
        FROM registro_geografico_imoveis i
        LEFT JOIN registro_geografico_imovel_agentes ia ON ia.id_imovel=i.id_imovel
        LEFT JOIN agentes a ON a.id_agente=ia.id_agente
        GROUP BY i.id_quarteirao
    """)
    return {row["id_quarteirao"]: bytes(row["marca"]) for row in rows}


def pacote(target, *, base=None, assinar=None):
    global _ultimas
    with closing(db.connect(target)) as conn:
        # O índice e as linhas devem corresponder à mesma versão do cadastro.
        if conn.backend == "postgresql":
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        else:
            conn.execute("BEGIN")
        blocos = _blocos(conn)
        ids = [bloco["id"] for bloco in blocos]
        incremental = conn.backend == "postgresql" and assinar is not None
        marcas = _marcas(conn) if incremental else {}
        anteriores = _ultimas
        assinaturas = {}
        if incremental and base is not None:
            for ident in ids:
                anterior = anteriores.get(ident)
                if (anterior and anterior[0] == marcas.get(ident)
                        and anterior[1] == base.get(str(ident))):
                    assinaturas[str(ident)] = anterior[1]
        linhas = {ident: [] for ident in ids if str(ident) not in assinaturas}
        consultar = list(linhas) if assinaturas else None
        for ident, linha in _linhas(conn, ids=consultar):
            if ident in linhas:
                linhas[ident].append(linha)
        resultado = {"blocos": blocos, "linhas": linhas}
        if assinar is not None:
            assinaturas.update({str(i): assinar(itens) for i, itens in linhas.items()})
            resultado["assinaturas"] = assinaturas
            if incremental:
                _ultimas = {i: (marcas.get(i), assinaturas[str(i)]) for i in ids}
        return resultado
