import unittest
from io import BytesIO

from openpyxl import Workbook

from app_core.condominios_importacao import ler_planilha


class CondominiosImportacaoTests(unittest.TestCase):
    def planilha(self, duplicado=False):
        workbook = Workbook()
        cadastro = workbook.active
        cadastro.title = "Cadastro"
        for _ in range(6):
            cadastro.append([])
        cadastro.append(["ID", "Denominação pesquisada", "Quarteirão"])
        cadastro.append(["AT001", "Residencial fictício", "0042"])
        if duplicado:
            cadastro.append(["AT001", "Outro", "0043"])
        estimativa = workbook.create_sheet("Estimativa")
        for _ in range(6):
            estimativa.append([])
        estimativa.append(["ID", "Unidades ocupadas em campo"])
        estimativa.append(["AT001", 12])
        localizacao = workbook.create_sheet("Geolocalização")
        for _ in range(4):
            localizacao.append([])
        localizacao.append(["ID", "Latitude (EPSG:4674)", "Longitude (EPSG:4674)"])
        localizacao.append(["AT001", -25.3, -49.3])
        stream = BytesIO()
        workbook.save(stream)
        return stream.getvalue()

    def test_preserva_quarteirao_e_associa_abas_pelo_identificador(self):
        item = ler_planilha(self.planilha())[0]
        self.assertEqual(item["cadastro"]["quarteirao"], "0042")
        self.assertEqual(item["estimativa"]["unidades ocupadas em campo"], 12)
        self.assertEqual(item["geolocalizacao"]["latitude (epsg:4674)"], -25.3)

    def test_identificador_duplicado_e_rejeitado(self):
        with self.assertRaisesRegex(ValueError, "mais de uma vez"):
            ler_planilha(self.planilha(duplicado=True))


if __name__ == "__main__":
    unittest.main()
