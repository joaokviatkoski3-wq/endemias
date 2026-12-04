import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from unittest.mock import patch

from app_core import contaovos_tbo, contaovos_tbo_territorio


class GruposTboTest(unittest.TestCase):
    def test_recorte_agrupamento_e_status_sem_alterar_visitas(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "teste.db")
            conn = sqlite3.connect(path)
            conn.execute("""CREATE TABLE visitas (
                id_visita TEXT PRIMARY KEY, data TEXT, id_localidade INTEGER,
                localidade TEXT, quarteirao INTEGER, tipo TEXT, CONTAOVOS_STATUS INTEGER
            )""")
            rows = [
                ('anterior', '2026-11-30', 1, 'A', 10, 'TBO', 0),
                ('a', '2026-12-01', 1, 'A', 10, 'TBO', 0),
                ('b', '2026-12-01', 1, 'A antiga', 10, 'TBO', 1),
                ('c', '2026-12-01', 2, 'B', 10, 'TBO', None),
                ('d', '2026-12-02', 1, 'A', 10, 'TBO', 0),
                ('outro', '2026-12-01', 1, 'A', 10, 'TB', 0),
            ]
            conn.executemany('INSERT INTO visitas VALUES (?,?,?,?,?,?,?)', rows)
            conn.commit()
            conn.close()

            result = contaovos_tbo.grupos(path)
            self.assertEqual(len(result), 3)
            self.assertEqual((result[0]['visitas'], result[0]['pendentes'], result[0]['sem_status']), (2, 1, 0))
            self.assertEqual((result[1]['id_localidade'], result[1]['sem_status']), (2, 1))
            conn = sqlite3.connect(path)
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM visitas').fetchone()[0], len(rows))
            self.assertEqual(conn.execute("SELECT CONTAOVOS_STATUS FROM visitas WHERE id_visita='a'").fetchone()[0], 0)
            conn.close()


