"""Localização das visitas operacionais para o mapa e a conferência de endereços."""

from collections import Counter
from contextlib import closing
from datetime import date, datetime, timedelta, timezone

from app_core import db
from app_core import geovsatt_enderecos as end
from app_core import geovsatt_busca as busca
from app_core import geovsatt_vigilancia as vig
from app_core import registro_geografico as rg
from app_core import visitas_integradas, work_types
from app_core.territorio import chave_territorial

CODIGO = "visitas_endemias"
SITUACOES = ("Normal", "Fechado", "Recusa", "Recuperado", "Outra situação", "Não informado")
LIMITE = 15000
NORMALIZACAO = {"normal": "Normal", "fechado": "Fechado", "fechada": "Fechado",
               "recusa": "Recusa", "recusado": "Recusa", "recusada": "Recusa",
               "recuperado": "Recuperado", "recuperada": "Recuperado"}


def registros(target, parametros, id_visita=None):
    de, ate = vig._intervalo(parametros)
    fim = date.fromisoformat(ate) if ate else date.today()
    inicio = date.fromisoformat(de) if de else fim - timedelta(days=6)
    if inicio > fim:
        raise ValueError("A data inicial deve ser anterior ou igual à final.")
    if (fim - inicio).days > 92:
        raise ValueError("Consulte até 93 dias por vez. Use localidade e tipo para refinar o recorte.")
    condicoes = ["v.data >= ?", "v.data <= ?"]
    valores = [inicio.isoformat(), fim.isoformat()]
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
    dados = visitas_integradas.query(target, f"""
        SELECT v.id_visita, v.data, v.tipo, v.visita, v.tipo_imovel, v.id_localidade,
               COALESCE(l.nome,v.localidade) AS localidade, v.quarteirao, v.logradouro, v.numero,
               pe.latitude AS pe_latitude, pe.longitude AS pe_longitude
          FROM visitas v
          LEFT JOIN localidades l ON l.id_localidade=v.id_localidade
          LEFT JOIN pontos_estrategicos pe ON pe.id_pe=v.id_pe
                OR (v.id_pe IS NULL AND pe.codigo_pe=NULLIF(TRIM(v.codigo_pe),''))
         WHERE {' AND '.join(condicoes)}
         ORDER BY v.data DESC, v.id_visita
         LIMIT ?
    """, [*valores, LIMITE + 1])
    if len(dados) > LIMITE:
        raise ValueError("O período tem muitas visitas. Reduza o intervalo ou selecione uma localidade ou tipo.")
    for row in dados:
        valor = rg._norm(row["visita"])
        row["situacao"] = NORMALIZACAO.get(valor, "Outra situação" if valor else "Não informado")
    situacao = rg._norm(parametros.get("situacao"))
    imovel = rg._norm(parametros.get("tipo_imovel"))
    return [row for row in dados if (not situacao or rg._norm(row["situacao"]) == situacao)
            and (not imovel or imovel == rg._norm(row["tipo_imovel"]))]


def georreferenciar(target, parametros, localizador, malha, obter_logradouros, *, id_visita=None):
    rows = registros(target, parametros, id_visita)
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
