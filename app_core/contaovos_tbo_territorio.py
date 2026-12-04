"""Prepara o cadastro territorial de um quarteirão para o Conta Ovos."""

import hashlib
import json

from shapely.errors import ShapelyError
from shapely.geometry import Polygon, shape

from app_core import db, geovsatt
from app_core.territorio import chave_territorial, quarteirao_canonico


LIMITE_COORDENADAS = 2000


def _contorno(geometria):
    try:
        area = shape(geometria)
    except (AttributeError, TypeError, ValueError, ShapelyError):
        raise ValueError("A geometria do quarteirão está inválida.") from None
    if area.geom_type == "MultiPolygon" and len(area.geoms) == 1:
        area = area.geoms[0]
    if area.geom_type != "Polygon" or not area.is_valid or area.is_empty or area.interiors:
        raise ValueError("O Conta Ovos precisa de um contorno único, válido e sem recortes internos.")
    xmin, ymin, xmax, ymax = area.bounds
    if not (-180 <= xmin <= xmax <= 180 and -90 <= ymin <= ymax <= 90):
        raise ValueError("A geometria do quarteirão precisa estar em latitude e longitude.")

    for tolerancia in (0, 0.000002, 0.000005, 0.00001, 0.00002):
        poligono = area.simplify(tolerancia, preserve_topology=True) if tolerancia else area
        pontos = [[round(lat, 6), round(lng, 6)] for lng, lat, *_ in poligono.exterior.coords]
        texto = json.dumps(pontos, separators=(",", ":"))
        if len(texto) > LIMITE_COORDENADAS:
            continue
        arredondado = Polygon([(lng, lat) for lat, lng in pontos])
        if not arredondado.is_valid or arredondado.area <= 0:
            continue
        if area.symmetric_difference(arredondado).area > area.area * 0.02:
            continue
        centro = arredondado.representative_point()
        return texto, round(centro.y, 8), round(centro.x, 8)

    raise ValueError("O contorno ultrapassa o limite do Conta Ovos sem uma simplificação segura.")


def preparar(target, base_dir, usuario, localidade, numero):
    chave = chave_territorial(localidade, numero)
    codigo = quarteirao_canonico(numero)
    camada = geovsatt.quarteiroes(target, base_dir, incluir_rg=False, usuario=usuario)
    encontrados = []
    for feature in camada.get("features", []):
        props = feature.get("properties") or {}
        if quarteirao_canonico(props.get("id_quart")) == codigo:
            encontrados.append((chave_territorial(props.get("Localidade"), codigo), feature))

    territorios = {territorio for territorio, _ in encontrados}
    if any(territorio != chave for territorio in territorios):
        raise ValueError("Esse número aparece em outro território. Confira o cadastro do quarteirão antes de enviar.")
    if len(encontrados) != 1:
        raise ValueError("Não foi encontrado um único contorno para esse quarteirão na malha ativa.")

    local = db.query_one(target, "SELECT nome FROM localidades WHERE id_localidade=?", (localidade,))
    if not local or not local["nome"]:
        raise ValueError("A localidade não foi encontrada no cadastro do VSATT.")
    contorno, lat, lng = _contorno(encontrados[0][1].get("geometry"))
    dados = {
        "block_group_id": codigo,
        "block_address_district": local["nome"],
        "block_coordinates": contorno,
        "block_lat": lat,
        "block_lng": lng,
    }
    fingerprint = hashlib.sha256(json.dumps(dados, sort_keys=True).encode()).hexdigest()
    return {"dados": dados, "hash": fingerprint, "vertices": len(json.loads(contorno)) - 1}
