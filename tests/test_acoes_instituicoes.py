from contextlib import closing
from pathlib import Path
import tempfile
import unittest

from app_core import acoes_instituicoes as core
from app_core import db


class InstituicoesTest(unittest.TestCase):
    def test_cobertura_e_vinculos_historicos(self):
        with tempfile.TemporaryDirectory() as tmp:
            alvo = str(Path(tmp) / "instituicoes.db")
            with closing(db.connect(alvo)) as conn, conn:
                conn.executescript("""
                    CREATE TABLE equipamentos_publicos (uid TEXT PRIMARY KEY,categoria TEXT,nome TEXT,logradouro TEXT,
                        numero TEXT,bairro TEXT,latitude REAL,longitude REAL,fonte_json TEXT);
                    CREATE TABLE acoes_setor (id_acao INTEGER PRIMARY KEY,data TEXT,local TEXT,
                        localidade TEXT,endereco TEXT,coordenadas TEXT,equipamento_uid TEXT,tipo TEXT,situacao TEXT);
                    CREATE TABLE bri_registros (id_bri TEXT PRIMARY KEY,data TEXT,local_tratamento TEXT,
                        localidade TEXT,logradouro TEXT,numero TEXT,quantidade_carga REAL,sispncd TEXT,
                        equipamento_uid TEXT,destino_tratamento TEXT);
                """)
                for uid, nome, categoria, tipo in (
                    ("s1", "Escola Municipal Pinheiro", "escolas_municipais", "EM"),
                    ("s2", "Escola Municipal Ipê", "escolas_municipais", "EM"),
                    ("s3", "CMEI Conveniado", "cmeis", "CONVENIADA"),
                    ("s4", "CMEI Inativo", "cmeis", "CMEI"),
                ):
                    core.registrar_equipamento(conn, {"uid":uid,"nome":nome,"tipo":tipo,"categoria":categoria,
                        "logradouro":"Rua de Teste","numero":"145","bairro":"Bairro","localidade":"Centro",
                        "latitude":-25.31,"longitude":-49.31,"situacao":"Desativado" if uid == "s4" else "Ativo"})
                conn.executescript("""
                    INSERT INTO acoes_setor VALUES(1,'2026-01-15','EM Pinhero','Centro','Rua de Teste, 145',NULL,NULL,'educativa','realizada');
                    INSERT INTO acoes_setor VALUES(2,'2026-01-17','Escola Municipal Ipê','Centro','Rua diferente, 36',NULL,NULL,'educativa','realizada');
                    INSERT INTO acoes_setor VALUES(3,'2026-01-18','EM Pinheiro','Centro',NULL,NULL,'s1','educativa','planejada');
                    INSERT INTO acoes_setor VALUES(4,'2026-01-19','EM Pinheiro','Centro',NULL,NULL,'s1','educativa','cancelada');
                    INSERT INTO bri_registros VALUES('bri1','2026-02-10','EM Pinheiro','Centro',NULL,NULL,0,NULL,'s1','Escolas Municipais');
                    INSERT INTO bri_registros VALUES('bri2','2026-02-11','EM Pinheiro','Centro',NULL,NULL,NULL,NULL,'s1','Escolas Municipais');
                    INSERT INTO bri_registros VALUES('bri3','2026-02-12','EM Pinheiro','Centro',NULL,NULL,3,NULL,'s1','Ovitrampa');
                """)
            filtros = {"inicio":"2026-01-01","fim":"2026-12-31"}
            acoes = core.painel(alvo, tmp, "acoes", filtros)
            bri = core.painel(alvo, tmp, "bri", filtros)
            self.assertEqual({r["uid"] for r in acoes["linhas"]}, {"s1","s2"})
            self.assertEqual({r["uid"] for r in bri["linhas"]}, {"s1","s2"})
            self.assertEqual({r["uid"]:len(r["atividades"]) for r in acoes["linhas"]}, {"s1":1,"s2":0})
            self.assertEqual({r["uid"]:len(r["atividades"]) for r in bri["linhas"]}, {"s1":2,"s2":0})
            self.assertEqual([r["id"] for r in acoes["duvidas"]], [2])
            equipamentos, aliases = core.catalogo(alvo, tmp)
            registros = {"acoes":core.registros(alvo, "acoes", filtros["inicio"], filtros["fim"])}
            with closing(db.connect(alvo)) as conn, conn:
                self.assertEqual(core.vincular_historico(conn, ("acoes",), equipamentos, aliases, registros), {"acoes":1})
                self.assertEqual(core.vincular_historico(conn, ("acoes",), equipamentos, aliases, registros), {"acoes":0})
            row = db.query_one(alvo, "SELECT local,equipamento_uid FROM acoes_setor WHERE id_acao=1")
            self.assertEqual((row["local"],row["equipamento_uid"]), ("EM Pinhero","s1"))
            com_acao = core.painel(alvo,tmp,"acoes",filtros | {"situacao":"com","localidade":"Centro"})
            self.assertEqual([r["uid"] for r in com_acao["linhas"]], ["s1"])
