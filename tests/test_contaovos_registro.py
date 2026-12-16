import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app_core import contaovos_client
from app_core import contaovos_registro
from app_core import db as db_core
from app_core import ovitrampas, geovsatt, mapa_ovitrampas_campo
from scripts import sincronizar_registro_ovitrampas_contaovos as cli_registro
from scripts import testar_registro_ovitrampas_postgresql


def _remote_row(group_id="97", **overrides):
    row = {
        "ovitrap_id": 4471,
        "ovitrap_group_id": group_id,
        "ovitrap_datetime": "2026-08-02 14:32:10",
        "ovitrap_lat": -25.31,
        "ovitrap_lng": -49.29,
        "ovitrap_lat_lng_error": 0,
        "group_id": 12,
        "user_id": 348,
        "ovitrap_eggs_mean": 7.5,
        "ovitrap_block_id": 4521,
        "municipality": "Almirante Tamandaré",
        "municipality_code": "4100400",
        "state_code": "PR",
    }
    row.update(overrides)
    return row


class ContaOvosRegistroTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp.name) / "registro.db"

    def tearDown(self):
        self.temp.cleanup()

    def _fetcher(self, rows):
        def fetcher(**params):
            return rows if params["page"] == 1 else []
        return fetcher

    def test_sincroniza_coordenadas_com_historico_e_preserva_pendencias(self):
        conn = db_core.connect(self.db_path)
        ovitrampas.ensure_schema(conn)
        for ident in ("97", "98", "99", "099"):
            conn.execute("INSERT INTO ovitrampas_armadilhas (ovitrampa_id, latitude, longitude, responsavel, atualizado_em) VALUES (?, ?, ?, ?, ?)",
                         (ident, -25.1, -49.1, "Pessoa", "2026-01-01"))
        conn.commit()
        conn.close()
        rows = [_remote_row("097"), _remote_row("98", ovitrap_lat=None), _remote_row("99")]
        resultado = contaovos_registro.synchronize(self.db_path, page_fetcher=self._fetcher(rows),
                                                   atualizar_coordenadas=True, usuario="teste")
        self.assertEqual(1, resultado["coordenadas"]["atualizadas"])
        self.assertEqual(["98"], resultado["coordenadas"]["invalidas"])
        self.assertEqual(["99"], resultado["coordenadas"]["ambiguas"])
        conn = db_core.connect(self.db_path)
        try:
            row = conn.execute("SELECT latitude, longitude, responsavel FROM ovitrampas_armadilhas WHERE ovitrampa_id='97'").fetchone()
            self.assertEqual((-25.31, -49.29, "Pessoa"), tuple(row))
            self.assertEqual(2, conn.execute("SELECT COUNT(*) FROM ovitrampas_armadilhas_historico").fetchone()[0])
        finally:
            conn.close()
        vazia = {"type": "FeatureCollection", "features": []}
        with mock.patch.object(mapa_ovitrampas_campo, "_ruas", return_value=vazia), \
             mock.patch.object(geovsatt, "quarteiroes", return_value=vazia):
            mapa_geo = geovsatt.ovitrampas(self.db_path)
            pacote_campo = mapa_ovitrampas_campo.pacote(self.db_path, self.temp.name, {"id_usuario": 5})
        for mapa in (mapa_geo, pacote_campo["ovitrampas"]):
            ponto = next(f for f in mapa["features"] if f["properties"]["ovitrampa_id"] == "97")
            self.assertEqual([-49.29, -25.31], ponto["geometry"]["coordinates"])
        repeticao = contaovos_registro.synchronize(self.db_path, page_fetcher=self._fetcher(rows), atualizar_coordenadas=True)
        self.assertEqual(0, repeticao["coordenadas"]["atualizadas"])

    def test_fetch_registro_pagina_e_deduplica_ate_lista_vazia(self):
        calls = []

        def fetcher(**params):
            calls.append(params["page"])
            if params["page"] in (1, 2):
                return [_remote_row()]
            return []

        result = contaovos_registro.fetch_registro(page_fetcher=fetcher)
        self.assertEqual([1, 2, 3], calls)
        self.assertEqual(3, result["pages"])
        self.assertEqual(1, len(result["records"]))

    def test_fetch_registro_recusa_paginacao_sem_limite(self):
        with self.assertRaises(contaovos_registro.ContaOvosRegistroError) as ctx:
            contaovos_registro.fetch_registro(
                max_pages=1, page_fetcher=lambda **params: [_remote_row()]
            )
        self.assertEqual("pagination_limit", ctx.exception.kind)

    def test_fetch_registro_recusa_municipio_divergente(self):
        with self.assertRaises(contaovos_registro.ContaOvosRegistroError) as ctx:
            contaovos_registro.fetch_registro(
                page_fetcher=self._fetcher([_remote_row(municipality_code="9999999")])
            )
        self.assertEqual("scope_mismatch", ctx.exception.kind)

    def test_fetch_registro_recusa_sem_group_id(self):
        with self.assertRaises(contaovos_registro.ContaOvosRegistroError) as ctx:
            contaovos_registro.fetch_registro(
                page_fetcher=self._fetcher([_remote_row(ovitrap_group_id=None)])
            )
        self.assertEqual("invalid_payload", ctx.exception.kind)

    def test_synchronize_e_idempotente_insere_atualiza_e_nao_altera(self):
        first = contaovos_registro.synchronize(
            self.db_path, page_fetcher=self._fetcher([_remote_row()])
        )
        self.assertEqual(1, first["inseridos"])
        self.assertTrue(first["ok"])

        second = contaovos_registro.synchronize(
            self.db_path, page_fetcher=self._fetcher([_remote_row()])
        )
        self.assertEqual(1, second["sem_alteracao"])

        third = contaovos_registro.synchronize(
            self.db_path,
            page_fetcher=self._fetcher([_remote_row(ovitrap_eggs_mean=99.0)]),
        )
        self.assertEqual(1, third["atualizados"])

        conn = db_core.connect(self.db_path)
        try:
            row = conn.execute(
                "SELECT * FROM contaovos_registro_ovitrampas WHERE ovitrampa_id_remoto='97'"
            ).fetchone()
            execucoes = conn.execute(
                "SELECT tipo, status FROM contaovos_execucoes"
            ).fetchall()
        finally:
            conn.close()
        self.assertEqual(99.0, row["ovos_media"])
        self.assertEqual(3, len(execucoes))
        self.assertTrue(all(e["tipo"] == "sincronizacao_registro_ovitrampas" for e in execucoes))
        self.assertTrue(all(e["status"] == "concluido" for e in execucoes))

    def test_synchronize_nao_grava_nada_quando_paginacao_falha(self):
        with self.assertRaises(contaovos_registro.ContaOvosRegistroError):
            contaovos_registro.synchronize(
                self.db_path,
                max_pages=1,
                page_fetcher=lambda **params: [_remote_row()],
            )
        conn = db_core.connect(self.db_path)
        try:
            count = conn.execute(
                "SELECT COUNT(*) FROM contaovos_registro_ovitrampas"
            ).fetchone()[0]
            execucao = conn.execute(
                "SELECT status FROM contaovos_execucoes"
            ).fetchone()
        finally:
            conn.close()
        self.assertEqual(0, count)
        self.assertEqual("erro", execucao["status"])

    def test_public_ovitraps_page_usa_get_sem_chave(self):
        seen = {}

        def opener(req, timeout):
            seen["method"] = req.get_method()
            seen["url"] = req.full_url
            from tests.test_contaovos_api import _Response
            return _Response([_remote_row()])

        rows = contaovos_client.public_ovitraps_page(page=1, opener=opener)
        self.assertEqual([_remote_row()], rows)
        self.assertEqual("GET", seen["method"])
        self.assertNotIn("key=", seen["url"])
        self.assertIn("municipality=", seen["url"])

    def test_public_ovitraps_page_bloqueia_rede_real_na_suite(self):
        with self.assertRaises(contaovos_client.ContaOvosError) as ctx:
            contaovos_client.public_ovitraps_page(page=1)
        self.assertEqual("test_network_blocked", ctx.exception.kind)


