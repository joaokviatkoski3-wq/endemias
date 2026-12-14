from datetime import datetime
import unittest
from unittest.mock import patch

from flask import Flask
import pymupdf

from blueprints import pontos_estrategicos as pe


class TermoBRITests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.config.update(TESTING=True, SECRET_KEY="teste", DB_PATH=":memory:")
        self.app.register_blueprint(pe.bp)
        self.client = self.app.test_client()
        with self.client.session_transaction() as session:
            session["uid"] = 1
        auth = patch.object(pe.auth_core, "usuario_atual", return_value={"id_usuario": 1})
        auth.start()
        self.addCleanup(auth.stop)
        self.url = "/pontos-estrategicos/12/termo-bri"

    @patch.object(pe.pe_core, "obter")
    def test_termo_em_uma_folha(self, obter):
        obter.return_value = dict(nome="Pátio de Teste", logradouro_exibicao="Rua São José",
                                  numero="124", quarteirao=17, localidade="Centro")
        with patch.object(pe, "datetime", wraps=datetime) as relogio:
            relogio.now.return_value = datetime(2026, 12, 14)
            resposta = self.client.get(self.url + "?data=2027-01-08&periodo=tarde")
        self.assertEqual(resposta.mimetype, "application/pdf")
        self.assertIn("inline", resposta.headers["Content-Disposition"])
        self.assertEqual(obter.call_args.args[1], 12)
        with pymupdf.open(stream=resposta.data, filetype="pdf") as pdf:
            self.assertEqual(len(pdf), 1)
            texto = pdf[0].get_text()
            for trecho in ("Pátio de Teste", "Rua São José, 124", "Localidade Centro",
                           "Quarteirão 17", "14 de dezembro de 2026", "8 de janeiro de 2027",
                           "período da tarde", "Débora Alves dos Santos",
                           "Coordenadora do Setor de Endemias", "Responsável pelo estabelecimento"):
                self.assertIn(trecho, texto)
            for trecho in ("Bairro", "___", "carimbo"):
                self.assertNotIn(trecho, texto)
            self.assertFalse(pdf[0].get_textbox(pymupdf.Rect(43, 686, 282, 751)).strip())
            self.assertFalse(any(170 < d["rect"].y0 < 700 and d["rect"].height < 1
                                 for d in pdf[0].get_drawings()))

    @patch.object(pe.pe_core, "obter", return_value=None)
    def test_validacao(self, obter):
        for query in ("", "?data=2026-02-30", "?data=2026-12-14&periodo=invalido"):
            self.assertEqual(self.client.get(self.url + query).status_code, 400)
        obter.assert_not_called()
        self.assertEqual(self.client.get(self.url + "?data=2026-12-14").status_code, 404)
