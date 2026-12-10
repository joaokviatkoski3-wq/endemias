"""Ensaio de condomínios no PostgreSQL de teste, usando apenas tabelas temporárias."""
import json
import io
import os
import sys
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app_core import condominios, db, geovsatt, microareas_partes, registro_geografico
from flask import Flask
from blueprints import condominios as rotas
from tests.test_condominios_importacao import CondominiosImportacaoTests


class ConexaoCompartilhada:
    def __init__(self, conn):
        self._conn = conn
        self.backend = "postgresql"

    def close(self):
        pass

    def __getattr__(self, nome):
        return getattr(self._conn, nome)


def main():
    target = db.DatabaseTarget("postgresql", "endemias_teste")
    conn = db.connect(target)
    original_connect = db.connect
    try:
        nome = conn.execute("SELECT current_database()").fetchone()[0]
        if nome != "endemias_teste":
            raise RuntimeError("O ensaio exige endemias_teste.")
        conn.execute("CREATE TEMP TABLE usuarios(id_usuario BIGINT PRIMARY KEY, nome TEXT) ON COMMIT PRESERVE ROWS")
        conn.execute("""CREATE TEMP TABLE registro_geografico_quarteiroes(
            id_quarteirao BIGINT PRIMARY KEY, id_localidade INTEGER, localidade TEXT, quarteirao TEXT
        ) ON COMMIT PRESERVE ROWS""")
        conn.execute("""CREATE TEMP TABLE registro_geografico_imoveis(
            id_imovel BIGINT PRIMARY KEY, id_quarteirao BIGINT, id_localidade INTEGER,
            localidade TEXT, quarteirao TEXT, logradouro TEXT, numero TEXT, lado TEXT,
            tipo TEXT, condominio INTEGER, data_atualizacao TEXT, busca_normalizada TEXT
        ) ON COMMIT PRESERVE ROWS""")
        conn.execute("SET search_path TO pg_temp")
        migration = (ROOT / "migrations/postgresql/0062_condominios.sql").read_text(encoding="utf-8")
        conn.execute(migration)
        conn.execute("INSERT INTO usuarios VALUES (1, 'Usuário fictício')")
        conn.execute("INSERT INTO registro_geografico_quarteiroes VALUES (1,1,'Localidade fictícia','42')")
        conn.execute("""INSERT INTO registro_geografico_imoveis
            VALUES (1,1,1,'Localidade fictícia','42','Rua fictícia','10','A','R',100,NULL,'rua ficticia')""")
        conn.commit()
        shared = ConexaoCompartilhada(conn)
        with mock.patch.object(db, "connect", lambda _: shared):
            conteudo = CondominiosImportacaoTests().planilha()
            ident_importacao = condominios.preparar_importacao(target, conteudo, "ficticio.xlsx", 1)
            assert len(condominios.obter_importacao(target, ident_importacao, 1)["registros"]) == 1
            assert condominios.confirmar_importacao(target, ident_importacao, 1, ["AT001"])["criados"] == ["AT001"]
            ident = conn.execute("SELECT id_condominio FROM condominios").fetchone()[0]
            item = condominios.obter(target, ident)
            condominios.salvar(target, {"nome": item["nome"], "situacao": "obra",
                "atualizado_em": item["atualizado_em"]}, 1, ident, item["atualizado_em"])
            atualizacao = condominios.preparar_importacao(target, conteudo, "ficticio.xlsx", 1)
            assert condominios.confirmar_importacao(target, atualizacao, 1, ["AT001"])["atualizados"] == ["AT001"]
            assert condominios.obter(target, ident)["situacao"] == "obra"
            condominios.vincular_rg(target, ident, 1, unidades_ocupadas=10, moradores=23)
            totais = registro_geografico.totais(shared)
            assert totais["residencias_reais"] == 100
            assert totais["residencias_estimativa"] == 10
            assert totais["populacao_aproximada"] == 23
            resumo = registro_geografico.resumo_mapa(target)
            bloco = resumo["quarteiroes"]["1:42"]
            assert bloco["populacao_aproximada"] == 23
            trecho = microareas_partes.trechos_rg(shared, 1, "42")[0]
            assert round(trecho["populacao_estimativa_exata"]) == 23
            malha = {"features": [{"type": "Feature", "properties": {"chave": "1:42"},
                "geometry": {"type": "Polygon", "coordinates": [[[0,0],[1,0],[1,1],[0,1],[0,0]]]}}],
                "metadata": {"origem": "ensaio"}}
            with mock.patch.object(geovsatt, "quarteiroes", return_value=malha):
                area = geovsatt.estimar_populacao(target, None, [[0,0],[1,0],[1,1],[0,1]],
                                                  usuario={"nivel": "superadmin"})
            assert area["populacao_estimada"] == 23
            condominios.acompanhar(target, ident, "2026-12-10", "Visita fictícia", None, 1)
            assert len(condominios.obter(target, ident)["acompanhamentos"]) == 1
            assert len(condominios.camada(target)["features"]) == 0
            servidor = Flask(__name__)
            servidor.secret_key = "ensaio-ficticio"
            servidor.testing = True
            servidor.config.update(DB_BACKEND="postgresql", PG_DATABASE="endemias_teste")
            servidor.register_blueprint(rotas.bp)
            usuario = {"id_usuario": 1, "nome": "Usuário fictício", "nivel": "superadmin"}
            cliente = servidor.test_client()
            with cliente.session_transaction() as sessao:
                sessao["uid"] = 1
            with mock.patch.object(rotas.bh, "db_target", return_value=target), \
                 mock.patch.object(rotas.bh, "usuario_atual", return_value=usuario), \
                 mock.patch.object(rotas.auth, "usuario_atual", return_value=usuario), \
                 mock.patch.object(rotas, "render_template", return_value="página de teste"):
                envio = cliente.post("/condominios/importar",
                    data={"arquivo": (io.BytesIO(conteudo), "ficticio.xlsx")})
                assert envio.status_code == 302
                assert cliente.get(envio.location).status_code == 200
                assert cliente.post(envio.location, data={"selecionados": ["AT001"]}).status_code == 302
                assert cliente.get(f"/condominios/{ident}").status_code == 200
                assert cliente.get("/condominios").status_code == 200
        print(json.dumps({"status": "aprovado", "banco": nome,
                          "populacao": totais["populacao_aproximada"]}))
    finally:
        db.connect = original_connect
        conn.rollback()
        conn.close()


if __name__ == "__main__":
    main()