class ContaOvosRegistroScriptTests(unittest.TestCase):
    def test_cli_exige_confirmacao_de_leitura_antes_de_qualquer_consulta(self):
        with mock.patch.object(
            cli_registro.contaovos_registro, "fetch_registro"
        ) as fetch:
            result = cli_registro.main([])
        self.assertEqual(2, result)
        fetch.assert_not_called()

    def test_cli_aplicar_exige_autorizacao_explicita(self):
        with mock.patch.object(cli_registro.contaovos_registro, "synchronize") as sync:
            result = cli_registro.main([
                "--confirmar-leitura", cli_registro.READ_CONFIRMATION,
                "--aplicar",
            ])
        self.assertEqual(2, result)
        sync.assert_not_called()

    def test_cli_fora_de_endemias_teste_exige_confirmar_banco(self):
        with mock.patch.object(cli_registro.contaovos_registro, "synchronize") as sync:
            result = cli_registro.main([
                "--confirmar-leitura", cli_registro.READ_CONFIRMATION,
                "--aplicar",
                "--autorizar-atualizacao-local", cli_registro.APPLY_CONFIRMATION,
                "--database", "endemias",
            ])
        self.assertEqual(2, result)
        sync.assert_not_called()

    def test_cli_leitura_nao_grava_nada(self):
        with mock.patch.object(
            cli_registro.contaovos_registro, "fetch_registro",
            return_value={"records": [], "pages": 1},
        ) as fetch, mock.patch.object(
            cli_registro.contaovos_registro, "synchronize"
        ) as sync:
            result = cli_registro.main([
                "--confirmar-leitura", cli_registro.READ_CONFIRMATION,
            ])
        self.assertEqual(0, result)
        fetch.assert_called_once()
        sync.assert_not_called()

    def test_ensaio_postgresql_recusa_banco_oficial(self):
        with mock.patch.object(
            testar_registro_ovitrampas_postgresql.postgresql, "connect"
        ) as connect:
            result = testar_registro_ovitrampas_postgresql.main(["--database", "endemias"])
        self.assertEqual(2, result)
        connect.assert_not_called()


if __name__ == "__main__":
    unittest.main()
