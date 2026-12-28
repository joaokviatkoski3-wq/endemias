"""Fundação do GeoVSATT com banco SQLite sintético e sem acesso à produção."""

import csv
import io
import json
import re
import shutil
import sqlite3
import tempfile
import unittest
from base64 import b64decode
from contextlib import closing
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree as ET

from PIL import Image
from shapely.geometry import box, mapping, shape

import app
from app_core import auth, db, dominios, geovsatt_busca, geovsatt_openfreemap, liraa, liraa_kobo, registro_geografico, sessoes, usuarios
from app_core import geovsatt, geovsatt_bloqueios, geovsatt_dengue, geovsatt_enderecos, ovitrampas_risco, pacientes_dengue
from app_core.version import APP_VERSION
from scripts.preparar_massa_web_teste import preparar


class GeoVSATTTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix=".tmp_test_geovsatt-", dir=Path(__file__).resolve().parents[1])
        cls.root = Path(cls.tmp.name)
        cls.seed = cls.root / "seed.db"
        preparar(cls.seed)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.directory = Path(tempfile.mkdtemp(dir=self.root))
        self.path = self.directory / "geo.db"
        shutil.copyfile(self.seed, self.path)
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("UPDATE usuarios SET nivel='superadmin' WHERE id_usuario=1")
        common = {
            "DB_PATH": str(self.path),
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "SETORES_ENABLED": True,
            "TERMOS_USO_ENABLED": False,
            "UPLOAD_TEMP": str(self.directory / "uploads"),
            "ANEXOS_DIR": str(self.directory / "anexos"),
            "BACKUP_DIR": str(self.directory / "backups"),
            "BACKUP_COMPLETO_DIR": str(self.directory / "completos"),
            "KOBO_CONFIG_PATH": str(self.directory / "kobo.json"),
        }
        self.geo = app.create_app({**common, "SETOR": "geo"})
        self.endemias = app.create_app({**common, "SETOR": "endemias"})
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("UPDATE usuarios SET setor='ambiental' WHERE id_usuario=3")

    def client(self, application=None, uid=1):
        application = application or self.geo
        client = application.test_client()
        user = db.query_one(str(self.path), "SELECT * FROM usuarios WHERE id_usuario=?", (uid,))
        with application.app_context(), client.session_transaction() as session:
            session.update(
                uid=uid,
                nome=user["nome"],
                auth_token=auth.token_sessao(user["senha_hash"]),
                sessao_id=sessoes.criar(str(self.path), user),
            )
        return client

    def test_home_abre_mapa_com_marca_e_respeita_estado_do_popup(self):
        client = self.client()
        self.assertEqual(client.get("/").location, "/geovsatt")
        response = client.get("/geovsatt")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"geovsatt-symbol.svg", response.data)
        self.assertIn(b'id="geo-map"', response.data)
        self.assertIn(b'id="geo-composicao"', response.data)
        from app_core.release_notes import POPUPS_ATIVOS
        self.assertEqual(b'id="release-dialog"' in response.data, POPUPS_ATIVOS)
        self.assertIn(b'id="geo-detail-source"', response.data)
        self.assertIn(b'id="geo-key-logradouros"', response.data)
        self.assertIn(b'id="geo-calor-camada"', response.data)
        self.assertNotIn(b"server.arcgisonline.com", response.data)

    def test_login_real_registra_auditoria_no_setor_geo(self):
        client = self.geo.test_client()
        response = client.post("/login", data={"usuario": "admin", "senha": "SenhaSomenteDeTeste123!"})
        self.assertEqual(response.status_code, 302)
        event = db.query_one(str(self.path), "SELECT setor FROM auditoria_eventos WHERE acao='login_sucesso' ORDER BY id_evento DESC LIMIT 1")
        self.assertEqual(event["setor"], "geo")

    def test_manifesto_e_worker_geo_tem_escopo_proprio_e_pagina_sem_dados(self):
        client = self.geo.test_client()
        manifest_url = "/geovsatt/manifest.webmanifest"
        with closing(client.get(manifest_url)) as manifest:
            self.assertEqual(manifest.status_code, 200)
            self.assertEqual(manifest.mimetype, "application/manifest+json")
            dados = json.loads(manifest.data)
        self.assertEqual(dados["start_url"], "/geovsatt")
        self.assertEqual(dados["scope"], "/geovsatt")
        for icone in dados["icons"]:
            dimensoes = tuple(map(int, icone["sizes"].split("x")))
            with closing(client.get(icone["src"])) as resposta, Image.open(io.BytesIO(resposta.data)) as imagem:
                self.assertEqual(imagem.size, dimensoes)
        with closing(client.get("/geovsatt-sw.js")) as worker:
            self.assertEqual(worker.headers["Service-Worker-Allowed"], "/geovsatt")
            self.assertEqual(worker.mimetype, "application/javascript")
            self.assertIn("no-store", worker.headers["Cache-Control"])
        for rota in ("/geovsatt-sw.js", "/geovsatt/offline"):
            self.assertEqual(client.get(rota, query_string={"v": "0.0.0"}).status_code, 409)
            with closing(client.get(rota, query_string={"v": APP_VERSION})) as resposta:
                self.assertEqual(resposta.status_code, 200)
        self.assertEqual(self.endemias.test_client().get(manifest_url).status_code, 403)
        self.assertNotEqual(client.get("/geovsatt").status_code, 200)
        pagina = client.get("/geovsatt/offline")
        self.assertEqual(pagina.status_code, 200)
        self.assertIn(b"GeoVSATT offline", pagina.data)
        self.assertIn(b'id="geo-map"', pagina.data)
        self.assertIn(b'data-pode-rg="0" hidden', pagina.data)
        self.assertIn(b'name="csrf-token" content=""', pagina.data)
        self.assertNotIn(b'data-conta=', pagina.data)
        self.assertNotIn(b'action="/logout"', pagina.data)
        self.assertIn(b'geovsatt_campo.mjs', pagina.data)
        for modulo in ("geovsatt_cofre", "geovsatt_dados_offline"):
            self.assertIn(f"/static/js/{modulo}.mjs?v={APP_VERSION}".encode(), pagina.data)

    def test_pacote_offline_exige_permissao_de_download_e_usa_dados_do_mapa(self):
        admin = self.client()
        comum = self.client(uid=2)
        rota = "/api/geovsatt/pacote-offline"
        escolhas = {"camadas": ["localidades", "logradouros", "localidades"]}
        self.assertNotEqual(self.geo.test_client().post(rota, json=escolhas).status_code, 200)
        self.assertEqual(comum.post(rota, json=escolhas).status_code, 403)
        self.assertEqual(admin.post(rota, json={"camadas": [["logradouros"]]}).status_code, 400)
        self.assertEqual(admin.post(rota, json={"camadas": ["camada-desconhecida"]}).status_code, 403)
        resposta = admin.post(rota, json=escolhas)
        self.assertEqual(resposta.status_code, 200)
        self.assertIn("no-store", resposta.headers["Cache-Control"])
        self.assertEqual(resposta.json["formato"], 1)
        self.assertEqual(resposta.json["usuario"], 1)
        self.assertEqual([item["id"] for item in resposta.json["camadas"]], ["localidades", "logradouros"])
        self.assertEqual(resposta.json["dados"]["localidades"], admin.get("/api/geovsatt/camadas/localidades").json)
        self.assertEqual(resposta.json["dados"]["logradouros"], admin.get("/api/geovsatt/camadas/logradouros").json)

    def test_base_openfreemap_offline_aceita_recorte_explicito_e_estilo_local(self):
        cliente = self.client(uid=2)
        rota = "/api/geovsatt/pacote-offline/openfreemap"
        recorte = [-49.31, -25.33, -49.309, -25.329]
        self.assertNotEqual(self.geo.test_client().post(rota, json={"recorte": recorte, "limite": 1000}).status_code, 200)
        self.assertEqual(cliente.post(rota, json={"recorte": [-180, -90, 180, 90], "limite": 1000}).status_code, 400)
        self.assertEqual(cliente.post(rota, json={"recorte": recorte, "limite": 0}).status_code, 400)
        preparo = cliente.post("/api/geovsatt/pacote-offline", json={"camadas": [], "openfreemap": True})
        self.assertEqual(preparo.status_code, 200)
        self.assertEqual(preparo.json["camadas"], [])

        origem = "https://tiles.openfreemap.org"
        def upstream(path, **opcoes):
            if path == "/styles/positron":
                return json.dumps({"sources": {"openmaptiles": {"url": origem + "/backup_planet"}},
                                   "sprite": origem + "/sprites/teste/ofm",
                                   "glyphs": origem + "/fonts/{fontstack}/{range}.pbf",
                                   "layers": [{"id": "ruas", "type": "symbol", "source": "openmaptiles",
                                               "layout": {"text-field": ["get", "name"], "text-font": ["Noto Sans Regular"]}},
                                              {"id": "outra", "type": "raster", "source": "ne2_shaded"}]}).encode()
            if path == "/backup_planet":
                return json.dumps({"maxzoom": 14, "tiles": [origem + "/backup_planet/ensaio/{z}/{x}/{y}.pbf"]}).encode()
            return b"dados ficticios"

        with patch.object(geovsatt_openfreemap, "_recurso", side_effect=upstream):
            resposta = cliente.post(rota, json={"recorte": recorte, "limite": 50_000})
            self.assertEqual(resposta.mimetype, "application/x-ndjson")
            self.assertIn("no-store", resposta.headers["Cache-Control"])
            linhas = [json.loads(linha) for linha in resposta.data.splitlines()]
            plano = linhas[1]
            self.assertEqual([item["id"] for item in plano["estilo"]["layers"]], ["ruas"])
            self.assertTrue(plano["estilo"]["glyphs"].startswith("geovsatt-ofm://"))
            self.assertEqual(plano["estilo"]["sources"]["openmaptiles"]["bounds"], recorte)
            self.assertEqual(linhas[-1], {"concluido": True})
            self.assertEqual(len(linhas[2:-1]), plano["total"])
            excedida = cliente.post(rota, json={"recorte": recorte, "limite": 50})
            self.assertIn("erro", json.loads(excedida.data.splitlines()[-1]))
            self.assertNotIn(b'"concluido"', excedida.data)

    def test_pacote_offline_rg_explicito_entrega_campos_do_mapa_e_estimativa(self):
        admin = self.client()
        with closing(sqlite3.connect(self.path)) as conn:
            nome = conn.execute("SELECT nome FROM localidades WHERE id_localidade=1").fetchone()[0]
        forma = {"type": "Feature", "properties": {"Localidade": nome, "id_Q": "0001"},
                 "geometry": mapping(box(-49.31, -25.33, -49.30, -25.32))}
        coleta = io.BytesIO(json.dumps({"type": "FeatureCollection", "features": [forma]}).encode())
        slug = "quarteiroes-qgis"
        self.assertEqual(admin.post("/geovsatt/admin/importar", data={
            "nome": "Quarteirões de ensaio", "codigo": slug, "grupo": "Território", "fonte": "Ensaio",
            "geojson": (coleta, "quarteiroes.geojson"),
        }).status_code, 303)
        self.assertEqual(admin.post(f"/geovsatt/admin/camadas/{slug}/versoes/1/publicar").status_code, 303)
        rota = "/api/geovsatt/pacote-offline"
        self.assertEqual(admin.post(rota, json={"camadas": ["localidades"], "enderecos": True}).status_code, 403)
        dados = admin.post(rota, json={"camadas": ["quarteiroes"]}).json
        self.assertNotIn("rg", dados)
        self.assertNotIn("rg_vocabulario", dados)
        self.assertEqual(dados["populacao"]["media"], 2.93)
        dados = admin.post(rota, json={"camadas": ["quarteiroes"], "enderecos": True}).json
        no_mapa = admin.get("/api/geovsatt/quarteiroes/1/1").json
        bloco = dados["rg"]["1:1"]
        self.assertEqual(bloco["resumo"], no_mapa["resumo"])
        self.assertEqual(bloco["registros"][0]["logradouro"], no_mapa["registros"][0]["logradouro"])
        self.assertEqual(bloco["registros"][0]["localidade"], no_mapa["registros"][0]["localidade"])
        self.assertEqual(dados["rg_vocabulario"]["abreviacoes"]["av"], "avenida")
        self.assertEqual(set(bloco["registros"][0]), {"id_imovel", "localidade", "logradouro", "numero", "sequencia",
                                                      "tipo", "tipo_label", "agentes"})

    def test_cadastro_equipamentos_preserva_acervo_historico_e_permissoes(self):
        admin = self.client()
        comum = self.client(uid=2)
        cadastro = "/geovsatt/admin/equipamentos"
        camada = "/geovsatt/admin/camadas/predios_publicos"
        mapa = "/api/geovsatt/camadas/predios_publicos"
        self.assertEqual(comum.get(cadastro).status_code, 403)
        self.assertEqual(comum.post(cadastro + "/novo", data={}).status_code, 403)
        ref = Path(self.geo.config["BASE_DIR"]) / "dados_referencia/equipamentos_publicos.csv"
        with ref.open(encoding="utf-8-sig", newline="") as arquivo:
            origem = next(row for row in csv.DictReader(arquivo) if row["servicos_no_local"] and row["horario"])
        ponto = {"type": "Feature", "geometry": {"type": "Point", "coordinates": [float(origem["longitude"]), float(origem["latitude"])]},
                 "properties": {"nome": origem["nome"], "tipo": origem["tipo"], "campo_qgis": "preservado"}}
        dados = io.BytesIO(json.dumps({"type": "FeatureCollection", "features": [ponto]}).encode())
        self.assertEqual(admin.post("/geovsatt/admin/importar", data={"nome": "Equipamentos", "codigo": "predios_publicos",
            "grupo": "Equipamentos", "fonte": "Referência de teste", "geojson": (dados, "equip.geojson")}).status_code, 303)
        self.assertEqual(admin.post(camada + "/versoes/1/publicar").status_code, 303)
        prefill = admin.get(cadastro + "/novo?latitude=-25.312345&longitude=-49.321234")
        self.assertIn(b'value="-25.312345"', prefill.data)
        inicial = admin.get(mapa).json["features"][0]["properties"]
        self.assertEqual(inicial["servicos_no_local"], origem["servicos_no_local"])
        self.assertNotIn("telefone", inicial)

        novo = {"nome": "Posto de ensaio", "tipo": "SAÚDE", "latitude": "-25,31", "longitude": "-49.32",
                "versao": "1", "cep": "83500000", "servicos_no_local": "Atendimento de ensaio"}
        self.assertEqual(admin.post(cadastro + "/novo", data={**novo, "latitude": "95"}).status_code, 400)
        self.assertEqual(admin.post(cadastro + "/novo", data=novo).status_code, 303)
        self.assertEqual(admin.post(cadastro + "/novo", data=novo).status_code, 409)
        versao = admin.get(mapa).json
        self.assertEqual(versao["metadata"]["versao"], 2)
        self.assertEqual(len(versao["features"]), 2)
        self.assertEqual(versao["features"][1]["geometry"]["coordinates"], [-49.32, -25.31])
        self.assertEqual(versao["features"][1]["properties"]["cep"], "83500-000")
        self.assertIn(b"Posto de ensaio", admin.get(cadastro + "?q=posto").data)
        editado = {**novo, "versao": "2", "nome": "Equipamento corrigido", "horario": origem["horario"],
                   "servicos_no_local": origem["servicos_no_local"]}
        self.assertEqual(admin.post(cadastro + "/2/0/editar", data=editado).status_code, 303)
        pontos = admin.get(mapa).json["features"]
        self.assertEqual(pontos[0]["properties"]["campo_qgis"], "preservado")
        self.assertEqual(pontos[0]["properties"]["nome"], "Equipamento corrigido")
        self.assertEqual(pontos[1]["properties"]["nome"], "Posto de ensaio")
        self.assertEqual(len(admin.get(camada + "/versoes/1/geojson").json["features"]), 1)
        self.assertEqual(db.scalar(str(self.path), "SELECT COUNT(*) FROM auditoria_eventos WHERE acao='geovsatt_equipamento_salvo'"), 2)

    def test_composicoes_privadas_restauram_configuracao_e_reavaliam_permissoes(self):
        rota = "/api/geovsatt/composicoes"
        admin = self.client()
        titular = self.client(uid=2)
        outro = self.client(uid=3)
        dados = {"titulo": "Mapa em retrato", "nota": "Visita de ensaio", "orientacao": "retrato", "layout": "lateral",
                 "base": "esri", "legenda": True, "centro": [-25.31, -49.30], "zoom": 16,
                 "camadas": ["quarteiroes", "logradouros"], "filtros": {"logradouros": [{"field": "nome", "match": "filled", "value": ""}]}}
        invalida = {**dados, "camadas": [*dados["camadas"], "esporotricose"]}
        self.assertEqual(titular.post(rota, json=invalida).status_code, 400)
        criada = titular.post(rota, json=dados)
        self.assertEqual(criada.status_code, 201, criada.json)
        item = f'{rota}/{criada.json["id_composicao"]}'
        self.assertEqual(titular.get(rota).json[0]["titulo"], "Mapa em retrato")
        self.assertEqual(titular.get(item).json["configuracao"], dados)
        vetorial = titular.post(rota, json=dados | {"base": "openfreemap"})
        self.assertEqual(vetorial.status_code, 201)
        self.assertEqual(titular.get(f'{rota}/{vetorial.json["id_composicao"]}').json["configuracao"]["base"], "openfreemap")
        self.assertEqual(outro.get(rota).json, [])
        self.assertEqual(admin.get(item).status_code, 404)
        entrada = {**dados, "titulo": "Nova revisão", "atualizada_em": criada.json["atualizada_em"]}
        self.assertEqual(admin.put(item, json=entrada).status_code, 404)
        self.assertEqual(titular.put(item, json=entrada).status_code, 200)
        self.assertEqual(titular.put(item, json=entrada).status_code, 409)
        admin.post("/geovsatt/admin/camadas/logradouros", data={"nome": "Logradouros", "grupo": "Território"})
        with patch.dict(self.geo.config, {"GEOVSATT_ESRI_LICENSED": False}):
            revisada = titular.get(item).json
        self.assertEqual(revisada["camadas_indisponiveis"], 1)
        self.assertTrue(revisada["base_indisponivel"])
        self.assertEqual(revisada["configuracao"]["base"], "none")
        self.assertEqual(revisada["configuracao"]["camadas"], ["quarteiroes"])
        self.assertEqual(revisada["configuracao"]["filtros"], {})

    def test_composicao_preserva_calor_sem_exigir_a_exibicao_dos_pontos(self):
        admin = self.client()
        titular = self.client(uid=2)
        rota = "/api/geovsatt/composicoes"
        pacote = "/api/geovsatt/pacote-offline"
        permissoes = "/geovsatt/admin/camadas/ovitrampas"
        camada = {"nome": "Ovitrampas", "grupo": "Vigilância"}
        filtro = [{"field": "ovos", "match": "gte", "value": "1"}]
        calor = {"camada": "ovitrampas", "raio": 48, "ponderar_ovos": True}
        dados = {"titulo": "Calor de ensaio", "nota": "", "orientacao": "paisagem", "layout": "inferior",
                 "base": "none", "legenda": True, "centro": [-25.31, -49.30], "zoom": 16,
                 "camadas": [], "filtros": {"ovitrampas": filtro}, "calor": calor}
        self.assertEqual(titular.post(rota, json=dados).status_code, 400)
        admin.post(permissoes, data=camada | {"usuarios": ["2"], "usuarios_exportacao": ["2"]})
        for invalido in (calor | {"raio": 65}, calor | {"camada": "logradouros"}, calor | {"ponderar_ovos": 1},
                         calor | {"intensidade": 201}, calor | {"opacidade": False}):
            self.assertEqual(titular.post(rota, json=dados | {"calor": invalido}).status_code, 400)
        criada = titular.post(rota, json=dados)
        self.assertEqual(criada.status_code, 201, criada.json)
        item = f'{rota}/{criada.json["id_composicao"]}'
        self.assertEqual(titular.get(item).json["configuracao"], dados)
        com_visual = {"calor": calor | {"intensidade": 125, "opacidade": 65}}
        resposta_visual = titular.post(rota, json=dados | com_visual)
        self.assertEqual(resposta_visual.status_code, 201, resposta_visual.json)
        item_visual = f'{rota}/{resposta_visual.json["id_composicao"]}'
        self.assertEqual(titular.get(item_visual).json["configuracao"]["calor"], com_visual["calor"])
        somente_ovitrampas = titular.post(pacote, json={"camadas": ["ovitrampas"]})
        self.assertEqual(somente_ovitrampas.status_code, 200, somente_ovitrampas.json)
        configs = {p["id_composicao"]: p["configuracao"] for p in somente_ovitrampas.json["composicoes"]}
        self.assertEqual(configs[criada.json["id_composicao"]], dados)
        self.assertEqual(configs[resposta_visual.json["id_composicao"]], dados | com_visual)
        admin.post("/geovsatt/admin/camadas/logradouros", data={"nome": "Logradouros", "grupo": "Território",
                                                               "usuarios": ["2"], "usuarios_exportacao": ["2"]})
        apenas_ruas = titular.post(pacote, json={"camadas": ["logradouros"]})
        self.assertEqual(apenas_ruas.status_code, 200, apenas_ruas.json)
        admin.post(permissoes, data=camada)
        revisada = titular.get(item).json
        for projeto in (apenas_ruas.json["composicoes"][0], revisada):
            self.assertTrue(projeto["calor_indisponivel"])
            self.assertNotIn("calor", projeto["configuracao"])
            self.assertEqual(projeto["configuracao"]["filtros"], {})

    def test_ortofoto_privada_com_rascunho_metadados_e_restauracao(self):
        def arquivo_mbtiles(nome, cor, formato="png"):
            caminho = self.directory / nome
            imagem = io.BytesIO()
            Image.new("RGB", (256, 256), cor).save(imagem, format="JPEG" if formato == "jpg" else "PNG")
            with closing(sqlite3.connect(caminho)) as conn, conn:
                conn.executescript("""
                    CREATE TABLE metadata(name text PRIMARY KEY, value text);
                    CREATE TABLE tiles(zoom_level integer,tile_column integer,tile_row integer,tile_data blob,
                                       PRIMARY KEY(zoom_level,tile_column,tile_row));
                """)
                conn.execute("INSERT INTO metadata VALUES ('format',?)", (formato,))
                conn.execute("INSERT INTO tiles VALUES (15,11896,13998,?)", (imagem.getvalue(),))
            return caminho.read_bytes(), imagem.getvalue()

        admin = self.client()
        comum = self.client(uid=2)
        ambiental = self.client(uid=3)
        importa = "/geovsatt/admin/ortofotos/importar"
        gestor = "/geovsatt/admin/camadas/ortofoto-ensaio"
        publico = "/api/geovsatt/ortofotos/ortofoto-ensaio"
        painel = "/geovsatt/admin/ortofotos/ortofoto-ensaio/"
        download = "/geovsatt/camadas/ortofoto-ensaio/exportar/mbtiles"
        catalogo = "/api/geovsatt/catalogo"
        campos = {"nome": "Ortofoto de ensaio", "codigo": "ortofoto-ensaio", "grupo": "Imagens e bases",
                  "fonte": "Fonte de ensaio", "data_referencia": "2025-05-10", "licenca": "Uso de ensaio"}
        bruto1, png1 = arquivo_mbtiles("primeiro.mbtiles", "#11686e")
        bruto2, jpeg2 = arquivo_mbtiles("segundo.mbtiles", "#8a452d", "jpg")
        invalido, _ = arquivo_mbtiles("vetorial.mbtiles", "#222222", "pbf")
        self.assertIn(b'Nova ortofoto MBTiles', admin.get("/geovsatt/admin/camadas?aba=importacao").data)
        self.assertIn(b'name="mbtiles"', admin.get(importa).data)
        self.assertEqual(comum.get(importa).status_code, 403)
        self.assertEqual(admin.post(importa, data=campos | {"mbtiles": (io.BytesIO(invalido), "vetorial.mbtiles")}).status_code, 400)
        self.assertEqual(db.scalar(str(self.path), "SELECT COUNT(*) FROM geovsatt_camadas"), 0)
        enviada = admin.post(importa, data=campos | {"mbtiles": (io.BytesIO(bruto1), "primeiro.mbtiles")})
        self.assertEqual(enviada.status_code, 303, enviada.data[:500])
        self.assertEqual(admin.get(catalogo).json["ortofotos"], [])
        self.assertIn(b'Mosaico de amostra da', admin.get(gestor).data)
        self.assertEqual(admin.get(painel + "versoes/1/amostra").data, png1)
        self.assertEqual(admin.get(gestor + "/versoes/1/geojson").status_code, 404)
        rota1 = f"{publico}/1/15/11896/18769"
        rota2 = f"{publico}/2/15/11896/18769"
        self.assertEqual(admin.get(rota1).status_code, 404)
        self.assertEqual(comum.get(painel + "versoes/1/amostra").status_code, 403)
        admin.post(gestor + "/versoes/1/metadados", data=campos | {"fonte": "Fonte revisada"})
        self.assertEqual(admin.post(gestor + "/versoes/1/publicar").status_code, 303)
        dados, = admin.get(catalogo).json["ortofotos"]
        self.assertEqual((dados["versao"], dados["fonte"], dados["zoom_max"]), (1, "Fonte revisada", 15))
        self.assertEqual(admin.get("/api/geovsatt/camadas/ortofoto-ensaio").status_code, 404)
        imagem = admin.get(rota1)
        self.assertEqual((imagem.mimetype, imagem.data), ("image/png", png1))
        self.assertEqual(imagem.headers["Cache-Control"], "private, no-store")
        from base64 import b64decode
        lote = admin.get(f"{publico}/1/mosaicos", query_string={"tiles": "15/11896/18769;15/11897/18769"})
        self.assertEqual(lote.status_code, 200)
        self.assertEqual(b64decode(lote.json["mosaicos"]["15/11896/18769"]), png1)
        self.assertNotIn("15/11897/18769", lote.json["mosaicos"])
        self.assertEqual(comum.get(f"{publico}/1/mosaicos?tiles=15/11896/18769").status_code, 404)
        self.assertEqual(admin.get(f"{publico}/1/mosaicos?tiles=invalid").status_code, 400)
        vazia = admin.get(f"{publico}/1/15/11897/18769")
        with Image.open(io.BytesIO(vazia.data)) as transparente:
            self.assertEqual(transparente.convert("RGBA").getpixel((0, 0))[3], 0)
        self.assertEqual(comum.get(rota1).status_code, 404)
        admin.post(gestor, data=campos | {"usuarios": ["2"]})
        self.assertEqual(comum.get(rota1).data, png1)
        self.assertIn(b'value="ortofoto:ortofoto-ensaio"', comum.get("/geovsatt").data)
        self.assertNotIn(b'value="ortofoto:ortofoto-ensaio"', ambiental.get("/geovsatt").data)
        self.assertEqual(comum.get(download).status_code, 403)
        rota_offline = "/api/geovsatt/pacote-offline"
        apenas_imagem = {"camadas": [], "ortofotos": ["ortofoto-ensaio"]}
        self.assertEqual(comum.post(rota_offline, json=apenas_imagem).status_code, 403)
        admin.post(gestor, data=campos | {"usuarios": ["2"], "usuarios_exportacao": ["2"]})
        exportada = comum.get(download)
        self.addCleanup(exportada.close)
        self.assertEqual(exportada.data, bruto1)
        self.assertIn('v1.mbtiles', exportada.headers["Content-Disposition"])
        oeste, sul, leste, norte = dados["limites"]
        recorte = [oeste + (leste - oeste) / 4, sul + (norte - sul) / 4,
                   leste - (leste - oeste) / 4, norte - (norte - sul) / 4]
        copiada = comum.post(rota_offline, json=apenas_imagem | {"recorte": recorte})
        self.assertEqual(copiada.status_code, 200)
        orto, = copiada.json["ortofotos"]
        self.assertEqual(orto["limites"], recorte)
        self.assertEqual(orto["mime"], "image/png")
        self.assertEqual(set(orto["mosaicos"]), {"15/11896/18769"})
        self.assertEqual(b64decode(orto["mosaicos"]["15/11896/18769"]), png1)
        self.assertEqual(comum.post(rota_offline, json=apenas_imagem | {"recorte": [0, 0, 1, 1]}).status_code, 400)
        self.assertEqual(comum.get(rota_offline + "/estado").json["ortofotos"], {"ortofoto-ensaio": 1})
        composicao = {"titulo": "Ensaio", "orientacao": "paisagem", "layout": "inferior",
                      "base": dados["base"], "legenda": True, "centro": [-25.3, -49.3], "zoom": 16, "camadas": []}
        salvas = "/api/geovsatt/composicoes"
        criada = comum.post(salvas, json=composicao)
        self.assertEqual(criada.status_code, 201)
        salva = f"{salvas}/{criada.json['id_composicao']}"
        self.assertEqual(ambiental.post(salvas, json=composicao).status_code, 400)
        self.assertEqual(admin.post(painel + "importar", data=campos | {
            "mbtiles": (io.BytesIO(bruto2), "segundo.mbtiles"),
        }).status_code, 303)
        admin.post(gestor + "/versoes/2/publicar")
        imagem2 = comum.get(rota2)
        self.assertEqual((imagem2.mimetype, imagem2.data), ("image/jpeg", jpeg2))
        self.assertEqual(comum.get(rota_offline + "/estado").json["ortofotos"], {"ortofoto-ensaio": 2})
        self.assertEqual(comum.get(rota1).status_code, 404)
        self.assertEqual(comum.get(salva).json["configuracao"]["base"], dados["base"])
        admin.post(gestor + "/versoes/1/publicar")
        self.assertEqual(comum.get(rota1).data, png1)
        self.assertEqual(comum.get(rota2).status_code, 404)
        admin.post(gestor, data=campos)
        self.assertEqual(comum.get(rota1).status_code, 404)
        self.assertEqual(comum.get(download).status_code, 404)
        self.assertTrue(comum.get(salva).json["base_indisponivel"])

    def test_simbologia_por_faixa_e_etiqueta_composta_preservam_regras_validas(self):
        admin = self.client()
        comum = self.client(uid=2)
        codigo = "profundidade-ensaio"
        gestor = f"/geovsatt/admin/camadas/{codigo}"
        geometria = mapping(box(-49.31, -25.31, -49.30, -25.30))
        dados = {"type": "FeatureCollection", "features": [
            {"type": "Feature", "geometry": geometria, "properties": {"nome": "Setor", "profundidade": 10.5}}
        ]}
        campos = {"nome": "Profundidade de ensaio", "codigo": codigo, "grupo": "Território", "fonte": "QGIS de ensaio"}
        self.assertEqual(admin.post("/geovsatt/admin/importar", data=campos | {
            "geojson": (io.BytesIO(json.dumps(dados).encode()), "profundidade.geojson"),
        }).status_code, 303)
        admin.post(gestor + "/versoes/1/publicar")
        consulta = "/api/geovsatt/catalogo"

        def estilo():
            return next(camada["estilo"] for camada in admin.get(consulta).json["camadas"] if camada["id"] == codigo)

        self.assertEqual(estilo()["modo_cor"], "")
        base = campos | {
            "modo_cor": "faixas", "atributo_cor": "profundidade", "usuarios": ["2"], "cor": "#c0ccdd",
            "faixa_de": ["10,5", ""], "faixa_ate": ["", "10,5"], "faixa_cor": ["#82223c", "#328B7C"],
            "faixa_legenda": ["Classe alta", "Classe baixa"], "rotulo": "nome", "rotulo_complemento": "profundidade",
            "rotulo_prefixo": "Área", "rotulo_sufixo": "m", "rotulo_zoom": "14", "rotulo_zoom_max": "19",
            "rotulo_halo": "1.5", "rotulo_halo_cor": "#FFEEDD",
        }
        salva = admin.post(gestor, data=base, follow_redirects=True)
        self.assertIn("Configuração salva.", salva.get_data(as_text=True))
        estilos = estilo()
        self.assertEqual(estilos["faixas_cor"], [
            {"de": None, "ate": 10.5, "cor": "#328b7c", "legenda": "Classe baixa"},
            {"de": 10.5, "ate": None, "cor": "#82223c", "legenda": "Classe alta"},
        ])
        self.assertEqual((estilos["rotulo_complemento"], estilos["rotulo_prefixo"], estilos["rotulo_sufixo"]),
                         ("profundidade", "Área", "m"))
        self.assertEqual((estilos["rotulo_zoom_max"], estilos["rotulo_halo"], estilos["rotulo_halo_cor"]),
                         (19, 1.5, "#FFEEDD"))
        self.assertIn("Prévia do estilo".encode("utf-8"), salva.data)
        self.assertIn(b'name="faixa_de"', salva.data)
        self.assertIn(b'geovsatt_estilos.js', comum.get("/geovsatt").data)
        self.assertEqual(comum.post(gestor, data=base).status_code, 403)
        for alteracao, mensagem in [
            ({"faixa_ate": ["", "12"]}, "sobrepor"),
            ({"faixa_de": ["nan", ""]}, "limites numéricos"),
            ({"faixa_cor": ["#82223c"]}, "faixas de cor"),
            ({"rotulo_zoom_max": "12"}, "zoom máximo"),
        ]:
            resposta = admin.post(gestor, data=base | alteracao, follow_redirects=True)
            self.assertIn(mensagem, resposta.get_data(as_text=True))
            self.assertEqual(estilo(), estilos)
        admin.post(gestor, data=campos | {"modo_cor": "unico", "cor": "#225566"})
        self.assertEqual(estilo()["faixas_cor"], [])
        self.assertEqual(estilo()["modo_cor"], "unico")

    def test_estimativa_area_parcial_usa_cadastro_rg_sem_duplicar_blocos(self):
        def poligono(x1, x2, chave=None):
            vertices = [[x1, -25.4], [x2, -25.4], [x2, -25.3], [x1, -25.3]]
            return {"geometry": {"type": "Polygon", "coordinates": [vertices + [vertices[0]]]},
                    "properties": {"chave": chave}}

        dados = {"features": [poligono(-49.4, -49.3, "1:1"), poligono(-49.4, -49.3, "1:1"),
                              poligono(-49.4, -49.3), poligono(-49.3, -49.2)],
                 "metadata": {"origem": "QGIS de ensaio"}}
        forma = [[-49.35, -25.4], [-49.3, -25.4], [-49.3, -25.3], [-49.35, -25.3]]
        rota = "/api/geovsatt/populacao"
        client = self.client()
        with patch("app_core.geovsatt.quarteiroes", return_value=dados):
            res = client.post(rota, json={"pontos": forma}).json
            self.assertEqual(res["populacao_estimada"], 6)
            self.assertEqual(res["residencias_equivalentes"], 2)
            self.assertEqual(res["quarteiroes_com_cadastro"], 1)
            self.assertEqual(res["quarteiroes_sem_cadastro"], 1)
            self.assertEqual(res["quarteiroes_parciais"], 1)
            sem_condominios = client.post(rota, json={"pontos": forma, "incluir_condominios": False}).json
            self.assertEqual(sem_condominios["populacao_estimada"], 0)
            vazia = client.post(rota, json={"pontos": poligono(-49.5, -49.45)["geometry"]["coordinates"][0]}).json
            self.assertIsNone(vazia["populacao_estimada"])
        self.assertEqual(client.post(rota, json={"pontos": [forma[i] for i in (0, 2, 1, 3)]}).status_code, 400)
        self.assertEqual(client.post(rota, json={"pontos": forma, "incluir_condominios": "false"}).status_code, 400)
        ambient = self.client(uid=3)
        self.assertEqual(ambient.post(rota, json={"pontos": forma}).status_code, 403)
        self.assertNotIn(b'data-medida="populacao"', ambient.get("/geovsatt").data)

    def test_trabalhos_agregam_visitas_e_liraa_na_malha_e_preservam_o_recorte(self):
        ciclo = liraa.criar_ciclo(str(self.path), {"ano": 2025, "nome": "Geo de ensaio",
                                                  "inicio": "2025-02-01", "fim": "2025-02-28"})
        with closing(db.connect(str(self.path))) as conn, conn:
            liraa_kobo.ensure_schema(conn)
            outra_localidade = conn.execute("INSERT INTO localidades(nome) VALUES('Outra localidade de ensaio')").lastrowid
            conn.executemany("""
                INSERT INTO visitas(id_visita,kobo_uuid,tipo,data,id_localidade,quarteirao,visita,morador,processado_em)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'Pessoa fictícia', '2026-11-26')
            """, [
                ("geo-1", "geo-1", "TB", "2025-02-01", 1, 1, "Normal"),
                ("geo-2", "geo-2", "TB", "2025-02-03", 1, 1, "Fechado"),
                ("geo-3", "geo-3", "PE", "2025-02-14", 1, 1, "Recuperado"),
                ("geo-4", "geo-4", "TB", "2025-02-16", 1, 999, "Normal"),
                ("geo-5", "geo-5", "TB", "2025-01-31", 1, 1, "Normal"),
                ("geo-6", "geo-6", "PVE", "2025-02-20", outra_localidade, 1, "Normal"),
            ])
            conn.execute("""
                INSERT INTO liraa_visitas(id_ciclo,kobo_uuid,data_visita,id_localidade,localidade_informada,
                    quarteirao,situacao_vinculo,morador,criado_em)
                VALUES (?, 'geo-liraa', '2025-02-28', 1, 'Localidade Ficticia', '0001', 'vinculado',
                    'Pessoa fictícia do LIRAa', '2026-11-26')
            """, (ciclo,))
        superadmin = self.client()
        comum = self.client(uid=2)
        ambiental = self.client(uid=3)
        geometria = box(-49.3012, -25.3012, -49.3008, -25.3008)
        geojson = {"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {"Localidade": "Localidade Ficticia", "id_Q": "0001"},
             "geometry": mapping(geometria)}] * 2}
        self.assertEqual(superadmin.post("/geovsatt/admin/importar", data={
            "nome": "Quarteirões QGIS", "codigo": "quarteiroes-qgis", "grupo": "Território", "fonte": "QGIS de ensaio",
            "geojson": (io.BytesIO(json.dumps(geojson).encode()), "blocos.geojson"),
        }).status_code, 303)
        superadmin.post("/geovsatt/admin/camadas/quarteiroes-qgis", data={
            "nome": "Quarteirões QGIS", "grupo": "Território", "usuarios": ["2"],
        })
        superadmin.post("/geovsatt/admin/camadas/quarteiroes-qgis/versoes/1/publicar")
        codigo = "quarteiroes_trabalhados"
        rota = f"/api/geovsatt/camadas/{codigo}"
        exportar = f"/geovsatt/camadas/{codigo}/exportar"
        periodo = {"inicio": "2025-02-01", "fim": "2025-02-28", "localidade": "1"}
        self.assertEqual(comum.get(rota, query_string=periodo).status_code, 404)
        superadmin.post(f"/geovsatt/admin/camadas/{codigo}", data={
            "nome": "Quarteirões trabalhados", "grupo": "Vigilância", "usuarios": ["2", "3"],
        })
        resposta = comum.get(rota, query_string=periodo)
        self.assertEqual(resposta.status_code, 200, resposta.json)
        self.assertNotIn("Pessoa fictícia", resposta.get_data(as_text=True))
        recorte = resposta.json
        feature, = recorte["features"]
        self.assertTrue(shape(feature["geometry"]).equals(geometria))
        self.assertEqual(recorte["metadata"]["origem_malha"], "Malha cartográfica QGIS")
        self.assertEqual(recorte["metadata"]["registros_no_recorte"], 5)
        self.assertEqual(recorte["metadata"]["registros_sem_malha"], 1)
        props = feature["properties"]
        self.assertEqual((props["chave"], props["atividade"], props["total_registros"]), ("1:1", "Mais de um tipo", 4))
        self.assertEqual((props["visitas_normais"], props["visitas_fechadas"], props["visitas_recuperadas"],
                          props["visitas_outras_situacoes"]), (1, 1, 1, 1))
        self.assertEqual(props["ultimo_registro"], "2025-02-28")
        self.assertIn("LIRAa (1)", props["tipos_registrados"])
        tb = periodo | {"tipo": "TB"}
        self.assertEqual(comum.get(rota, query_string=tb).json["features"][0]["properties"]["total_registros"], 2)
        self.assertEqual(comum.get(rota, query_string=periodo | {"inicio": "2025-02-30"}).status_code, 400)
        self.assertEqual(comum.get(rota, query_string=periodo | {"fim": "2025-01-30"}).status_code, 400)
        self.assertEqual(ambiental.get(rota, query_string=periodo).status_code, 404)
        self.assertEqual(comum.get(f"{exportar}/csv", query_string=tb).status_code, 403)
        rota_offline = "/api/geovsatt/pacote-offline"
        selecao = {"camadas": [codigo], "trabalhos": tb}
        self.assertEqual(comum.post(rota_offline, json=selecao).status_code, 403)
        superadmin.post(f"/geovsatt/admin/camadas/{codigo}", data={
            "nome": "Quarteirões trabalhados", "grupo": "Vigilância", "usuarios": ["2", "3"],
            "usuarios_exportacao": ["2", "3"],
        })
        pacote = comum.post(rota_offline, json=selecao)
        self.assertEqual(pacote.status_code, 200, pacote.json)
        self.assertEqual(pacote.json["dados"][codigo], comum.get(rota, query_string=tb).json)
        historico = pacote.json["historico_trabalhos"]
        self.assertEqual(historico["periodo"], {campo: periodo[campo] for campo in ("inicio", "fim")})
        self.assertEqual(set(historico["malha"]), {"1:1"})
        self.assertEqual({item["tipo"] for item in historico["dias"]}, {"TB", "PE", "PVE", "LIRAA"})
        self.assertEqual(sum(item["total"] for item in historico["dias"]), 6)
        self.assertNotIn("2025-01-31", {item["dia"] for item in historico["dias"]})
        self.assertNotIn("Pessoa fictícia", pacote.get_data(as_text=True))
        self.assertNotIn("geo-1", pacote.get_data(as_text=True))
        self.assertEqual(ambiental.post(rota_offline, json=selecao).status_code, 403)
        for formato in ("csv", "geojson", "kml"):
            download = comum.get(f"{exportar}/{formato}", query_string=tb)
            self.assertEqual(download.status_code, 200)
            self.assertIn("-2025-02-01-2025-02-28", download.headers["Content-Disposition"])
            self.assertNotIn("LIRAa (1)", download.get_data(as_text=True))
            self.assertEqual(ambiental.get(f"{exportar}/{formato}", query_string=tb).status_code, 404)
        download = comum.get(f"{exportar}/geojson", query_string=tb)
        self.assertEqual(download.get_json()["metadata"]["consulta"], tb)
        regras = [{"field": "data_visita", "match": "gte", "value": periodo["inicio"]},
                  {"field": "data_visita", "match": "lte", "value": periodo["fim"]},
                  {"field": "tipo_trabalho", "match": "exact", "value": "TB"},
                  {"field": "localidade_id", "match": "exact", "value": "1"}]
        dados = {"titulo": "Recorte do trabalho", "orientacao": "paisagem", "layout": "inferior",
                 "base": "none", "legenda": True, "centro": [-25.31, -49.30], "zoom": 16,
                 "camadas": [codigo], "filtros": {codigo: regras}}
        composicoes = "/api/geovsatt/composicoes"
        criada = comum.post(composicoes, json=dados)
        self.assertEqual(criada.status_code, 201, criada.json)
        item = f"{composicoes}/{criada.json['id_composicao']}"
        self.assertEqual(comum.get(item).json["configuracao"]["filtros"][codigo], regras)
        self.assertEqual(comum.post(composicoes, json=dados | {"filtros": {codigo: [regras[0], regras[0]]}}).status_code, 400)
        superadmin.post("/geovsatt/admin/camadas/quarteiroes", data={"nome": "Quarteirões", "grupo": "Território"})
        self.assertEqual(comum.get(rota).status_code, 404)
        self.assertEqual(comum.get(item).json["configuracao"]["filtros"], {})

    def test_exportacao_exige_permissao_propria_e_entrega_tres_formatos(self):
        admin = self.client()
        autorizado = self.client(uid=2)
        ambiental = self.client(uid=3)
        registro = {"type": "Feature", "properties": {"nome": "Ponto <QGIS>", "valor": "=HYPERLINK(1)"},
                    "geometry": {"type": "Point", "coordinates": [-49.31, -25.31]}}
        dados = {"type": "FeatureCollection", "features": [registro]}
        pagina = "/geovsatt/admin/camadas/teste-exportacao"
        rota = "/geovsatt/camadas/teste-exportacao/exportar/"
        config = {"nome": "Camada de ensaio", "grupo": "Território", "niveis": "visualizador", "setores": "endemias"}
        self.assertEqual(admin.post("/geovsatt/admin/importar", data={**config, "codigo": "teste-exportacao",
            "fonte": "Cartografia de ensaio", "geojson": (io.BytesIO(json.dumps(dados).encode()), "dados.geojson")}).status_code, 303)
        self.assertEqual(admin.post(pagina + "/versoes/1/publicar").status_code, 303)
        admin.post(pagina, data=config)
        self.assertEqual(autorizado.get("/api/geovsatt/camadas/teste-exportacao").status_code, 200)
        self.assertEqual(autorizado.get(rota + "csv").status_code, 403)
        self.assertNotIn(rota.encode(), autorizado.get("/geovsatt").data)
        admin.post(pagina, data={**config, "usuarios_exportacao": ["2", "3"]})
        self.assertIn(rota.encode(), autorizado.get("/geovsatt").data)
        self.assertEqual(ambiental.get(rota + "geojson").status_code, 404)
        csv = autorizado.get(rota + "csv")
        self.assertEqual(csv.status_code, 200)
        self.assertIn("geovsatt-teste-exportacao.csv", csv.headers["Content-Disposition"])
        self.assertIn("no-store", csv.headers["Cache-Control"])
        self.assertIn("'=HYPERLINK(1);POINT (-49.31 -25.31)", csv.data.decode("utf-8-sig"))
        geojson = autorizado.get(rota + "geojson")
        self.assertEqual(geojson.mimetype, "application/geo+json")
        self.assertEqual(geojson.json["features"], [registro])
        self.assertEqual(geojson.json["metadata"]["fonte"], "Cartografia de ensaio")
        kml = autorizado.get(rota + "kml")
        ns = {"k": "http://www.opengis.net/kml/2.2"}
        raiz = ET.fromstring(kml.data)
        self.assertEqual(raiz.findtext(".//k:Placemark/k:name", namespaces=ns), "Ponto <QGIS>")
        self.assertEqual(raiz.findtext(".//k:Point/k:coordinates", namespaces=ns), "-49.31,-25.31")
        self.assertEqual(admin.get(rota + "shp").status_code, 404)
        admin.post(pagina, data=config)
        self.assertEqual(autorizado.get(rota + "kml").status_code, 403)
        self.assertEqual(db.scalar(str(self.path), "SELECT COUNT(*) FROM auditoria_eventos WHERE acao='geovsatt_camada_exportada'"), 3)

    def test_camadas_reais_busca_e_detalhe_rg(self):
        client = self.client()
        blocks = client.get("/api/geovsatt/camadas/quarteiroes")
        self.assertEqual(blocks.status_code, 200, blocks.json)
        self.assertGreater(len(blocks.json["features"]), 1000)
        self.assertEqual(blocks.json["metadata"]["camada"], "quarteiroes")
        streets = client.get("/api/geovsatt/camadas/logradouros")
        self.assertGreater(len(streets.json["features"]), 2000)
        localities = client.get("/api/geovsatt/camadas/localidades")
        self.assertTrue(localities.json["metadata"]["derivada"])
        self.assertGreater(len(localities.json["features"]), 1)
        summary = client.get("/api/geovsatt/busca?q=Localidade").json["resultados"]
        self.assertTrue(summary)
        detail = client.get("/api/geovsatt/quarteiroes/1/1")
        self.assertEqual(detail.status_code, 200, detail.json)
        self.assertIn("populacao_aproximada", detail.json["resumo"])

    def test_malha_importada_substitui_o_desenho_e_preserva_vinculo_rg(self):
        client = self.client()
        nome = db.scalar(str(self.path), "SELECT nome FROM localidades WHERE id_localidade=1")
        geometria = {"type": "Polygon", "coordinates": [[[-49.3, -25.3], [-49.2, -25.3],
                       [-49.2, -25.25], [-49.3, -25.3]]]}
        for versao, (codigo, props) in enumerate((
            ("quarteiroes-qgis", {"Localidade": nome, "id_Q": "0001", "id_Q_antig": "A"}),
            ("localidades-areas-dispersas", {"nome": nome, "cod_loc": None}),
            ("limite-municipal", {}),
        ), 1):
            dados = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": props,
                     "geometry": geometria}]}
            resposta = client.post("/geovsatt/admin/importar", data={"nome": codigo, "codigo": codigo,
                "grupo": "Território", "fonte": "QGIS sintético",
                "geojson": (io.BytesIO(json.dumps(dados).encode()), f"{codigo}.geojson")})
            self.assertEqual(resposta.status_code, 303)
            self.assertEqual(client.post(f"/geovsatt/admin/camadas/{codigo}/versoes/{versao}/publicar").status_code, 303)
        camadas = {item['id']: item for item in client.get("/api/geovsatt/catalogo").json["camadas"]}
        self.assertNotIn("quarteiroes-qgis", camadas)
        self.assertNotIn("localidades-areas-dispersas", camadas)
        self.assertTrue(camadas["limite-municipal"]["disponivel"])
        quarteirao, = client.get("/api/geovsatt/camadas/quarteiroes").json["features"]
        self.assertEqual(quarteirao["geometry"], geometria)
        self.assertEqual(quarteirao["properties"]["chave"], "1:1")
        self.assertEqual(quarteirao["properties"]["id_Q_antig"], "A")
        localidade, = client.get("/api/geovsatt/camadas/localidades").json["features"]
        self.assertEqual(localidade["geometry"]["type"], "Polygon")
        self.assertEqual(localidade["properties"]["id_localidade"], 1)
        self.assertEqual(client.get("/api/geovsatt/quarteiroes/1/1").status_code, 200)

    def test_localizacao_permitida_apenas_no_mapa_e_na_copia(self):
        client = self.client()
        for url in ("/geovsatt", "/geovsatt/offline"):
            resposta = client.get(url)
            self.assertIn("geolocation=(self)", resposta.headers["Permissions-Policy"])
            self.assertIn(b'geo-localizacao', resposta.data)
        self.assertIn("geolocation=()", client.get("/api/geovsatt/catalogo").headers["Permissions-Policy"])
        self.assertIn("geolocation=()", self.client(self.endemias).get("/mapa").headers["Permissions-Policy"])

    def test_ovitrampa_positiva_no_historico_tem_folha_e_filtro_de_mes(self):
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("""INSERT INTO ovitrampas_armadilhas
                            (ovitrampa_id,localidade,latitude,longitude,atualizado_em)
                            VALUES('historica','Localidade Ficticia',-25.301,-49.301,'2026-11-26')""")
            conn.executemany("""INSERT INTO ovitrampas_leituras
                 (id_leitura,ovitrampa_id,ano,semana,data_coleta,ovos,importado_em)
                 VALUES(?, 'historica', 2026, ?, ?, ?, '2026-11-26')""",
                 (("teste-positiva", 40, "2026-10-07", 8), ("teste-negativa", 45, "2026-11-11", 0)))
        geo_client, end_client = self.client(), self.client(self.endemias)
        geo = geo_client.get("/api/geovsatt/camadas/ovitrampas?periodo=mes&mes=2026-10")
        self.assertEqual(geo.status_code, 200)
        feicao = next(f for f in geo.json["features"] if f["id"] == "historica")
        self.assertEqual(feicao["properties"]["leitura_bloqueio"], "legado:teste-positiva")
        leitura = end_client.get("/api/ovitrampas/armadilhas/historica").json["leituras"]
        self.assertTrue(next(row for row in leitura if row["id_leitura"] == "teste-positiva")["pode_imprimir_bloqueio"])
        url = "/ovitrampas/mapa-bloqueio/legado:teste-positiva"
        self.assertIn(b'Raio de 200 m', end_client.get(url).data)
        self.assertIn(b'Raio de 250 m', end_client.get(url + "?raio=250").data)
        self.assertEqual(end_client.get("/ovitrampas/mapa-bloqueio/legado:teste-negativa").status_code, 404)

    def test_prioridades_de_ovitrampas_usam_a_fila_e_exigem_gestao(self):
        codigo = "ovitrampas_prioridades"
        rota = f"/api/geovsatt/camadas/{codigo}"
        atalho = "/geovsatt/ovitrampas/prioridades"
        instante = "2026-12-09T11:00:00"
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("UPDATE usuarios SET nivel='admin' WHERE id_usuario=2")
            conn.execute("""
                INSERT INTO geovsatt_camadas (codigo,nome,grupo,descricao,configuracao)
                VALUES (?,?, 'Vigilância','Prioridades',?)
            """, (codigo, "Ovitrampas · Prioridades", json.dumps({"usuarios": [3], "niveis": ["admin", "operador"]})))
            conn.execute("INSERT INTO ovitrampas_calendario_grupos (id_grupo,nome,criado_em) VALUES (980,'Geo teste',?)", (instante,))
            conn.execute("INSERT INTO ovitrampas_diarios (id_diario,nome,criado_em) VALUES (980,'Geo teste',?)", (instante,))
            for id_arm, latitude, longitude in (
                ("vermelha", -25.311, -49.31), ("amarela", -25.31, -49.30),
                ("laranja", -25.31, -49.30), ("ausente", -25.311, -49.31),
                ("sem-posicao", None, None),
            ):
                conn.execute("""INSERT INTO ovitrampas_armadilhas
                   (ovitrampa_id,localidade,quarteirao,latitude,longitude,atualizado_em)
                   VALUES (?,'Sede','101',?,?,?)""", (id_arm, latitude, longitude, instante))
            for id_lote, dia, leituras in (
                (980, "2026-12-09", (("vermelha", 78), ("amarela", 10), ("laranja", 32), ("sem-posicao", 15))),
                (981, "2026-12-10", (("vermelha", 0), ("ausente", None))),
            ):
                conn.execute("""
                    INSERT INTO ovitrampas_calendario_eventos (id_evento,data,movimento,id_grupo,ciclo,criado_em)
                    VALUES (?,?,'troca',980,'14',?)
                """, (id_lote, dia, instante))
                conn.execute("""
                    INSERT INTO ovitrampas_laboratorio_lotes (id_lote,id_evento,id_diario,diario_nome,data_movimento,
                        movimento,ciclo,status,concluido_em,criado_em,atualizado_em)
                    VALUES (?,?,980,'Geo teste',?,'troca','14','concluido',?,?,?)
                """, (id_lote, id_lote, dia, instante, instante, instante))
                conn.executemany("""
                    INSERT INTO ovitrampas_laboratorio_itens (id_lote,ovitrampa_id,localidade,ovos,ocorrencia,atualizado_em)
                    VALUES (?,?,'Sede',?,?,?)
                """, [(id_lote, id_arm, ovos or 0, 2 if ovos is None else None, instante if ovos is not None else None)
                      for id_arm, ovos in leituras])

        area = box(-49.301, -25.311, -49.299, -25.309)
        malha = {"type": "FeatureCollection", "features": [
            {"type": "Feature", "geometry": mapping(area),
             "properties": {"Localidade_nome": "Sede", "id_quart": "0101"}},
            {"type": "Feature", "geometry": mapping(box(-49.34, -25.32, -49.33, -25.31)),
             "properties": {"Localidade_nome": "Outra", "id_quart": "0101"}},
        ]}
        operador = self.client(uid=3)
        self.assertNotIn(codigo, {item["id"] for item in operador.get("/api/geovsatt/catalogo").json["camadas"]})
        self.assertEqual(operador.get(rota).status_code, 404)
        self.assertEqual(operador.get(atalho).status_code, 404)
        login = self.geo.test_client().get(atalho)
        self.assertEqual(parse_qs(urlsplit(login.location).query)["next"], [atalho])
        with (
            patch.object(geovsatt, "malha_bloqueios", return_value=malha),
            patch.object(ovitrampas_risco, "date", wraps=date) as relogio,
        ):
            relogio.today.return_value = date(2026, 12, 11)
            for uid in (1, 2):
                with self.subTest(uid=uid):
                    client = self.client(uid=uid)
                    catalogo = {item["id"]: item for item in client.get("/api/geovsatt/catalogo").json["camadas"]}
                    self.assertIn(codigo, catalogo)
                    self.assertIn("ovitrampas_bloqueios", catalogo)
                    self.assertFalse(catalogo[codigo]["pode_exportar"])
                    tela = client.get(atalho)
                    self.assertEqual(tela.status_code, 200)
                    self.assertRegex(tela.data, rb'data-layer="ovitrampas_prioridades"[^>]*\bchecked\b')
                    tela_risco = self.client(self.endemias, uid=uid).get("/ovitrampas?aba=risco")
                    self.assertIn(f'href="http://localhost:5005{atalho}"'.encode(), tela_risco.data)
                    self.assertEqual(client.get(f"/geovsatt/camadas/{codigo}/exportar/geojson").status_code, 403)
                    resposta = client.get(rota)
                    self.assertEqual(resposta.status_code, 200)
                    self.assertEqual(resposta.json["metadata"]["pendencias_sem_posicao"], 1)
                    pontos = {f["id"]: f["properties"] for f in resposta.json["features"]}
                    self.assertEqual(pontos["vermelha"]["faixa_atual"], "Negativo")
                    self.assertEqual(pontos["vermelha"]["prioridade"], "Alto")
                    self.assertEqual(pontos["vermelha"]["abrangencia"], "Raio de 200 m")
                    self.assertTrue(shape(pontos["vermelha"]["area_acao"]).covers(shape({
                        "type": "Point", "coordinates": [-49.31, -25.311],
                    })))
                    for nome in ("amarela", "laranja"):
                        self.assertTrue(shape(pontos[nome]["area_acao"]).equals(area))
                    self.assertEqual(pontos["ausente"]["prioridade"], "Sem leitura")
                    self.assertEqual(pontos["ausente"]["situacao_acao"], "Sem ação pendente")
            relogio.today.return_value = date(2027, 1, 1)
            pontos = self.client().get(rota).json["features"]
            self.assertTrue(all(f["properties"]["situacao_acao"] == "Sem ação pendente" for f in pontos))

    def test_dengue_sync_isolada_retem_conflitos_e_protege_camadas_e_folha(self):
        _, bloco = self._malha_vigilancia()
        lon, lat = bloco.centroid.x, bloco.centroid.y
        cabe = ["DATA NOTIFICAÇÃO", "Nº NOTIFICAÇÃO", "NOME", "ENDEREÇO", "RESULTADO", "DATA BLOQUEIO",
                "LATITUDE", "LONGITUDE"]
        abas = {"2025": [cabe, ["12/10/2025", "9001", "Nome sintético", "", "Negativo"]],
                "2026": [cabe, ["01/06/2026", "112", "Sigiloso", "Rua fora do RG, 57", "Positivo", "01/06/2026", f"{lat},", lon],
                          ["01/06/2026", "113", "Sigiloso", "Rua Ficticia, 10", "", "", lat, lon],
                          ["01/06/2026", "113", "Sigiloso", "Rua Ficticia, 12", "", "", lat, lon]]}
        for _ in range(2):
            estado = geovsatt_dengue.sincronizar(str(self.path), {}, carregar=lambda _: abas)
            self.assertEqual(estado["total"], 3)
        with self.assertRaises(ValueError):
            geovsatt_dengue.sincronizar(str(self.path), {}, carregar=lambda _: {"2026": abas["2026"]})
        self.assertEqual(geovsatt_dengue.estado(str(self.path)), estado)
        cliente = self.client()
        resp = cliente.get("/api/geovsatt/camadas/dengue")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([f["id"] for f in resp.json["features"]], ["2026:112"])
        self.assertEqual(resp.json["features"][0]["geometry"]["coordinates"], [lon, lat])
        self.assertEqual(resp.json["features"][0]["properties"]["fonte_coordenadas"], "Google Sheets")
        endemias = self.client(self.endemias)
        pacientes = endemias.get("/pacientes-dengue?ano=2026&aba=notificacoes")
        self.assertIn(b"Imprimir mapa de bloqueio", pacientes.data)
        self.assertNotIn(b"9001", pacientes.data)
        historico = endemias.get("/pacientes-dengue?ano=2025&aba=notificacoes")
        self.assertIn(b"9001", historico.data)
        self.assertNotIn(b"Imprimir mapa de bloqueio", historico.data)
        self.assertEqual(cliente.get("/geovsatt/dengue/2025:9001/mapa-bloqueio").status_code, 404)
        self.assertEqual(self.client(self.endemias, uid=3).get("/pacientes-dengue").status_code, 403)
        self.assertEqual(self.client(self.endemias, uid=2).get("/pacientes-dengue").status_code, 404)
        folha = endemias.get("/pacientes-dengue/2026:112/mapa-bloqueio")
        self.assertIn(b"Raio de 200 m", folha.data)
        self.assertNotIn(b"Sem visita registrada", folha.data)
        self.assertNotIn(b'"execucao"', folha.data)
        self.assertNotIn(b'Sigiloso', resp.data)
        dados_admin = "/geovsatt/admin/camadas?aba=dengue"
        self.assertIn(b'Notifica', cliente.get(dados_admin).data)
        self.assertEqual(cliente.get("/geovsatt/dengue").location, dados_admin)
        self.assertEqual(self.client(uid=3).get(dados_admin).status_code, 403)
        self.assertNotIn(b'Notifica\xc3\xa7\xc3\xb5es de dengue e pend\xc3\xaancias', cliente.get("/geovsatt").data)
        self.assertIn(b'Raio de 200 m', cliente.get("/geovsatt/dengue/2026:112/mapa-bloqueio").data)
        self.assertEqual(cliente.get("/geovsatt/dengue/2026:113/mapa-bloqueio").status_code, 404)
        self.assertEqual(self.client(uid=3).get("/geovsatt/dengue/2026:112/mapa-bloqueio").status_code, 404)
        self.assertEqual(cliente.post("/api/geovsatt/pacote-offline", json={"camadas": ["dengue"]}).status_code, 403)

    def test_ficha_dengue_interna_cria_edita_e_protege_dados_pessoais(self):
        self._malha_vigilancia()
        endemias = self.client(self.endemias)
        url = "/pacientes-dengue/novo"
        self.assertEqual(endemias.get(url).status_code, 200)
        self.assertEqual(self.client().get(url).status_code, 404)
        dados = {"nome": "Paciente sintético reservado", "notificacao": "82345",
                 "data_notificacao": "2026-03-01", "resultado": "Confirmado",
                 "latitude": "-25.31", "longitude": "-49.31", "endereco": "Rua de teste"}
        resposta = endemias.post(url, data=dados)
        self.assertEqual(resposta.status_code, 303)
        ficha_url = resposta.location
        self.assertIn(dados["nome"].encode(), endemias.get(ficha_url).data)
        self.assertEqual(endemias.post(url, data=dados).status_code, 400)
        self.assertEqual(endemias.post(ficha_url, data=dados | {"revisao": "1", "resultado": "Descartado"}).status_code, 303)
        self.assertEqual(endemias.post(ficha_url, data=dados | {"revisao": "1"}).status_code, 400)
        self.assertIn(dados["nome"].encode(), endemias.get("/pacientes-dengue?ano=2026&aba=notificacoes").data)
        mapa = self.client().get("/api/geovsatt/camadas/dengue")
        self.assertEqual(mapa.status_code, 200)
        self.assertNotIn(dados["nome"].encode(), mapa.data)
        self.assertEqual(mapa.json["features"][0]["properties"]["situacao"], "Negativo ou descartado")

    def test_carga_dengue_preserva_duas_fichas_com_numero_repetido(self):
        campos = list(pacientes_dengue.CAMPOS_CSV.values())
        arquivo = io.StringIO()
        escritor = csv.DictWriter(arquivo, fieldnames=campos)
        escritor.writeheader()
        for nome in ("Sintético A", "Sintético B"):
            escritor.writerow({"no notificacao": "9876", "nome": nome,
                               "data notificacao": "02/01/2026", "bloqueio": "6- REALIZADO",
                               "coleta sorologia": "data inválida"})
        arquivo.seek(0)
        registros = pacientes_dengue.ler_geral(arquivo)
        with closing(db.connect(str(self.path))) as conn:
            geovsatt_enderecos.ensure_schema(conn)
            conn.execute("""INSERT INTO geovsatt_dengue (chave, ano, notificacao, conflito)
                            VALUES ('2026:9876', 2026, '9876', 1)""")
            conn.commit()
            self.assertEqual(pacientes_dengue.importar(conn, registros), 2)
            conn.commit()
            self.assertEqual(pacientes_dengue.importar(conn, registros), 0)
            conn.commit()
            casos = geovsatt_dengue.casos(str(self.path))
            self.assertEqual(len(casos), 2)
            self.assertTrue(all(caso["conflito"] and "nome" not in caso for caso in casos))
            ficha = pacientes_dengue.ficha(conn, casos[0]["chave"])
            self.assertTrue(ficha["numero_repetido"])
            self.assertIn("Bloqueio realizado sem data", ficha["revisar_importacao"])
            self.assertIn("Data da coleta inválida", ficha["revisar_importacao"])

    def test_portal_epidemiologia_restringe_conta_no_servidor(self):
        self._malha_vigilancia()
        target = str(self.path)
        senha = "Senha-de-teste-934"
        uid = usuarios.criar(target, {"nome": "Epidemiologia fictícia", "usuario": "epificha",
                             "senha": senha, "somente_epidemiologia": "1"}, actor_id=1)
        client = self.endemias.test_client()
        login = "/vigilancia-epidemiologica/login"
        self.assertEqual(client.get(login).status_code, 200)
        dados_login = {"usuario": "epificha", "senha": senha}
        self.assertEqual(client.post("/login", data=dados_login).location, login)
        self.assertEqual(client.post(login + "?next=/admin/usuarios", data=dados_login).location, "/pacientes-dengue")
        portal = client.get("/pacientes-dengue?ano=2026")
        self.assertEqual(portal.status_code, 200)
        self.assertIn(b'Minha senha', portal.data)
        self.assertNotIn(b'Ajuda do sistema', portal.data)
        for rota in ("/relatorio-agente", "/admin/usuarios", "/api/geovsatt/catalogo", "/api/presenca",
                     "/geovsatt/dengue/1/mapa-bloqueio", "/pacientes-dengue/padronizar-ubs"):
            self.assertEqual(client.get(rota).status_code, 403, rota)
        self.assertEqual(client.post("/admin/usuarios/criar", data={}).status_code, 403)
        dados = {"nome": "Paciente fictício", "notificacao": "195",
                 "data_notificacao": "2026-11-02", "resultado": "Confirmado",
                 "latitude": "-25.31", "longitude": "-49.31", "endereco": "Rua de teste"}
        resposta = client.post("/pacientes-dengue/novo", data=dados)
        self.assertEqual(resposta.status_code, 303)
        ficha = resposta.location
        mapa = ficha.replace("/ficha", "/mapa-bloqueio")
        self.assertEqual(client.get(mapa).status_code, 200)
        self.assertEqual(client.post(ficha, data=dados | {"revisao": "1", "bloqueio": "Realizado"}).status_code, 303)
        self.assertIn(b'Paciente fict', client.get("/pacientes-dengue?ano=2026&aba=bloqueios").data)
        cookie = client.get_cookie(self.endemias.config["SESSION_COOKIE_NAME"])
        self.assertEqual(client.post("/logout").location, login)
        client.set_cookie(cookie.key, cookie.value)
        self.assertEqual(client.get("/pacientes-dengue").status_code, 302)
        self.assertEqual(client.post(login, data=dados_login).status_code, 302)
        usuarios.editar(target, uid, "ativo", "0", usuario_atual_id=1)
        self.assertEqual(client.get("/pacientes-dengue").status_code, 302)
        with closing(db.connect(target)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM usuarios_sessoes WHERE usuario_id=?", (uid,)).fetchone()[0], 0)

    def test_ubs_dengue_previa_preserva_edicao_posterior(self):
        target = str(self.path)
        self.assertEqual(pacientes_dengue.ubs_canonica("ubs grasiela"), "UBS Graziela")
        self.assertEqual(pacientes_dengue.ubs_canonica("Sem correspondência"), "")
        caso = {"conflito": False, "cadastro_interno": True, "centro": (1, 2),
                "unidade": "UBS Roma", "localidade": "Sede"}
        self.assertIn("UBS de referência difere da localidade", pacientes_dengue.pendencias(caso, {}))
        self.assertEqual(pacientes_dengue.pendencias(caso, {"ubs_divergencia_confirmada": 1}), [])
        with closing(db.connect(target)) as conn:
            geovsatt_enderecos.ensure_schema(conn)
            conn.executemany("""INSERT INTO pacientes_dengue
                (chave,ano,notificacao,nome,data_notificacao,unidade,importado) VALUES (?,?,?,?,?,?,1)""", (
                ("a", 2026, "1", "Teste", "2026-01-01", "ubs grasiela"),
                ("b", 2026, "2", "Teste", "2026-01-02", "ubs sede"),
                ("c", 2026, "3", "Teste", "2026-01-03", "Ignorada"),
            ))
            conn.commit()
        client = self.client(self.endemias)
        url = "/pacientes-dengue/padronizar-ubs"
        previa = client.get(url)
        self.assertEqual(previa.status_code, 200)
        assinatura = re.search(rb'name="previa" value="([^"]+)"', previa.data).group(1).decode()
        with closing(db.connect(target)) as conn:
            conn.execute("UPDATE pacientes_dengue SET unidade='UBS Roma', revisao=2 WHERE chave='b'")
            conn.commit()
        self.assertEqual(client.post(url, data={"previa": assinatura}).status_code, 303)
        with closing(db.connect(target)) as conn:
            self.assertEqual([r[0] for r in conn.execute("SELECT unidade FROM pacientes_dengue ORDER BY chave")],
                             ["UBS Graziela", "UBS Roma", "Ignorada"])


    def test_dengue_identidade_importada_pode_ser_restaurada(self):
        target = str(self.path)
        client = self.client(self.endemias)
        base = dict(notificacao="99", nome="Ficha fictícia", data_notificacao="2026-03-01")
        with closing(db.connect(target)) as conn:
            geovsatt_enderecos.ensure_schema(conn)
            conn.execute("""INSERT INTO geovsatt_dengue (chave,ano,notificacao)
                            VALUES ('2026:99',2026,'99'), ('2026:97',2026,'97')""")
            conn.commit()
            pacientes_dengue.importar(conn, [base | dict(
                ano=2026, importado=1, notificacao_origem="99")])
            conn.commit()
        url = "/pacientes-dengue/2026:99/ficha"
        self.assertEqual(client.post(url, data=base | dict(notificacao="98", revisao="1")).status_code, 303)
        self.assertEqual(client.post(url, data=base | dict(revisao="2")).status_code, 303)
        self.assertEqual(client.post(url, data=base | dict(notificacao="97", revisao="3")).status_code, 400)
        self.assertEqual(client.post(url, data=base | dict(data_notificacao="2025-03-01", revisao="3")).status_code, 303)
        casos = geovsatt_dengue.casos(target, "2026:99")
        self.assertEqual([(row["ano"], row["cadastro_interno"]) for row in casos], [(2025, 1)])
        self.assertEqual(client.post(url, data=base | dict(revisao="4")).status_code, 303)

    def test_dengue_edicao_parcial_preserva_campos_e_aceita_limpeza_explicita(self):
        client = self.client(self.endemias)
        dados = dict(nome="Ficha fictícia", notificacao="123", data_notificacao="2026-03-01",
                     resultado="Confirmado", latitude="-25.31", longitude="-49.31",
                     id_localidade="1", unidade="UBS Roma", observacoes="Acompanhar")
        url = client.post("/pacientes-dengue/novo", data=dados).location
        edicao = {campo: dados[campo] for campo in ("notificacao", "data_notificacao")}
        edicao.update(nome="Ficha revista", revisao="1")
        self.assertEqual(client.post(url, data=edicao).status_code, 303)
        with closing(db.connect(str(self.path))) as conn:
            row = conn.execute("SELECT * FROM pacientes_dengue").fetchone()
            self.assertEqual((row["resultado"], row["observacoes"], row["id_localidade"],
                              row["unidade"], row["latitude"]),
                             ("Confirmado", "Acompanhar", 1, "UBS Roma", -25.31))
        self.assertEqual(client.post(url, data={"observacoes": "", "revisao": "1"}).status_code, 400)
        self.assertEqual(client.post(url, data={"nome": "", "observacoes": "", "revisao": "2"}).status_code, 400)
        self.assertEqual(client.post(url, data={"latitude": "", "revisao": "2"}).status_code, 400)
        self.assertEqual(client.post(url, data={"observacoes": "", "revisao": "2"}).status_code, 303)
        with closing(db.connect(str(self.path))) as conn:
            row = conn.execute("SELECT nome,observacoes,revisao FROM pacientes_dengue").fetchone()
            self.assertEqual(tuple(row), ("Ficha revista", "", 3))

    def test_dengue_origem_sem_espelho_e_duplicatas(self):
        target = str(self.path)
        client = self.client(self.endemias)
        base = dict(ano=2026, notificacao="59", data_notificacao="2026-04-01",
                    notificacao_origem="59", importado=1, nome="Caso fictício")
        with closing(db.connect(target)) as conn:
            self.assertEqual(pacientes_dengue.importar(conn, [
                base, base | dict(nome="Outro caso"), base | dict(notificacao="60", notificacao_origem="60"),
            ]), 3)
            conn.commit()
        casos = geovsatt_dengue.casos(target)
        repetidos = [c for c in casos if c["notificacao"] == "59"]
        self.assertEqual(len(repetidos), 2)
        self.assertTrue(all(c["conflito"] for c in repetidos))
        unico = next(c for c in casos if c["notificacao"] == "60")
        url = f"/pacientes-dengue/{unico['chave']}/ficha"
        self.assertEqual(client.post(url, data=dict(notificacao="61", revisao="1")).status_code, 303)
        self.assertEqual(client.post(url, data=dict(notificacao="60", revisao="2")).status_code, 303)
        url = f"/pacientes-dengue/{repetidos[0]['chave']}/ficha"
        self.assertEqual(client.post(url, data=dict(notificacao="58", revisao="1")).status_code, 303)
        self.assertEqual(client.post(url, data=dict(notificacao="59", revisao="2")).status_code, 400)
        self.assertEqual(len(geovsatt_dengue.casos(target)), 3)



    def test_dengue_busca_com_zeros_encontra_numero_exato(self):
        client = self.client(self.endemias)
        for numero, nome in (("00123", "Caso alfa"), ("1234", "Caso beta"), ("9123", "Caso gama")):
            r = client.post("/pacientes-dengue/novo", data=dict(
                notificacao=numero, nome=nome, data_notificacao="2026-03-01"))
            self.assertEqual(r.status_code, 303)
        lista = "/pacientes-dengue?ano=2026&aba=notificacoes&notificacao="
        resultado = client.get(lista + "00123").text
        self.assertIn("Caso alfa", resultado)
        self.assertNotIn("Caso beta", resultado)
        self.assertNotIn("Caso gama", resultado)
        self.assertIn("Caso beta", client.get(lista + "123").text)
        self.assertIn("Caso gama", client.get(lista + "123").text)
        self.assertNotIn("Caso alfa", client.get(lista + "texto").text)

    def test_dengue_nascimento_posterior_em_ficha_nova_e_legada(self):
        client = self.client(self.endemias)
        base = dict(nome="Caso fictício", notificacao="50", data_notificacao="2026-01-02")
        self.assertEqual(client.post("/pacientes-dengue/novo",
                                     data=base | dict(nascimento="2026-01-03")).status_code, 400)
        url = client.post("/pacientes-dengue/novo", data=base | dict(nascimento="2026-01-02")).location
        self.assertEqual(client.post(url, data=dict(revisao="1", data_notificacao="2026-01-01")).status_code, 400)
        with closing(db.connect(str(self.path))) as conn:
            conn.execute("UPDATE pacientes_dengue SET nascimento='2026-01-03'")
            conn.commit()
        aviso = "Nascimento posterior à data da notificação"
        self.assertIn(aviso, client.get(url).text)
        self.assertIn(aviso, client.get("/pacientes-dengue?ano=2026&aba=pendencias").text)
        self.assertEqual(client.post(url, data=base | dict(
            revisao="1", nascimento="2026-01-03", observacoes="Revisado")).status_code, 303)
        self.assertEqual(client.post(url, data=dict(revisao="2", nascimento="2026-01-04")).status_code, 400)
        self.assertEqual(client.post(url, data=dict(revisao="2", nascimento="2026-01-01")).status_code, 303)
        self.assertNotIn(aviso, client.get(url).text)

    def test_dengue_abertura_salvamento_e_volta_preservam_filtros_locais(self):
        client = self.client(self.endemias)
        base = dict(nome="Caso fictício", notificacao="59", data_notificacao="2026-03-01",
                    resultado="Confirmado", unidade="UBS Roma", bloqueio="Realizado",
                    data_bloqueio="2026-03-02", id_localidade="1")
        ficha = client.post("/pacientes-dengue/novo", data=base).location
        filtros = dict(aba="bloqueios", ano="2026", notificacao="59", unidade="UBS Roma",
                       localidade="Localidade Ficticia", inicio="2026-03-01", fim="2026-03-31",
                       bloqueio_de="2026-03-01", bloqueio_ate="2026-03-31", bloqueio="Realizado",
                       resultado="Positivo ou confirmado")
        from urllib.parse import urlencode
        lista = "/pacientes-dengue?" + urlencode(filtros)
        pagina = client.get(lista)
        self.assertEqual(pagina.status_code, 200)
        abrir = re.search(r'href="([^"]+)">Abrir ficha', pagina.text).group(1).replace("&amp;", "&")
        self.assertEqual(urlsplit(abrir).path, ficha)
        esperado = {k: [v] for k, v in filtros.items()}
        self.assertEqual(parse_qs(urlsplit(abrir).query), esperado)
        erro = client.post(abrir, data=dict(revisao="1", nome=""))
        self.assertEqual(erro.status_code, 400)
        salvo = client.post(abrir, data=dict(revisao="1", observacoes="Revisada"))
        self.assertEqual(salvo.status_code, 303)
        self.assertEqual(parse_qs(urlsplit(salvo.location).query), esperado)
        tela = client.get(salvo.location + "&next=https://example.invalid&redirect=//example.invalid")
        voltar = re.search(r'href="([^"]+)">Voltar às notificações', tela.text).group(1).replace("&amp;", "&")
        self.assertEqual(urlsplit(voltar).path, "/pacientes-dengue")
        self.assertFalse(urlsplit(voltar).netloc)
        self.assertEqual(parse_qs(urlsplit(voltar).query), esperado)



    def test_dengue_pendencias_de_resultado_e_bloqueio_sem_contagem_duplicada(self):
        client = self.client(self.endemias)
        senha = "Senha-sintetica-958!"
        usuarios.criar(str(self.path), dict(nome="VE fictícia", usuario="veresultado",
                       senha=senha, somente_epidemiologia="1"), actor_id=1)
        ve = self.endemias.test_client()
        self.assertEqual(ve.post("/vigilancia-epidemiologica/login",
                                data=dict(usuario="veresultado", senha=senha)).status_code, 302)
        self._malha_vigilancia()
        with closing(db.connect(str(self.path))) as conn:
            geovsatt_enderecos.ensure_schema(conn)
            conn.execute("""INSERT INTO geovsatt_dengue(chave,ano,notificacao,resultado,data_notificacao)
                            VALUES ('2025:91',2025,'91','Incerto','2025-03-01')""")
            conn.commit()
        dados = dict(nome="Dupla pendência", notificacao="11", data_notificacao="2026-03-01",
                     resultado="Indefinido", bloqueio="Realizado", unidade="UBS Roma",
                     latitude="-25.31", longitude="-49.31")
        ficha = ve.post("/pacientes-dengue/novo", data=dados).location
        for numero, resultado, data_bloqueio in (("12", "Confirmado", "2026-03-02"),
                                                  ("13", "Descartado", "2026-04-02")):
            self.assertEqual(client.post("/pacientes-dengue/novo", data=dados | dict(
                nome=f"Ficha {numero}", notificacao=numero, resultado=resultado,
                data_bloqueio=data_bloqueio)).status_code, 303)
        base = "/pacientes-dengue?ano=2026"
        for perfil in (client, ve):
            with self.subTest(perfil=perfil):
                painel = perfil.get(base).text
                for card, total in (("Notificações", 3), ("Em investigação", 0),
                                    ("Confirmados", 1), ("Resultado a revisar", 1), ("Para revisão", 1)):
                    self.assertIn(f"<span>{card}</span><strong>{total}</strong>", painel)
                pendencias = perfil.get(base + "&aba=pendencias").text.split("<tbody>")[1].split("</tbody>")[0]
                self.assertEqual(pendencias.count("<tr>"), 1)
                self.assertIn("<li>Resultado a revisar</li>", pendencias)
                self.assertIn("<li>Bloqueio realizado sem data", pendencias)
                revisao = perfil.get(base + "&aba=notificacoes&resultado=Resultado+a+revisar").text
                self.assertIn("1 registros", revisao)
                self.assertIn("Dupla pendência", revisao)
                descartados = perfil.get(base + "&aba=notificacoes&resultado=Negativo+ou+descartado").text
                self.assertIn("1 registros", descartados)
                self.assertNotIn("Dupla pendência", descartados)
                historico = perfil.get("/pacientes-dengue?ano=2025&aba=pendencias").text
                self.assertIn("<li>Resultado a revisar</li>", historico)
                bloqueios = perfil.get(base + "&aba=bloqueios&bloqueio=Realizado"
                                       "&bloqueio_de=2026-03-01&bloqueio_ate=2026-03-31").text
                self.assertIn("1 registros", bloqueios)
                self.assertNotIn("Dupla pendência", bloqueios)
                self.assertIn("1 bloqueio realizado sem data", bloqueios)
                self.assertIn("Fora do total de bloqueios no período", bloqueios)
                sem_data = perfil.get(base + "&aba=bloqueios&notificacao=11").text
                self.assertIn("Dupla pendência", sem_data)
                self.assertIn("Bloqueio realizado sem data", perfil.get(ficha).text)
        self.assertEqual(self.client(self.endemias, uid=2).get(base).status_code, 404)
        self.assertEqual(ve.post(ficha, data=dict(revisao="1", data_bloqueio="2026-03-03")).status_code, 303)
        self.assertNotIn("Bloqueio realizado sem data", ve.get(ficha).text)

    def test_dengue_aviso_importado_de_bloqueio_reflete_a_ficha_atual(self):
        client = self.client(self.endemias)
        alvo = str(self.path)
        dados = dict(nome="Importado fictício", notificacao="44", notificacao_origem="44",
                     data_notificacao="2026-03-01", ano=2026, importado=1, bloqueio="Realizado",
                     revisar_importacao="Bloqueio realizado sem data\nColeta inválida")
        with closing(db.connect(alvo)) as conn:
            pacientes_dengue.importar(conn, [dados])
            conn.commit()
        url = "/pacientes-dengue/2026:44/ficha"
        self.assertEqual(client.get(url).text.count("Bloqueio realizado sem data"), 1)
        self.assertEqual(client.post(url, data=dict(revisao="1", observacoes="Revisado")).status_code, 303)
        self.assertEqual(client.post(url, data=dict(revisao="2", data_bloqueio="2026-03-04")).status_code, 303)
        self.assertNotIn("Bloqueio realizado sem data", client.get(url).text)
        self.assertIn("Coleta inválida", client.get(url).text)
        pendencias = client.get("/pacientes-dengue?ano=2026&aba=pendencias").text
        self.assertNotIn("Bloqueio realizado sem data", pendencias)
        self.assertIn("Coleta inválida", pendencias)



    def test_dengue_colisao_manual_espelho_preserva_origens_e_filtros(self):
        client = self.client(self.endemias)
        target = str(self.path)
        cabecalho = ["Data notificação", "Nº notificação", "Endereço", "Resultado"]
        abas = {"2025": [cabecalho, ["01/12/2025", "70", "", ""]],
                "2026": [cabecalho, ["04/03/2026", "77", "", "Descartado"],
                         ["04/03/2026", "78", "", "Confirmado"]]}
        base = dict(nome="Ficha manual fictícia", notificacao="77", data_notificacao="2026-03-01",
                    resultado="Confirmado")
        criar = "/pacientes-dengue/novo"
        ficha = client.post(criar, data=base).location
        self.assertTrue(ficha)
        geovsatt_dengue.sincronizar(target, {}, carregar=lambda _: abas)
        self.assertEqual(client.post(criar, data=base | {"notificacao": "78"}).status_code, 400)
        self.assertEqual(client.post(ficha, data=dict(revisao="1", notificacao="78")).status_code, 400)
        casos = geovsatt_dengue.casos(target)
        colisoes = [c for c in casos if c["identidade_a_revisar"]]
        self.assertEqual({(c["chave"], c["resultado"]) for c in colisoes},
                         {("2026:77", "Descartado"), (ficha.split("/")[-2], "Confirmado")})
        self.assertTrue(geovsatt_dengue.casos(target, "2026:77")[0]["identidade_a_revisar"])
        lista = "/pacientes-dengue?ano=2026"
        painel = client.get(lista).text
        self.assertIn("<span>Registros de notificação</span><strong>3</strong>", painel)
        self.assertRegex(painel, r"1 grupo\s+e 2 registros deste recorte")
        pendencias = client.get(lista + "&aba=pendencias&notificacao=00077").text
        self.assertEqual(pendencias.count("<li>Identidade a revisar</li>"), 2)
        self.assertIn("Ficha manual", pendencias)
        self.assertIn("Espelho histórico", pendencias)
        self.assertEqual(self.client(self.endemias, uid=2).get(lista + "&aba=pendencias").status_code, 404)
        recorte = client.get(lista + "&aba=pendencias&inicio=2026-03-03").text
        self.assertRegex(recorte, r"1 grupo\s+e 1 registro deste recorte")
        self.assertNotIn("Ficha manual fictícia", recorte)
        self.assertEqual(client.post(ficha, data=dict(revisao="1", data_notificacao="2025-03-01")).status_code, 303)
        self.assertFalse(any(c["identidade_a_revisar"] for c in geovsatt_dengue.casos(target)))
        self.assertEqual(client.post(ficha, data=dict(revisao="2", data_notificacao="2026-03-01",
                                                     notificacao="79")).status_code, 303)
        self.assertFalse(any(c["identidade_a_revisar"] for c in geovsatt_dengue.casos(target)))
        self.assertEqual(client.post(ficha, data=dict(revisao="3", notificacao="77")).status_code, 400)

    def test_dengue_confirmacao_ubs_csrf_e_revisao(self):
        self.endemias.config["WTF_CSRF_ENABLED"] = True
        with closing(db.connect(str(self.path))) as conn:
            conn.execute("UPDATE localidades SET nome='Sede' WHERE id_localidade=1")
            conn.commit()
        client = self.client(self.endemias)
        novo = "/pacientes-dengue/novo"
        def token(url):
            return re.search(r'name="csrf_token"[^>]*value="([^"]+)"', client.get(url).text).group(1)
        def confirmada():
            with closing(db.connect(str(self.path))) as conn:
                return conn.execute("SELECT ubs_divergencia_confirmada FROM pacientes_dengue").fetchone()[0]
        dados = dict(nome="Ficha fictícia", notificacao="147", data_notificacao="2026-03-01",
                     id_localidade="1", unidade="UBS Roma")
        self.assertEqual(client.post(novo, data=dados).status_code, 400)
        from werkzeug.datastructures import MultiDict
        r = client.post(novo, data=MultiDict([
            *dados.items(), ("csrf_token", token(novo)),
            ("ubs_divergencia_confirmada", "1"), ("ubs_divergencia_confirmada", "0"),
        ]))
        self.assertEqual(r.status_code, 303)
        self.assertEqual(confirmada(), 1)
        ficha = r.location
        csrf = token(ficha)
        self.assertEqual(client.post(ficha, data=dict(revisao="1", csrf_token=csrf,
                                                     observacoes="Edição parcial")).status_code, 303)
        self.assertEqual(confirmada(), 1)
        self.assertEqual(client.post(ficha, data=dict(revisao="1", csrf_token=csrf,
                                                     ubs_divergencia_confirmada="0")).status_code, 400)
        self.assertEqual(confirmada(), 1)
        self.assertEqual(client.post(ficha, data=dict(revisao="2", csrf_token=csrf,
                                                     ubs_divergencia_confirmada="0")).status_code, 303)
        self.assertEqual(confirmada(), 0)
        self.endemias.config["WTF_CSRF_ENABLED"] = False


    def test_dengue_notificacoes_exibem_detalhes_apenas_para_gestao_e_ve(self):
        gestor = self.client(self.endemias)
        dados = dict(notificacao="721", nome="Paciente de teste", data_notificacao="2026-03-01",
                     endereco="Rua de exemplo, 55", origem="Unidade notificadora fictícia",
                     resultado="Confirmado", sintomas="2026-02-27",
                     realizou_coleta="Sim", data_coleta="2026-03-04",
                     criterio="Laboratorial", contaminacao="Autóctone",
                     celular="41999999990", observacoes="Observação reservada de teste")
        resposta = gestor.post("/pacientes-dengue/novo", data=dados)
        self.assertEqual(resposta.status_code, 303)
        lista = "/pacientes-dengue?ano=2026&aba=notificacoes"
        senha = "Somente-Ensaio-973!"
        usuarios.criar(str(self.path), dict(nome="VE de teste", usuario="vevisu",
                       senha=senha, somente_epidemiologia="1"), actor_id=1)
        ve = self.endemias.test_client()
        self.assertEqual(ve.post("/vigilancia-epidemiologica/login", data=dict(
            usuario="vevisu", senha=senha)).location, "/pacientes-dengue")
        detalhes = ("Rua de exemplo, 55", "Unidade notificadora fictícia",
                    "2026-03-04", "2026-02-27", "Laboratorial", "Autóctone")
        for client in (gestor, ve):
            pagina = client.get(lista)
            self.assertEqual(pagina.status_code, 200)
            for detalhe in detalhes:
                self.assertIn(detalhe, pagina.text)
            self.assertNotIn(dados["celular"], pagina.text)
            self.assertNotIn(dados["observacoes"], pagina.text)
        pendencias = gestor.get(lista.replace("notificacoes", "pendencias")).text
        self.assertNotIn(dados["endereco"], pendencias)
        self.assertNotIn(dados["data_coleta"], pendencias)

        admin_geo = self.client()
        self.assertEqual(admin_geo.post("/geovsatt/admin/camadas/dengue", data=dict(
            nome="Dengue", grupo="Vigilância", usuarios="2")).status_code, 303)
        leitor = self.client(self.endemias, uid=2)
        leitura = leitor.get(lista)
        self.assertEqual(leitura.status_code, 200)
        self.assertIn("721", leitura.text)
        for detalhe in (*detalhes, dados["nome"], "Abrir ficha"):
            self.assertNotIn(detalhe, leitura.text)
        self.assertEqual(leitor.get(resposta.location).status_code, 403)


    def _malha_vigilancia(self):
        area = box(-49.32, -25.32, -49.30, -25.30)
        base = {"type": "FeatureCollection", "features": [{"type": "Feature",
            "properties": {"Localidade": "1", "Localidade_nome": "Localidade Ficticia", "id_quart": "0001"},
            "geometry": mapping(area)}]}
        url = "/geovsatt/admin/importar"
        payload = {"codigo": "quarteiroes-qgis", "nome": "Malha de teste", "grupo": "Território",
                   "fonte": "Fixture", "geojson": (io.BytesIO(json.dumps(base).encode()), "malha.geojson")}
        cliente = self.client()
        self.assertEqual(cliente.post(url, data=payload).status_code, 303)
        self.assertEqual(cliente.post("/geovsatt/admin/camadas/quarteiroes-qgis/versoes/1/publicar").status_code, 303)
        return base, area

    def test_historico_visitas_sem_limite_e_com_paginacao(self):
        _, bloco = self._malha_vigilancia()
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("UPDATE visitas SET visita='Normal' WHERE id_visita='ficticio-visitas'")
            conn.executemany("""INSERT INTO visitas
                (id_visita,kobo_uuid,tipo,data,id_localidade,quarteirao,visita,logradouro,numero,processado_em)
                VALUES(?,?,'TB',?,1,'1','Fechado','Rua de Ensaio','S/N','2026-06-01')""",
                ((f"visita-{i:05d}", f"kobo-{i:05d}", "2026-06-01" if i < 15000 else "2025-01-20")
                 for i in range(15001)))
        cliente = self.client()
        rota = "/api/geovsatt/camadas/visitas_endemias"
        resposta = cliente.get(rota + "?fluxo=1&situacao=Fechado")
        self.assertEqual(resposta.status_code, 200)
        lotes = [json.loads(linha) for linha in resposta.data.splitlines()]
        self.assertEqual(lotes[-1], {"fim": True})
        self.assertEqual(sum(len(lote.get("features", [])) for lote in lotes), 15001)
        self.assertEqual(lotes[-2]["features"][0]["geometry"]["coordinates"], [bloco.centroid.x, bloco.centroid.y])
        intervalo = "inicio=2025-01-01&fim=2026-08-01&situacao=Fechado"
        aba = f"/geovsatt/admin/camadas?aba=visitas&consultar=1&{intervalo}&posicao=Aproximada"
        primeira = cliente.get(aba)
        self.assertEqual(primeira.status_code, 200)
        self.assertIn("Próxima".encode(), primeira.data)
        ultima = cliente.get(aba + "&pagina=151")
        self.assertIn(b"2025-01-20", ultima.data)
        self.assertIn(b"Anterior", ultima.data)
        self.assertNotIn("Próxima".encode(), ultima.data)

    def test_visita_pendente_pode_receber_posicao_manual_no_quarteirao(self):
        _, bloco = self._malha_vigilancia()
        lat, lon = bloco.centroid.y, bloco.centroid.x
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("""UPDATE visitas SET visita='Recusado', quarteirao='1',
                logradouro='Rua Georreferenciamento de Ensaio', numero='765A'
                WHERE id_visita='ficticio-visitas'""")
            conn.execute("INSERT INTO coletas(id_coleta,id_visita,num_tubo) VALUES('c1','ficticio-visitas','1')")
        cliente = self.client()
        intervalo = "inicio=2026-06-01&fim=2026-06-01"
        camada = f"/api/geovsatt/camadas/visitas_endemias?{intervalo}"
        self.assertEqual(cliente.get(camada).json["metadata"]["contagem"], {"Pendente": 1})
        aba = cliente.get(f"/geovsatt/admin/camadas?aba=visitas&consultar=1&{intervalo}")
        self.assertIn(b"Informar coordenadas", aba.data)
        salvar = "/geovsatt/admin/visitas/ficticio-visitas/confirmar"
        rejeitada = cliente.post(salvar, data={"latitude": "0", "longitude": "0"})
        self.assertEqual(rejeitada.status_code, 302)
        self.assertEqual(cliente.get(camada).json["metadata"]["contagem"], {"Pendente": 1})
        self.assertEqual(cliente.post(salvar, data={"latitude": lat, "longitude": lon}).status_code, 302)
        self.assertFalse(cliente.get(camada + "&situacao=Fechado").json["features"])
        visita, = cliente.get(camada + "&situacao=Recusa").json["features"]
        self.assertEqual(visita["geometry"]["coordinates"], [lon, lat])
        self.assertEqual(visita["properties"]["fonte_coordenadas"], "Conferência manual de visita")
        tubo, = cliente.get("/api/geovsatt/camadas/coletas_tubos").json["features"]
        self.assertEqual(tubo["geometry"], visita["geometry"])

    def test_geocodificacao_operacional_prioriza_numero_e_grafia_exata(self):
        malha, _ = self._malha_vigilancia()
        base = self.directory / "enderecos.sqlite"
        with closing(sqlite3.connect(base)) as conn, conn:
            conn.execute("CREATE TABLE feicoes (geojson TEXT NOT NULL)")
            for rua, longitude, sufixo in [
                ("RUA ANTONIO DE CARVALHO", -49.312, "A"),
                ("RUA ANTONIO JOSE CARVALHOS", -49.314, "A"),
                ("RUA ANTONIO DE CARVALHO", -49.316, ""),
            ]:
                feature = {"geometry": {"type": "Point", "coordinates": [longitude, -25.310]},
                           "properties": {"logradouro": rua, "numero": "25", "NV_GEO_COORD": 1,
                                          "DSC_MODIFICADOR": sufixo}}
                conn.execute("INSERT INTO feicoes VALUES (?)", (json.dumps(feature),))
        localizador = geovsatt_enderecos.Localizador(str(self.path), geovsatt.BASES, malha, "",
                                                     bases_cartograficas_db=base)
        chave = geovsatt_enderecos.chave_territorial(1, "0001")
        opcoes = {"esperado": chave, "localidade_ubs": True}
        exata = localizador.localizar("Rua Antônio de Carvalho, 25A", **opcoes)
        self.assertEqual(exata[0], (-25.310, -49.312))
        semelhante = localizador.localizar("Rua Antônio José Carvalhosz, 25A", **opcoes)
        self.assertEqual(semelhante[0], (-25.310, -49.314))
        self.assertIn("grafia semelhante", semelhante[2])
        self.assertIsNone(localizador.localizar("Travessa Antônio de Carvalho, 25A", **opcoes))

    def test_visita_sem_numero_fica_a_meio_caminho_da_via(self):
        self._malha_vigilancia()
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("""UPDATE visitas SET visita='Fechado', quarteirao='1', logradouro='Rua Teste', numero='S/N'
                         WHERE id_visita='ficticio-visitas'""")
        ruas = {"features": [{"geometry": {"type": "LineString",
                            "coordinates": [[-49.321, -25.318], [-49.299, -25.318]]},
                            "properties": {"nome": "Rua Teste"}}]}
        with patch.object(geovsatt, "_logradouros_coletas", return_value=ruas):
            resposta = self.client().get("/api/geovsatt/camadas/visitas_endemias?inicio=2026-06-01&fim=2026-06-01")
        visita, = resposta.json["features"]
        self.assertTrue(visita["properties"]["localizacao_aproximada"])
        self.assertEqual(visita["properties"]["situacao"], "Fechado")
        lon, lat = visita["geometry"]["coordinates"]
        self.assertAlmostEqual(lon, -49.31)
        self.assertAlmostEqual(lat, -25.314)

    def test_csv_coletas_reusa_chave_validada_e_recorte_cruza_apenas_visitas(self):
        base, bloco = self._malha_vigilancia()
        lat, lon = bloco.centroid.y, bloco.centroid.x
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("UPDATE visitas SET visita='Normal', quarteirao='1' WHERE id_visita='ficticio-visitas'")
            conn.execute("INSERT INTO coletas(id_coleta,id_visita,num_tubo) VALUES('c1','ficticio-visitas','1')")
        cliente = self.client()
        resp = cliente.get("/geovsatt/admin/coletas-tubo/pendencias.csv")
        self.assertEqual(resp.status_code, 200)
        linhas = list(csv.DictReader(io.StringIO(resp.data.decode("utf-8-sig"))))
        self.assertEqual(len(linhas), 1)
        linhas[0].update(latitude=lat, longitude=lon)
        texto = io.StringIO()
        escritor = csv.DictWriter(texto, fieldnames=geovsatt_enderecos.COLUNAS_CSV)
        escritor.writeheader()
        escritor.writerows(linhas)
        url = "/api/geovsatt/admin/coletas-tubo/importar"
        for etapa in ("validar", "aplicar"):
            resposta = cliente.post(url, data={"etapa": etapa, "csv": (io.BytesIO(texto.getvalue().encode()), "c.csv")})
            self.assertEqual(resposta.status_code, 200)
            self.assertEqual(resposta.json["validas"], 1)
        tubos = cliente.get("/api/geovsatt/camadas/coletas_tubos").json["features"]
        self.assertEqual(tubos[0]["properties"]["situacao"], "Aguardando resultado")

        eventos = [{"id": "1", "centro": (lat, lon), "data_bloqueio": "2026-06-01"}]
        partes = geovsatt_bloqueios.execucao(str(self.path), "dengue", eventos, base, raio_mapa=400)
        restante, feito = partes
        self.assertEqual(feito["properties"]["situacao_execucao"], "Trabalhado")
        self.assertEqual(restante["properties"]["situacao_execucao"], "Fora do raio operacional")
        geom = shape(feito["geometry"])
        self.assertTrue(bloco.covers(geom))
        self.assertLess(geom.area, shape(restante["geometry"]).area)
        self.assertLess(geom.area, bloco.area)
        oeste, sul, leste, norte = bloco.bounds
        blocos_contiguos = dict(base, features=[
            {**base["features"][0], "geometry": mapping(box(oeste, sul, lon, norte))},
            {**base["features"][0], "geometry": mapping(box(lon, sul, leste, norte)),
             "properties": dict(base["features"][0]["properties"], id_quart="2")},
        ])
        segundo = dict(eventos[0], id="2", data_bloqueio="2026-06-02")
        recortes = geovsatt_bloqueios.execucao(str(self.path), "dengue", eventos + [segundo], blocos_contiguos)
        trabalho = [f["properties"] for f in recortes if f["properties"]["situacao_execucao"] == "Trabalhado"]
        self.assertEqual([(p["evento"], p["id_quart"]) for p in trabalho], [("1", "0001")])
        self.assertTrue(any(f["properties"]["id_quart"] == "2" for f in recortes))
        indicadores = cliente.get("/api/geovsatt/camadas/indicadores_endemias?modo=focos&inicio=2026-06-01&fim=2026-06-01")
        self.assertEqual(indicadores.status_code, 200)
        legado = self.client(self.endemias).get("/api/mapa?d_ini=2026-06-01&d_fim=2026-06-01")
        atuais = next(f["properties"] for f in indicadores.json["features"] if f["id"] == "1:1")
        self.assertEqual(atuais["total"], legado.json["1:1"]["total"])
        self.assertEqual(atuais["focos"], legado.json["1:1"]["focos"])

    def test_coletas_aceitam_cnefe_proximo_e_ovitrampa_no_mesmo_endereco(self):
        _, bloco = self._malha_vigilancia()
        lon, lat = bloco.centroid.x, bloco.centroid.y
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("""UPDATE visitas SET logradouro='Rua Ficticia', numero='10', quarteirao='1'
                             WHERE id_visita='ficticio-visitas'""")
            conn.execute("INSERT INTO coletas(id_coleta,id_visita,num_tubo) VALUES('teste','ficticio-visitas','1')")
        cliente = self.client()
        camada = "/api/geovsatt/camadas/coletas_tubos"
        csv = self.directory / "cnefe.csv"
        cabecalho = "COD_MUNICIPIO;NOM_TIPO_SEGLOGR;NOM_SEGLOGR;NUM_ENDERECO;LATITUDE;LONGITUDE;DSC_LOCALIDADE\n"
        linha = "4100400;Rua;Ficticia;10;{};{};Bairro divergente\n"
        perto = linha.format(lat, lon) + linha.format(lat + .00002, lon)
        csv.write_text(cabecalho + perto, encoding="utf-8")
        self.geo.config["GEOVSATT_CNEFE_CSV"] = str(csv)
        geovsatt_enderecos._ler_cnefe.cache_clear()
        feicoes = cliente.get(camada).json["features"]
        self.assertEqual(feicoes[0]["properties"]["fonte_coordenadas"], "CNEFE 2022 · registros próximos")
        self.assertIn(feicoes[0]["geometry"]["coordinates"], [[lon, lat], [lon, lat + .00002]])
        chave = geovsatt_enderecos.chave_endereco("Rua Ficticia, 10, Localidade Ficticia")
        arquivo_anterior = f"chave,latitude,longitude\n{chave},{lat},{lon}\n".encode()
        resposta = cliente.post("/api/geovsatt/admin/coletas-tubo/importar",
                                data={"etapa": "validar", "csv": (io.BytesIO(arquivo_anterior), "anterior.csv")})
        self.assertEqual(resposta.json["validas"], 1)
        csv.write_text(cabecalho + perto + linha.format(lat + .001, lon), encoding="utf-8")
        geovsatt_enderecos._ler_cnefe.cache_clear()
        self.assertEqual(cliente.get(camada).json["features"], [])
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("""INSERT INTO ovitrampas_armadilhas(ovitrampa_id,rua,numero,latitude,longitude,atualizado_em)
                            VALUES('certo','R. Ficticia','10',?,?,'2026-01-01'),
                                  ('fora','Rua Ficticia','10',0.2,0.2,'2026-01-01'),
                                  ('outro','Rua Ficticia','12',?,?,'2026-01-01')""", (lat, lon, lat + .001, lon))
        feicoes = cliente.get(camada).json["features"]
        self.assertEqual(feicoes[0]["properties"]["fonte_coordenadas"], "Cadastro de ovitrampas · mesmo endereço")
        self.assertEqual(feicoes[0]["geometry"]["coordinates"], [lon, lat])
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("""UPDATE ovitrampas_armadilhas SET numero='10' WHERE ovitrampa_id='outro'""")
        self.assertEqual(cliente.get(camada).json["features"], [])

    def test_cnefe_reconhece_variante_conferida_apenas_para_coleta_no_quarteirao(self):
        malha, bloco = self._malha_vigilancia()
        lon, lat = bloco.centroid.x, bloco.centroid.y
        base = self.directory / "cnefe.csv"
        base.write_text(
            "COD_MUNICIPIO;NOM_TIPO_SEGLOGR;NOM_SEGLOGR;NUM_ENDERECO;LATITUDE;LONGITUDE;DSC_LOCALIDADE\n"
            f"4100400;Rua;Professor Antonio Rodrigues Dias;10;{lat};{lon};Bonfim\n",
            encoding="utf-8",
        )
        localizador = geovsatt_enderecos.Localizador(str(self.path), geovsatt.BASES, malha, str(base))
        endereco = "Rua Antônio Rodrigues Dias, 10, Localidade Fictícia"
        _, _, fonte = localizador.localizar(endereco, esperado="1:1", localidade_ubs=True)
        self.assertEqual(fonte, "CNEFE 2022")
        self.assertIsNone(localizador.localizar(endereco, localidade_ubs=True))
        self.assertIsNone(localizador.localizar(endereco, esperado="2:1", localidade_ubs=True))

    def test_coletas_desde_2026_reusam_pe_e_aceitam_kml(self):
        _, bloco = self._malha_vigilancia()
        lon, lat = bloco.centroid.x, bloco.centroid.y
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("""INSERT INTO pontos_estrategicos(codigo_pe,nome,latitude,longitude,criado_em,atualizado_em)
                            VALUES('P1','PE com ponto',?,?,'2026-01-01','2026-01-01')""", (lat, lon))
            conn.execute("""INSERT INTO pontos_estrategicos(codigo_pe,nome,criado_em,atualizado_em)
                            VALUES('P2','PE sem ponto','2026-01-01','2026-01-01')""")
            conn.executemany("""INSERT INTO visitas
                 (id_visita,kobo_uuid,tipo,data,id_localidade,localidade,quarteirao,logradouro,numero,codigo_pe,processado_em)
                 VALUES(?,?,?,?,1,'Localidade Ficticia',1,'Rua Ficticia','10',?,'2026-01-01')""",
                 (("a", "a", "PE", "2026-01-01", "P1"), ("b", "b", "PE", "2026-06-01", "P2"),
                  ("c", "c", "TB", "2025-12-31", None)))
            conn.executemany("INSERT INTO coletas(id_coleta,id_visita,num_tubo) VALUES(?,?,?)",
                             (("a", "a", "1"), ("b", "b", "2"), ("c", "c", "3"),
                              ("d", "ficticio-visitas", "4")))
        cliente = self.client()
        camada = "/api/geovsatt/camadas/coletas_tubos"
        self.assertEqual({f["id"] for f in cliente.get(camada).json["features"]}, {"a"})
        dados_admin = "/geovsatt/admin/camadas?aba=coletas"
        self.assertIn(b"Baixar CSV para Google Earth", cliente.get(dados_admin).data)
        self.assertEqual(self.client(uid=3).get(dados_admin).status_code, 403)
        csv_url = "/geovsatt/admin/coletas-tubo/pendencias.csv"
        linhas = list(csv.DictReader(io.StringIO(cliente.get(csv_url).data.decode("utf-8-sig"))))
        self.assertEqual(len(linhas), 1)
        chave = linhas[0]["chave"]
        self.assertIn("Almirante Tamandaré, Paraná, Brasil", linhas[0]["endereco_google_earth"])
        self.assertNotIn("Localidade Ficticia", linhas[0]["endereco_google_earth"])
        earth_url = csv_url + "?destino=earth"
        self.assertEqual(self.client(uid=3).get(earth_url).status_code, 403)
        earth = cliente.get(earth_url)
        earth_csv = list(csv.DictReader(io.StringIO(earth.data.decode("utf-8"))))
        self.assertEqual(earth_csv, [{"name": chave, "address": linhas[0]["endereco_google_earth"]}])
        kml = f"""<kml xmlns="http://www.opengis.net/kml/2.2"><Document>
          <Placemark><name>{chave}</name><Point><coordinates>{lon},{lat},0</coordinates></Point></Placemark>
          </Document></kml>"""
        url = "/api/geovsatt/admin/coletas-tubo/importar"
        kml_earth = f"""<kml xmlns="http://www.opengis.net/kml/2.2"><Document>
          <Schema id="managed"><SimpleField name="COL123" type="string">
            <displayName>name</displayName></SimpleField></Schema>
          <Placemark><ExtendedData><SchemaData schemaUrl="#managed">
            <SimpleData name="COL123">{chave}</SimpleData>
          </SchemaData></ExtendedData><Point><coordinates>{lon},{lat},0</coordinates></Point></Placemark>
          </Document></kml>"""
        for etapa, conteudo in (("validar", kml), ("validar", kml_earth), ("aplicar", kml_earth)):
            resposta = cliente.post(url, data={"etapa": etapa, "arquivo": (io.BytesIO(conteudo.encode()), "pontos.kml")})
            self.assertEqual(resposta.status_code, 200)
            self.assertEqual(resposta.json["validas"], 1)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("UPDATE pontos_estrategicos SET latitude=?,longitude=? WHERE codigo_pe='P2'", (lat, lon))
        feicoes = cliente.get(camada).json["features"]
        self.assertEqual({f["id"] for f in feicoes}, {"a", "b", "d"})
        self.assertEqual(next(f["properties"]["fonte_coordenadas"] for f in feicoes if f["id"] == "d"),
                         "Google Earth")
        ajuste = "/api/geovsatt/admin/coletas-tubo/posicao"
        nova = {"id": "d", "latitude": lat + .002, "longitude": lon + .002}
        self.assertEqual(self.client(uid=3).post(ajuste, json=nova).status_code, 403)
        self.assertEqual(cliente.post(ajuste, json=nova | {"id": "a"}).status_code, 400)
        self.assertEqual(cliente.post(ajuste, json=nova | {"id": "c"}).status_code, 404)
        self.assertEqual(cliente.post(ajuste, json=nova | {"latitude": 40}).status_code, 400)
        self.assertEqual(cliente.post(ajuste, json=nova).status_code, 200)
        ajustada = next(f for f in cliente.get(camada).json["features"] if f["id"] == "d")
        self.assertEqual(ajustada["geometry"]["coordinates"], [nova["longitude"], nova["latitude"]])
        self.assertEqual(ajustada["properties"]["fonte_coordenadas"], "Ajuste no GeoVSATT")

    def test_geovsatt_filtra_coletas_e_marca_primeira_posicao(self):
        _, bloco = self._malha_vigilancia()
        lon, lat = bloco.centroid.x, bloco.centroid.y
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("""UPDATE visitas SET tipo='TB', logradouro='Rua Fictícia', numero='SN', quarteirao=1
                            WHERE id_visita='ficticio-visitas'""")
            conn.execute("""INSERT INTO visitas(id_visita,kobo_uuid,tipo,data,id_localidade,localidade,quarteirao,
                                                logradouro,numero,processado_em)
                            VALUES('pve','pve','PVE','2026-01-05',1,'Localidade Ficticia',1,'Rua Fictícia','12','2026-01-05')""")
            conn.execute("""INSERT INTO coletas(id_coleta,id_visita,num_tubo)
                            VALUES('tubo-a','ficticio-visitas','10'), ('tubo-b','pve','12')""")
            conn.execute("""INSERT INTO resultados_laboratorio(id_coleta,num_tubo,data_coleta,data_leitura,atualizado_em,
                                                               aegypt_larvas,albopictus_pupas)
                            VALUES('tubo-a','10','2026-01-05','2026-01-05','2026-01-05',1,2),
                                  ('tubo-b','12','2026-01-05','2026-01-05','2026-01-05',1,0)""")
        cliente = self.client()
        camada = "/api/geovsatt/camadas/coletas_tubos"
        pendencias = "/geovsatt/admin/camadas?aba=coletas&especie=albopictus&tipo=TB"
        localizar = "/geovsatt/admin/coletas-tubo/localizar/tubo-a"
        lista = cliente.get(pendencias)
        self.assertIn(b"Marcar no mapa", lista.data)
        self.assertIn(b"localizar/tubo-a", lista.data)
        self.assertNotIn(b"localizar/tubo-b", lista.data)
        self.assertEqual(self.client(uid=3).get(localizar).status_code, 403)
        self.assertIn(b'geo-coleta-pendente', cliente.get(localizar).data)
        aproximada, = cliente.get(camada).json["features"]
        self.assertEqual(aproximada["id"], "tubo-a")
        self.assertTrue(aproximada["properties"]["localizacao_aproximada"])
        self.assertIn("aguarda confirmação", aproximada["properties"]["fonte_coordenadas"])
        self.assertEqual(aproximada["geometry"]["coordinates"], [lon, lat])
        ruas = {"features": [
            {"properties": {"nome": "R. Fictícia"}, "geometry": {"type": "MultiLineString", "coordinates": [
                [[lon+.008, lat+.003], [lon+.008, lat+.007]], [[lon-.009, lat], [lon-.009, lat-.006]],
            ]}},
            {"properties": {"nome": "Rua Diferente"}, "geometry": {"type": "LineString", "coordinates": [
                [lon+.001, lat], [lon+.001, lat+.004],
            ]}},
        ]}
        with patch("app_core.geovsatt.logradouros", return_value=ruas):
            entre_via_e_centro, = cliente.get(camada).json["features"]
        self.assertIn("entre o centro do quarteirão e o logradouro", entre_via_e_centro["properties"]["fonte_coordenadas"])
        meio_lon, meio_lat = entre_via_e_centro["geometry"]["coordinates"]
        self.assertAlmostEqual(meio_lon, lon+.004)
        self.assertAlmostEqual(meio_lat, lat+.0015)
        ruas["features"][0]["properties"]["origem"] = "IBGE 2022"
        with patch("app_core.geovsatt._logradouros_coletas", return_value=ruas):
            do_ibge, = cliente.get(camada).json["features"]
        self.assertIn("IBGE 2022", do_ibge["properties"]["fonte_coordenadas"])
        self.assertEqual(do_ibge["geometry"]["coordinates"], [meio_lon, meio_lat])
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertIsNone(conn.execute("SELECT 1 FROM sqlite_master WHERE name='geovsatt_posicoes_coletas'").fetchone())
        csv_url = "/geovsatt/admin/coletas-tubo/pendencias.csv?tipo=PVE&especie=aegypt"
        linhas = list(csv.DictReader(io.StringIO(cliente.get(csv_url).data.decode("utf-8-sig"))))
        self.assertEqual([linha["numero"] for linha in linhas], ["12"])
        url = "/api/geovsatt/admin/coletas-tubo/posicao"
        dados = {"id":"tubo-a", "latitude":lat+.001, "longitude":lon, "primeira_posicao":True}
        self.assertEqual(cliente.post(url,json=dados).status_code, 200)
        self.assertEqual(cliente.post(url,json=dados | {"latitude":lat+.002}).status_code, 409)
        self.assertEqual(cliente.get(localizar).status_code, 303)
        self.assertEqual(cliente.post(url,json=dados | {"id":"tubo-b"}).status_code, 200)
        self.assertEqual(cliente.get(pendencias).data.count(b"Marcar no mapa"), 0)
        for especie, tipo, ids in (("aegypt","",{"tubo-a","tubo-b"}), ("albopictus","TB",{"tubo-a"}),
                                  ("albopictus","PVE",set()), ("aegypt","PVE",{"tubo-b"})):
            feicoes = cliente.get(camada, query_string={"especie":especie,"tipo":tipo}).json["features"]
            self.assertEqual({f["id"] for f in feicoes}, ids)
        feicao, = cliente.get(camada, query_string={"especie":"albopictus"}).json["features"]
        self.assertEqual(feicao["properties"]["especies"], "Aedes aegypti, Aedes albopictus")
        self.assertNotIn("localizacao_aproximada", feicao["properties"])
        self.assertEqual(feicao["properties"]["fonte_coordenadas"], "Ajuste no GeoVSATT")
        self.assertEqual(feicao["geometry"]["coordinates"], [lon, lat+.001])

    def test_geovsatt_corrige_posicao_de_tubo_integrado_do_liraa(self):
        _, bloco = self._malha_vigilancia()
        lon, lat = bloco.centroid.x, bloco.centroid.y
        ciclo = liraa.criar_ciclo(str(self.path), {"ano": 2026, "nome": "Coletas no mapa",
                                                 "inicio": "2026-03-01", "fim": "2026-03-15"})
        with closing(db.connect(str(self.path))) as conn, conn:
            liraa_kobo.ensure_schema(conn)
            visita = conn.execute("""INSERT INTO liraa_visitas(id_ciclo,kobo_uuid,data_visita,id_localidade,
                    localidade_informada,quarteirao,situacao_vinculo,criado_em)
                    VALUES(?, 'tubo-ficticio', '2026-03-15', 1, 'Localidade Ficticia', '0001',
                    'vinculado', '2026-03-15')""", (ciclo,)).lastrowid
            tubito = conn.execute("""INSERT INTO liraa_visita_tubitos(id_visita,ordem,numero)
                                     VALUES(?,1,'31')""", (visita,)).lastrowid
        cliente = self.client()
        ajuste = "/api/geovsatt/admin/coletas-tubo/posicao"
        mapa = "/api/geovsatt/camadas/coletas_tubos"
        id_coleta = f"liraa-t-{tubito}"
        self.assertEqual(cliente.get(mapa).json["features"], [])
        for p in (lat, lat + .001):
            resp = cliente.post(ajuste, json={"id": id_coleta, "latitude": p, "longitude": lon})
            self.assertEqual(resp.status_code, 200, resp.json)
            feicao, = cliente.get(mapa).json["features"]
            self.assertEqual(feicao["id"], id_coleta)
            self.assertEqual(feicao["geometry"]["coordinates"], [lon, p])
        with closing(db.connect(str(self.path))) as conn, conn:
            conn.execute("DELETE FROM liraa_visita_tubitos WHERE id_tubito=?", (tubito,))
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM geovsatt_posicoes_tubitos_liraa").fetchone()[0], 0)
        self.assertEqual(cliente.get(mapa).json["features"], [])

    def test_cores_por_filtro_aparecem_no_catalogo_e_usam_seletor(self):
        cliente = self.client()
        url = "/geovsatt/admin/camadas/quarteiroes"
        payload = {"nome": "Quarteirões", "grupo": "Território", "modo_cor": "filtros",
                   "filtro_cor_campo": "Localidade_nome", "filtro_cor_operador": "igual",
                   "filtro_cor_valor": "Localidade Ficticia", "filtro_cor_cor": "#6d3ca6", "cor": "#008c30"}
        self.assertEqual(cliente.post(url, data=payload).status_code, 303)
        painel = cliente.get(url)
        self.assertIn(b'id="gc-filtros-cor"', painel.data)
        self.assertIn(b'type="color" value="#008c30"', painel.data)
        camadas = cliente.get("/api/geovsatt/catalogo").json["camadas"]
        estilo = next(c["estilo"] for c in camadas if c["id"] == "quarteiroes")
        self.assertEqual(estilo["filtros_cor"], [{"campo": "Localidade_nome", "operador": "igual",
                                                "valor": "Localidade Ficticia", "cor": "#6d3ca6"}])

    def test_indicador_ambiental_respeita_area_e_agente_e_redireciona_so_quando_habilitado(self):
        self._malha_vigilancia()
        config = dict(self.endemias.config, SETOR="ambiental")
        ambiental = self.client(app.create_app(config))
        args = "fonte=Esporotricose&agente=Agente+Ficticio&localidade=Localidade+Ficticia"
        legado = ambiental.get("/api/mapa?" + args)
        novo = self.client().get("/api/geovsatt/camadas/visitas_ambientais?" + args)
        self.assertEqual(novo.status_code, 200)
        self.assertEqual(sum(f["properties"]["total_registros"] for f in novo.json["features"]),
                         legado.json["registros"])
        self.assertEqual(ambiental.get("/mapa").status_code, 200)
        with patch.dict(ambiental.application.config, {"GEOVSATT_REDIRIGIR_MAPA_LEGADO": True,
                                                        "ACESSO_EXTERNO": True, "DOMINIO_BASE": "vsatt.com.br"}):
            self.assertEqual(ambiental.get("/mapa").location, "https://geo.vsatt.com.br/geovsatt")
            self.assertEqual(ambiental.get("/api/mapa?" + args).json["registros"], legado.json["registros"])

    def test_camadas_operacionais_e_perfis(self):
        client = self.client()
        ambiental = self.client(uid=3)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("""INSERT INTO ovitrampas_armadilhas(ovitrampa_id,localidade,latitude,longitude,atualizado_em)
                            VALUES('001','Ensaio',-25.301,-49.301,'2026-11-26')""")
            conn.execute("""INSERT INTO ovitrampas_leituras(id_leitura,ovitrampa_id,ano,semana,ovos,importado_em)
                            VALUES('teste','001',2026,45,12,'2026-11-26')""")
            conn.execute("""INSERT INTO pontos_estrategicos(codigo_pe,nome,latitude,longitude,criado_em,atualizado_em)
                            VALUES('001','Ponto de ensaio',-25.301,-49.301,'2026-11-26','2026-11-26')""")
            conn.execute("""INSERT INTO acoes_setor(tipo,data,local,coordenadas,criado_em)
                            VALUES('vistoria','2026-11-26','Ação de ensaio','-25.301, -49.301','2026-11-26')""")
        for codigo in ("ovitrampas", "pontos_estrategicos", "acoes_atendimentos"):
            url = f"/api/geovsatt/camadas/{codigo}"
            resultado = client.get(url)
            self.assertEqual(resultado.status_code, 200)
            ponto = next(p for p in resultado.json["features"] if p["geometry"]["coordinates"] == [-49.301, -25.301])
            self.assertNotIn("responsavel", ponto["properties"])
            self.assertEqual(ambiental.get(url).status_code, 404)
        dados = client.get("/api/geovsatt/camadas/ovitrampas").json["features"]
        self.assertTrue(any(p["properties"]["resultado"] == "Positiva" for p in dados))

    def test_fronteira_geo_e_catalogo_administrativo(self):
        geo = self.client()
        self.assertEqual(geo.get("/visitas").status_code, 403)
        self.assertTrue(geo.get("/api/geovsatt/catalogo").json["pode_configurar"])
        self.assertEqual(self.client(self.endemias).get("/geovsatt").status_code, 403)

    def test_portal_e_dispatcher_incluem_geo(self):
        portal = dominios.portal_application("vsatt.com.br", external=False).test_client()
        response = portal.get("/", base_url="https://vsatt.com.br")
        self.assertIn(b"https://geo.vsatt.com.br", response.data)
        self.assertIn(b"geovsatt-logo.svg", response.data)
        dispatcher = dominios.application(self.endemias)
        self.assertIn("geo.vsatt.com.br", dispatcher.applications)
        self.assertEqual(dispatcher.applications["geo.vsatt.com.br"].config["SETOR"], "geo")

    def test_catalogo_importacao_publicacao_historico_e_acesso(self):
        admin = self.client()
        visualizador = self.client(uid=2)
        ambiental = self.client(uid=3)
        indicado = self.client(uid=4)
        gerencia = "/geovsatt/admin/camadas"
        camada = gerencia + "/bairros"
        api = "/api/geovsatt/camadas/bairros"
        configuracao = {"nome": "Limites de bairros", "grupo": "Território"}

        self.assertEqual(visualizador.get(gerencia).status_code, 403)
        self.assertEqual(visualizador.post(gerencia, data=configuracao).status_code, 403)
        self.assertEqual(admin.post(gerencia, data={**configuracao, "codigo": "bairros"}).location, camada + "/importar")
        self.assertIn(b"Importar rascunho", admin.get(camada + "/importar").data)
        self.assertIn((camada + "/importar").encode(), admin.get("/geovsatt/admin/atualizar").data)

        def importar(nome, coords):
            dados = {"type": "FeatureCollection", "features": [{
                "type": "Feature", "properties": {"nome": nome},
                "geometry": {"type": "Point", "coordinates": coords},
            }]}
            return admin.post(camada + "/importar", data={
                "geojson": (io.BytesIO(json.dumps(dados).encode()), "qgis.geojson"), "fonte": "QGIS sintético",
            }, follow_redirects=True)

        self.assertIn(b"Fei", importar("Inválido", [700000, 7220000]).data)
        self.assertEqual(db.scalar(str(self.path), "SELECT COUNT(*) FROM geovsatt_versoes"), 0)
        self.assertIn(b"Vers", importar("Primeira", [-49.3, -25.3]).data)
        self.assertEqual(admin.get(api).status_code, 404)
        self.assertEqual(admin.post(camada + "/versoes/1/publicar").status_code, 303)
        self.assertEqual(visualizador.get(api).status_code, 404)
        self.assertEqual(ambiental.get(camada + "/versoes/1/geojson").status_code, 403)

        admin.post(camada, data={**configuracao, "niveis": ["visualizador", "operador"], "setores": "endemias",
                                 "usuarios": "4", "cor": "#338899", "atributo_cor": "nome",
                                 "regras_cor": "Primeira = #024680", "visivel_inicial": "1", "rotulo": "nome"})
        resposta = visualizador.get(api)
        self.assertEqual(resposta.json["features"][0]["properties"]["nome"], "Primeira")
        self.assertIn("no-store", resposta.headers["Cache-Control"])
        self.assertEqual(ambiental.get(api).status_code, 404)
        self.assertEqual(indicado.get(api).status_code, 200)
        self.assertNotIn(b'data-layer="bairros"', ambiental.get("/geovsatt").data)
        self.assertIn(b'data-layer="bairros"', visualizador.get("/geovsatt").data)
        entrada = next(item for item in visualizador.get("/api/geovsatt/catalogo").json["camadas"] if item["id"] == "bairros")
        self.assertEqual(entrada["estilo"]["cores"], {"Primeira": "#024680"})
        self.assertNotIn("config", entrada)

        importar("Segunda", [-49.4, -25.4])
        admin.post(camada + "/versoes/2/publicar")
        self.assertEqual(visualizador.get(api).json["features"][0]["properties"]["nome"], "Segunda")
        admin.post(camada + "/versoes/1/publicar")
        admin.post(camada + "/versoes/999/publicar")
        self.assertEqual(visualizador.get(api).json["features"][0]["properties"]["nome"], "Primeira")
        admin.post(camada + "/versoes/1/metadados", data={"fonte": "Cartografia homologada", "data_referencia": "2026-11-26"})
        self.assertIn(b"Cartografia homologada", admin.get(camada).data)
        self.assertEqual(db.scalar(str(self.path), "SELECT COUNT(*) FROM geovsatt_versoes WHERE ativa=1"), 1)
        self.assertEqual(db.scalar(str(self.path), "SELECT COUNT(*) FROM auditoria_eventos WHERE acao='geovsatt_versao_publicada'"), 3)

    def test_nova_camada_e_arquivo_formam_uma_operacao(self):
        admin = self.client()
        rota = "/geovsatt/admin/importar"
        self.assertEqual(self.client(uid=2).get(rota).status_code, 403)
        form = admin.get(rota)
        self.assertIn(b'type="file"', form.data)
        self.assertIn(b'/geovsatt/admin/atualizar', admin.get("/geovsatt/admin/camadas?aba=importacao").data)
        campos = {"codigo": "nova", "nome": "Nova camada", "grupo": "Território", "fonte": "Massa fictícia"}
        erro = admin.post(rota, data={**campos, "geojson": (io.BytesIO(b"[]"), "invalido.geojson")})
        self.assertEqual(erro.status_code, 400)
        self.assertEqual(db.scalar(str(self.path), "SELECT COUNT(*) FROM geovsatt_camadas"), 0)
        dados = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {},
                 "geometry": {"type": "Point", "coordinates": [-49.3, -25.3]}}]}
        ok = admin.post(rota, data={**campos, "geojson": (io.BytesIO(json.dumps(dados).encode()), "nova.geojson")})
        self.assertEqual(ok.location, "/geovsatt/admin/camadas/nova#versoes")
        self.assertEqual(db.scalar(str(self.path), "SELECT COUNT(*) FROM geovsatt_versoes WHERE ativa=0"), 1)

    def test_esporotricose_agrega_coordenadas_e_restringe_a_origem(self):
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("""INSERT INTO esporotricose_doentes_animais(chave,nome,tutor,latitude,longitude,criado_em,atualizado_em)
                            VALUES ('ficticio','Animal de ensaio','Tutor de ensaio',-25.301,-49.301,'2026-11-26','2026-11-26')""")
        admin = self.client()
        comum = self.client(uid=2)
        ambiental = self.client(uid=3)
        rota = "/api/geovsatt/camadas/esporotricose"
        self.assertEqual(comum.get(rota).status_code, 404)
        self.assertEqual(ambiental.get(rota).status_code, 404)
        alvo = admin.get(rota)
        self.assertEqual(alvo.status_code, 200)
        self.assertNotIn(b'Tutor de ensaio', alvo.data)
        ponto, = alvo.json["features"]
        self.assertEqual(ponto["geometry"]["coordinates"], [-49.301, -25.301])
        admin.post("/geovsatt/admin/camadas/esporotricose", data={"nome": "Esporotricose animal",
                   "grupo": "Vigilância", "usuarios": ["2", "3"]})
        self.assertEqual(comum.get(rota).status_code, 404)
        agregado = ambiental.get(rota)
        self.assertEqual(agregado.status_code, 200)
        ponto, = agregado.json["features"]
        self.assertEqual(ponto["properties"]["animais"], 1)
        self.assertNotEqual(ponto["geometry"]["coordinates"], [-49.301, -25.301])

    def test_raios_e_abrangencia_usam_a_malha_qgis_e_permissoes_da_origem(self):
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.executemany("""
                INSERT INTO esporotricose_doentes_animais
                       (chave,nome,tutor,latitude,longitude,bloqueio,data_bloqueio,criado_em,atualizado_em)
                VALUES (?, 'Animal de ensaio', 'Tutor de ensaio', -25.301, ?, ?, ?, '2026-11-26', '2026-11-26')
            """, [("feito", -49.301, "Realizado", "2026-11-26"), ("pendente", -49.301, "Não realizado", None),
                  ("sem-coordenada", None, "Não necessário", None)])
            conn.execute("UPDATE usuarios SET nivel='admin',setor='ambiental' WHERE id_usuario=2")
        superadmin = self.client()
        admin = self.client(uid=2)
        ambiental = self.client(uid=3)
        nome = db.scalar(str(self.path), "SELECT nome FROM localidades WHERE id_localidade=1")
        shapes = (
            (1, box(-49.3012, -25.3012, -49.3008, -25.3008)),
            (1, box(-49.3012, -25.3012, -49.3008, -25.3008)),
            (2, box(-49.3000, -25.3012, -49.2988, -25.3008)),
            (3, box(-49.31, -25.31, -49.309, -25.309)),
        )
        geojson = {"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {"Localidade": nome, "id_Q": str(numero)}, "geometry": mapping(poligono)}
            for numero, poligono in shapes]}
        superadmin.post("/geovsatt/admin/importar", data={
            "nome": "Quarteirões QGIS", "codigo": "quarteiroes-qgis", "grupo": "Território", "fonte": "QGIS de ensaio",
            "geojson": (io.BytesIO(json.dumps(geojson).encode()), "blocos.geojson"),
        })
        superadmin.post("/geovsatt/admin/camadas/quarteiroes-qgis", data={
            "nome": "Quarteirões QGIS", "grupo": "Território", "niveis": ["admin"], "setores": ["ambiental"],
        })
        self.assertEqual(superadmin.post("/geovsatt/admin/camadas/quarteiroes-qgis/versoes/1/publicar").status_code, 303)
        raio = "esporotricose_bloqueios"
        zona = "esporotricose_quarteiroes"
        rota = "/api/geovsatt/camadas/"
        download = f"/geovsatt/camadas/{raio}/exportar/"
        fontes = admin.get(rota + raio)
        self.assertEqual(fontes.status_code, 200)
        self.assertNotIn(b"Tutor de ensaio", fontes.data)
        self.assertEqual(fontes.json["metadata"]["origem_malha"], "Malha cartográfica QGIS")
        realizado, nao_realizado = fontes.json["features"]
        props = realizado["properties"]
        self.assertEqual((props["situacao_bloqueio"], props["data_bloqueio"]), ("Realizado", "2026-11-26"))
        self.assertEqual(nao_realizado["properties"]["situacao_bloqueio"], "Não realizado")
        self.assertIsNone(nao_realizado["properties"]["data_bloqueio"])
        self.assertEqual((props["raio_metros"], props["quarteiroes_abrangidos"], props["quarteiroes_integrais"]),
                         (150, 2, 1))
        centro = shape(realizado["geometry"]).centroid
        self.assertAlmostEqual(centro.x, -49.301, places=6)
        self.assertAlmostEqual(centro.y, -25.301, places=6)
        self.assertAlmostEqual((shape(realizado["geometry"]).bounds[3] - centro.y) * 111_195, 150, places=1)
        blocos = {f["properties"]["id_quart"]: f["properties"] for f in admin.get(rota + zona).json["features"]}
        self.assertEqual(set(blocos), {"1", "2"})
        self.assertEqual((blocos["1"]["cobertura"], blocos["1"]["percentual_no_raio"]), ("Integral", 100.0))
        self.assertEqual(blocos["2"]["cobertura"], "Parcial")
        self.assertLess(blocos["2"]["percentual_no_raio"], 100)
        self.assertEqual(blocos["2"]["casos_com_bloqueio_realizado"], 1)
        self.assertEqual(blocos["2"]["casos_com_bloqueio_nao_realizado"], 1)
        self.assertEqual(admin.get(download + "geojson").status_code, 403)
        config = {"nome": "Raios de bloqueio", "grupo": "Vigilância", "niveis": ["admin"],
                  "setores": ["ambiental"], "usuarios": ["3"], "usuarios_exportacao": ["2", "3"]}
        superadmin.post(f"/geovsatt/admin/camadas/{raio}", data=config)
        for formato in ("csv", "geojson", "kml"):
            exportada = admin.get(download + formato)
            self.assertEqual(exportada.status_code, 200)
            self.assertNotIn(b"Tutor de ensaio", exportada.data)
            self.assertEqual(ambiental.get(download + formato).status_code, 404)
        self.assertEqual(ambiental.get(rota + raio).status_code, 404)
        self.assertNotIn(raio, [c["id"] for c in ambiental.get("/api/geovsatt/catalogo").json["camadas"]])
        superadmin.post("/geovsatt/admin/camadas/quarteiroes", data={"nome": "Quarteirões", "grupo": "Território"})
        self.assertEqual(admin.get(rota + zona).status_code, 404)
        sem_malha = admin.get(rota + raio).json
        self.assertIsNone(sem_malha["metadata"]["origem_malha"])
        self.assertNotIn("quarteiroes_abrangidos", sem_malha["features"][0]["properties"])
        superadmin.post("/geovsatt/admin/camadas/esporotricose", data={"nome": "Esporotricose", "grupo": "Vigilância"})
        self.assertEqual(admin.get(rota + raio).status_code, 404)
        self.assertEqual(admin.get(download + "geojson").status_code, 404)

    def test_seletor_cep_e_base_de_satelite_no_mapa(self):
        client = self.client()
        mapa = client.get("/geovsatt")
        self.assertIn(b"CEP / BrasilAPI", mapa.data)
        self.assertIn(b'value="logradouro"', mapa.data)
        self.assertIn(b'value="sentinel"', mapa.data)
        self.assertIn(b'value="openfreemap"', mapa.data)
        self.assertIn(b'value="esri"', mapa.data)
        self.assertLess(mapa.data.index(b'value="none"'), mapa.data.index(b'value="esri"'))
        with patch.dict(self.geo.config, {"GEOVSATT_ESRI_LICENSED": False}):
            self.assertNotIn(b'value="esri"', client.get("/geovsatt").data)
        csp = mapa.headers.get("Content-Security-Policy") or mapa.headers["Content-Security-Policy-Report-Only"]
        self.assertIn("https://tiles.maps.eox.at", csp)
        self.assertIn("connect-src 'self' https://tiles.openfreemap.org;", csp)
        self.assertIn("worker-src 'self';", csp)
        worker = client.get("/static/vendor/maplibre/maplibre-gl-worker.mjs")
        self.addCleanup(worker.close)
        self.assertEqual(worker.status_code, 200)
        self.assertIn("javascript", worker.mimetype)
        csp_worker = worker.headers.get("Content-Security-Policy") or worker.headers["Content-Security-Policy-Report-Only"]
        self.assertIn("connect-src 'self' https://tiles.openfreemap.org;", csp_worker)

    def test_permissao_camada_nativa_tambem_protege_busca_e_detalhe(self):
        admin = self.client()
        comum = self.client(uid=2)
        ambiental = self.client(uid=3)
        self.assertEqual(comum.get("/api/geovsatt/quarteiroes/1/1").status_code, 200)
        self.assertEqual(ambiental.get("/api/geovsatt/quarteiroes/1/1").status_code, 403)
        admin.post("/geovsatt/admin/camadas/quarteiroes", data={"nome": "Quarteirões", "grupo": "Território"})
        self.assertEqual(comum.get("/api/geovsatt/camadas/quarteiroes").status_code, 404)
        self.assertEqual(comum.get("/api/geovsatt/quarteiroes/1/1").status_code, 403)
        self.assertNotIn(b'data-layer="quarteiroes"', comum.get("/geovsatt").data)
        self.assertTrue(all(item["tipo"] == "localidade"
                            for item in comum.get("/api/geovsatt/busca?q=Localidade").json["resultados"]))

    def test_endereco_completo_rg_busca_numero_exato_e_respeita_permissoes(self):
        termos = {"logradouro": "Rua Doutor João de Souza", "numero": "10", "localidade": "Localidade Ficticia",
                  "quarteirao": "0001", "observacao": "Praça Segredo Fictício"}
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("""
                UPDATE registro_geografico_imoveis SET logradouro=?,observacao=?,busca_normalizada=? WHERE id_imovel=1
            """, (termos["logradouro"], termos["observacao"], registro_geografico._busca_normalizada(termos)))
        permitido = self.client(uid=2)
        url = "/api/geovsatt/busca"
        consulta = "R. Dr. Joao de Souza, nº 010, Localidade Fictícia, Almirante Tamandaré - PR, 83500-000"
        resposta = permitido.post(url, json={"q": consulta})
        item, = resposta.json["resultados"]
        self.assertEqual(item["titulo"], "Rua Doutor João de Souza, 10")
        self.assertEqual(item["chave"], "1:1")
        self.assertEqual(item["imoveis"], [1])
        self.assertIn("Localidade Ficticia · Q. 1", item["subtitulo"])
        self.assertEqual(permitido.post(url, json={"q": "Doutor João de Souza 100"}).json["resultados"], [])
        self.assertEqual(permitido.post(url, json={"q": "Praça Segredo Fictício"}).json["resultados"], [])
        self.assertEqual(self.client(uid=3).post(url, json={"q": consulta}).json["resultados"], [])
        sugestao = permitido.post(url, json={"q": "João de Sou", "sugestao": True}).json["resultados"]
        self.assertEqual(sugestao[0]["titulo"], "Rua Doutor João de Souza")
        prefixo = permitido.post(url, json={"q": "João de Souza, 1", "sugestao": True}).json["resultados"]
        self.assertEqual(prefixo[0]["titulo"], "Rua Doutor João de Souza, 10")
        self.assertEqual(permitido.post(url, json={"q": "João de Souza, 1"}).json["resultados"], [])
        self.assertEqual(self.client(uid=3).post(url, json={"q": "João de Sou", "sugestao": True}).json["resultados"], [])
        self.client().post("/geovsatt/admin/camadas/quarteiroes", data={"nome": "Quarteirões", "grupo": "Território"})
        self.assertEqual(permitido.post(url, json={"q": consulta}).json["resultados"], [])

    def test_nominatim_foi_removido_do_mapa_e_da_api(self):
        cliente = self.client()
        self.assertNotIn(b'value="nominatim"', cliente.get("/geovsatt").data)
        self.assertEqual(cliente.post("/api/geovsatt/nominatim", json={"q": "Rua Teste"}).status_code, 404)

    def test_cep_passa_somente_o_codigo_e_identifica_origem(self):
        with patch.object(geovsatt_busca._CEP_HTTP, "open") as pedir:
            resposta = MagicMock(status=200)
            resposta.read.return_value = json.dumps({
                "street": "Rua Fictícia", "city": "Almirante Tamandaré", "state": "PR",
                "location": {"coordinates": {"longitude": "-49.3", "latitude": "-25.3"}},
            }).encode()
            pedir.return_value.__enter__.return_value = resposta
            client = self.client()
            self.assertEqual(client.get("/api/geovsatt/cep/abc").status_code, 400)
            pedir.assert_not_called()
            cep = client.get("/api/geovsatt/cep/83500-000").json
            self.assertEqual(cep["logradouro"], "Rua Fictícia")
            self.assertTrue(cep["municipio_rg"])
            self.assertNotIn("location", cep)
            requisicao = pedir.call_args.args[0]
            self.assertEqual(requisicao.full_url, "https://brasilapi.com.br/api/cep/v2/83500000")
            resposta.read.assert_called_once_with(16_385)
            pedir.side_effect = HTTPError(requisicao.full_url, 404, "Not found", {}, io.BytesIO())
            self.assertEqual(client.get("/api/geovsatt/cep/83500-000").status_code, 404)
            pedir.side_effect = HTTPError(requisicao.full_url, 301, "Moved", {}, io.BytesIO())
            self.assertEqual(client.get("/api/geovsatt/cep/83500-000").status_code, 502)

    def test_ceps_por_logradouro_preserva_bairros_e_trechos(self):
        url = "/api/geovsatt/ceps-por-logradouro"
        rua = {"logradouro": "Rua da Praça", "localidade": "Almirante Tamandaré", "uf": "PR"}
        postal = [
            rua | {"cep": "83501-020", "bairro": "Jardim 1", "complemento": "lado par", "unidade": "Ignorar"},
            rua | {"cep": "83501020"},
            rua | {"cep": "83501-021", "bairro": "Jardim 2"},
            rua | {"cep": "99999-999", "localidade": "Outro município"},
        ]
        client = self.client(uid=3)
        with patch.object(geovsatt_busca._CEP_HTTP, "open") as pedir:
            resposta = MagicMock(status=200)
            resposta.read.return_value = json.dumps(postal).encode()
            pedir.return_value.__enter__.return_value = resposta
            self.assertEqual(client.post(url, json={"logradouro": "R."}).status_code, 400)
            self.assertEqual(client.post(url, json={"logradouro": "https://example.com"}).status_code, 400)
            self.assertEqual(client.post(url, json={"logradouro": []}).status_code, 400)
            self.assertEqual(self.geo.test_client().post(url, json={"logradouro": "Rua da Praça"}).status_code, 302)
            pedir.assert_not_called()
            obtidos = client.post(url, json={"logradouro": "  Rua da Praça, 150, Bairro  "}).json["resultados"]
            self.assertEqual(obtidos, [
                {"cep": "83501-020", "bairro": "Jardim 1", "complemento": "lado par", "logradouro": "Rua da Praça"},
                {"cep": "83501-021", "bairro": "Jardim 2", "complemento": "", "logradouro": "Rua da Praça"},
            ])
            self.assertEqual(pedir.call_args.args[0].full_url,
                             "https://viacep.com.br/ws/PR/Almirante%20Tamandar%C3%A9/Rua%20da%20Pra%C3%A7a/json/")
            resposta.read.return_value = b"[]"
            self.assertEqual(client.post(url, json={"logradouro": "Sem resultado"}).json["resultados"], [])
            resposta.read.return_value = b'{"erro":true}'
            self.assertEqual(client.post(url, json={"logradouro": "Rua da Praça"}).status_code, 502)


if __name__ == "__main__":
    unittest.main()
