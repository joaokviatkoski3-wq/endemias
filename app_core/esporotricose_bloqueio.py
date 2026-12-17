
"""Recorte territorial do raio de bloqueio de Esporotricose."""
from collections import defaultdict
import json
import math
from functools import lru_cache
from pathlib import Path

from shapely import make_valid
from shapely.geometry import Polygon, box, mapping, shape
from shapely.ops import linemerge, unary_union

from app_core import registro_geografico


RAIO_METROS = 150


def _circulo(latitude, longitude, raio):
    """Anel que segue a distância em metros sobre a Terra."""
    lat, lon = math.radians(latitude), math.radians(longitude)
    distance = raio / 6371000
    pontos = []
    for grau in range(0, 360, 3):
        rumo = math.radians(grau)
        y = math.asin(math.sin(lat)*math.cos(distance) + math.cos(lat)*math.sin(distance)*math.cos(rumo))
        x = lon + math.atan2(math.sin(rumo)*math.sin(distance)*math.cos(lat),
                             math.cos(distance) - math.sin(lat)*math.sin(y))
        pontos.append((math.degrees(x), math.degrees(y)))
    return Polygon(pontos)


def coordenadas(animal):
    try:
        lat, lon = float(animal.get("latitude")), float(animal.get("longitude"))
    except (TypeError, ValueError):
        return None
    if not (-90 < lat < 90 and -180 < lon < 180) or (lat, lon) == (0, 0):
        return None
    return lat, lon


@lru_cache(maxsize=2)
def _vias(arquivo, versao):
    conteudo = json.loads(arquivo.read_text(encoding="utf-8"))
    return tuple((shape(f["geometry"]), f["properties"]["nome"]) for f in conteudo["features"])


def _rotulos_ruas(base_dir, janela, raio):
    arquivo = Path(base_dir) / "dados_referencia" / "esporotricose_ruas.geojson"
    por_nome = defaultdict(list)
    try:
        vias = _vias(arquivo, arquivo.stat().st_mtime_ns)
    except (OSError, ValueError):
        return []
    for geom, nome in vias:
        if not nome or not geom.intersects(janela):
            continue
        recorte = geom.intersection(janela)
        for linha in getattr(recorte, "geoms", (recorte,)):
            if linha.geom_type == "LineString" and not linha.is_empty:
                por_nome[nome].append(linha)
    marcadores = []
    for nome, linhas in por_nome.items():
        uniao = unary_union(linhas)
        eixo = uniao if uniao.geom_type == "LineString" else linemerge(uniao)
        trechos = sorted(getattr(eixo, "geoms", (eixo,)),
                         key=lambda linha: (linha.intersects(raio), linha.length), reverse=True)
        if trechos:
            marcadores.append({"nome": nome, "no_raio": trechos[0].intersects(raio),
                               "linhas": [[[y, x] for x, y in linha.coords] for linha in trechos]})
    return marcadores


def mapa(target, base_dir, centro, raio_metros=RAIO_METROS, *, malha=None, quarteirao=None):
    lat, lon = centro
    if quarteirao is None:
        raio = _circulo(lat, lon, raio_metros)
        _, sul, _, norte = _circulo(lat, lon, raio_metros * 1.32).bounds
        oeste, _, leste, _ = _circulo(lat, lon, raio_metros * 1.68).bounds
        janela = box(oeste, sul, leste, norte)
    else:
        raio = make_valid(shape(quarteirao["geometry"]))
        oeste, sul, leste, norte = raio.bounds
        margem = max(leste - oeste, norte - sul) * .35
        janela = box(oeste - margem, sul - margem, leste + margem, norte + margem)
    camada = {"type": "FeatureCollection", "features": []}
    atingidos = []
    try:
        base = malha if malha is not None else registro_geografico.geojson_ativo(target, base_dir)
    except ValueError:
        base = None
    for feature in (base or {}).get("features", []):
        geometria = shape(feature["geometry"])
        if not geometria.is_valid:
            geometria = make_valid(geometria)
        if not geometria.intersects(janela):
            continue
        props = feature.get("properties") or {}
        codigo = props.get("id_quart") or props.get("id_Q") or ""
        localidade = props.get("Localidade_nome") or props.get("Localidade_origem") or props.get("Localidade") or ""
        if str(localidade).isdecimal():
            localidade = ""
        atingido = geometria.intersection(raio).area > 0 if quarteirao is None else feature is quarteirao
        ponto_rotulo = None
        if atingido:
            area_rotulo = geometria.intersection(raio)
            if not area_rotulo.is_empty:
                ponto = area_rotulo.representative_point()
                ponto_rotulo = [ponto.y, ponto.x]
            atingidos.append({"codigo": str(codigo), "localidade": str(localidade),
                              "parcial": not raio.covers(geometria)})
        camada["features"].append({"type": "Feature", "properties": {"codigo": codigo, "atingido": atingido,
                                                                       "ponto_rotulo": ponto_rotulo},
                                   "geometry": mapping(geometria.intersection(janela))})
    return {"rotulos_ruas": _rotulos_ruas(base_dir, janela, raio), "centro": list(centro), "raio_metros": raio_metros,
            "circulo": mapping(raio), "quarteiroes": camada,
            "atingidos": sorted(atingidos, key=lambda item: (item["localidade"], item["codigo"])),
            "camada_disponivel": base is not None}
