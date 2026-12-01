"""Catálogo e acompanhamento compartilhado de instituições de Endemias."""

from collections import defaultdict
from contextlib import closing
from datetime import date
from difflib import SequenceMatcher
from hashlib import sha256
import json
from math import cos, hypot, radians
import re

from shapely.geometry import Point, shape
from shapely.strtree import STRtree

from app_core import db, geovsatt, geovsatt_catalogo, geovsatt_equipamentos
from app_core.registro_geografico import _sem_prefixo_logradouro
from app_core.formulario_campo import chave


EDUCACAO = {"escolas_municipais": "Escola", "cmeis": "CMEI"}
ROTULOS = EDUCACAO | {"unidades_de_saude": "Unidade de saúde", "outros_equipamentos_publicos": "Outro equipamento"}


def _grupo(tipo, anterior=None):
    valor = chave(tipo)
    if valor in {"em", "erm", "escola", "escolamunicipal", "escolaruralmunicipal", "escolaeestadual", "escolaestadual"}:
        return "escolas_municipais"
    if valor == "cmei":
        return "cmeis"
    if valor in {"saude", "ubs"}:
        return "unidades_de_saude"
    if valor == "conveniada":
        return "outros_equipamentos_publicos"
    return anterior or "outros_equipamentos_publicos"


def _endereco(linha):
    return ", ".join(str(linha[k]) for k in ("logradouro", "numero", "bairro") if linha.get(k))


def _base(target):
    if db.is_sqlite(target):
        from app_core.formulario_equipamentos import ensure_sqlite
        with closing(db.connect(target)) as conn:
            if not db.table_exists(conn, "equipamentos_publicos"):
                ensure_sqlite(conn)
                conn.commit()
    return db.query(target, "SELECT * FROM equipamentos_publicos ORDER BY uid")


def catalogo(target, base_dir):
    linhas = {}
    for row in _base(target):
        item = db.serialize_row(row)
        props = json.loads(item.pop("fonte_json"))
        linhas[item["uid"]] = item | {"localidade": props.get("territorio", ""), "tipo": props.get("tipo"),
                                      "situacao": props.get("status_funcionamento")}
    aliases = {}
    with closing(db.connect(target)) as conn:
        tem_catalogo = db.table_exists(conn, "geovsatt_camadas")
    camada = None
    if tem_catalogo:
        try:
            camada = geovsatt_catalogo.obter(target, geovsatt_equipamentos.CODIGO, geovsatt.BASES, incluir_dados=True)
        except geovsatt_catalogo.CamadaAusente:
            pass
    if camada and camada["id_versao"]:
        for feature in geovsatt_equipamentos.geojson(camada, base_dir)["features"]:
            if feature["geometry"]["type"] != "Point":
                continue
            props = feature["properties"]
            if not props.get("nome"):
                continue
            lon, lat = feature["geometry"]["coordinates"][:2]
            uid = props.get("uid") or geovsatt_equipamentos.uid_operacional(feature)
            iguais = [key for key, row in linhas.items() if chave(row["nome"]) == chave(props["nome"])
                      and abs(row["latitude"] - lat) < .00005 and abs(row["longitude"] - lon) < .00005]
            if uid not in linhas and len(iguais) == 1:
                aliases[uid] = iguais[0]
                uid = iguais[0]
            anterior = linhas.get(uid, {})
            linhas[uid] = dict(uid=uid, nome=props["nome"], logradouro=props.get("logradouro"),
                               numero=props.get("numero"), bairro=props.get("bairro_loteamento"),
                               localidade=props.get("territorio") or anterior.get("localidade"), latitude=lat,
                               longitude=lon, tipo=props.get("tipo"), situacao=props.get("status_funcionamento"),
                               categoria=_grupo(props.get("tipo"), anterior.get("categoria")))
    territorios = []
    try:
        if not tem_catalogo:
            return _finalizar(linhas, aliases, territorios)
        locais = geovsatt.localidades(target, base_dir, usuario={"nivel":"superadmin","id_usuario":0,"setor":"endemias"})
        for feature in locais["features"]:
            if feature["geometry"]["type"] in {"Polygon", "MultiPolygon"}:
                props = feature["properties"]
                nome = props.get("Localidade_nome") or props.get("nome")
                if nome:
                    territorios.append((shape(feature["geometry"]), nome))
    except (OSError, ValueError):
        pass
    return _finalizar(linhas, aliases, territorios)


