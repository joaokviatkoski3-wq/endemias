from contextlib import closing
import json
import tempfile
import unittest
from pathlib import Path

from app_core import audit, db
from app_core import esporotricose as core
from app_core import esporotricose_estoque as estoque
from scripts.abrir_estoque_esporotricose import abrir
from scripts.acertar_estoque_esporotricose import aplicar
from scripts.reconciliar_entregas_zoomed import signatures, snapshot

CORTE = "2026-12-02T10:00:00-03:00"


def preparar_cenario(target):
    with closing(db.connect(target)) as conn:
        core.ensure_schema(conn)
    animal = core.salvar_doente(target, {"nome": "Animal de teste", "tutor": "Tutor de teste"})
    receita = core.salvar_receita_doente(target, animal, {"capsulas_total": 300})
    entrega = core.salvar_entrega_doente(target, receita, {"quantidade": 30, "data_entrega": "2026-12-01"})
    antiga = core.salvar_entrega_doente(target, receita, {"quantidade": 120, "fonte_medicacao": "Município"})
    core.salvar_estoque_medicacao(target, {"tipo": "Entrada", "quantidade": 1800})
    core.salvar_estoque_medicacao(target, {"tipo": "Sobra", "quantidade": 500})
    with closing(db.connect(target)) as conn:
        assinaturas = signatures(snapshot(conn))
    plano = {
        "corte": CORTE, "responsavel": "Equipe de teste", "zoomed_sha256": "hash-relatorio",
        "saldos": {"SESA": 260, "Município": 270}, "assinaturas_vsatt": assinaturas,
        "totais_zoomed": {"SESA": {"registros": 1, "capsulas": 30}, "Município": {"registros": 0, "capsulas": 0}},
        "entregas": [{"referencia": "linha-1", "fonte": "SESA", "data": "2026-12-01",
                      "quantidade": 30, "id_receita": receita, "id_entrega": entrega}],
    }
    return animal, receita, entrega, antiga, plano


class EstoqueAberturaTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.target = str(Path(tmp.name) / "ensaio.db")
        self.animal, self.receita, self.historica, self.legada, self.plano = preparar_cenario(self.target)

    def abrir(self):
        with closing(db.connect(self.target)) as conn, conn:
            return abrir(conn, self.plano, "hash-do-plano", aplicar=True)

    def resumo(self):
        return {item["fonte"]: item for item in estoque.resumo(self.target)["fontes"]}

    def entregar(self, fonte="SESA"):
        return core.salvar_entrega_doente(self.target, self.receita, {
            "quantidade": 30, "data_entrega": "2026-12-02", "fonte_medicacao": fonte, "baixa_zoomed": "Sim",
        }, exigir_abertura=True)

    def test_abertura_e_fluxo_30_capsulas(self):
        self.assertFalse(estoque.resumo(self.target)["aberto"])
        with self.assertRaisesRegex(core.ValidationError, "abertura"):
            self.entregar()
        self.assertEqual(self.abrir()["estado"], "aplicado")
        for fonte, saldo in (("SESA", 260), ("Município", 270)):
            item = self.resumo()[fonte]
            self.assertEqual((item["entradas"], item["saidas"], item["saldo"]), (0, 0, saldo))
        ficha = core.obter_doente(self.target, self.animal)
        self.assertEqual([e["id_entrega"] for e in ficha["receitas"][0]["entregas"]], [self.historica])
        self.assertEqual(estoque.extrato(self.target, "SESA")["quantidade_historica"], 30)

        entrega = self.entregar()
        self.assertEqual(self.resumo()["SESA"]["saldo"], 230)
        self.assertEqual(self.resumo()["Município"]["saldo"], 270)
        self.assertEqual(estoque.resumo(self.target)["pendentes"][0]["id_entrega"], entrega)
        baixa = estoque.confirmar_baixa(self.target, entrega, "Operador")
        repetida = estoque.confirmar_baixa(self.target, entrega, "Outro operador")
        self.assertTrue(baixa["confirmada_agora"])
        self.assertFalse(repetida["confirmada_agora"])
        self.assertEqual(repetida["baixa_confirmada_por"], "Operador")
        self.assertEqual(repetida["baixa_confirmada_em"], baixa["baixa_confirmada_em"])
        self.assertEqual(estoque.resumo(self.target)["pendentes"], [])
        self.assertEqual(self.resumo()["SESA"]["saldo"], 230)
        self.assertEqual(self.abrir()["estado"], "ja_aplicado")
        self.assertEqual(self.resumo()["SESA"]["saldo"], 230)

    def test_entrega_retroativa_desconta_do_saldo_atual(self):
        self.abrir()
        entrega = core.salvar_entrega_doente(self.target, self.receita, {
            "quantidade": 30, "data_entrega": "2026-11-30", "fonte_medicacao": "SESA",
        }, exigir_abertura=True)

        ficha = core.obter_doente(self.target, self.animal)
        registro = next(e for e in ficha["receitas"][0]["entregas"] if e["id_entrega"] == entrega)
        self.assertEqual(registro["data_entrega"], "2026-11-30")
        self.assertEqual(registro["estoque_novo"], 1)
        self.assertEqual(self.resumo()["SESA"]["saldo"], 230)
        self.assertEqual(self.resumo()["SESA"]["saidas"], 30)
        self.assertEqual(estoque.resumo(self.target)["pendentes"][0]["id_entrega"], entrega)

    def test_edicao_de_saida_atual_permite_data_anterior_a_abertura(self):
        self.abrir()
        entrega = self.entregar()

        core.atualizar_entrega_doente(self.target, entrega, {"data_entrega": "2026-11-30"})

        ficha = core.obter_doente(self.target, self.animal)
        registro = next(e for e in ficha["receitas"][0]["entregas"] if e["id_entrega"] == entrega)
        self.assertEqual(registro["data_entrega"], "2026-11-30")
        self.assertEqual(registro["estoque_novo"], 1)
        self.assertEqual(self.resumo()["SESA"]["saldo"], 230)

    def test_conferencia_armazena_saldos_fisicos_e_preserva_entregas(self):
        self.abrir()
        primeiras = [self.entregar() for _ in range(8)]
        self.entregar("Município")
        with closing(db.connect(self.target)) as conn, conn:
            audit.garantir_tabela_auditoria(None, conn=conn)
            conn.execute("INSERT INTO esporotricose_estoque_compensacao_municipio (id, limite) VALUES (1, 150)")
            conn.executemany("UPDATE esporotricose_doentes_entregas SET compensacao_municipio=30 WHERE id_entrega=?",
                             [(entrega,) for entrega in primeiras[:5]])
            conn.executemany("INSERT INTO auditoria_eventos (acao, detalhes_json, criado_em) VALUES (?, ?, ?)", [
                ("esporotricose_compensacao_municipio_aplicada", "{}", CORTE),
                ("esporotricose_entrega_editada", '{"antes":{"quantidade":30,"compensacao_municipio":30}}', CORTE),
            ])

        registros = estoque.listar_saidas(self.target)
        saldos = {"SESA": 170, "Município": 90}
        fisico = {"SESA": 200, "Município": 120}
        acervo = Path(self.target).with_name("original.json")
        self.assertEqual({f: v["saldo"] for f, v in self.resumo().items()}, saldos)
        with closing(db.connect(self.target)) as conn, conn:
            with self.assertRaisesRegex(ValueError, "mudaram"):
                aplicar(conn, esperados=fisico, fisico=fisico, instante=CORTE, arquivo=acervo)
        self.assertFalse(acervo.exists())
        with closing(db.connect(self.target)) as conn, conn:
            aplicar(conn, esperados=saldos, fisico=fisico, instante=CORTE, arquivo=acervo)
            self.assertEqual(conn.execute("SELECT SUM(compensacao_municipio) FROM esporotricose_doentes_entregas").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM esporotricose_estoque_compensacao_municipio").fetchone()[0], 0)
            evento = conn.execute("SELECT acao, detalhes_json FROM auditoria_eventos").fetchone()
            self.assertEqual(evento["acao"], "esporotricose_entrega_editada")
            self.assertEqual(json.loads(evento["detalhes_json"]), {"antes": {"quantidade": 30}})
        self.assertEqual(len(json.loads(acervo.read_text(encoding="utf-8"))["entregas"]), 5)
        self.assertEqual(estoque.listar_saidas(self.target), registros)
        self.assertEqual({f: v["saldo"] for f, v in self.resumo().items()}, fisico)
        for fonte, delta in (("Município", -120), ("SESA", 180)):
            movimentos = estoque.extrato(self.target, fonte)["movimentos"]
            self.assertEqual([m["quantidade"] for m in movimentos if m["tipo"] == "Acerto de saldo"], [delta])
            self.assertEqual(self.resumo()[fonte]["entradas"], 0)
        ficha = core.obter_doente(self.target, self.animal)
        self.assertNotIn("compensacao_municipio", json.dumps(ficha))
        self.entregar()
        self.assertEqual(self.resumo()["SESA"]["saldo"], 170)

    def test_cobertura_dos_gatos_soma_pendencia_por_receita_e_compara_estoque(self):
        self.abrir()
        with closing(db.connect(self.target)) as conn, conn:
            conn.execute("UPDATE esporotricose_doentes_animais SET status='Em tratamento' WHERE id_animal_doente=?",
                         (self.animal,))
        segunda = core.salvar_receita_doente(self.target, self.animal, {"capsulas_total": 20})
        core.salvar_receita_doente(self.target, self.animal, {"receita_pendente_origem": "tutor"})
        for nome, especie, status, quantidade in (
            ("Cão ativo", "Cão", "Em tratamento", 900),
            ("Gato curado", "Gato", "Curado", 900),
            ("Gato aguardando", "Gato", "Aguardando medicação", 900),
            ("Gato sem receita", "Gato", "Em tratamento", None),
        ):
            animal = core.salvar_doente(self.target, {"nome": nome, "especie": especie, "status": status,
                                                     "tutor": "Tutor de teste"})
            if quantidade:
                core.salvar_receita_doente(self.target, animal, {"capsulas_total": quantidade})
        entrega = self.entregar()
        core.salvar_entrega_doente(self.target, segunda, {"quantidade": 30, "data_entrega": "2026-12-02",
                                                         "fonte_medicacao": "Município"})
        esperado = {"capsulas_necessarias": 240, "saldo_disponivel": 470, "diferenca": 230,
                    "gatos_em_tratamento": 2, "gatos_com_necessidade": 1, "gatos_sem_total_definido": 2}
        self.assertEqual(estoque.resumo(self.target)["cobertura_tratamentos"], esperado)
        estoque.confirmar_baixa(self.target, entrega, "Operador")
        self.assertEqual(estoque.resumo(self.target)["cobertura_tratamentos"], esperado)
        core.salvar_receita_doente(self.target, self.animal, {"capsulas_total": 500})
        self.assertEqual(estoque.resumo(self.target)["cobertura_tratamentos"],
                         {**esperado, "capsulas_necessarias": 740, "diferenca": -270})

    def test_lancamentos_por_fonte_e_protecao_do_historico(self):
        self.abrir()
        entrega = self.entregar("Município")
        self.assertEqual(self.resumo()["Município"]["saldo"], 240)
        estoque.registrar_entrada(self.target, {"data": "2026-12-02", "fonte": "Município",
                                                "quantidade": 15, "referencia": "Recebimento de teste"})
        self.assertEqual(self.resumo()["Município"]["saldo"], 255)
        core.atualizar_entrega_doente(self.target, entrega, {"quantidade": 20})
        self.assertEqual(self.resumo()["Município"]["saldo"], 265)
        core.excluir_entrega_doente(self.target, entrega)
        self.assertEqual(self.resumo()["Município"]["saldo"], 285)
        with self.assertRaisesRegex(core.ValidationError, "ZooMed"):
            core.excluir_entrega_doente(self.target, self.historica)
        with self.assertRaisesRegex(core.ValidationError, "vinculadas"):
            core.excluir_receita_doente(self.target, self.receita)

    def test_previa_recusa_movimentacao_e_total_divergente(self):
        with closing(db.connect(self.target)) as conn, conn:
            self.assertEqual(abrir(conn, self.plano, "plano")["estado"], "validado")
            self.plano["totais_zoomed"]["SESA"]["capsulas"] = 31
            with self.assertRaisesRegex(ValueError, "totais"):
                abrir(conn, self.plano, "plano")
        core.salvar_estoque_medicacao(self.target, {"tipo": "Entrada", "quantidade": 1})
        with self.assertRaisesRegex(ValueError, "mudaram"):
            self.abrir()
        self.assertFalse(estoque.resumo(self.target)["aberto"])

    def test_historico_local_aparece_na_ficha_e_extrato_sem_alterar_saldo(self):
        self.abrir()
        with closing(db.connect(self.target)) as conn, conn:
            conn.execute(
                """INSERT INTO esporotricose_doentes_entregas
                   (id_entrega, id_receita, quantidade, data_entrega, baixa_zoomed, fonte_medicacao, criado_em)
                   VALUES (?, ?, 30, '2026-12-01', 'Não se aplica', 'Município', '2026-12-01T11:00:00')""",
                (self.legada, self.receita),
            )
        resumo = self.resumo()
        self.assertEqual(resumo["Município"]["saldo"], 270)
        self.assertEqual(resumo["Município"]["saidas"], 0)
        self.assertEqual(resumo["Município"]["historico_vsatt"], 30)
        self.assertEqual(resumo["Município"]["saidas_registradas"], 30)
        self.assertEqual(resumo["SESA"]["historico_zoomed"], 30)
        self.assertFalse(estoque.resumo(self.target)["pendentes"])
        extrato = estoque.extrato(self.target, "Município")["historico"][0]
        self.assertEqual(extrato["id_entrega"], self.legada)
        self.assertEqual(extrato["id_animal_doente"], self.animal)
        self.assertEqual(extrato["baixa_zoomed"], "Não se aplica")
        lista = core.listar_doentes(self.target, {"fonte_entrega": "Município", "entregas": "com"})["registros"]
        self.assertEqual(lista[0]["id_ultima_entrega"], self.legada)
        self.assertEqual(lista[0]["ultima_entrega"], "2026-12-01")
        self.assertEqual(core.listar_doentes(self.target, {"entregas": "sem"})["total"], 0)
        self.assertFalse(core.listar_doentes_csv(self.target, {"entrega_ini": "2026-12-02"}))
        self.assertEqual(core.listar_doentes_csv(self.target, {"entrega_fim": "2026-12-01"})[0]["ultima_entrega_fonte"], "Município")

    def test_listagem_de_saidas_reune_historico_e_movimentos_atuais(self):
        self.abrir()
        nova = self.entregar("Município")
        self.assertEqual({r["id_entrega"] for r in estoque.listar_saidas(self.target)["registros"]},
                         {self.historica, nova})
        historico = estoque.listar_saidas(self.target, fonte="SESA", recorte="historico")["registros"]
        self.assertEqual([r["id_entrega"] for r in historico], [self.historica])
        atual = estoque.listar_saidas(self.target, fonte="Município", recorte="periodo")["registros"]
        self.assertEqual([r["id_entrega"] for r in atual], [nova])
        self.assertEqual(atual[0]["id_animal_doente"], self.animal)

    def test_entrega_sem_data_nao_oculta_a_ultima_data_conhecida(self):
        lista = core.listar_doentes(self.target)["registros"]
        self.assertEqual(lista[0]["id_ultima_entrega"], self.historica)
        self.assertEqual(lista[0]["ultima_entrega"], "2026-12-01")
