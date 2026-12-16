import json
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from app_core.geovsatt_bases_cartograficas import buscar_logradouros_cnefe, fonte


class BuscaCnefeTest(unittest.TestCase):
    def test_busca_logradouro_sem_numero_e_sem_acento(self):
        with tempfile.TemporaryDirectory() as pasta:
            caminho = Path(pasta) / "bases.sqlite"
            with closing(sqlite3.connect(caminho)) as conn, conn:
                conn.execute("CREATE TABLE feicoes (id INTEGER PRIMARY KEY, geojson TEXT)")
                for nome, origem in [
                    ("RUA ANTÔNIO SILVA", fonte("cnefe-enderecos")),
                    ("RUA ANTÔNIO SILVA", fonte("pi-vias")),
                ]:
                    feature = {"properties": {"logradouro": nome, "fonte_cartografica": origem}}
                    conn.execute("INSERT INTO feicoes(geojson) VALUES (?)", (json.dumps(feature),))
            self.assertEqual(len(buscar_logradouros_cnefe(caminho, "Rua Antonio Silva")), 1)
            self.assertEqual(buscar_logradouros_cnefe(caminho, "Rua inexistente"), [])