def _finalizar(linhas, aliases, territorios):
    indice = STRtree([g for g, _ in territorios])
    for item in linhas.values():
        if str(item.get("localidade") or "").strip().isdigit():
            item["localidade"] = ""
        if not item.get("localidade"):
            ponto = Point(item["longitude"], item["latitude"])
            nomes = {territorios[i][1] for i in indice.query(ponto, predicate="covered_by")}
            item["localidade"] = next(iter(nomes)) if len(nomes) == 1 else ""
        item["endereco"] = _endereco(item)
        item["rotulo_tipo"] = ROTULOS[item["categoria"]]
        situacao = chave(item.get("situacao"))
        item["ativo"] = not any(situacao.startswith(s) for s in ("inativo", "desativado", "fechado", "encerrado", "paralisado"))
    return linhas, aliases


def registrar_equipamento(conn, item):
    conn.execute("""INSERT INTO equipamentos_publicos(uid,categoria,nome,logradouro,numero,bairro,latitude,longitude,fonte_json)
        VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT (uid) DO NOTHING""",
        (*[item[k] for k in ("uid","categoria","nome","logradouro","numero","bairro","latitude","longitude")],
         json.dumps({"territorio":item["localidade"], "tipo":item["tipo"], "status_funcionamento":item["situacao"]},
                    ensure_ascii=False)))


def _confirmacao(row, item, modo):
    rua = row.get("logradouro")
    numero = row.get("numero")
    if modo == "acoes":
        partes = [p.strip() for p in (row.get("endereco") or "").split(",")]
        rua = partes[0]
        numero = partes[1] if len(partes) > 1 and re.fullmatch(r"\d+\w?", partes[1]) else None
        if not numero and (final := re.fullmatch(r"(.+?)\s+(\d+[A-Za-z]?)", rua)):
            rua, numero = final.groups()
    ponto = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*[,;]\s*(-?\d+(?:\.\d+)?)\s*", row.get("coordenadas") or "")
    dist = None
    if ponto:
        lat, lon = map(float, ponto.groups())
        dist = 111195 * hypot(lat-item["latitude"], (lon-item["longitude"])*cos(radians(lat)))
    via = _sem_prefixo_logradouro(rua)
    endereco = _sem_prefixo_logradouro(item.get("logradouro"))
    num, num_item = _numero(numero), _numero(item.get("numero"))
    local = chave(row.get("localidade"))
    local_item = chave(item.get("localidade"))
    divergente = (dist is not None and dist > 100) or bool(local and local_item and local != local_item) or bool(via and endereco and num and num_item
                                  and (via != endereco or num != num_item))
    corroborado = (dist is not None and dist <= 40) or bool(via and via == endereco and num and num == num_item)
    return not divergente, corroborado


def _numero(valor):
    texto = str(valor or "").strip()
    if encontrado := re.fullmatch(r"0*(\d+)(?:[.,]0+)?([A-Za-z]?)", texto):
        return "".join(encontrado.groups()).lower()
    return ""


def vinculo(row, modo, equipamentos, aliases):
    uid = row.get("equipamento_uid")
    if uid:
        return aliases.get(uid, uid), []
    nome = _nome(row.get("local") if modo == "acoes" else row.get("local_tratamento"))
    grupo = ("unidades_de_saude" if nome.startswith("ubs") else "escolas_municipais" if nome.startswith("em")
             else "cmeis" if nome.startswith("cmei") else None)
    if not nome:
        return None, []
    exatos, proximos, sugestoes = [], [], []
    for item in equipamentos.values():
        if grupo and item["categoria"] != grupo:
            continue
        descricao = _nome(item["nome"], grupo)
        if not descricao:
            continue
        exato = nome == descricao
        if not exato and (len(nome) < 8 or SequenceMatcher(None, nome, descricao, autojunk=False).ratio() < .82):
            continue
        compativel, corroborado = _confirmacao(row, item, modo)
        uid = item["uid"]
        sugestoes.append(uid)
        if exato:
            exatos.append((uid, compativel))
        elif compativel and corroborado:
            proximos.append(uid)
    if len(exatos) == 1 and exatos[0][1]:
        return exatos[0][0], []
    if not exatos and len(proximos) == 1:
        return proximos[0], []
    return None, sugestoes


