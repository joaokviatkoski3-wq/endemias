"""Fluxo do cadastro e da estimativa com banco e usuários fictícios."""
import io
import unittest
from unittest import mock

from app_core import condominios, db, geovsatt, registro_geografico
from tests import test_setores as fixtures
from tests.test_condominios_importacao import CondominiosImportacaoTests


class CondominiosFluxoTests(unittest.TestCase):
    setUpClass = classmethod(fixtures.SetoresTests.setUpClass.__func__)
    tearDownClass = classmethod(fixtures.SetoresTests.tearDownClass.__func__)
    setUp = fixtures.SetoresTests.setUp
    sql = fixtures.SetoresTests.sql
    client = fixtures.SetoresTests.client

    def test_importacao_assistida_cadastro_vinculo_e_estimativa(self):
        client = self.client("endemias")
        planilha = CondominiosImportacaoTests().planilha()
        resposta = client.post("/condominios/importar",
                               data={"arquivo": (io.BytesIO(planilha), "ficticio.xlsx")})
        self.assertEqual(resposta.status_code, 302)
        preview = client.get(resposta.location)
        self.assertIn("Residencial fictício", preview.get_data(as_text=True))
        self.assertEqual(db.scalar(str(self.path), "SELECT COUNT(*) FROM condominios"), 0)
        resposta = client.post(resposta.location, data={"selecionados": ["AT001"]})
        self.assertEqual(resposta.status_code, 302)
        ident = db.scalar(str(self.path), "SELECT id_condominio FROM condominios WHERE id_origem='AT001'")
        detalhe = client.get(f"/condominios/{ident}")
        self.assertEqual(detalhe.status_code, 200)
        item = condominios.obter(str(self.path), ident)
        resposta = client.post(f"/condominios/{ident}/editar", data={
            "nome": item["nome"], "situacao": "obra", "atualizado_em": item["atualizado_em"],
            "latitude": item["latitude"], "longitude": item["longitude"],
        })
        self.assertEqual(resposta.status_code, 302)
        self.sql("UPDATE registro_geografico_imoveis SET tipo='R',condominio=4 WHERE id_imovel=1")
        resposta = client.post(f"/condominios/{ident}/vinculos",
                               data={"imovel": 1, "unidades_ocupadas": 2})
        self.assertEqual(resposta.status_code, 302)
        item = condominios.obter(str(self.path), ident)
        self.assertEqual(len(item["vinculos"]), 1)
        conn = db.connect(str(self.path))
        try:
            totais = registro_geografico.totais(conn)
        finally:
            conn.close()
        self.assertEqual(totais["residencias_reais"], 4)
        self.assertEqual(totais["residencias_estimativa"], 2)
        self.assertEqual(totais["populacao_aproximada"], 6)
        resumo = registro_geografico.resumo_mapa(str(self.path))
        self.assertEqual(resumo["total"]["populacao_aproximada"], 6)
        bloco = next(iter(resumo["quarteiroes"].values()))
        self.assertEqual(bloco["residencias_estimativa"], 2)
        malha = {"type": "FeatureCollection", "features": [{
            "type": "Feature", "properties": {"chave": bloco["chave"]},
            "geometry": {"type": "Polygon", "coordinates": [[[0,0],[1,0],[1,1],[0,1],[0,0]]]}}],
            "metadata": {"origem": "ensaio"}}
        with mock.patch.object(geovsatt, "quarteiroes", return_value=malha):
            area = geovsatt.estimar_populacao(str(self.path), None,
                [[0,0],[1,0],[1,1],[0,1]], usuario={"nivel": "superadmin"})
        self.assertEqual(area["populacao_estimada"], 6)
        resposta = client.post(f"/condominios/{ident}/acompanhamentos",
                               data={"data_visita": "2026-12-10", "descricao": "Obra fictícia"})
        self.assertEqual(resposta.status_code, 302)
        self.assertIn("Obra fictícia", client.get(f"/condominios/{ident}").get_data(as_text=True))
        self.assertEqual(len(condominios.camada(str(self.path))["features"]), 1)
        self.assertEqual(client.post(f"/condominios/{ident}/vinculos/1/remover").status_code, 302)
        conn = db.connect(str(self.path))
        try:
            self.assertEqual(registro_geografico.totais(conn)["populacao_aproximada"], 12)
        finally:
            conn.close()

    def test_importacao_exige_administrador_e_nao_duplica(self):
        client = self.client("endemias")
        planilha = CondominiosImportacaoTests().planilha()
        resposta = client.post("/condominios/importar",
                               data={"arquivo": (io.BytesIO(planilha), "ficticio.xlsx")})
        url = resposta.location
        self.assertEqual(client.post(url, data={"selecionados": ["AT001"]}).status_code, 302)
        self.assertEqual(client.post(url, data={"selecionados": ["AT001"]}).status_code, 400)
        self.assertEqual(db.scalar(str(self.path), "SELECT COUNT(*) FROM condominios"), 1)
        outra_importacao = client.post("/condominios/importar",
            data={"arquivo": (io.BytesIO(planilha), "ficticio.xlsx")})
        self.assertIn("Já cadastrado", client.get(outra_importacao.location).get_data(as_text=True))
        export = client.get("/condominios/exportar.xlsx")
        self.assertEqual(export.status_code, 200)
        from openpyxl import load_workbook
        sheet = load_workbook(io.BytesIO(export.data), data_only=True).active
        self.assertEqual(sheet["A2"].value, "AT001")
        self.assertEqual(sheet["R2"].value, -25.3)
        self.sql("UPDATE usuarios SET nivel='visualizador' WHERE id_usuario=2")
        visualizador = self.client("endemias", 2)
        self.assertEqual(visualizador.get("/condominios").status_code, 200)
        self.assertEqual(visualizador.get("/condominios/importar").status_code, 403)

    def test_obra_sem_ocupacao_e_moradores_confirmados_no_rg_e_microarea(self):
        from app_core import microareas_partes

        self.sql("UPDATE registro_geografico_imoveis SET tipo='R',condominio=100,lado='A' WHERE id_imovel=1")
        ident = condominios.salvar(str(self.path), {"nome": "Obra fictícia", "situacao": "obra"}, 1)
        condominios.vincular_rg(str(self.path), ident, 1)
        conn = db.connect(str(self.path))
        try:
            self.assertEqual(registro_geografico.totais(conn)["populacao_aproximada"], 0)
            self.assertEqual(registro_geografico.totais(conn)["condominios_revisao"], 1)
            quarto = conn.execute("SELECT quarteirao FROM registro_geografico_imoveis WHERE id_imovel=1").fetchone()[0]
            trecho = microareas_partes.trechos_rg(conn, 1, quarto)[0]
            self.assertEqual(trecho["populacao_estimativa_exata"], 0)
        finally:
            conn.close()
        condominios.vincular_rg(str(self.path), ident, 1, unidades_ocupadas=12, moradores=29)
        conn = db.connect(str(self.path))
        try:
            totais = registro_geografico.totais(conn)
            self.assertEqual(totais["populacao_aproximada"], 29)
            self.assertEqual(totais["residencias_estimativa"], 12)
        finally:
            conn.close()

    def test_importacao_preserva_concorrencia_e_alerta_de_obra_sem_vinculo(self):
        ident = condominios.salvar(str(self.path), {"nome": "Condomínio fictício", "situacao": "obra"}, 1)
        original = condominios.obter(str(self.path), ident)
        condominios.salvar(str(self.path), {"nome": "Novo nome", "situacao": "obra"}, 1,
                           ident, original["atualizado_em"])
        with self.assertRaisesRegex(ValueError, "mudou"):
            condominios.salvar(str(self.path), {"nome": "Nome antigo"}, 1,
                               ident, original["atualizado_em"])
        self.assertIn("sem vínculo confirmado", self.client("endemias").get(
            "/condominios").get_data(as_text=True))

    def test_atualizacao_assistida_preserva_ocupacao_e_detecta_edicao_concorrente(self):
        from openpyxl import load_workbook
        target = str(self.path)
        arquivo = CondominiosImportacaoTests().planilha()
        primeira = condominios.preparar_importacao(target, arquivo, "teste.xlsx", 1)
        condominios.confirmar_importacao(target, primeira, 1, ["AT001"])
        ident = db.scalar(target, "SELECT id_condominio FROM condominios WHERE id_origem='AT001'")
        item = condominios.obter(target, ident)
        condominios.salvar(target, {"nome": item["nome"], "situacao": "obra",
            "latitude": -25.35, "longitude": -49.35, "unidades_ocupadas": 7,
            "moradores": 20}, 1, ident, item["atualizado_em"])
        workbook = load_workbook(io.BytesIO(arquivo))
        workbook["Cadastro"]["B8"] = "Nome atualizado"
        novo = io.BytesIO()
        workbook.save(novo)
        previa = condominios.preparar_importacao(target, novo.getvalue(), "teste.xlsx", 1)
        resultado = condominios.confirmar_importacao(target, previa, 1, ["AT001"])
        self.assertEqual(resultado["atualizados"], ["AT001"])
        item = condominios.obter(target, ident)
        self.assertEqual((item["nome"], item["situacao"], item["latitude"],
                          item["unidades_ocupadas"], item["moradores"]),
                         ("Nome atualizado", "obra", -25.35, 7, 20))
        self.assertEqual(self.client("endemias").get(f"/condominios/{ident}").status_code, 200)
        antiga = condominios.preparar_importacao(target, novo.getvalue(), "teste.xlsx", 1)
        condominios.salvar(target, {"nome": "Alteração posterior", "situacao": "obra"},
                           1, ident, item["atualizado_em"])
        self.assertTrue(condominios.obter_importacao(target, antiga, 1)["registros"][0]["divergente"])
        with self.assertRaisesRegex(ValueError, "mudou"):
            condominios.confirmar_importacao(target, antiga, 1, ["AT001"])
        self.assertEqual(condominios.obter(target, ident)["nome"], "Alteração posterior")


if __name__ == "__main__":
    unittest.main()
