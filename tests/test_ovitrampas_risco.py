import json
import tempfile
import unittest
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from flask import Flask
from shapely.geometry import Point, box, mapping, shape

from app_core import db, geovsatt_bloqueios, ovitrampas_laboratorio, ovitrampas_risco
from blueprints import ovitrampas


class OvitrampasRiscoTests(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.banco = Path(pasta.name) / "risco.db"
        with closing(db.connect(self.banco)) as conn, conn:
            conn.executescript("""
                CREATE TABLE usuarios (id_usuario INTEGER PRIMARY KEY, nome TEXT, nivel TEXT, ativo INTEGER);
                CREATE TABLE agentes (id_agente INTEGER PRIMARY KEY, nome TEXT, ativo INTEGER);
                INSERT INTO usuarios VALUES (1,'Gestora','admin',1), (2,'Operador','operador',1),
                    (3,'Gestor técnico','superadmin',1), (4,'Agente','usuario',1);
            """)
        ovitrampas_laboratorio.ensure_schema(self.banco)
        self.dia = date(2026, 12, 2)
        relogio = patch.object(ovitrampas_risco, "date", wraps=date)
        self.relogio = relogio.start()
        self.relogio.today.return_value = date(2026, 12, 31)
        self.addCleanup(relogio.stop)
        with closing(db.connect(self.banco)) as conn, conn:
            ovitrampas_risco.ensure_sqlite_schema(conn)
            conn.executescript("""
                INSERT INTO ovitrampas_calendario_grupos (id_grupo,nome,criado_em) VALUES (980,'Sede','teste');
                INSERT INTO ovitrampas_diarios (id_diario,nome,criado_em) VALUES (1,'Sede','teste');
                INSERT INTO ovitrampas_armadilhas
                    (ovitrampa_id,localidade,quarteirao,latitude,longitude,atualizado_em)
                VALUES ('A-01','Sede','100',-25.31,-49.3,'teste');
            """)

    def inserir(self, ovos, ciclo="Ciclo 1", *, status="concluido", ocorrencia=None):
        self.dia += timedelta(days=1)
        dia = self.dia.isoformat()
        agora = dia + "T10:00:00"
        with closing(db.connect(self.banco)) as conn, conn:
            evento = conn.execute("""
                INSERT INTO ovitrampas_calendario_eventos (data,movimento,id_grupo,ciclo,criado_em)
                VALUES (?,'troca',980,?,?)
            """, (dia, ciclo, agora)).lastrowid
            lote = conn.execute("""
                INSERT INTO ovitrampas_laboratorio_lotes
                    (id_evento,id_diario,diario_nome,data_movimento,movimento,ciclo,status,
                     concluido_em,criado_em,atualizado_em)
                VALUES (?,1,'Sede',?,'troca',?,?,?,?,?)
            """, (evento, dia, ciclo, status, agora if status != "pendente" else None, agora, agora)).lastrowid
            return conn.execute("""
                INSERT INTO ovitrampas_laboratorio_itens (id_lote,ovitrampa_id,localidade,ovos,ocorrencia,atualizado_em)
                VALUES (?,'A-01','Sede',?,?,?)
            """, (lote, ovos or 0, ocorrencia, agora if ovos is not None else None)).lastrowid

    def fila(self):
        return ovitrampas_risco.listar(self.banco)[0]

    def registrar(self, situacao):
        ovitrampas_risco.atualizar(self.banco, "A-01", situacao, self.fila()["versao"], {"id_usuario": 1})

    def test_limites_das_faixas(self):
        valores = [None, 0, 1, 24, 25, 50, 51, 99, 100]
        self.assertEqual([ovitrampas_risco.faixa(n) for n in valores],
                         ["sem_leitura", "verde", "amarelo", "amarelo", "laranja", "laranja", "vermelho", "vermelho", "roxo"])

    def test_escalada_na_mesma_armadilha_e_raio_anterior_apos_queda(self):
        for ovos, raio in ((18, 0), (32, 100), (35, 150), (78, 200), (61, 200)):
            with self.subTest(ovos=ovos):
                self.inserir(ovos)
                self.assertEqual(self.fila()["acao"]["raio"], raio)
        self.assertEqual(self.fila()["acao"]["codigo"], "vermelho_recorrente")
        self.registrar("em_andamento")
        self.inserir(20)
        self.assertEqual(self.fila()["faixa"], "amarelo")
        self.assertEqual(self.fila()["acao"]["raio"], 200)
        self.assertEqual(self.fila()["acao"]["situacao"], "em_andamento")
        self.registrar("concluida")
        self.assertIsNone(self.fila()["acao"])
        self.assertEqual(self.fila()["historico"][0]["responsavel"], "Gestora")
        self.inserir(105)
        self.assertEqual(self.fila()["acao"]["raio"], 300)

    def test_reincidencia_entre_ciclos_e_contagem_ausente(self):
        self.inserir(15)
        self.inserir(18, "Ciclo 2")
        self.assertEqual(self.fila()["acao"]["raio"], 0)
        self.inserir(32, "Ciclo 2")
        self.inserir(35, "Ciclo 3")
        self.assertEqual(self.fila()["acao"]["raio"], 150)
        self.inserir(78, "Ciclo 3")
        self.inserir(61, "Ciclo 4")
        self.assertEqual(self.fila()["acao"]["codigo"], "vermelho")
        self.registrar("concluida")
        self.inserir(None, "Ciclo 4", ocorrencia=2)
        self.assertEqual(self.fila()["faixa"], "sem_leitura")
        self.inserir(75, "Ciclo 4")
        self.assertEqual(self.fila()["acao"]["codigo"], "vermelho")
        self.inserir(0, "Ciclo 4", status="pendente")
        self.assertEqual(self.fila()["faixa"], "sem_leitura")
        self.inserir(0, "Ciclo 4")
        self.assertEqual(self.fila()["faixa"], "verde")
        self.assertEqual(self.fila()["acao"]["raio"], 200)

    def test_amarelo_apos_qualquer_faixa_positiva_no_mesmo_ciclo(self):
        leitura = {"ovos": 2, "ciclo": "14", "id_grupo": 980, "instalacao": "2026-12-03", "data": "2026-12-14"}
        anterior = leitura | {"data": "2026-12-09"}
        for ovos in (4, 40, 60, 120):
            with self.subTest(ovos=ovos):
                self.assertEqual(ovitrampas_risco.acao_para(leitura, anterior | {"ovos": ovos}), "amarelo")
        for mudanca in ({"ovos": 0}, {"ovos": None}, {"ciclo": "13"}, {"id_grupo": 981},
                        {"instalacao": "2026-12-01"}, {"ciclo": None}):
            with self.subTest(mudanca=mudanca):
                self.assertEqual(ovitrampas_risco.acao_para(leitura, anterior | mudanca), "quarteirao")

    def test_mapa_de_reforco_amarelo_e_mapa_do_quarteirao_pendentes(self):
        self.dia = date(2026, 12, 8)
        laranja = self.inserir(40, "14")
        self.dia = date(2026, 12, 13)
        amarelo = self.inserir(2, "14")
        app = Flask(__name__)
        app.secret_key = "somente-teste"
        app.config.update(TESTING=True, DB_PATH=str(self.banco), BASE_DIR=self.banco.parent)
        app.register_blueprint(ovitrampas.bp)
        client = app.test_client()
        malha = {"type": "FeatureCollection", "features": [{
            "type": "Feature", "properties": {"Localidade_nome": "Sede", "id_quart": "0100"},
            "geometry": mapping(box(-49.301, -25.311, -49.299, -25.309)),
        }]}
        for uid in (1, 3):
            with self.subTest(uid=uid), client.session_transaction() as sess:
                sess["uid"] = uid
            dados = client.get("/api/ovitrampas/risco").json
            self.assertEqual(dados["pendentes"], 1)
            linha = dados["armadilhas"][0]
            self.assertEqual(linha["faixa"], "amarelo")
            for acao, id_item, raio in ((linha["acao"], laranja, 0), (linha["reforco"], amarelo, 100)):
                self.assertEqual((acao["id_item"], acao["raio"], acao["situacao"]), (id_item, raio, "pendente"))
                with (patch.object(ovitrampas.geo, "malha_bloqueios", return_value=malha),
                      patch.object(ovitrampas, "render_template", return_value="Mapa") as renderizar):
                    self.assertEqual(client.get(acao["mapa"]).status_code, 200)
                    mapa = renderizar.call_args.kwargs["mapa"]
                    self.assertTrue(mapa["priorizar_quarteiroes"])
                    self.assertEqual(mapa.get("somente_quarteirao", False), raio == 0)
                    self.assertEqual(mapa["raio_metros"], raio)
                    for feature in mapa["quarteiroes"]["features"]:
                        if feature["properties"]["atingido"]:
                            lat, lon = feature["properties"]["ponto_rotulo"]
                            ponto = Point(lon, lat)
                            self.assertTrue(shape(mapa["circulo"]).covers(ponto))
                            self.assertTrue(shape(feature["geometry"]).covers(ponto))

    def test_corte_historico_e_correcao_de_acao_executada(self):
        self.dia = date(2026, 12, 1)
        primeira = self.inserir(16)
        self.assertEqual(ovitrampas_risco.listar(self.banco), [])
        segunda = self.inserir(18)
        self.assertEqual(self.fila()["acao"]["raio"], 0)
        versao_anterior = self.fila()["versao"]
        self.registrar("concluida")
        with closing(db.connect(self.banco)) as conn, conn:
            conn.execute("UPDATE ovitrampas_laboratorio_itens SET ovos = 0 WHERE id_item IN (?,?)", (primeira, segunda))
        with self.assertRaisesRegex(ValueError, "A fila mudou"):
            ovitrampas_risco.atualizar(self.banco, "A-01", "concluida", versao_anterior, {"id_usuario": 1})
        self.assertTrue(self.fila()["revisar"])
        self.registrar("revisada")
        self.assertFalse(self.fila()["revisar"])
        self.assertEqual(len(self.fila()["historico"]), 1)
        self.assertIsNone(self.fila()["acao"])

    def test_virada_arquiva_pendencias_e_mantem_nova_coleta_ativa(self):
        self.dia = date(2026, 12, 28)
        concluida = self.inserir(18, "14")
        self.registrar("concluida")
        andamento = self.inserir(60, "14")
        self.registrar("em_andamento")
        pendente = self.inserir(30, "14", status="pendente")
        self.assertEqual(self.fila()["acao"]["id_item"], andamento)
        self.relogio.today.return_value = date(2027, 1, 1)
        with closing(db.connect(self.banco)) as conn, conn:
            conn.execute("""
                UPDATE ovitrampas_laboratorio_lotes SET status='concluido', concluido_em='2027-01-01T09:00:00'
                 WHERE id_lote=(SELECT id_lote FROM ovitrampas_laboratorio_itens WHERE id_item=?)
            """, (pendente,))
        fila = self.fila()
        self.assertIsNone(fila["acao"])
        self.assertFalse(fila["revisar"])
        historico = {acao["id_item"]: acao["situacao"] for acao in fila["historico"]}
        self.assertEqual(historico, {concluida: "concluida", andamento: "arquivada", pendente: "arquivada"})
        self.assertIsNone(ovitrampas_risco.consultar_acao(self.banco, "A-01", andamento))
        self.assertEqual(ovitrampas_risco.consultar_acao(self.banco, "A-01", andamento, historico="arquivada")["raio"], 200)
        nova = self.inserir(34, "1")
        self.assertEqual(self.fila()["acao"]["id_item"], nova)
        self.assertEqual(self.fila()["acao"]["raio"], 150)
        self.registrar("concluida")
        self.assertEqual(
            next(a for a in self.fila()["historico"] if a["id_item"] == andamento)["situacao"], "arquivada",
        )

    def test_arquivo_preserva_acao_concluida_e_nova_acao_de_leitura_corrigida(self):
        item = self.inserir(18, "14")
        self.registrar("concluida")
        with closing(db.connect(self.banco)) as conn, conn:
            conn.execute("UPDATE ovitrampas_laboratorio_itens SET ovos = 78 WHERE id_item = ?", (item,))
        self.assertEqual(self.fila()["acao"]["raio"], 200)
        self.relogio.today.return_value = date(2027, 1, 1)
        self.assertIsNone(self.fila()["acao"])
        for historico, raio in (("1", 0), ("arquivada", 200)):
            mapa = ovitrampas_risco.consultar_acao(self.banco, "A-01", item, historico=historico)
            self.assertEqual(mapa["raio"], raio)

    def test_mapa_primeiro_amarelo_exige_quarteirao_da_localidade(self):
        self.inserir(18)
        acao = self.fila()["acao"]
        features = [{
            "type": "Feature", "properties": {"Localidade_nome": nome, "id_quart": "0100"},
            "geometry": mapping(box(-49.301, -25.311, -49.299, -25.309)),
        } for nome in ("Sede", "Outra")]
        malha = {"type": "FeatureCollection", "features": features}
        mapa = geovsatt_bloqueios.folha_risco_ovitrampa(self.banco, self.banco.parent, acao, malha)
        self.assertTrue(mapa["somente_quarteirao"])
        self.assertEqual(mapa["atingidos"], [{"codigo": "0100", "localidade": "Sede", "parcial": False}])
        self.assertIsNone(geovsatt_bloqueios.folha_risco_ovitrampa(
            self.banco, self.banco.parent, acao | {"localidade": "Inválida"}, malha,
        ))

    def test_primeiro_laranja_abre_mapa_do_quarteirao_inclusive_em_acompanhamento_antigo(self):
        item = self.inserir(32)
        acao = ovitrampas_risco.consultar_acao(self.banco, "A-01", item)
        self.assertEqual(acao["raio"], 0)
        self.registrar("em_andamento")
        with closing(db.connect(self.banco)) as conn, conn:
            salva = conn.execute("SELECT acao FROM ovitrampas_risco_acompanhamento WHERE id_item=?", (item,)).fetchone()
            antiga = json.loads(salva["acao"]) | {"raio": None, "descricao": "Alerta laranja"}
            conn.execute("UPDATE ovitrampas_risco_acompanhamento SET acao=? WHERE id_item=?",
                         (json.dumps(antiga), item))
        fila = self.fila()
        self.assertEqual(fila["acao"]["situacao"], "em_andamento")
        self.assertEqual(fila["acao"]["raio"], 0)
        self.assertFalse(fila["revisar"])
        self.inserir(35)
        self.assertEqual(self.fila()["acao"]["raio"], 150)

    def test_rotas_e_contador_restritos_a_gestao(self):
        self.inserir(105)
        app = Flask(__name__)
        app.secret_key = "somente-teste"
        app.config.update(TESTING=True, DB_PATH=str(self.banco))
        app.register_blueprint(ovitrampas.bp)
        app.add_url_rule("/login", endpoint="auth.login", view_func=lambda: "Login")
        client = app.test_client()
        self.assertEqual(client.get("/api/ovitrampas/risco").status_code, 302)
        for uid in (2, 4):
            with client.session_transaction() as sess:
                sess["uid"] = uid
            for url in ("/ovitrampas", "/api/ovitrampas/armadilhas", "/api/ovitrampas/risco",
                        "/ovitrampas/risco/mapa/1?armadilha=A-01"):
                with self.subTest(uid=uid, url=url), patch.object(ovitrampas, "render_template"):
                    self.assertEqual(client.get(url).status_code, 403)
        for uid in (1, 3):
            with client.session_transaction() as sess:
                sess["uid"] = uid
            self.assertEqual(client.get("/api/ovitrampas/risco?contador=1").json, {"pendentes": 1})
            linha = client.get("/api/ovitrampas/risco").json["armadilhas"][0]
            self.assertEqual(linha["acao"]["raio"], 300)
        with patch.object(ovitrampas.audit, "registrar_evento") as audit:
            resposta = client.put("/api/ovitrampas/risco/A-01", json={
                "situacao": "concluida", "versao": linha["versao"],
            })
            self.assertEqual(resposta.status_code, 200)
            audit.assert_called_once()
        self.assertEqual(client.get("/api/ovitrampas/risco?contador=1").json, {"pendentes": 0})

    def test_cruzamento_respeita_acesso_periodo_e_limite_do_bloqueio(self):
        app = Flask(__name__)
        app.config.update(SETORES_ENABLED=True, GEOVSATT_CNEFE_CSV="")
        centro = (-25.31, -49.3)
        comeco, fim = "2026-08-01", "2026-08-31"
        mapa = {"circulo": mapping(box(-49.303, -25.313, -49.297, -25.307))}
        linha = {"centro": centro, "situacao": "Suspeito ou em investigação", "data_notificacao": fim}
        casos = [linha, linha | {"centro": (-25.5, -49.4)}, linha | {"data_notificacao": "2026-07-31"},
                 linha | {"situacao": "Positivo ou confirmado"}, linha | {"centro": None}]
        with (
            app.test_request_context(f"/?inicio={comeco}&fim={fim}"),
            patch.object(ovitrampas.geovsatt_catalogo, "obter", return_value={"disponivel": True}),
            patch.object(ovitrampas.geo, "pode_ver_camada", side_effect=[False, True]),
            patch.object(ovitrampas.geovsatt_enderecos, "Localizador"),
            patch.object(ovitrampas.geovsatt_vigilancia, "preparar_dengue", return_value=casos) as carregar,
        ):
            self.assertIsNone(ovitrampas._suspeitas_no_bloqueio(self.banco, self.banco.parent, {}, mapa, {}))
            carregar.assert_not_called()
            self.assertEqual(ovitrampas._suspeitas_no_bloqueio(self.banco, self.banco.parent, {}, mapa, {}),
                             {"inicio": comeco, "fim": fim, "total": 1})
        self.assertEqual(mapa["suspeitos"], [centro])