class EnvioTboTest(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.path = os.path.join(pasta.name, "teste.db")
        self.chave = ("2026-12-01", 1, 10)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.executescript("""
                CREATE TABLE visitas (id_visita TEXT PRIMARY KEY, data TEXT, id_localidade INTEGER,
                    localidade TEXT, quarteirao INTEGER, tipo TEXT, CONTAOVOS_STATUS INTEGER,
                    logradouro TEXT, numero TEXT, visita TEXT, tipo_imovel TEXT, SISPNCD TEXT);
                CREATE TABLE coletas (id_visita TEXT);
                CREATE TABLE depositos_inspecionados (id_visita TEXT, tipo_deposito TEXT,
                    inspecionado INTEGER, eliminado INTEGER, tratado INTEGER, qtd_carga REAL);
                INSERT INTO visitas VALUES
                    ('a','2026-12-01',1,'A',10,'TBO',0,'Rua A','1','Normal','residencia',NULL),
                    ('b','2026-12-01',1,'A',10,'TBO',0,'Rua A','2','Fechado','terreno_baldio',NULL),
                    ('c','2026-12-01',2,'B',10,'TBO',0,'Rua B','3','Normal','comercio','0000/0000'),
                    ('d','2026-12-02',1,'A',10,'TBO',0,'Rua A','4','Normal','residencia',NULL);
                INSERT INTO coletas VALUES ('a');
                INSERT INTO depositos_inspecionados VALUES ('a','A1',2,1,1,1.5);
            """)
        bloco = patch.object(contaovos_tbo.contaovos_client, "private_blocks_page", return_value=[
            {"block_id": 42, "municipality_code": "4100400", "state_code": "PR"},
        ])
        bloco.start()
        self.addCleanup(bloco.stop)

    def enviar(self, chave, hash_previa):
        return contaovos_tbo.enviar(self.path, *chave, 42, hash_previa, "gestor", "teste")

    def test_corte_confirmacao_conflito_e_conciliacao(self):
        previa = contaovos_tbo.previa(self.path, *self.chave)
        self.assertEqual(previa["payload"]["action_deposit_a1_larvicid"], "1.5")
        self.assertEqual(previa["payload"]["action_land_empty_out"], 1)
        self.assertEqual(previa["payload"]["action_land_residence_breedings"], 1)
        with patch.object(contaovos_tbo.contaovos_client, "send_action", return_value={
            "ok": False, "status_code": 409,
        }) as post:
            with self.assertRaisesRegex(ValueError, "primeiro grupo"):
                self.enviar(self.chave, previa["hash"])
            contaovos_tbo.iniciar(self.path, 1, 10, "gestor")
            self.assertEqual(self.enviar(self.chave, previa["hash"])["status"], "conflito")
            with self.assertRaisesRegex(ValueError, "Já existe"):
                self.enviar(self.chave, previa["hash"])
            post.assert_called_once()
        contaovos_tbo.conciliar(self.path, *self.chave, "ação 123", "gestor")
        self.assertEqual(contaovos_tbo.grupos(self.path)[0]["status"], "confirmado")
        with closing(sqlite3.connect(self.path)) as conn, conn:
            estados = conn.execute("SELECT SISPNCD, CONTAOVOS_STATUS FROM visitas ORDER BY id_visita").fetchall()
        self.assertEqual(estados, [(None, 0), (None, 0), ("0000/0000", 0), (None, 0)])

    def test_libera_outro_grupo_do_mesmo_dia_e_preserva_envio_manual(self):
        segundo = ("2026-12-01", 2, 10)
        manual = ("2026-12-02", 1, 10)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("UPDATE visitas SET CONTAOVOS_STATUS=1 WHERE id_visita='d'")

        contaovos_tbo.iniciar(self.path, 1, 10, "gestor")
        previa_primeira = contaovos_tbo.previa(self.path, *self.chave)
        previa_segunda = contaovos_tbo.previa(self.path, *segundo)
        previa_manual = contaovos_tbo.previa(self.path, *manual)
        with patch.object(contaovos_tbo.contaovos_client, "send_action", return_value={
            "ok": True, "status_code": 200,
        }) as post:
            self.assertEqual(self.enviar(self.chave, previa_primeira["hash"])["status"], "aceito")
            contaovos_tbo.conciliar(self.path, *self.chave, "447728", "gestor")
            estados = [grupo["status"] for grupo in contaovos_tbo.grupos(self.path)]
            self.assertEqual(estados, ["confirmado", "pendente", "historico"])
            with patch.object(contaovos_tbo, "consultar_bloco", return_value={"block_id": 43}):
                with self.assertRaisesRegex(ValueError, "lançadas manualmente"):
                    self.enviar(manual, previa_manual["hash"])
                resposta = contaovos_tbo.enviar(
                    self.path, *segundo, 43, previa_segunda["hash"], "gestor", "teste",
                )
            self.assertEqual(resposta["status"], "aceito")
            self.assertEqual(post.call_count, 2)
        estados = [grupo["status"] for grupo in contaovos_tbo.grupos(self.path)]
        self.assertEqual(estados, ["confirmado", "aceito", "historico"])

    def test_previa_obsoleta_e_envio_incerto(self):
        contaovos_tbo.iniciar(self.path, 1, 10, "gestor")
        previa = contaovos_tbo.previa(self.path, *self.chave)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("UPDATE depositos_inspecionados SET qtd_carga=2 WHERE id_visita='a'")
        with patch.object(contaovos_tbo.contaovos_client, "send_action", return_value={
            "ok": False, "status_code": -1,
        }) as post:
            with self.assertRaisesRegex(ValueError, "mudaram"):
                self.enviar(self.chave, previa["hash"])
            atual = contaovos_tbo.previa(self.path, *self.chave)
            self.assertEqual(self.enviar(self.chave, atual["hash"])["status"], "incerto")
            with self.assertRaisesRegex(ValueError, "Já existe"):
                self.enviar(self.chave, atual["hash"])
            post.assert_called_once()
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("UPDATE depositos_inspecionados SET qtd_carga=3 WHERE id_visita='a'")
        self.assertTrue(contaovos_tbo.grupos(self.path)[0]["alterado"])
        with self.assertRaisesRegex(ValueError, "mudaram"):
            contaovos_tbo.conciliar(self.path, *self.chave, "ação 123", "gestor")


    def test_recusa_explicita_permite_nova_confirmacao_com_auditoria(self):
        contaovos_tbo.iniciar(self.path, 1, 10, "gestor")
        previa = contaovos_tbo.previa(self.path, *self.chave)
        with patch.object(contaovos_tbo.contaovos_client, "send_action", side_effect=[
            {"ok": False, "status_code": 400}, {"ok": True, "status_code": 200},
        ]) as post:
            self.assertEqual(self.enviar(self.chave, previa["hash"])["status"], "recusado")
            self.assertEqual(self.enviar(self.chave, previa["hash"])["status"], "aceito")
            self.assertEqual(post.call_count, 2)
        resultado = contaovos_tbo.previa(self.path, *self.chave)
        self.assertEqual(resultado["recusas_anteriores"][0]["http"], 400)


    def test_envia_por_codigo_com_contorno_e_reserva_unica(self):
        contaovos_tbo.iniciar(self.path, 1, 10, "gestor")
        previa = contaovos_tbo.previa(self.path, *self.chave)
        geometria = {
            "type": "MultiPolygon",
            "coordinates": [[[[-49.30, -25.30], [-49.30, -25.301], [-49.299, -25.301],
                              [-49.299, -25.30], [-49.30, -25.30]]]],
        }
        camada = {"features": [{"properties": {"Localidade": 1, "id_quart": "0010"},
                                "geometry": geometria}]}
        with patch.object(contaovos_tbo_territorio.geovsatt, "quarteiroes", return_value=camada), \
             patch.object(contaovos_tbo_territorio.db, "query_one", return_value={"nome": "Tamboara"}):
            destino = contaovos_tbo_territorio.preparar(self.path, ".", {}, 1, 10)["dados"]
            outra = {"properties": {"Localidade": 2, "id_quart": 10}, "geometry": geometria}
            camada["features"].append(outra)
            with self.assertRaisesRegex(ValueError, "outro território"):
                contaovos_tbo_territorio.preparar(self.path, ".", {}, 1, 10)

        with patch.object(contaovos_tbo.contaovos_client, "validate_private_access") as validar, \
             patch.object(contaovos_tbo.contaovos_client, "send_action",
                          return_value={"ok": True, "status_code": 200}) as post:
            def enviar():
                return contaovos_tbo.enviar(self.path, *self.chave, None, previa["hash"],
                                          "gestor", "teste", cadastro=destino)
            self.assertEqual(enviar()["status"], "aceito")
            with self.assertRaisesRegex(ValueError, "Já existe"):
                enviar()
        post.assert_called_once()
        validar.assert_called_with("teste")
        payload = post.call_args.args[1]
        self.assertEqual(payload["block_group_id"], "10")
        self.assertEqual(payload["block_address_district"], "Tamboara")
        self.assertEqual(json.loads(payload["block_coordinates"])[0], [-25.30, -49.30])
        self.assertNotIn("block_id", payload)
        self.assertEqual(contaovos_tbo.grupos(self.path)[0]["codigo_remoto"], "10")


if __name__ == '__main__':
    unittest.main()
