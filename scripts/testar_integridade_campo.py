"""Ensaio em navegador com conta comum, SQLite descartável e mapas simulados."""
import json, os, sys, tempfile, threading
from urllib.parse import parse_qs, urlsplit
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
        ENDEMIAS_DB_PATH=str(dbpath), ENDEMIAS_TEST_DB_ISOLATED="1", ENDEMIAS_INSTANCE_DIR=str(tmp),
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
    from tests.test_formularios_kobo import definicao_pe
    forms[0] = definicao_pe()
    (tmp/"schemas.json").write_text(json.dumps({"forms":forms}),encoding="utf-8")
    from scripts.preparar_massa_web_teste import preparar
    preparar(dbpath)
    from app_core import db, formularios
    with closing(db.connect(str(dbpath))) as conn, conn:
        formularios.ensure_schema(conn)
        conn.execute("UPDATE usuarios SET id_agente=1 WHERE usuario='ficticio4'")
    from datetime import date
    from app_core import mapa_ovitrampas_campo, ovitrampas
    original_mapa = mapa_ovitrampas_campo.pacote

    def mapa_ficticio(*args):
        dados = original_mapa(*args)
        dados["diarios"] = [{"id": 1, "nome": "Diário teste", "sem_coordenadas": 0}]
        dados["ovitrampas"] = {"type": "FeatureCollection", "features": [
            {"type": "Feature", "geometry": {"type": "Point", "coordinates": [-49.31 + parada/1000, -25.32]},
             "properties": {"ovitrampa_id": f"OX{parada}", "situacao": "Ativa",
                            "diarios": [{"id": 1, "nome": "Diário teste", "ordem": parada}]}}
            for parada in (2, 1)
        ]}
        return dados

    def agenda_ficticia(target, ano):
        hoje = date.today()
        dia = hoje if ano == hoje.year else date(ano, 1, 10)
        return {"eventos": [
            {"data": dia.isoformat(), "movimento": "troca", "movimento_label": "Troca",
             "grupo_nome": "Grupo A", "grupo_cor": "#15833a", "agentes": [{"id_agente": 1}]},
            {"data": dia.isoformat(), "movimento": "troca", "movimento_label": "Troca",
             "grupo_nome": "Grupo B", "grupo_cor": "#234589", "agentes": [{"id_agente": 2}]},
            {"data": dia.isoformat(), "movimento": "feriado", "grupo_nome": "Feriado de teste"}
        ]}

    mapa_ovitrampas_campo.pacote = mapa_ficticio
    ovitrampas.calendario_dados = agenda_ficticia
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
        def informe(resposta):
            return resposta.url.endswith("/campo/acompanhamento") and resposta.request.method == "POST"

        with page.expect_response(informe) as inicial:
            page.get_by_role("button",name="Entrar",exact=True).click()
        assert inicial.value.ok
        page.wait_for_url(url+"/formularios/campo-offline")
        expect(page.get_by_role("heading",name="Central de campo")).to_be_visible()
        expect(page.locator("#sidebarMobileOpen")).to_have_count(0)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        home = page.url
        expect(page.locator("#campo-conexao")).to_have_text("Conectado ao sistema")
        expect(page.locator("#campo-hoje-visitas")).to_have_text("0")
        page.locator("#campo-dispositivo > summary").click()
        page.click("#campo-conferir-aparelho")
        expect(page.locator("#campo-aparelho-lista")).to_contain_text("Código do aparelho")
        page.locator("#campo-dialogo-aparelho").get_by_role("button",name="Fechar").click()
        page.locator("#campo-dispositivo > summary").click()
        with closing(db.connect(str(dbpath))) as conn:
            codigo = conn.execute("SELECT aparelho FROM campo_acompanhamento WHERE id_usuario=4").fetchone()[0]
        assert len(codigo) == 32
        page.locator("#diarios > summary").click()
        page.click('[data-fixar="TBO"]')
        expect(page.locator("#campo-favorito")).to_have_text("Bloqueio de Ovitrampa")
        transferencias = {"inicio": 0, "restante": 0, "base": 0, "reuso": 0}
        versao_base = "a" * 64
        estados_rg = []
        estados_agenda = []
        estados_mapa = []
        page.on("response", lambda r: estados_rg.append(r.json()) if r.url.endswith("/rg/pacote-offline") and r.ok else None)
        page.on("response", lambda r: estados_mapa.append(r.json()) if "/mapa-ovitrampas?partes=1" in r.url and r.ok else None)
        page.on("response", lambda r: estados_agenda.append(r.status) if "/campo/agenda?ano=" in r.url else None)

        def base_offline(rota):
            if rota.request.post_data_json.get("versao_local") == versao_base:
                transferencias["reuso"] += 1
                eventos = [{"reutilizar": versao_base}]
            else:
                transferencias["base"] += 1
                eventos = [{"estilo": {"version": 8}, "recorte": rota.request.post_data_json["recorte"],
                            "total": 1, "versao": versao_base},
                           {"chave": "tile/9/1/2", "dados": "AA=="}, {"concluido": True}]
            rota.fulfill(content_type="application/x-ndjson", body="".join(json.dumps(evento)+"\n" for evento in eventos))

        def ortofoto_offline(rota):
            cursor = parse_qs(urlsplit(rota.request.url).query).get("apos")
            if cursor:
                transferencias["restante"] += 1
                if transferencias["restante"] == 1:
                    return rota.fulfill(status=503, json={"erro": "Interrupção simulada"})
            else:
                transferencias["inicio"] += 1
            rota.fulfill(json={"mosaicos": [[12, 1, 3 if cursor else 2, "AA=="]], "total": 2,
                               "tipo": "image/jpeg", "proximo": None if cursor else "12/1/2"})

        page.route("**/openfreemap", base_offline)
        page.route("**/ortofoto", lambda rota: rota.fulfill(json={"id": "ortofoto-teste", "versao": 13, "limites": [-49.5, -25.5, -49.2, -25.2], "zoom_min": 12, "zoom_max": 18}))
        page.route("**/ortofoto/13/pacote?*", ortofoto_offline)
        page.locator("#campo-dispositivo > summary").click()
        page.click("#campo-offline-preparar")
        expect(page.locator("#campo-offline-status")).to_contain_text("Preparação offline parcial", timeout=30000)
        expect(page.locator("#campo-offline-componentes")).to_contain_text("Interrupção simulada")
        pack = page.evaluate("""async()=> (await (await caches.match('/__endemias_campo_user')).json()).pack""")
        page.locator("#campo-offline-reparo summary").click()
        page.click('[data-reparo="ortofoto"]')
        expect(page.locator("#campo-offline-status")).to_contain_text("Pronto para uso offline", timeout=30000)
        assert transferencias == {"inicio": 1, "restante": 2, "base": 1, "reuso": 0}, transferencias
        assert len(estados_rg) == 1
        assert page.evaluate("""async()=> (await (await caches.match('/__endemias_campo_user')).json()).pack""")==pack
        page.click("#campo-offline-preparar")
        expect(page.locator("#campo-offline-status")).to_contain_text("Pronto para uso offline", timeout=30000)
        assert transferencias == {"inicio": 1, "restante": 2, "base": 1, "reuso": 1}, transferencias
        assert estados_rg[-1]["inalterado"]
        assert estados_agenda[-3:] == [304, 304, 304], estados_agenda
        assert "ruas" in estados_mapa[0] and "quarteiroes" in estados_mapa[0]
        assert "ruas" not in estados_mapa[-1] and "quarteiroes" not in estados_mapa[-1]
        with closing(db.connect(str(dbpath))) as conn, conn:
            conn.execute("UPDATE registro_geografico_imoveis SET observacao='Atualizado'")
        page.click('[data-reparo="rg"]')
        expect(page.locator("#campo-offline-status")).to_contain_text("Pronto para uso offline", timeout=30000)
        assert len(estados_rg[-1]["linhas"]) == 1
        assert transferencias == {"inicio": 1, "restante": 2, "base": 1, "reuso": 1}, transferencias
        context.set_offline(True)
        page.locator("#campo-dispositivo").evaluate("el => el.open = true")
        page.click("#campo-conferir-aparelho")
        expect(page.locator("#campo-aparelho-status")).to_have_text("Preparação offline conferida.")
        expect(page.locator("#campo-aparelho-lista")).to_contain_text("2 mosaicos conferidos")
        expect(page.locator("#campo-aparelho-lista")).to_contain_text(codigo[:8].upper())
        context.grant_permissions(["geolocation"])
        context.set_geolocation({"latitude": -25.32, "longitude": -49.3098, "accuracy": 12})
        page.click("#campo-testar-gps")
        expect(page.locator("#campo-aparelho-gps")).to_contain_text("12 m")
        page.locator("#campo-dialogo-aparelho").get_by_role("button",name="Fechar").click()
        page.click("#campo-proxima-atividade")
        expect(page.locator("#agenda-status")).to_contain_text("Cópia offline")
        expect(page.locator(".campo-agenda-marcas span")).to_have_count(3)
        page.check("#agenda-meus")
        expect(page.locator(".campo-agenda-marcas span")).to_have_count(2)
        page.click("#agenda-seguinte")
        expect(page.locator("#agenda-eventos")).to_contain_text("Grupo A")
        expect(page.locator("#agenda-eventos")).to_contain_text("Feriado de teste")
        expect(page.locator("#agenda-eventos")).not_to_contain_text("Grupo B")
        page.goto(home+"/mapa-ovitrampas")
        expect(page.locator("#campo-mapa-status")).to_contain_text("2 ovitrampas")
        page.locator("#campo-mapa-menu > summary").click()
        expect(page.locator('#campo-mapa-base option[value="esri"]')).to_be_disabled()
        expect(page.locator("#campo-mapa-base")).to_have_value("ortofoto-offline")
        page.select_option("#campo-mapa-diario","1")
        page.click("#campo-mapa-parada-proxima")
        expect(page.locator(".leaflet-popup")).to_contain_text("Ovitrampa OX1")
        page.locator(".leaflet-popup").get_by_role("button",name="Próxima parada").click()
        expect(page.locator(".leaflet-popup").filter(has_text="Ovitrampa OX2")).to_be_visible()
        context.grant_permissions(["geolocation"])
        context.set_geolocation({"latitude": -25.32, "longitude": -49.3098, "accuracy": 12})
        page.click("#campo-mapa-gps")
        expect(page.locator("#campo-mapa-parada")).to_contain_text("cerca de")
        page.click("#campo-mapa-gps")
        page.goto(home)
        expect(page.locator("#campo-conexao")).to_have_text("Sem internet")
        expect(page.locator("#campo-hoje-fonte")).to_contain_text("Visitas consultadas")
        page.set_viewport_size({"width":320,"height":800})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.click("#campo-favorito")
        expect(page.locator("#fk-rede")).to_have_text("Sem internet")
        expect(page.locator("#fk-secoes option[value='fk-secao-0']")).to_have_count(1)
        page.select_option("#fk-secoes","fk-secao-0")
        expect(page.locator("#fk-secao-0")).to_be_focused()
        page.locator('[data-field][data-path="Data"]').fill("2026-12-17")
        expect(page.locator("#fk-save-status")).to_contain_text("Rascunho salvo")
        page.click("#fk-listar")
        expect(page.locator("#fk-lista")).to_contain_text("Rascunho")
        page.click("#fk-ir-acoes")
        expect(page.locator("#fk-acoes")).to_be_focused()
        page.click("#fk-voltar-campo")
        expect(page.locator("#campo-hoje-rascunhos")).to_have_text("1")
        page.click("#campo-continuar")
        expect(page.locator('[data-field][data-path="Data"]')).to_have_value("2026-12-17")
        page.on("dialog", lambda dialog: dialog.accept())
        page.click("#fk-apagar")
        page.click("#fk-voltar-campo")
        expect(page.locator("#campo-hoje-rascunhos")).to_have_text("0")
        expect(page.locator("#campo-continuar")).to_be_hidden()
        page.set_viewport_size({"width":390,"height":844})
        page.goto(url+"/formularios/rg-campo")
        page.select_option("#rgc-territorio", index=1)
        page.select_option("#rgc-quadra", index=1)
        page.click("#rgc-preencher")
        expect(page.locator("#rgc-app")).to_have_class("rgc-modo-compacta")
        page.click('[data-action="referencia"]')
        expect(page.locator("#rgc-referencia-status")).to_contain_text("Cópia offline")
        expect(page.locator("#rgc-referencia-lista")).to_contain_text("Rua Ficticia")
        expect(page.locator("#rgc-referencia-lista")).to_contain_text("Atualizado")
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
        expect(page.locator("#campo-hoje-fila")).to_have_text("1")
        page.click("#campo-conferir-dia")
        expect(page.locator("#campo-producao-lista")).to_contain_text("Envios pendentes no aparelho · 1")
        page.click("#campo-producao-sync")
        expect(page.locator("#campo-producao-sync-status")).to_contain_text("Sem internet")
        page.locator("#campo-dialogo-dias").get_by_role("button",name="Fechar").click()
        context.set_offline(False)
        expect(page.locator("#campo-sync-status")).to_contain_text("1 recebido")
        expect(page.locator("#campo-ultimo-envio")).to_be_visible()
        page.click("#campo-conferir-dia")
        expect(page.locator("#campo-producao-lista")).to_contain_text("Formulários recebidos hoje · 1")
        page.locator("#campo-dialogo-dias").get_by_role("button",name="Fechar").click()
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
        page.click('[data-situacao="revisao"]')
        expect(page.locator(".campo-visita-situacao").get_by_text("Em revisão", exact=True)).to_be_visible()
        page.locator("#campo-visitas-itens summary").first.click()
        expect(page.locator(".campo-visita-passos")).to_contain_text("Recebido pelo sistema")
        # Uma visita PE recebida para revisão já entra no dia. O RG não é visita.
        page.goto(home)
        expect(page.locator("#campo-hoje-visitas")).to_have_text("0")
        context.set_offline(True)
        antigo = page.evaluate("""async () => {
            const pe=(await CampoOffline.pacote(4)).esquemas.PE;
            const uuid=crypto.randomUUID();
            await CampoOffline.salvar({usuario:4,uuid,tipo:'PE',status:'rascunho',atualizado:Date.now(),
                payload:{versao:pe.tratamento_anterior.versao,repeats:{},values:{
                    'group_rb5ho54/Houve_tratamento_quimico':'bti__p',
                    'group_rb5ho54/Tipo':'natular__pastilha',
                    'group_rb5ho54/Quantidade_usada':'4',
                    'group_rb5ho54/Quantidade_carga':'4'}}});
            return uuid;
        }""")
        page.goto(url+"/formularios/kobo/PE?local="+antigo)
        expect(page.locator('[data-field][data-path$="/Tipo"]')).to_have_value("natular__pastilha")
        expect(page.locator('[data-field][data-path$="/Quantidade_usada"]')).to_have_value("4")
        page.click("#fk-novo")
        page.locator('[data-field][data-path="Digite_a_data"]').fill(date.today().isoformat())
        houve = page.locator('[data-field][data-path$="/Houve_tratamento_quimico"]')
        carga = page.locator('[data-field][data-path$="/Quantidade_carga"]')
        houve.select_option("natular__pastilha")  # Código original de Não.
        expect(carga).to_be_hidden()
        houve.select_option("bti__p")
        expect(page.locator('[data-field][data-path$="/Tipo"], [data-field][data-path$="/Quantidade_usada"]')).to_have_count(0)
        expect(page.locator("#fk-campos")).to_contain_text("colher medidora pequena")
        carga.fill("2.5")
        page.locator('[data-field][data-path$="/Quantidade_dep_sitos_tratados"]').fill("3")
        page.click('[data-action="enviado"]')
        expect(page.locator("#fk-acao-status")).to_contain_text("fila")
        page.click("#fk-voltar-campo")
        expect(page.locator("#campo-hoje-fila")).to_have_text("1")
        expect(page.locator("#campo-hoje-visitas")).to_have_text("0")
        context.set_offline(False)
        expect(page.locator("#campo-hoje-visitas")).to_have_text("1")
        expect(page.locator("#campo-hoje-fonte")).to_contain_text("Em revisão: 1")
        page.click("#campo-conferir-dia")
        expect(page.locator("#campo-producao-lista")).to_contain_text("Visitas de hoje em revisão · 1")
        page.locator("#campo-dialogo-dias").get_by_role("button",name="Fechar").click()
        # Injetar três fichas locais em correção sem criar visitas oficiais.
        with page.expect_response(informe):
            page.goto(home)
        page.evaluate("""async () => {
            for(let i=0;i<3;i++) {
                await CampoOffline.salvar({usuario:4,uuid:crypto.randomUUID(),tipo:'BRI',
                    status:'corrigir',erro:'Conferir número',atualizado:Date.now()-90000000});
            }
        }""")
        with page.expect_response(informe) as celular:
            page.reload()
        assert celular.value.ok
        assert celular.value.request.post_data_json["aparelho"] == codigo
        assert celular.value.request.post_data_json["pendentes"] == 3
        tablet = browser.new_context(viewport={"width":1024,"height":768})
        tablet.add_cookies(context.cookies())
        segunda = tablet.new_page()
        with segunda.expect_response(informe) as vazio:
            segunda.goto(home)
        assert vazio.value.ok
        assert vazio.value.request.post_data_json["aparelho"] != codigo
        assert vazio.value.request.post_data_json["pendentes"] == 0
        gestor = browser.new_page()
        gestor.goto(url+"/login")
        gestor.locator("[name=usuario]").fill("admin")
        gestor.locator("[name=senha]").fill("SenhaSomenteDeTeste123!")
        gestor.get_by_role("button",name="Entrar",exact=True).click()
        gestor.goto(url+"/formularios?aba=acompanhamento")
        detalhe = gestor.locator(".campo-informes").filter(has_text=codigo[:8].upper())
        expect(detalhe.locator("summary")).to_contain_text("3 para enviar")
        expect(detalhe).to_contain_text("Fila há 24 h")
        expect(detalhe).to_contain_text("Envios com falha · 3")
        assert not errors, errors
        browser.close()
    server.close()
    print("OK - Central offline, diagnóstico do aparelho, produção do dia e acompanhamento dos envios.")
