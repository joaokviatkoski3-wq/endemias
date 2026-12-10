import unittest

from app_core import condominios
from tests import test_geovsatt as fixtures


class CondominiosGeoTests(unittest.TestCase):
    setUpClass = classmethod(fixtures.GeoVSATTTests.setUpClass.__func__)
    tearDownClass = classmethod(fixtures.GeoVSATTTests.tearDownClass.__func__)
    setUp = fixtures.GeoVSATTTests.setUp
    client = fixtures.GeoVSATTTests.client
    def test_camada_por_permissao_e_filtro_de_situacao(self):
        ident = condominios.salvar(str(self.path), {
            "nome": "Obra fictícia", "situacao": "obra",
            "latitude": -25.3, "longitude": -49.3,
        }, 1)
        admin = self.client()
        page = admin.get("/geovsatt")
        self.assertIn("Condomínios", page.get_data(as_text=True))
        resposta = admin.get("/api/geovsatt/camadas/condominios")
        self.assertEqual(resposta.status_code, 200)
        ponto, = resposta.json["features"]
        self.assertEqual(ponto["properties"]["id_condominio"], ident)
        self.assertEqual(ponto["properties"]["situacao"], "Em obra")
        self.assertEqual(ponto["geometry"]["coordinates"], [-49.3, -25.3])
        self.assertEqual(self.client(uid=3).get("/api/geovsatt/camadas/condominios").status_code, 404)
