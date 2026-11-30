"""Converte GeoPackages municipais em GeoJSON indexado. Requer ogr2ogr no PATH."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app_core.geovsatt_bases_cartograficas import CAMADAS, NUMERO_CNEFE, fonte


def coordenadas(aninhadas):
    if aninhadas and isinstance(aninhadas[0], (int, float)):
        yield aninhadas[:2]
    else:
        for item in aninhadas:
            yield from coordenadas(item)


def preparar(territorial, cnefe, destino):
    destino = Path(destino).resolve()
    with tempfile.TemporaryDirectory(dir=destino.parent) as temp:
        arquivo = Path(temp) / "bases.sqlite"
        sequencia = Path(temp) / "camada.geojsonl"
        with closing(sqlite3.connect(arquivo)) as conn, conn:
            conn.executescript("""
                CREATE TABLE feicoes (id INTEGER PRIMARY KEY, geojson TEXT NOT NULL);
                CREATE VIRTUAL TABLE recortes USING rtree(id, oeste, leste, sul, norte, camada_min, camada_max);
            """)
            for indice, (codigo, (tabela, _, _, _, _, _)) in enumerate(CAMADAS.items()):
                caminho = cnefe if codigo == "cnefe-enderecos" else territorial
                subprocess.run(["ogr2ogr", "-f", "GeoJSONSeq", "-t_srs", "EPSG:4326", "-lco", "COORDINATE_PRECISION=7",
                                str(sequencia), str(caminho), tabela], check=True)
                total = 0
                with sequencia.open(encoding="utf-8") as linhas:
                    for local_id, linha in enumerate(linhas, 1):
                        feature = json.loads(linha)
                        geom = feature.get("geometry")
                        pontos = list(coordenadas(geom["coordinates"])) if geom else []
                        if not pontos:
                            continue
                        xs, ys = zip(*pontos)
                        oeste, leste, sul, norte = min(xs), max(xs), min(ys), max(ys)
                        if not (-50 < oeste <= leste < -48 and -26 < sul <= norte < -24):
                            raise ValueError(f"Geometria fora da região em {tabela}, registro {local_id}")
                        feature["id"] = local_id
                        feature["properties"]["fonte_cartografica"] = fonte(codigo)
                        chave = conn.execute("INSERT INTO feicoes(geojson) VALUES (?)",
                                            (json.dumps(feature, ensure_ascii=False, separators=(",", ":")),)).lastrowid
                        conn.execute("INSERT INTO recortes VALUES (?, ?, ?, ?, ?, ?, ?)",
                                     (chave, oeste, leste, sul, norte, indice, indice))
                        total += 1
                sequencia.unlink()
                print(codigo, total, flush=True)
            conn.execute(f"CREATE INDEX cnefe_numero ON feicoes ({NUMERO_CNEFE})")
        arquivo.replace(destino)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("territorial", "cnefe", "destino"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    preparar(args.territorial, args.cnefe, args.destino)
