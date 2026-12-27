"""Migra interface e cache local da Central no mesmo endereço de teste."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import zipfile

from jinja2 import FileSystemLoader
from playwright.sync_api import expect, sync_playwright
from waitress import create_server

ROOT = Path(__file__).resolve().parents[1]
if ROOT == Path(r"C:\endemias"):
    raise SystemExit("Use uma cópia de trabalho isolada.")
sys.path.insert(0, str(ROOT))


def ensaiar(tmp):
    anterior = tmp / "anterior"
    anterior.mkdir()
    arquivo = subprocess.check_output(
        ["git", "archive", "--format=zip", "68fc3638", "static", "templates"], cwd=ROOT
    )
    with zipfile.ZipFile(io.BytesIO(arquivo)) as zip_anterior:
        zip_anterior.extractall(anterior)
    os.environ.update(
        ENDEMIAS_INSTANCE_DIR=str(tmp), ENDEMIAS_DB_PATH=str(tmp / "seed.db"),
        ENDEMIAS_TEST_DB_ISOLATED="1", ENDEMIAS_DB_BACKEND="sqlite",
        ENDEMIAS_AMBIENTE="teste", ENDEMIAS_TEST_BLOCK_CONTAOVOS_NETWORK="1",
    )
    from scripts.preparar_massa_web_teste import preparar
    from app_core import campo_release, version
    preparar(tmp / "seed.db")
    from tests.test_formularios_kobo import ApiFormularioTests

    ApiFormularioTests.setUpClass()
    teste = ApiFormularioTests()
    teste.setUp()
    teste.f.sql("UPDATE usuarios SET nivel='usuario', id_agente=1 WHERE id_usuario=5")
    app = teste.f.apps["endemias"]
    candidata, label = version.APP_VERSION, version.APP_VERSION_LABEL
    loader, static_path = app.jinja_loader, app.static_folder

    def interface(antiga):
        version.APP_VERSION = campo_release.APP_VERSION = "2.66.1" if antiga else candidata
        version.APP_VERSION_LABEL = "Endemias v2.66.1 - dezembro/2026" if antiga else label
        app.jinja_loader = FileSystemLoader(anterior / "templates") if antiga else loader
        app.static_folder = str(anterior / "static") if antiga else static_path
        app.jinja_env.cache.clear()

    interface(True)
    servidor = create_server(app, host="127.0.0.1", port=0, map={})
    threading.Thread(target=servidor.run, daemon=True).start()
    base = "http://127.0.0.1:" + str(servidor.effective_port)
    url = base + "/formularios/campo-offline"
    cookie = teste.f.client("endemias", 5).get_cookie(app.config["SESSION_COOKIE_NAME"])

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel=os.getenv("CAMPO_BROWSER", "msedge"))
            contexto = browser.new_context(viewport={"width": 390, "height": 844})
            contexto.add_cookies([dict(name=cookie.key, value=cookie.value, url=base)])
            pagina = contexto.new_page()
            erros = []
            pagina.on("pageerror", lambda e: erros.append(str(e)))
            requisicoes = {"ortofoto": 0, "base": 0}
            assinatura = "b" * 64

            def ortofoto(route):
                requisicoes["ortofoto"] += 1
                route.fulfill(json={"total": 1, "mosaicos": [[12, 1, 2, "AA=="]],
                                    "proximo": None, "tipo": "image/jpeg"})

            def mapa_base(route):
                if route.request.post_data_json.get("versao_local") == assinatura:
                    linhas = [{"reutilizar": assinatura}]
                else:
                    requisicoes["base"] += 1
                    linhas = [{"estilo": {"version": 8}, "total": 1, "versao": assinatura},
                              {"chave": "tile/9/1/2", "dados": "AA=="}, {"concluido": True}]
                route.fulfill(content_type="application/x-ndjson",
                              body="".join(json.dumps(linha)+"\n" for linha in linhas))

            pagina.route("**/ortofoto", lambda rota: rota.fulfill(
                json={"versao": 13, "id": "ortofoto-teste", "limites": [-50, -26, -49, -25]}))
            pagina.route("**/ortofoto/13/pacote?*", ortofoto)
            pagina.route("**/openfreemap", mapa_base)

            def preparar_pagina(versao, status):
                pagina.goto(url)
                expect(pagina.locator("html")).to_have_attribute("data-versao", versao)
                pagina.locator("#campo-dispositivo").evaluate("el=>el.open=true")
                pagina.click("#campo-offline-preparar")
                expect(pagina.locator("#campo-offline-status")).to_contain_text(status, timeout=50000)

            preparar_pagina("2.66.1", "Pronto para uso offline")
            referencia = pagina.evaluate("async()=> (await CampoOffline.pacote(5)).ortofoto.copia")
            contexto.set_offline(True)
            pagina.goto(base+"/formularios/kobo/BRI")
            pagina.select_option('[data-field][data-path="Onde_vai_ser_realizado_o_trata"]', "outro")
            campo = pagina.locator('[data-field][data-path="group_pt6ft99/N_mero"]')
            campo.fill("453")
            expect(pagina.locator("#fk-save-status")).to_contain_text("Rascunho salvo")
            registro = pagina.evaluate("async()=> (await CampoOffline.listar(5))[0]")
            assert registro["payload"]["values"]["group_pt6ft99/N_mero"] == "453"
            uuid = registro["uuid"]
            rascunho = base + "/formularios/kobo/BRI?local=" + uuid

            interface(False)
            contexto.set_offline(False)
            consulta = browser.new_context()
            login = consulta.new_page()
            login.goto(base + "/login")
            expect(login.get_by_text(label, exact=True)).to_be_visible()
            consulta.close()
            preparar_pagina(candidata, candidata)
            assert pagina.evaluate("async()=> (await CampoOffline.pacote(5)).ortofoto.copia") == referencia
            assert requisicoes == {"ortofoto": 1, "base": 2}, requisicoes
            contexto.set_offline(True)
            pagina.goto(rascunho)
            expect(campo).to_have_value("453")
            expect(pagina.locator("#fk-rede")).to_have_text("Sem internet")
            expect(pagina.locator("html")).to_have_attribute("data-versao", candidata)
            assert not erros, erros
            browser.close()
    finally:
        servidor.close()
        interface(False)
        teste.doCleanups()
        ApiFormularioTests.tearDownClass()


if __name__ == "__main__":
    (ROOT / ".venv").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="atualizacao-campo-", dir=ROOT / ".venv",
                                     ignore_cleanup_errors=True) as pasta:
        ensaiar(Path(pasta))
    print("OK - atualização 2.66.1, rascunho recuperado offline e ortofoto reaproveitada.")
