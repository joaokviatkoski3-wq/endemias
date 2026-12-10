import unittest

from app_core.condominios_estimativa import contribuicao, populacao


class CondominiosEstimativaTests(unittest.TestCase):
    def test_obra_sem_ocupacao_nao_conta_unidades_projetadas(self):
        item = contribuicao(120, situacao="obra")
        self.assertEqual(item.residencias, 0)
        self.assertTrue(item.revisao)
        self.assertEqual(populacao(item, 2.93), 0)

    def test_obra_parcialmente_ocupada_substitui_contribuicao_do_rg(self):
        item = contribuicao(120, situacao="obra", unidades_ocupadas=20)
        self.assertEqual(item.residencias, 20)
        self.assertEqual(populacao(item, 2.93), 59)

    def test_moradores_informados_tem_precedencia(self):
        item = contribuicao(120, situacao="obra", unidades_ocupadas=20, moradores=43)
        self.assertEqual(populacao(item, 2.93), 43)

    def test_dados_desconhecidos_sao_sinalizados(self):
        item = contribuicao(50, situacao="desconhecida")
        self.assertTrue(item.revisao)
        self.assertEqual(item.residencias, 50)

    def test_quantidades_invalidas_sao_rejeitadas(self):
        with self.assertRaises(ValueError):
            contribuicao(20, situacao="obra", unidades_ocupadas=-1)


if __name__ == "__main__":
    unittest.main()
