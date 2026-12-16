import sqlite3
import unittest
from unittest import mock

from flask import Flask

from app_core import db as db_core
from app_core import boletim_mensal as boletim_core
from blueprints import boletim_mensal


def _view_sem_decoradores(view):
    while hasattr(view, "__wrapped__"):
        view = view.__wrapped__
    return view


class BoletimMensalPostgreSQLCompatTests(unittest.TestCase):
    def test_schema_postgresql_fica_sob_responsabilidade_das_migracoes(self):
        target = db_core.DatabaseTarget("postgresql", "endemias_teste")

        with mock.patch.object(boletim_core.db_core, "connect") as connect:
            boletim_core.ensure_schema(target)

        connect.assert_not_called()

    def test_inspecao_de_tabela_usa_helper_dual(self):
        conn = mock.Mock()
        with mock.patch.object(
            boletim_core.db_core,
            "table_exists",
            return_value=True,
        ) as table_exists:
            existe = boletim_core._table_exists(conn, "recolhimentos")

        self.assertTrue(existe)
        table_exists.assert_called_once_with(conn, "recolhimentos")

    def test_substituicao_de_itens_usa_sql_portavel(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        try:
            conn.execute(
                """
                CREATE TABLE boletim_mensal_itens (
                    id_item INTEGER PRIMARY KEY AUTOINCREMENT,
                    ano_mes TEXT NOT NULL,
                    chave TEXT NOT NULL,
                    origem TEXT NOT NULL,
                    ordem INTEGER NOT NULL,
                    indicador TEXT NOT NULL,
                    quantidade INTEGER NOT NULL,
                    unidade TEXT,
                    ativo INTEGER NOT NULL,
                    atualizado_em TEXT NOT NULL,
                    UNIQUE(ano_mes, chave)
                )
                """
            )
            conn.execute(
                """
                INSERT INTO boletim_mensal_itens
                    (ano_mes, chave, origem, ordem, indicador, quantidade,
                     unidade, ativo, atualizado_em)
                VALUES ('2026-07', 'antigo', 'manual', 10, 'Antigo', 1,
                        'registro', 1, '2026-07-01T08:00:00')
                """
            )

            resumo = boletim_core.substituir_itens(
                conn,
                "2026-07",
                [
                    {
                        "chave": "visitas_pve",
                        "origem": "auto",
                        "ordem": 20,
                        "indicador": "Vistorias PVE ajustadas",
                        "quantidade": "7",
                        "unidade": "visitas",
                        "ativo": True,
                    },
                    {
                        "origem": "manual",
                        "indicador": "Linha manual",
                        "quantidade": "invalida",
                        "ativo": False,
                    },
                ],
            )
            rows = conn.execute(
                """SELECT chave, origem, quantidade, ativo
                     FROM boletim_mensal_itens
                    ORDER BY ordem"""
            ).fetchall()
        finally:
            conn.close()

        self.assertEqual(resumo, {"ano_mes": "2026-07", "itens": 2, "ativos": 1})
        self.assertEqual(rows[0]["chave"], "visitas_pve")
        self.assertEqual(rows[0]["quantidade"], 7)
        self.assertTrue(rows[1]["chave"].startswith("manual_"))
        self.assertEqual(rows[1]["quantidade"], 0)
        self.assertEqual(rows[1]["ativo"], 0)

    def test_rota_de_leitura_encaminha_periodo_postgresql(self):
        app = Flask(__name__)
        target = db_core.DatabaseTarget("postgresql", "endemias_teste")
        app.config["DB_TARGET"] = target
        with app.test_request_context("/api/boletim-mensal?inicio=2024-02-01&fim=2024-04-30"), mock.patch.object(
            boletim_core, "linhas_automaticas", return_value=[]
        ) as gerar:
            response = _view_sem_decoradores(boletim_mensal.api_boletim)()
        dados = response.get_json()
        self.assertEqual(dados["periodo"]["d_ini"], "2024-02-01")
        self.assertEqual(dados["periodo"]["d_fim"], "2024-04-30")
        self.assertEqual(gerar.call_args.args[0], target)
        self.assertEqual(gerar.call_args.args[1], dados["periodo"])

    def test_intervalo_consulta_inclui_ambas_as_extremidades(self):
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as diretorio:
            banco = os.path.join(diretorio, "boletim.db")
            conn = sqlite3.connect(banco)
            conn.execute("CREATE TABLE visitas (id_visita TEXT, tipo TEXT, data TEXT)")
            conn.executemany("INSERT INTO visitas VALUES (?, 'PVE', ?)", [
                ("antes", "2024-01-31"), ("inicio", "2024-02-01"),
                ("bissexto", "2024-02-29"), ("fim", "2024-04-30"),
                ("depois", "2024-05-01"),
            ])
            conn.commit()
            conn.close()
            periodo = {"d_ini": "2024-02-01", "d_fim": "2024-04-30"}
            linhas = boletim_core.linhas_automaticas(banco, periodo)
            pve = next(linha for linha in linhas if linha["chave"] == "visitas_pve")
            self.assertEqual(pve["quantidade"], 3)

    def test_periodo_invalido_e_rejeitado(self):
        app = Flask(__name__)
        for query in ("inicio=2024-02-30&fim=2024-03-01", "inicio=2024-04-01&fim=2024-03-01", "inicio=2024-01-01"):
            with self.subTest(query=query), app.test_request_context("/?" + query):
                with self.assertRaises(ValueError):
                    boletim_mensal._dados()


if __name__ == "__main__":
    unittest.main()
