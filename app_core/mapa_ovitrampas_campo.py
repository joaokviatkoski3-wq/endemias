"""Dados de campo para localizar ovitrampas sem abrir o GeoVSATT."""
from collections import defaultdict
from datetime import datetime
from functools import lru_cache

from app_core import db, formulario_piloto, geovsatt, setores


def permitido(usuario):
    return setores.atual() in (None, "endemias") and formulario_piloto.habilitado(usuario)


def _geometria(coordenadas):
    if isinstance(coordenadas[0], (float, int)):
        return [round(valor, 6) for valor in coordenadas[:2]]
    return [_geometria(parte) for parte in coordenadas if parte]


def _camada(colecao, campos):
    return {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": feicao["geometry"]["type"],
                                         "coordinates": _geometria(feicao["geometry"]["coordinates"])},
         "properties": {k: v for k, v in (feicao.get("properties") or {}).items() if k in campos}}
        for feicao in colecao["features"]
        if feicao.get("geometry") and feicao["geometry"].get("coordinates")
    ]}


@lru_cache(maxsize=4)
def _ruas(base_dir):
    campos = {"nome", "name", "logradouro", "nm_log", "NM_LOG", "Nome", "NOME", "TIPO", "NOME_LOGR",
              "Nome_Logr", "nm_tip_log", "nm_tit_log", "nm_nom_log"}
    return _camada(geovsatt._logradouros_coletas(base_dir), campos)


def pacote(target, base_dir, usuario):
    pontos = geovsatt.ovitrampas(target)
    detalhes = {row["ovitrampa_id"]: dict(row) for row in db.query(target, """
        SELECT ovitrampa_id, rua, numero, complemento, bairro, localizacao, ativo
          FROM ovitrampas_armadilhas""")}
    diarios = defaultdict(list)
    nomes = {}
    for row in db.query(target, """
        SELECT a.ovitrampa_id, d.id_diario, d.nome, a.ordem
          FROM ovitrampas_diarios d
          LEFT JOIN ovitrampas_diario_armadilhas a ON a.id_diario=d.id_diario
         WHERE d.ativo=1 ORDER BY d.nome, a.ordem"""):
        nomes[row["id_diario"]] = row["nome"]
        if row["ovitrampa_id"] is not None:
            diarios[row["ovitrampa_id"]].append(
                {"id": row["id_diario"], "nome": row["nome"], "ordem": row["ordem"]})
    for feicao in pontos["features"]:
        props = feicao["properties"]
        ident = props["ovitrampa_id"]
        cadastro = detalhes.get(ident, {})
        props.update({campo: cadastro.get(campo) for campo in ("rua", "numero", "complemento", "bairro", "localizacao")})
        props["diarios"] = diarios[ident]
        props.pop("leitura_bloqueio", None)
    com_ponto = {feicao["properties"]["ovitrampa_id"] for feicao in pontos["features"]}
    sem_coordenadas = [ident for ident, row in detalhes.items() if row["ativo"] == 1 and ident not in com_ponto]
    por_diario = defaultdict(int)
    for ident in sem_coordenadas:
        for diario in diarios[ident]:
            por_diario[diario["id"]] += 1
    return {
        "usuario": usuario["id_usuario"],
        "baixado_em": datetime.now().astimezone().isoformat(timespec="seconds"),
        "ruas": _ruas(base_dir),
        "quarteiroes": _camada(geovsatt.quarteiroes(target, base_dir, incluir_rg=False, usuario=usuario),
                              {"id_quart", "Localidade_nome"}),
        "ovitrampas": pontos,
        "sem_coordenadas": len(sem_coordenadas),
        "diarios": [{"id": ident, "nome": nome, "sem_coordenadas": por_diario[ident]}
                    for ident, nome in nomes.items()],
    }
