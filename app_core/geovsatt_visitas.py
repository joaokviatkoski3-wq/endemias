"""Localização das visitas operacionais para o mapa e a conferência de endereços."""

from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from functools import lru_cache
from itertools import islice

from app_core import db
from app_core import geovsatt_enderecos as end
from app_core import geovsatt_busca as busca
from app_core import geovsatt_vigilancia as vig
from app_core import registro_geografico as rg
from app_core import visitas_integradas, work_types
from app_core.territorio import chave_territorial

CODIGO = "visitas_endemias"
SITUACOES = ("Normal", "Fechado", "Recusa", "Recuperado", "Outra situação", "Não informado")
LOTE = 1000
POR_PAGINA = 100
NORMALIZACAO = {"normal": "Normal", "fechado": "Fechado", "fechada": "Fechado",
               "recusa": "Recusa", "recusado": "Recusa", "recusada": "Recusa",
               "recuperado": "Recuperado", "recuperada": "Recuperado"}


def lotes_registros(target, parametros, id_visita=None):
    de, ate = vig._intervalo(parametros)
    condicoes, valores = [], []
    for limite, operador in ((de, ">="), (ate, "<=")):
        if limite:
            condicoes.append(f"v.data {operador} ?")
            valores.append(limite)
    if id_visita is not None:
        condicoes, valores = ["v.id_visita = ?"], [id_visita]
    tipo = (parametros.get("tipo") or "").strip().upper()
    if tipo:
        condicoes.append("UPPER(TRIM(v.tipo)) = ?")
        valores.append(tipo)
    localidade = (parametros.get("localidade") or "").strip()
    if localidade.isascii() and localidade.isdecimal():
        condicoes.append("v.id_localidade = ?")
        valores.append(int(localidade[:18]))
    elif localidade:
        condicoes.append("LOWER(TRIM(COALESCE(l.nome,v.localidade))) = LOWER(?)")
        valores.append(localidade)
    sql = f"""
        SELECT v.id_visita, v.data, v.tipo, v.visita, v.tipo_imovel, v.id_localidade,
               COALESCE(l.nome,v.localidade) AS localidade, v.quarteirao, v.logradouro, v.numero,
               pe.latitude AS pe_latitude, pe.longitude AS pe_longitude
          FROM visitas v
          LEFT JOIN localidades l ON l.id_localidade=v.id_localidade
          LEFT JOIN pontos_estrategicos pe ON pe.id_pe=v.id_pe
                OR (v.id_pe IS NULL AND pe.codigo_pe=NULLIF(TRIM(v.codigo_pe),''))
         {"WHERE " + " AND ".join(condicoes) if condicoes else ""}
         ORDER BY v.data DESC, v.id_visita
    """
    situacao = rg._norm(parametros.get("situacao"))
    imovel = rg._norm(parametros.get("tipo_imovel"))
    with closing(visitas_integradas.connect(target)) as conn:
        cursor = conn.execute(sql, valores)
        while dados := cursor.fetchmany(LOTE):
            lote = []
            for registro in dados:
                row = db.serialize_row(registro)
                valor = rg._norm(row["visita"])
                row["situacao"] = NORMALIZACAO.get(valor, "Outra situação" if valor else "Não informado")
                if ((not situacao or rg._norm(row["situacao"]) == situacao)
                        and (not imovel or imovel == rg._norm(row["tipo_imovel"]))):
                    lote.append(row)
            if lote:
                yield lote


def georreferenciar(target, parametros, localizador, malha, obter_logradouros, *, id_visita=None):
    return [row for lote in lotes_georreferenciados(
        target, parametros, localizador, malha, obter_logradouros, id_visita=id_visita) for row in lote]


def lotes_georreferenciados(target, parametros, localizador, malha, obter_logradouros, *, id_visita=None):
    ruas = lru_cache(maxsize=1)(obter_logradouros)
    with closing(lotes_registros(target, parametros, id_visita)) as origem:
        for lote in origem:
            if len(localizador.cache) >= 20000:
                localizador.cache.clear()
            yield _georreferenciar_lote(lote, localizador, malha, ruas)


def pagina_visitas(target, parametros, localizador, malha, obter_logradouros, pagina):
    inicio = (pagina - 1) * POR_PAGINA
    posicao = parametros.get("posicao")
    if posicao:
        with closing(lotes_georreferenciados(target, parametros, localizador, malha, obter_logradouros)) as lotes:
            rows = (row for lote in lotes for row in lote if row["localizacao"] == posicao)
            selecionadas = list(islice(rows, inicio, inicio + POR_PAGINA + 1))
    else:
        with closing(lotes_registros(target, parametros)) as lotes:
            rows = (row for lote in lotes for row in lote)
            selecionadas = list(islice(rows, inicio, inicio + POR_PAGINA + 1))
        _georreferenciar_lote(selecionadas[:POR_PAGINA], localizador, malha, obter_logradouros)
    return selecionadas[:POR_PAGINA], len(selecionadas) > POR_PAGINA


