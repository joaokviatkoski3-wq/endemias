import io
import re
import unittest
from datetime import date, timedelta
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pymupdf
from openpyxl import load_workbook
from app_core import epi, db
from scripts.testar_epi import exemplos


class EpiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tests.test_setores import SetoresTests

        cls.fixture = SetoresTests
        cls.fixture.setUpClass()

    @classmethod
    def tearDownClass(cls):
        cls.fixture.tearDownClass()

    def setUp(self):
        self.f = self.fixture()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.path = str(self.f.path)
        self.f.sql("UPDATE usuarios SET nivel='usuario',id_agente=1 WHERE id_usuario=3")
        self.f.sql("UPDATE agentes SET matricula='MAT-3' WHERE id_agente=1")
        self.user = self.f.client("endemias", 3)
        self.admin = self.f.client("endemias", 5)
        self.super = self.f.client("endemias", 1)
        exemplos(self.path)
        self.dados = dict(
            dia=date.today().isoformat(), q_1="2", r_1="1", q_2="1", r_2="1"
        )

    def revisar(self, client=None):
        r = (client or self.user).post("/epi/revisar", data=self.dados)
        self.assertEqual(r.status_code, 200)
        return re.search('name="token" value="([^"]+)"', r.text)[1], r.text

    def confirmar(self, t, client=None):
        return (client or self.user).post(
            "/epi/confirmar", data=dict(token=t, aceite="sim")
        )

    def test_catalogo_inicial_e_dados_de_outros_setores(self):
        self.f.sql("DELETE FROM epi_materiais")
        self.assertIn("Nenhum material disponível", self.user.get("/epi/campo").text)
        self.assertIn(
            "Cadastre o primeiro material",
            self.admin.get("/epi/gestao?aba=materiais").text,
        )
        self.assertNotIn("ficticio4", self.admin.get("/epi/gestao?aba=servidores").text)
        self.assertEqual(self.admin.get("/epi/gestao?uid=4").status_code, 404)
        self.assertEqual(self.admin.get("/epi/gestao?uid=abc").status_code, 400)

    def test_permissoes(self):
        for c in (self.user, self.admin, self.super):
            central = c.get("/formularios/campo-offline").text
            card = central.split('id="epi-card"', 1)[1].split("</a>", 1)[0]
            self.assertIn("Retirar materiais", card)
            self.assertNotIn("<img", card)
            self.assertNotIn("<svg", card)
            page = c.get("/epi/campo")
            self.assertIn("Luva de proteção", page.text)
            self.assertNotIn("Bota de segurança", page.text)
            self.assertIn("no-store", page.headers["Cache-Control"])
        self.assertIn("MAT-3", self.user.get("/epi/campo").text)
        for c in (
            self.user,
            self.f.client("ambiental", 4),
            self.f.client("ambiental", 1),
            self.f.client("endemias", 2),
        ):
            self.assertEqual(c.get("/epi/gestao").status_code, 403)
            self.assertEqual(c.post("/epi/gestao/material").status_code, 403)
        self.assertIn('href="/epi/gestao"', self.admin.get("/epi/gestao").text)
        self.assertNotIn('href="/epi/gestao"', self.user.get("/epi/campo").text)
        for aba in ("retiradas", "materiais", "servidores", "relatorios"):
            self.assertEqual(self.admin.get("/epi/gestao?aba=" + aba).status_code, 200)
        self.assertEqual(
            self.confirmar(self.revisar(self.super)[0], self.super).status_code, 303
        )
        self.assertEqual(
            self.user.get("/epi/registro/1?gestao=1&formato=pdf").status_code, 404
        )
        self.assertNotIn(
            f"{date.today().year}-000001", self.user.get("/epi/historico?uid=1").text
        )

    def test_aceite_imutavel(self):
        t, html = self.revisar()
        self.assertIn("<details open>", html)
        self.assertEqual(
            self.user.post("/epi/confirmar", data=dict(token=t)).status_code, 400
        )
        self.assertEqual(self.confirmar(t, self.admin).status_code, 400)
        self.assertEqual(self.confirmar(t + "xx").status_code, 400)
        self.assertEqual(self.confirmar(t).status_code, 303)
        self.assertEqual(self.confirmar(t).status_code, 303)
        self.assertEqual(db.scalar(self.path, "select count(*) from epi_retiradas"), 1)
        _, html = self.revisar()
        self.assertNotIn("<details open>", html)
        self.assertIn("últimas 24 horas", html)
        with patch.object(epi, "VERSAO", "nova"):
            self.assertIn("<details open>", self.revisar()[1])
        self.admin.post(
            "/epi/gestao/material",
            data=dict(
                id=1, revisao=1, nome="Outro", estado="Arquivado", categoria="EPI"
            ),
        )
        self.f.sql("UPDATE agentes SET matricula='NOVA'")
        for c, suffix in [(self.user, ""), (self.admin, "?gestao=1")]:
            r = c.get("/epi/registro/1" + suffix)
            self.assertIn("MAT-3", r.text)
            self.assertIn("Luva de proteção", r.text)
        self.assertIn("Luva de proteção", self.user.get("/epi/historico").text)

    def test_validacao(self):
        for d in (
            dict(q_1=-1),
            dict(q_1="1.2"),
            dict(q_1=0, q_2=0),
            dict(dia=str(date.today() + timedelta(days=1))),
        ):
            self.assertEqual(
                self.user.post("/epi/revisar", data={**self.dados, **d}).status_code,
                400,
            )
        t, _ = self.revisar()
        self.admin.post(
            "/epi/gestao/material",
            data=dict(id=2, revisao=1, alternar=1, estado="Indisponível"),
        )
        self.assertEqual(self.confirmar(t).status_code, 400)
        self.assertEqual(db.scalar(self.path, "select count(*) from epi_retiradas"), 0)

    def test_relatorios(self):
        self.confirmar(self.revisar()[0])
        for rel in range(6):
            path = "/epi/gestao?rel=" + str(rel) + "&formato="
            x = load_workbook(io.BytesIO(self.admin.get(path + "xlsx").data))
            if rel in (1, 2):
                self.assertEqual(x.active.max_row, 3)
            with pymupdf.open(
                stream=self.admin.get(path + "pdf").data, filetype="pdf"
            ) as d:
                self.assertGreater(d[0].rect.width, d[0].rect.height)
        for path in ("/epi/gestao?uid=3&", "/epi/registro/1?"):
            with pymupdf.open(
                stream=self.admin.get(path + "gestao=1&formato=pdf").data,
                filetype="pdf",
            ) as d:
                self.assertIn("1978", d[0].get_text())
                self.assertIn("MAT-3", d[0].get_text())
        url = "/epi/gestao/anular/1"
        self.assertEqual(self.admin.post(url, data={}).status_code, 400)
        self.assertEqual(
            self.admin.post(
                url, data=dict(confirmar="sim", motivo="Outro", justificativa="Teste")
            ).status_code,
            303,
        )
        self.assertEqual(epi.consultar(self.path, {}, rel=1)[1], 0)
        self.assertEqual(epi.consultar(self.path, {}, rel=5)[1], 1)

    def test_concorrencia(self):
        p = epi.identidade(
            self.path, dict(id_usuario=1, usuario="teste", nome="Servidor")
        )

        def gravar(n):
            return epi.confirmar(self.path, p, "mesma", str(date.today()), [(1, 1, 1)])

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(list(pool.map(gravar, range(2))), [1, 1])

    def test_catalogo_e_foto(self):
        from PIL import Image

        arquivo = io.BytesIO()
        Image.new("RGB", (600, 320), "blue").save(arquivo, format="PNG")
        arquivo.seek(0)
        url = "/epi/gestao/material"
        dados = dict(nome="=Especial", categoria="Outros", estado="Disponível")
        self.assertEqual(
            self.admin.post(
                url, data={**dados, "imagem": (arquivo, "teste.png")}
            ).status_code,
            303,
        )
        m = next(x for x in epi.catalogo(self.path) if x["nome"] == "=Especial")
        self.assertFalse(m["unidade"] or m["ca"])
        self.assertEqual(
            self.user.get("/epi/foto/" + str(m["id"])).mimetype, "image/jpeg"
        )
        x = load_workbook(
            io.BytesIO(self.admin.get("/epi/gestao?rel=4&formato=xlsx").data)
        )
        self.assertEqual(
            next(
                row[0] for row in x.active.rows if row[0].value == "=Especial"
            ).data_type,
            "s",
        )
        self.assertEqual(
            self.admin.post(
                url, data=dict(id=m["id"], revisao=1, alternar=1, estado="Arquivado")
            ).status_code,
            303,
        )
        self.assertEqual(self.user.get("/epi/foto/" + str(m["id"])).status_code, 404)
        self.assertEqual(
            self.admin.post(
                url, data={**dados, "imagem": (io.BytesIO(b"invalido"), "foto.png")}
            ).status_code,
            400,
        )

    def test_paginacao_inativos_e_filtros(self):
        p = epi.identidade(
            self.path,
            db.query_one(self.path, "select * from usuarios where id_usuario=3"),
        )
        for i in range(27):
            epi.confirmar(
                self.path,
                p,
                str(i),
                str(date.today() - timedelta(days=i * 10)),
                [(1, 1, 2), (2, 1, 1)],
            )
        self.assertIn("Próxima", self.user.get("/epi/historico").text)
        self.assertIn("Anterior", self.user.get("/epi/historico?pagina=2").text)
        self.assertEqual(
            epi.consultar(self.path, dict(ordem="antigas"), pagina=1)[0][0]["id"], 27
        )
        self.f.sql("UPDATE usuarios SET ativo=0 WHERE id_usuario=3")
        self.assertIn(
            "MAT-3", self.admin.get("/epi/gestao?aba=servidores&busca=MAT-3").text
        )
        x = load_workbook(
            io.BytesIO(
                self.admin.get(
                    "/epi/gestao?uid=3&rel=1&material=Luva&formato=xlsx"
                ).data
            )
        )
        self.assertEqual(x.active.max_row, 2)
        self.assertEqual(x.active["D2"].value, 54)
        with pymupdf.open(
            stream=self.admin.get("/epi/gestao?uid=3&formato=pdf").data, filetype="pdf"
        ) as pdf:
            self.assertGreater(len(pdf), 1)
            self.assertTrue(all("Confirmação" in page.get_text() for page in pdf))
        self.assertEqual(
            self.admin.get("/epi/gestao?inicio=2026-12-02&fim=2026-11-01").status_code,
            400,
        )

    def test_versao_e_fronteira(self):
        from app_core.version import APP_VERSION_LABEL

        self.assertIn(
            APP_VERSION_LABEL, self.f.apps["endemias"].test_client().get("/login").text
        )
        self.assertIn(APP_VERSION_LABEL, self.admin.get("/epi/gestao").text)
        self.f.sql("UPDATE usuarios SET setor='ambiental' WHERE id_usuario=5")
        self.assertEqual(self.admin.get("/epi/gestao").status_code, 403)
        self.assertNotIn(
            "Retirar materiais", self.admin.get("/formularios/campo-offline").text
        )
        self.assertNotIn(
            "Retirar materiais",
            self.f.client("ambiental", 1).get("/formularios/campo-offline").text,
        )