def _nome(texto, grupo=None):
    nome = chave(texto)
    for prefixo in ("escolamunicipaldocampo", "escolaruralmunicipal", "escolamunicipal", "escolaestadual", "escola"):
        if nome.startswith(prefixo):
            return "em" + nome[len(prefixo):]
    if nome.startswith("centromunicipaldeeducacaoinfantil"):
        return "cmei" + nome.removeprefix("centromunicipaldeeducacaoinfantil")
    prefixo = {"escolas_municipais":"em", "cmeis":"cmei", "unidades_de_saude":"ubs"}.get(grupo, "")
    if prefixo and not nome.startswith(prefixo):
        return prefixo + nome
    return nome


def registros(target, modo, inicio, fim):
    if modo == "acoes":
        return db.query(target, """SELECT id_acao AS id,data,local,localidade,endereco,coordenadas,equipamento_uid
           FROM acoes_setor WHERE tipo='educativa' AND situacao='realizada' AND SUBSTR(data,1,10) BETWEEN ? AND ?
           ORDER BY data DESC,id_acao""", (inicio, fim))
    return db.query(target, """SELECT id_bri AS id,data,local_tratamento AS local,local_tratamento,localidade,
           logradouro,numero,quantidade_carga,sispncd,equipamento_uid FROM bri_registros WHERE data BETWEEN ? AND ?
           AND COALESCE(destino_tratamento,'') NOT IN ('Ponto Estratégico','Ovitrampa')
           ORDER BY data DESC,id_bri""", (inicio, fim))


def painel(target, base_dir, modo, filtros):
    hoje = date.today()
    inicio = date.fromisoformat(filtros.get("inicio") or date(hoje.year, 1, 1).isoformat())
    fim = date.fromisoformat(filtros.get("fim") or date(hoje.year, 12, 31).isoformat())
    if inicio > fim:
        raise ValueError("A data inicial deve ser anterior ou igual à final.")
    equipamentos, aliases = catalogo(target, base_dir)
    alvos = {uid: item for uid, item in equipamentos.items() if item["ativo"] and item["categoria"] in EDUCACAO
             and chave(item.get("tipo")) != "conveniada"}
    feitos = defaultdict(list)
    duvidas = []
    for row in registros(target, modo, inicio.isoformat(), fim.isoformat()):
        registro = db.serialize_row(row)
        uid, opcoes = vinculo(registro, modo, equipamentos, aliases)
        if uid in alvos:
            feitos[uid].append(registro)
        elif not uid and any(c in alvos for c in opcoes):
            duvidas.append(registro | {"opcoes": [equipamentos[c] for c in opcoes if c in alvos]})
    linhas = []
    for uid, item in alvos.items():
        if filtros.get("localidade") and item["localidade"] != filtros["localidade"]:
            continue
        if filtros.get("tipo") and item["categoria"] != filtros["tipo"]:
            continue
        atividades = feitos[uid]
        situacao = filtros.get("situacao")
        if situacao and (situacao == "com") != bool(atividades):
            continue
        linhas.append(item | {"atividades": atividades})
    pendentes = sum(not reg.get("equipamento_uid") for item in linhas for reg in item["atividades"])
    return {"linhas":sorted(linhas, key=lambda item: chave(item["nome"])), "duvidas":duvidas,
            "vinculos_encontrados": pendentes,
            "alvos": alvos,
            "localidades": sorted({a["localidade"] for a in alvos.values() if a["localidade"]}),
            "inicio":inicio, "fim":fim, "tipos":EDUCACAO, "filtros":filtros}


def vincular_historico(conn, modos, equipamentos, aliases, registros_por_modo, *, permitidos=None):
    alterados = {}
    for modo in modos:
        tabela, campo = ("acoes_setor", "id_acao") if modo == "acoes" else ("bri_registros", "id_bri")
        alterados[modo] = 0
        for row in registros_por_modo[modo]:
            if row.get("equipamento_uid"):
                continue
            uid, _ = vinculo(row, modo, equipamentos, aliases)
            if not uid or (permitidos is not None and uid not in permitidos):
                continue
            registrar_equipamento(conn, equipamentos[uid])
            alterados[modo] += conn.execute(
                f"UPDATE {tabela} SET equipamento_uid=? WHERE {campo}=? AND equipamento_uid IS NULL",
                (uid, row["id"])).rowcount
    return alterados