def _georreferenciar_lote(rows, localizador, malha, obter_logradouros):
    aproximaveis = {}
    for row in rows:
        chave = chave_territorial(row["id_localidade"], row["quarteirao"])
        via = rg._sem_prefixo_logradouro(row["logradouro"])
        numero = rg._norm(row["numero"]).replace(" ", "")
        endereco = end.endereco_rotulado(row)
        row.update(logradouro_normalizado=via, numero_normalizado=busca._numero(row["numero"]),
                   fonte_coordenadas="", endereco_ibge="", qualidade_cnefe="",
                   localizacao="Pendente", latitude=None, longitude=None)
        ponto_pe = end.ponto(row["pe_latitude"], row["pe_longitude"])
        if ponto_pe and localizador.validar(ponto_pe, aceitar_sem_quarteirao=True) is not None:
            row.update(latitude=ponto_pe[0], longitude=ponto_pe[1],
                       fonte_coordenadas="Ponto estratégico", localizacao="Localizada")
        elif numero in {"", "sn", "s/n", "0", "semnumero"}:
            if chave and via and row["tipo"] != "PE":
                aproximaveis[row["id_visita"]] = chave, via
        else:
            localizado = None
            if not chave:
                manual = localizador.verificados.get(end.chave_confirmacao_visita(endereco, None, row["id_visita"]))
                if manual:
                    pos = end.ponto(manual["latitude"], manual["longitude"])
                    props = localizador.validar(pos, aceitar_sem_quarteirao=True)
                    if props is not None:
                        localizado = pos, props, manual["fonte"]
            localizado = localizado or localizador.localizar(endereco, esperado=chave, localidade_ubs=True)
            if localizado:
                pos, props, fonte = localizado
                row.update(latitude=pos[0], longitude=pos[1], fonte_coordenadas=fonte, localizacao="Localizada",
                           endereco_ibge=props.get("endereco_ibge"), qualidade_cnefe=props.get("qualidade_cnefe"))
    posicoes = vig._pontos_aproximados(aproximaveis, localizador, malha, obter_logradouros)
    for row in rows:
        if encontrado := posicoes.get(aproximaveis.get(row["id_visita"])):
            pos, fonte = encontrado
            row.update(latitude=pos[0], longitude=pos[1], fonte_coordenadas=fonte, localizacao="Aproximada")
    return rows


def permite_conferencia(row):
    return (row["localizacao"] == "Pendente"
            and row["logradouro_normalizado"] and row["numero_normalizado"] not in {"", "sn", "0"})


def confirmar(target, row, localizador, latitude, longitude):
    if not permite_conferencia(row):
        raise ValueError("A confirmação manual está disponível para endereço completo pendente.")
    pos = end.ponto(latitude, longitude)
    quarteirao = chave_territorial(row["id_localidade"], row["quarteirao"])
    if pos is None or localizador.validar(pos, quarteirao, aceitar_sem_quarteirao=True) is None:
        raise ValueError("A posição deve estar no município e no quarteirão indicado, quando cadastrado.")
    chave = end.chave_confirmacao_visita(end.endereco_rotulado(row), quarteirao, row["id_visita"])
    with closing(db.connect(target)) as conn:
        end.ensure_schema(conn)
        conn.execute("""INSERT INTO geovsatt_enderecos_verificados
            (chave,latitude,longitude,fonte,atualizado_em) VALUES (?,?,?,?,?)
            ON CONFLICT (chave) DO NOTHING""",
            (chave, *pos, "Conferência manual de visita", datetime.now(timezone.utc).isoformat()))
        salvo = conn.execute("SELECT latitude,longitude FROM geovsatt_enderecos_verificados WHERE chave=?", (chave,)).fetchone()
        if end.ponto(salvo["latitude"], salvo["longitude"]) != pos:
            raise ValueError("Já existe outra posição confirmada para este endereço.")
        conn.commit()


def camada(rows):
    features = []
    for row in rows:
        if row["latitude"] is None:
            continue
        campos = {k: row[k] for k in ("data", "situacao", "visita", "tipo_imovel", "localidade",
                                       "quarteirao", "logradouro", "numero", "fonte_coordenadas", "localizacao",
                                       "endereco_ibge", "qualidade_cnefe")}
        campos.update(tipo_trabalho=work_types.WORK_TYPE_LABELS.get(row["tipo"], row["tipo"]),
                      localizacao_aproximada=row["localizacao"] == "Aproximada")
        features.append(vig._ponto(row["id_visita"], (row["latitude"], row["longitude"]), campos))
    return vig.colecao(features, "Visitas de Endemias e LIRAa") | {
        "metadata": {"contagem": dict(Counter(row["localizacao"] for row in rows))}}
