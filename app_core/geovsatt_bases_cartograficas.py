"""Bases de referência servidas como GeoJSON com índice espacial local."""

from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3


CAMADAS = {
    "pi-bairros": ("BAIRRO_A", "Bairros · Paraná Interativo", "poligono", 11, "#e68c45", "NmBairro"),
    "pi-vias": ("MALHAVIARIA_L", "Malha viária · Paraná Interativo", "linha", 14, "#d67716", "NmCompletoLogradouro"),
    "pi-limite": ("LIMITEMUNICIPAL_A", "Limite municipal · Paraná Interativo", "poligono", 10, "#284752", ""),
    "pi-perimetro": ("PERIMETROURBANO_A", "Perímetro urbano", "poligono", 10, "#207d8a", ""),
    "pi-ferrovia": ("FERROVIAEIXO_L", "Ferrovia", "linha", 11, "#414462", ""),
    "pi-quadras": ("QUADRA_A", "Quadras cadastrais", "poligono", 15, "#8a9da0", ""),
    "pi-lotes": ("LOTE_A", "Lotes cadastrais", "poligono", 17, "#9bab94", ""),
    "pi-zoneamento": ("ZONA_A", "Zoneamento", "poligono", 11, "#7a69aa", ""),
    "pi-saude": ("EQUIPSAUDE_P", "Equipamentos de saúde · Paraná Interativo", "ponto", 11, "#1674b6", ""),
    "cnefe-enderecos": ("ENDERECOS_CNEFE_2022", "Endereços · IBGE/CNEFE 2022", "ponto", 18, "#226e8c", ""),
}
LIMITE = 2400
NUMERO_CNEFE = "ltrim(json_extract(geojson, '$.properties.numero'), '0')"


def arquivo(base_dir):
    return Path(os.environ.get("GEOVSATT_BASES_DB") or Path(base_dir) / "geovsatt_bases.sqlite").resolve()


def fonte(codigo):
    return "IBGE · CNEFE, Censo 2022" if codigo == "cnefe-enderecos" else "Paraná Interativo · PARANACIDADE (pacote de 2026)"


def enderecos_por_numero(path, numero):
    if not path or not path.is_file():
        return []
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as conn:
        linhas = conn.execute(f"""
            SELECT geojson FROM feicoes WHERE {NUMERO_CNEFE} = ?
        """, (numero,)).fetchall()
    return [json.loads(dado) for dado, in linhas]


def lote_candidato(base_dir, longitude, latitude):
    from shapely import make_valid
    from shapely.geometry import Point, shape
    ponto = Point(longitude, latitude)
    epsilon = .000001
    bbox = (longitude - epsilon, latitude - epsilon, longitude + epsilon, latitude + epsilon)
    candidatos = consultar(base_dir, "pi-lotes", {"zoom": 22, "bbox": ",".join(map(str, bbox))})["features"]
    codigos = {item["properties"].get("CdLote_A") for item in candidatos if make_valid(shape(item["geometry"])).covers(ponto)}
    if len(codigos) == 1:
        return next(iter(codigos))
    return None


def definicoes():
    for codigo, (_, nome, tipo, _, _, rotulo) in CAMADAS.items():
        yield {"id": codigo, "grupo": "Lotes e endereços" if codigo in {"pi-lotes", "cnefe-enderecos"} else "Paraná Interativo",
               "nome": nome, "descricao": fonte(codigo), "tipo": tipo, "rotulo_padrao": rotulo,
               "visivel_inicial": False, "disponivel": True}


def consultar(base_dir, codigo, parametros):
    _, _, tipo, minimo, cor, _ = CAMADAS[codigo]
    metadata = {"fonte": fonte(codigo), "zoom_minimo": minimo, "cor_base": cor, "tipo_base": tipo}
    colecao = {"type": "FeatureCollection", "features": [], "metadata": metadata}
    try:
        zoom = float(parametros.get("zoom", 0))
        oeste, sul, leste, norte = map(float, parametros.get("bbox", "").split(","))
    except ValueError:
        return colecao
    if not (minimo <= zoom <= 22 and -180 <= oeste < leste <= 180 and -90 <= sul < norte <= 90):
        return colecao
    path = arquivo(base_dir)
    if not path.is_file():
        raise ValueError("A base cartográfica ainda não foi instalada.")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as conn:
        linhas = conn.execute("""
            SELECT f.geojson FROM recortes r JOIN feicoes f ON f.id=r.id
             WHERE r.oeste <= ? AND r.leste >= ? AND r.sul <= ? AND r.norte >= ?
               AND r.camada_min <= ? AND r.camada_max >= ?
             LIMIT ?
        """, (leste, oeste, norte, sul, list(CAMADAS).index(codigo), list(CAMADAS).index(codigo), LIMITE + 1)).fetchall()
    if len(linhas) > LIMITE:
        metadata["aproximar"] = True
    else:
        colecao["features"] = [json.loads(dado) for dado, in linhas]
    return colecao
