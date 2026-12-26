"""Exercita a fila com 32 envios de BRI fictícios em duas páginas no Edge."""
import os
import sys
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright, expect
from waitress import create_server

root = Path(__file__).resolve().parents[1]
if root == Path(r"C:\endemias"):
    raise SystemExit("Execute em uma cópia de trabalho isolada.")
sys.path.insert(0, str(root))
(root / ".venv").mkdir(exist_ok=True)
with tempfile.TemporaryDirectory(dir=root / ".venv", ignore_cleanup_errors=True) as diretorio:
    tmp = Path(diretorio)
    os.environ.update(ENDEMIAS_INSTANCE_DIR=str(tmp), ENDEMIAS_DB_PATH=str(tmp / "seed.db"),
                      ENDEMIAS_TEST_DB_ISOLATED="1", ENDEMIAS_DB_BACKEND="sqlite",
                      ENDEMIAS_AMBIENTE="teste", ENDEMIAS_TEST_BLOCK_CONTAOVOS_NETWORK="1")
    from scripts.preparar_massa_web_teste import preparar
    preparar(tmp / "seed.db")
    from tests.test_formularios_kobo import ApiFormularioTests, db
    ApiFormularioTests.setUpClass()
    t = ApiFormularioTests()
    t.setUp()
    app = t.f.apps["endemias"]
    antes = db.scalar(str(t.f.path), "SELECT COUNT(*) FROM bri_registros")
    for i in range(32):
        t.payload["values"]["group_pt6ft99/N_mero"] = str(50+i)
        assert t.send().status_code == 200
    server = create_server(app, host="127.0.0.1", port=0, map={})
    threading.Thread(target=server.run, daemon=True).start()
    url = "http://127.0.0.1:" + str(server.effective_port)
    cookie = t.client.get_cookie(app.config["SESSION_COOKIE_NAME"])
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel=os.getenv("CAMPO_BROWSER", "msedge"))
            context = browser.new_context(viewport=dict(width=390, height=840))
            context.add_cookies([dict(name=cookie.key, value=cookie.value, url=url)])
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(url + "/formularios?aba=revisao&tipo=kobo_BRI")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            marcados = page.locator(".fila-marcar")
            expect(marcados).to_have_count(30)
            marcados.first.check()
            page.locator(".fila-paginacao a").last.click()
            expect(page.locator("#fila-contagem")).to_contain_text("1 selecionado")
            page.locator(".fila-paginacao a").first.click()
            expect(marcados.first).to_be_checked()
            page.click("#fila-editar")
            page.select_option("#fila-campo", "Digite_a_data")
            page.fill("#fila-valor input", "2026-06-07")
            page.click("#fila-conferir")
            expect(page.locator("#fila-resumo")).to_contain_text("2026-06-07")
            page.click("#fila-confirmar")
            expect(page.locator("#fila-progresso")).to_contain_text("salvas em revisão")
            page.click("#fila-cancelar")
            expect(page.locator(".fila-situacao").first).to_have_text("Em revisão")
            page.wait_for_load_state("load")
            expect(page.locator("#fila-contagem")).to_have_text("0 selecionado(s)")
            page.locator(".fila-detalhe").first.click()
            editor = page.frame_locator("#fila-editor")
            expect(editor.locator("#fk-status")).to_contain_text("carregado do servidor", timeout=10000)
            editor.locator("#fk-campos input[type=date]").first.fill("2026-06-08")
            editor.locator("[data-action=editar]").click()
            expect(editor.locator("#fk-status")).to_contain_text("registrada")
            page.click("#fila-fechar")
            expect(page.locator(".fila-card time").first).to_have_text("08/06/2026")
            expect(page.locator("#fila-contagem")).to_have_text("0 selecionado(s)")
            page.click("#fila-aceitar-todos")
            expect(page.locator("#fila-progresso")).to_contain_text("32 apto", timeout=45000)
            page.click("#fila-confirmar")
            expect(page.locator("#fila-progresso")).to_contain_text("32 registro(s) oficializado", timeout=120000)
            assert db.scalar(str(t.f.path), "SELECT COUNT(*) FROM bri_registros") == antes + 32
            assert db.scalar(str(t.f.path), "SELECT COUNT(*) FROM formularios_edicoes WHERE id_formulario=32") >= 2
            assert not errors, errors
            browser.close()
    finally:
        server.close()
        t.doCleanups()
        ApiFormularioTests.tearDownClass()
    print("OK - seleção entre páginas, edições e 32 registros oficiais de teste.")
