import tempfile
import unittest
from pathlib import Path

from app_core import db, esporotricose as core
from contextlib import closing


class FiltroReceitasDoentesTests(unittest.TestCase):
    def test_receita_pendente_historica_nao_e_pendencia_de_animal_falecido(self):
        with tempfile.TemporaryDirectory() as pasta:
            banco = str(Path(pasta) / 'encerrado.db')
            ident = core.salvar_doente(banco, {'nome':'Histórico','tutor':'Tutor','status':'Faleceu'})
            core.salvar_receita_doente(banco, ident, {'receita_pendente':True})
            self.assertEqual(core.listar_doentes(banco, {'situacao_receita':'pendente'})['total'],0)
            row = core.listar_doentes(banco, {'situacao_receita':'regular'})['registros'][0]
            self.assertFalse(row['receita_pendente'])
            self.assertTrue(row['receita_pendente_historica'])

    def test_pendente_sem_pendencia_e_sem_receita(self):
        with tempfile.TemporaryDirectory() as pasta:
            banco = str(Path(pasta) / "receitas.db")
            sem_receita = core.salvar_doente(banco, {"nome": "Sem receita", "tutor": "Tutor", "status": "Em tratamento"})
            regular = core.salvar_doente(banco, {"nome": "Regular", "tutor": "Tutor", "status": "Em tratamento"})
            pendente = core.salvar_doente(banco, {"nome": "Pendente", "tutor": "Tutor", "status": "Em tratamento"})
            core.salvar_receita_doente(banco, regular, {"capsulas_total": 30})
            core.salvar_receita_doente(banco, pendente, {"capsulas_total": 30})
            core.salvar_receita_doente(banco, pendente, {"receita_pendente": True})

            def ids(situacao):
                dados = core.listar_doentes(banco, {"situacao_receita": situacao})
                self.assertEqual(dados["total"], len(dados["registros"]))
                return {item["id_animal_doente"] for item in dados["registros"]}

            self.assertEqual(ids("pendente"), {pendente})
            self.assertEqual(ids("regular"), {regular})
            self.assertEqual(ids("sem_receita"), {sem_receita})
            self.assertEqual(ids(""), {sem_receita, regular, pendente})

    def test_legado_veterinario_e_motivo_tutor_no_filtro_e_na_ficha(self):
        with tempfile.TemporaryDirectory() as pasta:
            banco = str(Path(pasta) / "receitas.db")
            vet = core.salvar_doente(banco, {"nome": "Aguarda vet", "tutor": "Equipe"})
            tutor = core.salvar_doente(banco, {"nome": "Aguarda tutor", "tutor": "Equipe"})
            legada = core.salvar_receita_doente(banco, vet, {"receita_pendente": True})
            with closing(db.connect(banco)) as conn, conn:
                conn.execute("UPDATE esporotricose_doentes_receitas SET receita_pendente_origem=NULL WHERE id_receita=?", (legada,))
            nova = core.salvar_receita_doente(banco, tutor, {"receita_pendente_origem":"tutor"})
            casos_vet = core.listar_doentes(banco, {"situacao_receita":"veterinario"})["registros"]
            self.assertEqual([r["id_animal_doente"] for r in casos_vet], [vet])
            self.assertEqual(casos_vet[0]["pendencias_receita"], ["Aguardando receita do veterinário"])
            csv_tutor = core.listar_doentes_csv(banco, {"situacao_receita":"tutor"})
            self.assertEqual([r["id_animal_doente"] for r in csv_tutor], [tutor])
            self.assertEqual(csv_tutor[0]["pendencias_receita"], "Aguardando receita do tutor")

            core.atualizar_receita_doente(banco, nova, {"receita_pendente": True})
            ficha = core.obter_doente(banco, tutor)
            self.assertEqual(ficha["receitas"][0]["receita_pendente_origem"], "tutor")
            core.atualizar_receita_doente(banco, nova, {
                "receita_pendente_origem":"", "capsulas_total":90, "data_receita":"2026-12-03",
            })
            receita = core.obter_doente(banco, tutor)["receitas"][0]
            self.assertIsNone(receita["receita_pendente_origem"])
            self.assertFalse(receita["receita_pendente"])
            self.assertEqual(core.listar_doentes(banco, {"situacao_receita":"tutor"})["total"], 0)

    def test_multiplos_filtros_de_situacao_e_receita(self):
        with tempfile.TemporaryDirectory() as pasta:
            banco = str(Path(pasta) / "multiplos.db")
            a = core.salvar_doente(banco, {"nome": "A", "tutor": "T", "status": "Em tratamento", "ficha_epizootia": "Sim", "sinan": "123", "bloqueio": "Realizado"})
            b = core.salvar_doente(banco, {"nome": "B", "tutor": "T", "status": "Em tratamento", "ficha_epizootia": "Não", "sinan": "456"})
            c = core.salvar_doente(banco, {"nome": "C", "tutor": "T", "status": "Em tratamento", "ficha_epizootia": "Sim"})
            core.salvar_receita_doente(banco, a, {"capsulas_total": 30})
            core.salvar_receita_doente(banco, b, {"receita_pendente_origem": "tutor"})
            filtros = {"status": ["__ficha_pendente", "__sinan_pendente"], "situacao_receita": ["tutor", "sem_receita"]}
            ids = {item["id_animal_doente"] for item in core.listar_doentes(banco, filtros)["registros"]}
            self.assertEqual(ids, {b, c})
            self.assertEqual(len(core.listar_doentes_csv(banco, filtros)), 2)
            bloqueio = core.listar_doentes(banco, {"status": ["__bloqueio:Realizado"]})["registros"]
            self.assertEqual([item["id_animal_doente"] for item in bloqueio], [a])

    def test_situacao_invalida(self):
        with tempfile.TemporaryDirectory() as pasta:
            banco = str(Path(pasta) / "receitas.db")
            with self.assertRaises(core.ValidationError):
                core.listar_doentes(banco, {"situacao_receita": "qualquer"})

    def test_lista_calcula_saldo_e_previsao_por_receita(self):
        with tempfile.TemporaryDirectory() as pasta:
            banco = str(Path(pasta) / "receitas.db")
            animal = core.salvar_doente(banco, {"nome": "Gato em tratamento", "tutor": "Tutor", "status": "Em tratamento"})
            anterior = core.salvar_receita_doente(banco, animal, {"data_receita": "2026-09-01", "capsulas_total": 60})
            atual = core.salvar_receita_doente(banco, animal, {"data_receita": "2026-12-01", "capsulas_total": 180,
                                                             "capsulas_por_dia": 2})
            core.salvar_entrega_doente(banco, anterior, {"quantidade": 65, "data_entrega": "2026-10-01"})
            core.salvar_entrega_doente(banco, atual, {"quantidade": 30, "data_entrega": "2026-12-03"})
            core.salvar_entrega_doente(banco, atual, {"quantidade": 5})
            core.salvar_doente(banco, {"nome": "Outro animal", "tutor": "Tutor"})

            caso, = core.listar_doentes(banco, {"busca": "Gato em tratamento"}, incluir_receitas=True)["registros"]
            recente, concluida = caso["resumo_receitas"]
            self.assertEqual((recente["id_receita"], recente["capsulas_entregues"], recente["capsulas_restantes"]),
                             (atual, 35, 145))
            self.assertEqual(recente["proxima_entrega"], "2026-12-18")
            self.assertEqual((concluida["id_receita"], concluida["capsulas_restantes"], concluida["capsulas_excedentes"]),
                             (anterior, 0, 5))
            self.assertIsNone(concluida.get("proxima_entrega"))
