"""Ensaio em navegador com conta comum, SQLite descartável e mapas simulados."""
import json, os, sys, tempfile, threading
from pathlib import Path
from contextlib import closing


root = Path(__file__).resolve().parents[1]
if root == Path(r"C:\endemias"):
    raise SystemExit("Execute somente em cópia de trabalho isolada.")
sys.path.insert(0, str(root))
(root / ".venv").mkdir(exist_ok=True)
with tempfile.TemporaryDirectory(prefix="central-campo-", dir=root / ".venv", ignore_cleanup_errors=True) as directory:
    tmp = Path(directory)
    dbpath = tmp / "teste.db"
    os.environ.update(ENDEMIAS_AMBIENTE="teste", ENDEMIAS_DB_BACKEND="sqlite",
        ENDEMIAS_DB_PATH=str(dbpath), ENDEMIAS_INSTANCE_DIR=str(tmp),
        ENDEMIAS_SECRET_KEY_PATH=str(tmp/"secret.key"), ENDEMIAS_ANEXOS_DIR=str(tmp/"anexos"),
        ENDEMIAS_UPLOAD_TEMP=str(tmp/"uploads"), ENDEMIAS_LOG_PATH=str(tmp/"teste.log"),
        ENDEMIAS_KOBO_CONFIG_PATH=str(tmp/"kobo.json"), ENDEMIAS_BACKUP_DIR=str(tmp/"backup"),
        ENDEMIAS_BACKUP_COMPLETO_DIR=str(tmp/"completo"), ENDEMIAS_TEST_BLOCK_CONTAOVOS_NETWORK="1",
        ENDEMIAS_FORMULARIOS_KOBO_SCHEMA=str(tmp/"schemas.json"),
        ENDEMIAS_FORMULARIOS_OFFLINE_USUARIO="outra")
    def fld(name, kind="text", **kw):
        return dict(name=name,label=name,type=kind,**kw)
    forms=[]
    for tipo in ('PE','TB','TBO','PVE','BRI','RECOLHIMENTO','LIRAA'):
        forms.append(dict(tipo=tipo, survey=[
            fld("Data","date",required=True),
            fld("Hora_inicio","time",required=True),
            fld("Agentes","select_multiple",select_from_list_name="equipe",required=True),
            fld("Dados_visita","begin_group"),
            fld("Localidade","select_one",select_from_list_name="loc",required=True),
            fld("Quarteir_o",required=True),fld("Logradouro",required=True),
            fld("Numero",required=True),fld("Morador"),
            fld("","end_group"),
        ], choices=[
            dict(list_name="equipe",name="a1",label="Agente Um"),
            dict(list_name="equipe",name="a2",label="Agente Dois"),
            dict(list_name="loc",name="Tamboara",label="Tamboara"),
        ]))
    (tmp/"schemas.json").write_text(json.dumps({"forms":forms}),encoding="utf-8")
    from scripts.preparar_massa_web_teste import preparar
    preparar(dbpath)
    from app_core import db, formularios
    with closing(db.connect(str(dbpath))) as conn, conn:
        formularios.ensure_schema(conn)
        conn.execute("UPDATE usuarios SET id_agente=1 WHERE usuario='ficticio4'")
    from app import create_app
    from waitress import create_server
    from playwright.sync_api import sync_playwright, expect
    app=create_app(dict(TESTING=True, DB_PATH=str(dbpath), SETORES_ENABLED=True, SETOR="endemias",
                        TERMOS_USO_ENABLED=False, CSP_REPORT_ONLY=False))
    server=create_server(app,host="127.0.0.1",port=0,threads=4,map={})
    threading.Thread(target=server.run,daemon=True).start()
    url="http://127.0.0.1:"+str(server.effective_port)
    errors=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel=os.getenv("CAMPO_BROWSER", "msedge"),headless=True)
        context=browser.new_context(viewport={"width":390,"height":844},has_touch=True,reduced_motion="reduce")
        page=context.new_page()
        page.set_default_timeout(7000)
        page.on("pageerror",lambda err: errors.append(str(err)))
        page.goto(url+"/login")
        page.locator("[name=usuario]").fill("ficticio4")
        page.locator("[name=senha]").fill("SenhaSomenteDeTeste123!")
        page.get_by_role("button",name="Entrar",exact=True).click()
        page.wait_for_url(url+"/formularios/campo-offline")
        expect(page.get_by_role("heading",name="Central de campo")).to_be_visible()
        expect(page.locator("#sidebarMobileOpen")).to_have_count(0)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        home = page.url
        page.route("**/openfreemap", lambda r: r.fulfill(status=503, body=""))
        page.route("**/ortofoto", lambda r: r.fulfill(body="null", content_type="application/json"))
        page.locator("#campo-dispositivo summary").click()
        page.click("#campo-offline-preparar")
        expect(page.locator("#campo-offline-status")).to_contain_text("Pronto para uso offline", timeout=30000)
        context.set_offline(True)
        page.goto(url+"/formularios/rg-campo")
        page.select_option("#rgc-territorio", index=1)
        page.select_option("#rgc-quadra", index=1)
        page.click("#rgc-preencher")
        expect(page.locator("#rgc-app")).to_have_class("rgc-modo-compacta")
        page.click('[data-action="referencia"]')
        expect(page.locator("#rgc-referencia-status")).to_contain_text("Cópia offline")
        expect(page.locator("#rgc-referencia-lista")).to_contain_text("Rua Ficticia")
        page.click('[data-action="fechar-referencia"]')
        page.select_option("[data-field=rua-lista]", index=1)
        page.fill("[data-field=numero]", "56")
        page.click("[data-action=imovel-novo]")
        page.locator("[data-field=sequencia]").last.fill("3")
        for width, height in [(768,1024), (1024,768)]:
            page.set_viewport_size({"width":width,"height":height})
            expect(page.locator(".rgc-tabela thead")).to_be_visible()
            assert page.locator(".rgc-tabela-wrap").evaluate("(e)=>e.scrollWidth<=e.clientWidth+1")
        page.click("#rgc-foco")
        expect(page.locator("#rgc-foco")).to_have_attribute("aria-pressed","true")
        page.click("#rgc-foco")
        page.locator('[data-action="imovel-remover"]').last.click()
        page.click("#rgc-desfazer")
        expect(page.locator("[data-field=sequencia]").last).to_have_value("3")
        page.set_viewport_size({"width":390,"height":844})
        expect(page.locator(".rgc-tabela thead")).to_be_hidden()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.select_option("#rgc-modo","tabela")
        expect(page.locator(".rgc-tabela thead")).to_be_visible()
        page.select_option("#rgc-modo","compacta")
        expect(page.locator(".rgc-tabela thead")).to_be_hidden()
        page.click("#rgc-enviar")
        expect(page.locator("#rgc-envio-erro")).to_contain_text("Imóvel 2")
        expect(page.locator("#rgc-salvo")).to_contain_text("Salvo neste aparelho")
        page.goto(home)
        page.click("#campo-offline-rascunhos summary")
        page.locator("#campo-offline-fila a").click()
        expect(page.locator("[data-field=sequencia]").last).to_have_value("3")
        page.locator(".rgc-compacto-botao").last.click()
        page.locator('[data-action="sem-numero"]').last.click()
        expect(page.locator("[data-field=numero]").last).to_have_value("SN")
        page.click("#rgc-enviar")
        expect(page.locator("#rgc-conferencia-lista")).to_contain_text("SN")
        page.click('[data-action="confirmar-envio"]')
        expect(page.locator("#rgc-envios")).to_contain_text("Aguardando envio")
        page.goto(home)
        expect(page.locator("#campo-offline-fila")).to_contain_text("Na fila para enviar")
        context.set_offline(False)
        expect(page.locator("#campo-sync-status")).to_contain_text("1 recebido")
        page.click("#campo-offline-sincronizar")
        expect(page.locator("#campo-sync-status")).to_contain_text("Nenhum novo envio")
        rows = db.query(str(dbpath), "SELECT payload_json FROM formularios WHERE status='enviado'")
        assert len(rows) == 1
        payload = json.loads(rows[0]["payload_json"])
        assert [row["numero"] for row in payload["linhas"]] == ["56", "SN"]
        assert payload["_base_rg"] != "novo"
        page.goto(url+"/formularios/rg-campo")
        expect(page.locator("#rgc-conexao")).to_contain_text("Conectado ao sistema")
        expect(page.locator("[data-view=preparar]")).to_have_count(0)
        ident = db.scalar(str(dbpath), "SELECT id_formulario FROM formularios WHERE status='enviado'")
        original = formularios.obter(str(dbpath), ident)
        edicao = original["payload"]
        edicao["linhas"][0]["numero"] = "57"
        formularios.revisar(str(dbpath), ident, edicao, formularios.STATUS_EM_REVISAO,
                            {"id_usuario":1,"nome":"Gestor fictício"}, esperado=formularios.versao(original))
        page.goto(url+"/formularios/rg-campo?aba=envios")
        expect(page.locator("#rgc-envios")).to_contain_text("Em revisão")
        page.goto(url+"/formularios/campo-offline/minhas-visitas")
        expect(page.get_by_role("button", name="Ver devolvidos")).to_have_count(0)
        expect(page.locator(".campo-visita-situacao").get_by_text("Em revisão", exact=True)).to_be_visible()
        assert not errors, errors
        browser.close()
    server.close()
    print("OK - RG offline, retomada, bloqueio de linha incompleta e sincronização sem duplicação.")
