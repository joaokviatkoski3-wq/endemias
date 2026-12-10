import sqlite3
import tempfile
import unittest
from pathlib import Path

from app_core import condominios, db


class CondominiosCadastroTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = str(Path(self.tmp.name) / "condominios.db")
        conn = sqlite3.connect(self.path)
        conn.executescript("""
            CREATE TABLE usuarios (id_usuario INTEGER PRIMARY KEY);
            CREATE TABLE registro_geografico_imoveis (id_imovel INTEGER PRIMARY KEY);
            INSERT INTO usuarios VALUES (1);
        """)
        conn.close()

    def registro(self, ident, latitude=-25.3, longitude=-49.3):
        return {
            "id_origem": ident,
            "cadastro": {"denominacao pesquisada": "Condomínio fictício",
                         "quarteirao": "0042", "total publicado": 40},
            "geolocalizacao": {"latitude (epsg:4674)": latitude,
                               "longitude (epsg:4674)": longitude},
            "estimativa": {}, "fontes": [],
        }

    def test_importacao_repetida_preserva_registro_existente(self):
        registro = self.registro("AT001")
        self.assertEqual(condominios.importar_novos(self.path, [registro], 1), ["AT001"])
        registro["cadastro"]["denominacao pesquisada"] = "Outro nome"
        self.assertEqual(condominios.importar_novos(self.path, [registro], 1), [])
        row = db.query_one(self.path, "SELECT nome, quarteirao, situacao FROM condominios")
        self.assertEqual((row["nome"], row["quarteirao"], row["situacao"]),
                         ("Condomínio fictício", "0042", "desconhecida"))

    def test_importacao_incompleta_reverte_lote_inteiro(self):
        with self.assertRaisesRegex(ValueError, "coordenadas"):
            condominios.importar_novos(
                self.path, [self.registro("AT001"), self.registro("AT002", longitude=None)], 1
            )
        self.assertEqual(db.scalar(self.path, "SELECT COUNT(*) FROM condominios"), 0)

    def test_camada_inclui_somente_pontos_com_coordenadas(self):
        condominios.importar_novos(
            self.path, [self.registro("AT001"), self.registro("AT002", None, None)], 1
        )
        features = condominios.camada(self.path)["features"]
        self.assertEqual(len(features), 1)
        self.assertEqual(features[0]["geometry"]["coordinates"], [-49.3, -25.3])
        self.assertEqual(features[0]["properties"]["situacao"], "desconhecida")


if __name__ == "__main__":
    unittest.main()
