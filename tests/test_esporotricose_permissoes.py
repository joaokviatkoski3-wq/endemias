import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from flask import Flask

from app_core import esporotricose as esporotricose_core
from blueprints.esporotricose import bp


ROOT = Path(__file__).resolve().parents[1]


class EsporotricosePermissoesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "permissoes.db"
        self.app = Flask(
            __name__,
            template_folder=str(ROOT / "templates"),
            static_folder=str(ROOT / "static"),
        )
        self.app.config.update(
            TESTING=True,
            SECRET_KEY="teste-permissoes",
            DB_PATH=str(self.db_path),
            ANEXOS_DIR=str(Path(self.tmp.name) / "anexos"),
        )
        self.app.register_blueprint(bp)
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute("CREATE TABLE localidades (nome TEXT NOT NULL)")
            conn.execute(
                """
                CREATE TABLE usuarios (
                    id_usuario INTEGER PRIMARY KEY,
                    usuario TEXT NOT NULL,
                    nome TEXT NOT NULL,
                    nivel TEXT NOT NULL,
                    ativo INTEGER NOT NULL DEFAULT 1
                )
                """
            )
            conn.executemany(
                """
                INSERT INTO usuarios (id_usuario, usuario, nome, nivel, ativo)
                VALUES (?, ?, ?, ?, 1)
                """,
                [
                    (1, "leitor", "Usuário visualizador", "visualizador"),
                    (2, "operador", "Usuário operador", "operador"),
                    (3, "admin", "Usuário administrador", "admin"),
                    (4, "superadmin", "Usuário superadministrador", "superadmin"),
                ],
            )
            conn.commit()
        finally:
            conn.close()

    def tearDown(self):
        self.tmp.cleanup()

    def _client_logado(self, id_usuario):
        client = self.app.test_client()
        with client.session_transaction() as sess:
            sess["uid"] = id_usuario
        return client

    def test_visualizador_nao_altera_dados_da_esporotricose(self):
        client = self._client_logado(1)
        operacoes = [
            ("PUT", "/api/esporotricose/visitas/visita-1"),
            ("DELETE", "/api/esporotricose/visitas/visita-1"),
            ("PUT", "/api/esporotricose/animais/animal-1"),
            ("POST", "/api/esporotricose/animais/animal-1/buscas-ferido"),
            ("POST", "/api/esporotricose/doentes/status"),
            ("POST", "/api/esporotricose/doentes/estoque"),
            ("POST", "/api/esporotricose/doentes/estoque/entregas/1/confirmar"),
            ("POST", "/api/esporotricose/doentes/entregas/1/baixa"),
            ("POST", "/api/esporotricose/doentes"),
            ("PUT", "/api/esporotricose/doentes/1"),
            ("DELETE", "/api/esporotricose/doentes/1"),
            ("POST", "/api/esporotricose/doentes/1/receitas"),
            ("PUT", "/api/esporotricose/doentes/receitas/1"),
            ("DELETE", "/api/esporotricose/doentes/receitas/1"),
            ("POST", "/api/esporotricose/doentes/receitas/1/entregas"),
            ("PUT", "/api/esporotricose/doentes/entregas/1"),
            ("DELETE", "/api/esporotricose/doentes/entregas/1"),
            ("POST", "/api/esporotricose/doentes/1/anexos"),
            ("DELETE", "/api/esporotricose/doentes/anexos/1"),
        ]

        for metodo, caminho in operacoes:
            with self.subTest(metodo=metodo, caminho=caminho):
                resposta = client.open(caminho, method=metodo, json={})
                self.assertEqual(resposta.status_code, 403)
                self.assertIn("permissão", resposta.get_json()["erro"])

    def test_somente_admin_e_superadmin_podem_apagar_visita(self):
        rota = "/api/esporotricose/visitas/visita-1"
        with patch.object(esporotricose_core, "excluir_visita", return_value={"ok": True, "excluida": True}) as excluir:
            self.assertEqual(self._client_logado(2).delete(rota).status_code, 403)
            self.assertEqual(self._client_logado(3).delete(rota).status_code, 200)
            self.assertEqual(self._client_logado(4).delete(rota).status_code, 200)
        self.assertEqual(excluir.call_count, 2)

    def test_visualizador_continua_acessando_consultas(self):
        client = self._client_logado(1)
        with (
            patch.object(esporotricose_core, "status_doentes", return_value=[]),
            patch.object(esporotricose_core, "obter_doente", return_value={"id_animal_doente": 1, "anexos": []}),
        ):
            caminhos = [
                "/api/esporotricose/doentes/status",
                "/api/esporotricose/doentes/estoque",
                "/api/esporotricose/doentes/1",
                "/api/esporotricose/doentes/1/anexos",
            ]
            for caminho in caminhos:
                with self.subTest(caminho=caminho):
                    self.assertEqual(client.get(caminho).status_code, 200)

    def test_visualizador_nao_abre_formularios_de_edicao(self):
        client = self._client_logado(1)
        with patch("app_core.auth.render_template", return_value="Sem permissão"):
            for caminho in [
                "/esporotricose/doentes/novo",
                "/esporotricose/doentes/1/editar",
            ]:
                with self.subTest(caminho=caminho):
                    self.assertEqual(client.get(caminho).status_code, 403)

    def test_operador_pode_criar_doente(self):
        client = self._client_logado(2)
        animal = {"id_animal_doente": 7, "animal": "Teste"}
        with (
            patch.object(esporotricose_core, "salvar_doente", return_value=7),
            patch.object(esporotricose_core, "obter_doente", return_value=animal),
        ):
            resposta = client.post("/api/esporotricose/doentes", json={"animal": "Teste"})

        self.assertEqual(resposta.status_code, 201)
        self.assertEqual(resposta.get_json(), animal)

    def test_pendencias_de_ficha_epizootia_e_sinan_na_lista(self):
        client = self._client_logado(2)
        url = "/api/esporotricose/doentes"
        cadastro = {"nome": "Gato de teste", "tutor": "Tutor de teste", "sinan": "  "}
        criada = client.post(url, json=cadastro)
        self.assertEqual(criada.status_code, 201)
        animal = criada.get_json()
        self.assertEqual(animal["ficha_epizootia"], "Não")
        self.assertTrue(animal["sinan_pendente"])
        detalhe = f"{url}/{animal['id_animal_doente']}"

        recebida = client.put(detalhe, json={**cadastro, "ficha_epizootia": "Sim"})
        self.assertEqual(recebida.status_code, 200)
        registro, = client.get(url).get_json()["registros"]
        self.assertEqual(registro["ficha_epizootia"], "Sim")
        self.assertTrue(registro["sinan_pendente"])

        # Um cliente que edita o SINAN sem enviar o novo campo preserva a ficha recebida.
        atualizada = client.put(detalhe, json={**cadastro, "sinan": "123456"})
        self.assertEqual(atualizada.status_code, 200)
        registro, = client.get(url).get_json()["registros"]
        self.assertEqual(registro["ficha_epizootia"], "Sim")
        self.assertFalse(registro["sinan_pendente"])

        reaberta = client.put(detalhe, json={**cadastro, "sinan": "123456", "ficha_epizootia": "Não"})
        self.assertEqual(reaberta.status_code, 200)
        registro, = client.get(url).get_json()["registros"]
        self.assertEqual(registro["ficha_epizootia"], "Não")
        self.assertFalse(registro["sinan_pendente"])

    def test_admin_e_superadmin_gerenciam_estoque_conferido(self):
        from contextlib import closing
        from app_core import db

        with closing(db.connect(str(self.db_path))) as conn, conn:
            esporotricose_core.ensure_schema(conn)
            conn.executemany(
                "INSERT INTO esporotricose_estoque_abertura VALUES (?, ?, ?, ?, ?, ?)",
                [(fonte, qtd, "2026-12-02T10:00:00-03:00", "Teste", "ref", "plano")
                 for fonte, qtd in (("SESA", 260), ("Município", 270))],
            )
        url = "/api/esporotricose/doentes/estoque"
        for uid in (3, 4):
            with self.subTest(usuario=uid):
                client = self._client_logado(uid)
                criada = client.post(url, json={"data": "2026-12-02", "fonte": "SESA", "quantidade": 10, "referencia": "Recebimento"})
                self.assertEqual(criada.status_code, 201)
                self.assertEqual(client.get("/esporotricose/humanos").status_code, 404)
                extrato = client.get(url + "/extrato?fonte=SESA")
                self.assertEqual(extrato.status_code, 200)
                self.assertEqual(extrato.get_json()["abertura"]["quantidade"], 260)
        totais = {item["fonte"]: item for item in client.get(url).get_json()["fontes"]}
        self.assertEqual(totais["SESA"]["saldo"], 280)
        self.assertEqual(totais["Município"]["saldo"], 270)

    def test_lista_e_csv_exibem_o_mesmo_recorte(self):
        esporotricose_core.salvar_doente(str(self.db_path), {
            "nome": "Felino no período", "tutor": "Tutor A", "especie": "Gato", "data_notificacao": "2026-12-02",
        })
        esporotricose_core.salvar_doente(str(self.db_path), {
            "nome": "Felino anterior", "tutor": "Tutor B", "especie": "Gato", "data_notificacao": "2026-12-01",
        })
        esporotricose_core.salvar_doente(str(self.db_path), {
            "nome": "Canino no período", "tutor": "Tutor C", "especie": "Cão", "data_notificacao": "2026-12-02",
        })
        client = self._client_logado(4)
        filtro = "?especie=Gato&d_ini=2026-12-02&d_fim=2026-12-02"
        dados = client.get("/api/esporotricose/doentes" + filtro).get_json()
        self.assertEqual([linha["nome"] for linha in dados["registros"]], ["Felino no período"])
        csv = client.get("/esporotricose/doentes/casos.csv" + filtro).data.decode("utf-8-sig")
        self.assertIn("Felino no período", csv)
        self.assertNotIn("Felino anterior", csv)
        self.assertNotIn("Canino no período", csv)

    def test_saida_preserva_autoria_e_saldo_ao_reabrir_e_confirmar_baixa(self):
        from contextlib import closing
        from app_core import db

        target = str(self.db_path)
        animal = esporotricose_core.salvar_doente(target, {"nome": "Gato", "tutor": "Tutor"})
        receita = esporotricose_core.salvar_receita_doente(target, animal, {"capsulas_total": 60})
        antiga = esporotricose_core.salvar_entrega_doente(target, receita, {"quantidade": 10})
        with closing(db.connect(target)) as conn, conn:
            conn.executemany(
                "INSERT INTO esporotricose_estoque_abertura VALUES (?, ?, ?, ?, ?, ?)",
                [(fonte, 260, "2026-12-02T10:00:00-03:00", "Teste", "ref", "plano")
                 for fonte in ("SESA", "Município")],
            )

        operador = self._client_logado(2)
        admin = self._client_logado(4)
        estoque_url = "/api/esporotricose/doentes/estoque"
        criada = operador.post(f"/api/esporotricose/doentes/receitas/{receita}/entregas", json={
            "quantidade": 30, "data_entrega": "2026-12-03", "fonte_medicacao": "SESA",
            "registrado_por": "Autor informado pelo formulário",
        })
        self.assertEqual(criada.status_code, 201)
        id_entrega = criada.get_json()["id_entrega"]
        pendente = admin.get(estoque_url).get_json()["pendentes"][0]
        self.assertEqual(pendente["registrado_por"], "Usuário operador (#2)")

        atualizada = admin.put(f"/api/esporotricose/doentes/entregas/{id_entrega}", json={
            "quantidade": 25, "registrado_por": "Autor alterado",
        })
        self.assertEqual(atualizada.status_code, 200)
        baixa = admin.post(f"{estoque_url}/entregas/{id_entrega}/confirmar", json={})
        self.assertEqual(baixa.status_code, 200)
        atual, historica = admin.get(estoque_url + "/saidas").get_json()["registros"]
        self.assertEqual(atual["registrado_por"], "Usuário operador (#2)")
        self.assertEqual(atual["baixa_confirmada_por"], "Usuário superadministrador (#4)")
        self.assertIsNone(historica["registrado_por"])
        extrato = admin.get(estoque_url + "/extrato?fonte=SESA").get_json()
        self.assertEqual(extrato["movimentos"][0]["registrado_por"], atual["registrado_por"])

        rota_baixa = f"/api/esporotricose/doentes/entregas/{id_entrega}/baixa"
        self.assertEqual(operador.post(rota_baixa, json={"baixa_zoomed": "Não se aplica"}).status_code, 400)
        historico = operador.post(f"/api/esporotricose/doentes/entregas/{antiga}/baixa", json={"baixa_zoomed": "Sim"})
        self.assertEqual(historico.status_code, 400)
        reabertura = operador.post(rota_baixa, json={"baixa_zoomed": "Não"}).get_json()
        self.assertTrue(reabertura["alterada_agora"])
        self.assertIsNone(reabertura["baixa_confirmada_por"])
        self.assertIsNone(reabertura["baixa_confirmada_em"])
        resumo = operador.get(estoque_url).get_json()
        self.assertEqual([r["id_entrega"] for r in resumo["pendentes"]], [id_entrega])
        self.assertEqual({f["fonte"]: f["saldo"] for f in resumo["fontes"]}, {"SESA": 235, "Município": 260})
        self.assertFalse(operador.post(rota_baixa, json={"baixa_zoomed": "Não"}).get_json()["alterada_agora"])

        confirmacao = operador.post(rota_baixa, json={"baixa_zoomed": "Sim"}).get_json()
        self.assertEqual(confirmacao["baixa_confirmada_por"], "Usuário operador (#2)")
        resumo = operador.get(estoque_url).get_json()
        self.assertEqual(resumo["pendentes"], [])
        self.assertEqual({f["fonte"]: f["saldo"] for f in resumo["fontes"]}, {"SESA": 235, "Município": 260})
        with closing(db.connect(target)) as conn:
            eventos = conn.execute("""SELECT usuario_id, detalhes_json FROM auditoria_eventos
                                    WHERE acao='esporotricose_baixa_zoomed_alterada' AND entidade_id=?
                                    ORDER BY id_evento""", (str(id_entrega),)).fetchall()
        self.assertEqual([(r["usuario_id"], json.loads(r["detalhes_json"])["status_novo"])
                          for r in eventos], [(4, "Sim"), (2, "Não"), (2, "Sim")])
        reabertura_auditada = json.loads(eventos[1]["detalhes_json"])["confirmacao_anterior"]
        self.assertEqual(reabertura_auditada["usuario"], "Usuário superadministrador (#4)")

    def test_operador_edita_entrega_historica_e_confirmada_com_auditoria(self):
        from contextlib import closing
        from app_core import db

        target = str(self.db_path)
        animal = esporotricose_core.salvar_doente(target, {"nome": "Gato", "tutor": "Tutor"})
        receita = esporotricose_core.salvar_receita_doente(target, animal, {"capsulas_total": 90})
        historica = esporotricose_core.salvar_entrega_doente(target, receita, {
            "quantidade": 30, "data_entrega": "2026-11-19", "fonte_medicacao": "Município",
        })
        with closing(db.connect(target)) as conn, conn:
            conn.executemany("INSERT INTO esporotricose_estoque_abertura VALUES (?, ?, ?, ?, ?, ?)",
                             [(fonte, 260, "2026-12-02T10:00:00-03:00", "Teste", "ref", "plano")
                              for fonte in ("SESA", "Município")])

        operador = self._client_logado(2)
        estoque_url = "/api/esporotricose/doentes/estoque"
        rota = f"/api/esporotricose/doentes/entregas/{historica}"
        self.assertEqual(operador.put(rota, json={"fonte_medicacao": "SESA", "baixa_zoomed": "Não"}).status_code, 200)
        ficha = operador.get(f"/api/esporotricose/doentes/{animal}").get_json()
        entrega = ficha["receitas"][0]["entregas"][0]
        self.assertEqual((entrega["fonte_medicacao"], entrega["baixa_zoomed"], entrega["estoque_novo"]), ("SESA", "Não", 0))
        resumo = operador.get(estoque_url).get_json()
        self.assertEqual(resumo["pendentes"], [])
        self.assertEqual({f["fonte"]: f["saldo"] for f in resumo["fontes"]}, {"SESA": 260, "Município": 260})
        self.assertEqual(operador.delete(rota).status_code, 404)
        self.assertEqual(operador.put(rota, json={"baixa_zoomed": "Não se aplica"}).status_code, 400)

        criada = operador.post(f"/api/esporotricose/doentes/receitas/{receita}/entregas", json={
            "quantidade": 30, "data_entrega": "2026-12-03", "fonte_medicacao": "SESA",
        })
        id_atual = criada.get_json()["id_entrega"]
        rota_atual = f"/api/esporotricose/doentes/entregas/{id_atual}"
        self.assertEqual(operador.put(rota_atual, json={"baixa_zoomed": "Sim"}).status_code, 200)
        self.assertEqual(operador.put(rota_atual, json={"quantidade": 25, "fonte_medicacao": "Município"}).status_code, 200)
        self.assertEqual(operador.put(rota_atual, json={"data_entrega": "2026-11-19"}).status_code, 200)
        lista = operador.get(estoque_url + "/saidas").get_json()["registros"]
        atual = next(item for item in lista if item["id_entrega"] == id_atual)
        self.assertEqual((atual["data"], atual["estoque_novo"], atual["baixa_zoomed"],
                          atual["baixa_confirmada_por"], atual["quantidade"]),
                         ("2026-11-19", 1, "Sim", "Usuário operador (#2)", 25))
        saldos = {f["fonte"]:f["saldo"] for f in operador.get(estoque_url).get_json()["fontes"]}
        self.assertEqual(saldos, {"SESA":260, "Município":235})
        with closing(db.connect(target)) as conn:
            evento = conn.execute("""SELECT usuario_id, detalhes_json FROM auditoria_eventos
                                     WHERE entidade_id=? AND acao='esporotricose_entrega_editada'""", (str(historica),)).fetchone()
        self.assertEqual(evento["usuario_id"], 2)
        dados = json.loads(evento["detalhes_json"])
        self.assertEqual((dados["antes"]["origem"], dados["depois"]["origem"], dados["depois"]["status_baixa"]),
                         ("Município", "SESA", "Não"))

    def test_operador_exclui_somente_entrega_e_recebe_404_ao_repetir(self):
        animal = esporotricose_core.salvar_doente(str(self.db_path), {
            "nome": "Gato", "tutor": "Responsável", "status": "Em tratamento",
        })
        receita = esporotricose_core.salvar_receita_doente(
            str(self.db_path), animal, {"capsulas_total": 30},
        )
        entrega = esporotricose_core.salvar_entrega_doente(
            str(self.db_path), receita, {"quantidade": 12, "fonte_medicacao": "Município"},
        )
        client = self._client_logado(2)
        resposta = client.delete(f"/api/esporotricose/doentes/entregas/{entrega}")
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.get_json()["quantidade_restaurada"], 12)
        self.assertEqual(resposta.get_json()["fonte_medicacao"], "Município")
        self.assertEqual(len(esporotricose_core.obter_doente(str(self.db_path), animal)["receitas"]), 1)
        self.assertEqual(client.delete(f"/api/esporotricose/doentes/entregas/{entrega}").status_code, 404)


if __name__ == "__main__":
    unittest.main()
