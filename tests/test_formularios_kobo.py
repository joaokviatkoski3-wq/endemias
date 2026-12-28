"""Definições e envios fictícios; não lê credenciais nem respostas reais."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from uuid import uuid4

from app_core import formularios_kobo as core,formularios as forms,db


def definicao(tipo='BRI'):
    def field(name,kind='text',**kw):return {'name':name,'type':kind,'label':[name],**kw}
    return {'tipo':tipo,'sector':'endemias','survey':[
        field('Digite_a_data','date',required=True),field('Digite_a_hora','time'),
        field('Onde_vai_ser_realizado_o_trata','select_one',required=True,select_from_list_name='destino'),
        field('group_pt6ft99','begin_group',relevant="${Onde_vai_ser_realizado_o_trata} = 'outro'"),
        field('localidade_001'),field('Logradouro_001'),field('Quarteir_o'),field('N_mero','integer'),field('','end_group'),
        field('group_rb5ho54','begin_group'),field('Quantidade_de_carga','decimal'),field('','end_group'),
        field('group_jr1vc40','begin_repeat'),field('N_mero_do_tubito','integer'),field('','end_repeat')],
        'choices':[{'list_name':'destino','name':'outro','label':['Outro']}]}


def definicao_pe():
    sim = "${Houve_tratamento_quimico} = 'bti__p'"
    return {"tipo": "PE", "survey": [
        dict(name="Digite_a_data", type="date", required=True),
        dict(name="Digite_a_hora", type="time"),
        dict(name="group_rb5ho54", type="begin_group"),
        dict(name="Houve_tratamento_quimico", type="select_one", select_from_list_name="houve"),
        dict(name="Tipo", type="select_one", select_from_list_name="produto", relevant=sim, required=True),
        dict(name="Quantidade_usada", type="decimal", relevant=sim, required=True),
        dict(name="Quantidade_dep_sitos_tratados", type="integer", relevant=sim, required=True),
        dict(name="Quantidade_carga", type="integer", relevant=sim, required=True),
        dict(type="end_group"),
    ], "choices": [
        dict(list_name="houve", name="bti__p", label="Sim"),
        dict(list_name="houve", name="natular__pastilha", label="Não"),
        dict(list_name="produto", name="bti__p", label="BTI (pó)"),
        dict(list_name="produto", name="natular__pastilha", label="Natular"),
    ]}


def preenchimento(tree):
    return {'versao':tree['versao'],'values':{'Digite_a_data':'2026-06-03','Digite_a_hora':'08:00',
        'Onde_vai_ser_realizado_o_trata':'outro','group_pt6ft99/localidade_001':'Localidade Ficticia',
        'group_pt6ft99/Logradouro_001':'Rua Ficticia','group_pt6ft99/Quarteir_o':'42','group_pt6ft99/N_mero':'12',
        'group_rb5ho54/Quantidade_de_carga':'2.5'},'repeats':{}}


class ValidacaoFormularioTests(unittest.TestCase):
    def test_tratamento_bti_preserva_rascunhos_e_exporta_carga_por_diario(self):
        from app_core import kobo_api, liraa_kobo
        import etl

        for tipo in ("TB", "PVE", "TBO", "LIRAA"):
            with self.subTest(tipo=tipo):
                definicao = definicao_pe()
                definicao["tipo"] = tipo
                grupo = "Depositos_inspecionados" if tipo == "TBO" else "tratamento_001" if tipo == "LIRAA" else "group_rb5ho54"
                if tipo == "TBO":
                    definicao["survey"] = [
                        dict(name=grupo, type="begin_group"),
                        dict(name="Inspecionado_A1", type="integer"),
                        dict(name="Tratado_A1", type="integer"),
                        dict(name="Tipo_de_tratamento_A1", type="select_one", select_from_list_name="produto"),
                        dict(name="Quantidade_de_carga_usada_A1", type="integer", required=True,
                             relevant="${Tratado_A1} >= 1"),
                        dict(type="end_group"),
                    ]
                    valores = {grupo+"/Inspecionado_A1": 1, grupo+"/Tratado_A1": 1, "vsatt_ovitrampas": "OX1"}
                    carga = grupo+"/Quantidade_de_carga_usada_A1"
                else:
                    pergunta = "foi_tratado" if tipo == "LIRAA" else "O_im_vel_foi_Tratado_com_Larvi"
                    tratamento = [
                        dict(name=grupo, type="begin_group"),
                        dict(name=pergunta, type="select_one", select_from_list_name="yn"),
                    ]
                    condicao = "${"+pergunta+"} = 'sim'"
                    if tipo != "LIRAA":
                        tratamento.append(dict(name="Tipo_L1", type="select_one", select_from_list_name="produto",
                                               relevant=condicao))
                    for nome, kind in (("Quantidade_carga_gr", "decimal"), ("Quantidade_dep_sitos_tratados", "integer")):
                        tratamento.append(dict(name=nome, type=kind, relevant=condicao))
                    definicao["survey"] = tratamento + [dict(type="end_group")]
                    definicao["choices"] += [dict(list_name="yn", name="sim", label="Sim"),
                                             dict(list_name="yn", name="nao", label="Não")]
                    valores = {grupo+"/"+pergunta: "sim", grupo+"/Quantidade_dep_sitos_tratados": 3}
                    carga = grupo+"/Quantidade_carga_gr"
                arvore = core.esquema_campo(definicao, tipo)
                antes = core.esquema_campo(definicao, tipo, arvore["tratamento_anterior"]["versao"])
                self.assertTrue(antes["tratamento_legado"])
                self.assertEqual(bool(arvore.get("campo_v2")), tipo != "LIRAA")
                campos = {n["name"]:n for n in core.percorrer(arvore["nodes"])}
                self.assertNotIn("Tipo_L1", campos)
                self.assertNotIn("Tipo_de_tratamento_A1", campos)
                self.assertIn("colher medidora pequena", campos[carga.split("/")[-1]]["hint"])
                payload = dict(versao=arvore["versao"], values=valores)
                with self.assertRaisesRegex(ValueError, "obrigatório"):
                    core.validar(arvore, payload)
                valores[carga] = 0
                with self.assertRaisesRegex(ValueError, "maior que zero"):
                    core.validar(arvore, payload)
                valores[carga] = "1,5"
                registro = core.registro(arvore, payload, str(uuid4()))
                linha = kobo_api._ensure_visit_columns(kobo_api._flat_record(registro), tipo, {}, registro)
                if tipo == "TBO":
                    deposito, = etl.extrair_depositos(linha, tipo)
                    self.assertEqual((deposito["qtd_carga"], deposito["tipo_tratamento"]), (1.5, "bti__p"))
                elif tipo == "LIRAA":
                    self.assertEqual(json.loads(liraa_kobo._tratamento(registro))["Quantidade_carga_gr"], 1.5)
                else:
                    self.assertEqual(etl.extrair_tratamentos(linha, tipo), [
                        dict(tipo="bti__p", quantidade_carga=1.5, qtd_depositos_tratados=3)])

    def setUp(self):self.tree=core.compilar(definicao());self.payload=preenchimento(self.tree)

    def test_dez_tipos_compativeis_registrados(self):
        for tipo in core.TITULOS:self.assertIsNotNone(forms.formulario_por_tipo('kobo_'+tipo))

    def test_tipo_condicoes_e_registro_com_identificacao_propria(self):
        self.payload.update(inicio='2026-06-03T08:00:00-03:00',fim='2026-06-03T08:20:00-03:00')
        record=core.registro(self.tree,self.payload,str(uuid4()))
        self.assertEqual(record['group_rb5ho54/Quantidade_de_carga'],2.5)
        self.assertEqual(record['group_pt6ft99/N_mero'],12)
        self.assertTrue(record['_uuid'].startswith('vsatt-'))
        self.assertEqual(record['end'],'2026-06-03T08:20:00-03:00')

    def test_opcao_falsa_versao_antiga_e_campo_desconhecido(self):
        for mutate in (lambda p:p.update(versao='antiga'),lambda p:p['values'].update(erro='x'),
                       lambda p:p['values'].update(Onde_vai_ser_realizado_o_trata='invalido')):
            payload=copy.deepcopy(self.payload);mutate(payload)
            with self.assertRaises(ValueError):core.validar(self.tree,payload)

    def test_repeticoes_e_obrigatoriedade(self):
        self.payload['repeats']={'group_jr1vc40':[{'group_jr1vc40/N_mero_do_tubito':'99'}]}
        self.assertEqual(core.validar(self.tree,self.payload)['group_jr1vc40'][0]['group_jr1vc40/N_mero_do_tubito'],99)
        self.payload['values']['Digite_a_data']=''
        with self.assertRaises(ValueError):core.validar(self.tree,self.payload)
        core.validar(self.tree,self.payload,publicar=False)

    def test_tipo_finito_negativo_e_quantidade_de_repeticoes(self):
        for value in ('nan','inf','-1',True,[],{}):
            with self.subTest(value=value):
                self.payload['values']['group_rb5ho54/Quantidade_de_carga']=value
                with self.assertRaises(ValueError):core.validar(self.tree,self.payload)

    def test_catalogo_acs_usado_pelo_envio_respeita_transacao(self):
        import sqlite3
        conn=sqlite3.connect(':memory:');conn.row_factory=sqlite3.Row
        self.addCleanup(conn.close)
        conn.execute('CREATE TABLE acs_catalogo(acs_codigo TEXT PRIMARY KEY,nome TEXT,atualizado_em TEXT)');conn.commit()
        tree={'nodes':[{'name':'Qual_quais_ACS','path':'grupo/Qual_quais_ACS','options':[
            {'value':'acs-ficticio','label':'ACS Fictício'},{'value':'acs-nao-selecionado','label':'Outro Fictício'}]}]}
        core.sincronizar_acs(conn,tree,{'grupo/Qual_quais_ACS':'acs-ficticio'})
        self.assertEqual(conn.execute('SELECT nome FROM acs_catalogo').fetchone()[0],'ACS Fictício')
        conn.rollback()
        self.assertEqual(conn.execute('SELECT COUNT(*) FROM acs_catalogo').fetchone()[0],0)

    def test_texto_que_parece_formula_nao_some_na_leitura_do_importador(self):
        import pandas as pd
        from openpyxl import load_workbook
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'intermediario.xlsx'
            pd.DataFrame([{'Observações':'=1+1','Quantidade':2.5}]).to_excel(path,index=False)
            core.preservar_textos_planilhas([path])
            book=load_workbook(path,data_only=True)
            try:
                self.assertEqual(book.active['A2'].value,'=1+1')
                self.assertEqual(book.active['B2'].value,2.5)
            finally:book.close()

    def test_laboratorista_de_escolha_unica_preserva_codigo_com_espacos(self):
        from app_core.formulario_campo import conferir_responsavel
        tree={'responsavel':{'usuario_id':1,'campos':{'Nome_do_laboratorista':'laboratorista ficticio'}},
              'nodes':[{'name':'Nome_do_laboratorista','path':'Nome_do_laboratorista','kind':'select_one'}]}
        payload={'values':{'Nome_do_laboratorista':'laboratorista ficticio'}}
        conferir_responsavel(tree,payload)
        self.assertEqual(payload['responsavel']['usuario_id'],1)

    def test_superadmin_do_piloto_sem_vinculo_registra_autoria_e_equipe(self):
        from app_core.formulario_campo import conferir_responsavel
        tree = {'responsavel': {'usuario_id': 1, 'id_agente': None, 'campos': {}},
                'nodes': [{'name': 'Agentes', 'path': 'Agentes', 'kind': 'select_multiple'}]}
        payload = {'values': {}}
        conferir_responsavel(tree, payload)
        self.assertEqual(payload['values'], {})
        payload = {'values': {'Agentes': 'agente-de-teste'}, 'responsavel': {'usuario_id': 999}}
        conferir_responsavel(tree, payload)
        self.assertEqual(payload['responsavel']['usuario_id'], 1)
        self.assertIsNone(payload['responsavel']['id_agente'])
        self.assertEqual(payload['values']['Agentes'], 'agente-de-teste')


class ApiFormularioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tests.test_setores import SetoresTests
        cls.fixture=SetoresTests;cls.fixture.setUpClass()

    @classmethod
    def tearDownClass(cls):cls.fixture.tearDownClass()

    def setUp(self):
        self.f=self.fixture('test_migracao_preserva_contas_senhas_e_historico_dos_agentes');self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.tree=core.compilar(definicao());self.payload=preenchimento(self.tree)
        self.patch=mock.patch.object(core,'carregar',side_effect=lambda tipo:definicao(tipo));self.patch.start();self.addCleanup(self.patch.stop)
        self.client=self.f.client('endemias',5)

    def send(self):
        return self.client.post('/api/formularios/kobo/BRI',json={'usuario':5,'uuid':str(uuid4()),'status':'enviado',
            'payload':self.payload,'captura':{'versao':1,'revisao':1,'dispositivo':str(uuid4())}})

    def test_pe_bti_e_contagem_antes_e_depois_do_aceite(self):
        url = "/api/formularios/kobo/PE"
        dia = "2026-06-03"
        def totais():
            return self.client.get("/api/formularios/campo/minhas-visitas",
                                   query_string=dict(inicio=dia, fim=dia, tipo="kobo_PE")).json["totais"]
        with mock.patch.object(core, "carregar", side_effect=lambda tipo: definicao_pe() if tipo == "PE" else definicao(tipo)):
            schema = self.client.get(url+"/esquema").json
            prefix = "group_rb5ho54/"
            nomes = {n["name"]:n for n in core.percorrer(schema["nodes"])}
            self.assertNotIn("Quantidade_usada", nomes)
            self.assertNotIn("Tipo", nomes)
            self.assertIn("colher medidora pequena", nomes["Quantidade_carga"]["hint"])
            valores = {"Digite_a_data":dia, "Digite_a_hora":"09:00", prefix+"Houve_tratamento_quimico":"bti__p",
                       prefix+"Quantidade_carga":"2,5", prefix+"Quantidade_dep_sitos_tratados":"3"}
            payload = dict(versao=schema["versao"], values=valores)
            sem = copy.deepcopy(payload)
            sem["values"][prefix+"Houve_tratamento_quimico"] = "natular__pastilha"
            registro = core.registro(schema, sem, str(uuid4()))
            self.assertEqual(registro[prefix+"Houve_tratamento_quimico"], "Não")
            from app_core import kobo_api
            import etl
            linha = kobo_api._ensure_visit_columns(kobo_api._flat_record(registro), "PE", {}, registro)
            self.assertEqual(etl.extrair_tratamentos(linha, "PE"), [])
            self.assertNotIn(prefix+"Tipo", registro)
            self.assertNotIn(prefix+"Quantidade_carga", registro)
            anterior = core.esquema_campo(definicao_pe(), "PE", schema["tratamento_anterior"]["versao"])
            antigo = dict(valores)
            antigo.update({prefix+"Tipo":"natular__pastilha", prefix+"Quantidade_usada":4, prefix+"Quantidade_carga":4})
            historico = core.registro(anterior, dict(versao=anterior["versao"], values=antigo), str(uuid4()))
            self.assertEqual(historico[prefix+"Tipo"], "natular__pastilha")
            antes = totais()
            uid = str(uuid4())
            body = dict(usuario=5, uuid=uid, status="enviado", payload=payload,
                        captura=dict(versao=1, revisao=1, dispositivo=str(uuid4())))
            resposta = self.client.post(url, json=body)
            self.assertEqual(resposta.status_code, 200, resposta.json)
            ident = resposta.json["id"]
            self.assertEqual(totais(), dict(antes, revisao=antes["revisao"]+1))
            item = self.client.get(f"{url}/{ident}").json
            aceite = self.client.post(f"{url}/{ident}/revisar", json=dict(
                payload=item["payload"], etag=item["etag"], decisao="aprovado"))
            self.assertEqual(aceite.status_code, 200, aceite.json)
            self.assertEqual(totais(), dict(antes, visitas=antes["visitas"]+1))
            dados = db.query(str(self.f.path), """SELECT t.tipo, t.quantidade_carga, t.qtd_depositos_tratados
                FROM tratamentos t JOIN visitas v ON v.id_visita=t.id_visita WHERE v.kobo_uuid=?""", ("vsatt-"+uid,))
            self.assertEqual([dict(r) for r in dados], [dict(tipo="BTI (pó)", quantidade_carga=2.5, qtd_depositos_tratados=3)])

    def test_contexto_recente_ignora_rascunho_e_envio_de_outra_conta(self):
        self.assertEqual(self.send().status_code, 200)
        novo = copy.deepcopy(self.payload)
        novo['values']['Digite_a_data'] = '2026-06-04'
        forms.salvar(str(self.f.path), 'kobo_BRI', novo, {'id_usuario': 5},
                     uuid_cliente=str(uuid4()), status='rascunho')
        forms.salvar(str(self.f.path), 'kobo_BRI', novo, {'id_usuario': 3},
                     uuid_cliente=str(uuid4()), status='enviado')
        resposta = self.client.get('/api/formularios/kobo/BRI/contexto-recente')
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.json['valores'], {'Digite_a_data': '2026-06-03'})

    def test_apagar_rascunho_exige_autor_e_versao_e_bloqueia_reenvio(self):
        base = '/api/formularios/kobo/BRI'
        body = {'usuario': 5, 'uuid': str(uuid4()), 'status': 'rascunho', 'payload': self.payload,
                'captura': {'versao': 1, 'revisao': 1, 'dispositivo': str(uuid4())}}
        response = self.client.post(base, json=body)
        self.assertEqual(response.status_code, 200, response.json)
        url = f'{base}/{response.json["id"]}'
        primeira = self.client.get(url).json
        self.assertTrue(primeira['apagavel'])
        gestor = self.f.client('endemias', 1)
        self.assertEqual(gestor.delete(url, json={'usuario':1,'etag':primeira['etag']}).status_code,404)
        body['captura']['revisao'] = 2
        self.assertEqual(self.client.post(base, json=body).status_code, 200)
        self.assertEqual(self.client.delete(url, json={'usuario':5,'etag':primeira['etag']}).status_code,409)
        etag = self.client.get(base+'?proprios=1').json['itens'][0]['etag_rascunho']
        self.assertEqual(self.client.delete(url, json={'usuario':5,'etag':etag}).status_code,200)
        self.assertEqual(self.client.get(url).status_code,404)
        self.assertEqual(self.client.get(base+'?proprios=1').json['itens'],[])
        self.assertEqual(self.client.post(base, json=body).status_code,409)

    def test_apagar_rascunho_jamais_remove_lancamento_enviado(self):
        ident = self.send().json['id']
        url = f'/api/formularios/kobo/BRI/{ident}'
        for estado in ("enviado", "rascunho"):
            self.f.sql("UPDATE formularios SET status=? WHERE id_formulario=?", (estado, ident))
            record = self.client.get(url).json
            self.assertFalse(record['apagavel'])
            self.assertEqual(self.client.delete(url, json={'usuario':5,'etag':record['etag']}).status_code,409)
            self.assertEqual(self.client.get(url).status_code,200)

    def test_captura_revisao_aplicacao_atomica_e_repeticao(self):
        response=self.send();self.assertEqual(response.status_code,200,response.json);ident=response.json['id']
        item=self.client.get(f'/api/formularios/kobo/BRI/{ident}').json
        review=self.client.post(f'/api/formularios/kobo/BRI/{ident}/revisar',json={'payload':item['payload'],'etag':item['etag'],'decisao':'aprovado'})
        self.assertEqual(review.status_code,200,review.json)
        before=db.scalar(str(self.f.path),'SELECT COUNT(*) FROM bri_registros')
        response=self.client.post(f'/api/formularios/kobo/BRI/{ident}/oficializar',json={})
        self.assertEqual(response.status_code,200,response.json)
        self.assertEqual(db.scalar(str(self.f.path),'SELECT COUNT(*) FROM bri_registros'),before+1)
        self.assertEqual(forms.obter(str(self.f.path),ident)['status'],'oficializado')
        self.assertEqual(self.client.post(f'/api/formularios/kobo/BRI/{ident}/oficializar',json={}).status_code,200)
        self.assertEqual(db.scalar(str(self.f.path),'SELECT COUNT(*) FROM bri_registros'),before+1)

    def test_aprovar_v2_registra_na_mesma_operacao_e_repetir_nao_duplica(self):
        schema = self.client.get('/api/formularios/kobo/BRI/esquema').json
        payload = preenchimento(schema)
        body = {'usuario': 5, 'uuid': str(uuid4()), 'status': 'enviado', 'payload': payload,
                'captura': {'versao': 1, 'revisao': 1, 'dispositivo': str(uuid4())}}
        response = self.client.post('/api/formularios/kobo/BRI', json=body)
        self.assertEqual(response.status_code, 200, response.json)
        ident = response.json['id']
        item = self.client.get(f'/api/formularios/kobo/BRI/{ident}').json
        review_body = {'payload': item['payload'], 'etag': item['etag'], 'decisao': 'aprovado'}
        endpoint = f'/api/formularios/kobo/BRI/{ident}/revisar'
        before = db.scalar(str(self.f.path), 'SELECT COUNT(*) FROM bri_registros')
        from app_core import formulario_piloto
        with mock.patch.object(formulario_piloto, 'persistir', side_effect=ValueError('falha de ensaio')):
            failure = self.client.post(endpoint, json=review_body)
        self.assertEqual(failure.status_code, 400, failure.json)
        self.assertEqual(forms.obter(str(self.f.path), ident)['status'], 'enviado')
        self.assertEqual(db.scalar(str(self.f.path), 'SELECT COUNT(*) FROM bri_registros'), before)
        response = self.client.post(endpoint, json=review_body)
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(forms.obter(str(self.f.path), ident)['status'], 'oficializado')
        self.assertTrue(self.client.post(endpoint, json=review_body).json['ja_aplicado'])
        self.assertEqual(db.scalar(str(self.f.path), 'SELECT COUNT(*) FROM bri_registros'), before + 1)

    def test_minhas_visitas_filtra_proprios_e_oficiais_por_vinculo(self):
        url = "/api/formularios/campo/minhas-visitas"
        self.f.sql("UPDATE usuarios SET nivel='usuario', id_agente=1 WHERE id_usuario=5")
        id_bri = forms.salvar(str(self.f.path), "kobo_BRI", self.payload, {"id_usuario": 5},
                             uuid_cliente=str(uuid4()), status="enviado")
        self.f.sql("UPDATE formularios SET status='em_revisao', motivo_devolucao=? WHERE id_formulario=?",
                   ("Confira a carga.", id_bri))
        outro = forms.salvar(str(self.f.path), "kobo_BRI", self.payload, {"id_usuario": 1},
                            uuid_cliente=str(uuid4()), status="enviado")
        self.f.sql("UPDATE formularios SET status='em_revisao' WHERE id_formulario=?", (outro,))

        response = self.client.get(url, query_string={"inicio": "2026-06-03", "fim": "2026-06-03",
                                                       "tipo": "kobo_BRI", "status": "em_revisao"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["Cache-Control"])
        item, = response.json["itens"]
        self.assertEqual((item["id"], item["data"], item.get("motivo")), (id_bri, "2026-06-03", None))
        for busca in ("ENVIO #" + str(id_bri), "00042", "Quarteirão 0042", "Rua Ficticia"):
            consulta = self.client.get(url, query_string={"busca": busca, "status": "em_revisao"})
            self.assertEqual([row["id"] for row in consulta.json["itens"]], [id_bri], busca)
        bairro = self.client.get(url, query_string={"busca": "qualquer outra rua"})
        self.assertEqual(bairro.json["total"], 0)
        self.assertEqual(item["href"], f"/formularios/kobo/BRI?envio={id_bri}")
        self.assertEqual(self.client.get(f"/api/formularios/kobo/BRI/{outro}").status_code, 404)
        self.assertEqual(self.client.get(url, query_string={"inicio": "2026-06-04",
                                                            "status": "em_revisao"}).json["total"], 0)
        self.assertEqual(self.client.get(url + "?inicio=2026-06-05&fim=2026-06-03").status_code, 400)
        oficiais = self.client.get(url + "?status=oficializado").json["itens"]
        self.assertEqual({row["id"] for row in oficiais},
                         {"ficticio-visitas", "ficticio-bri_registros", "ficticio-recolhimentos"})
        oficial = next(row for row in oficiais if row["tipo"] == "kobo_TB")
        self.assertEqual(oficial["endereco"], "Rua Ficticia, 10")
        self.assertEqual(oficial["situacao_imovel"], "normal")
        consulta = self.client.get(url, query_string={"busca": "QUADRA 0001", "tipo": "kobo_TB", "status": "oficializado"})
        self.assertEqual(consulta.json["total"], 1)
        self.f.sql("UPDATE visitas SET data='2026-06-01 12:00:00' WHERE id_visita='ficticio-visitas'")
        self.assertEqual(self.client.get(url + "?tipo=kobo_TB&inicio=2026-06-01&fim=2026-06-01").json["total"], 1)
        uuid_tb = str(uuid4())
        tb = forms.salvar(str(self.f.path), "kobo_TB", self.payload, {"id_usuario": 5},
                          uuid_cliente=uuid_tb, status="enviado")
        self.f.sql("UPDATE formularios SET status='oficializado' WHERE id_formulario=?", (tb,))
        self.f.sql("UPDATE visitas SET kobo_uuid=? WHERE id_visita='ficticio-visitas'", ("vsatt-" + uuid_tb,))
        self.assertEqual([row["id"] for row in self.client.get(url + "?tipo=kobo_TB&status=oficializado").json["itens"]], [tb])
        self.assertEqual(self.f.client("endemias", 2).get(url).status_code, 403)
        self.assertEqual(self.f.client("ambiental", 1).get(url).json["itens"], [])
        self.assertEqual(self.f.client("ambiental", 4).get(url + "?tipo=kobo_TB").status_code, 400)

        central = self.client.get("/formularios/campo-offline")
        self.assertIn(b'Minhas visitas', central.data)
        page = self.client.get("/formularios/campo-offline/minhas-visitas")
        self.assertEqual(page.headers["X-Endemias-Campo-Offline"], "1")
        self.assertNotIn(b'Confira a carga.', page.data)
        copia = self.client.get("/api/formularios/kobo/pacote-offline").json["minhas_visitas"]
        self.assertEqual(copia["total"], 4)
        self.assertTrue(all(not ({"motivo", "href", "payload", "endereco", "situacao_imovel"} & row.keys())
                            for row in copia["itens"]))

    def test_minhas_visitas_filtra_e_apresenta_equipe_morador_e_coletas(self):
        self.f.sql("UPDATE usuarios SET nivel='usuario', id_agente=1 WHERE id_usuario=5")
        self.f.sql("UPDATE visitas SET morador=?, observacoes=? WHERE id_visita='ficticio-visitas'",
                   ("Morador de Ensaio", "Observação de ensaio"))
        self.f.sql("INSERT INTO agentes(id_agente,nome,ativo) VALUES(90,'Agente da Dupla',1)")
        self.f.sql("INSERT INTO visita_agentes(id_visita,id_agente) VALUES('ficticio-visitas',90)")
        self.f.sql("""INSERT INTO coletas(id_coleta,id_visita,num_tubo,codigo_deposito,tipo_deposito,deposito_eliminado)
                      VALUES('coleta-painel','ficticio-visitas','9876','A1','Caixa',1)""")
        url = "/api/formularios/campo/minhas-visitas"
        dados = self.client.get(url, query_string={
            "equipe": "dupla", "morador": "morador de ensaio", "tubo": "9876",
            "situacao_imovel": "normal", "coleta": "com", "status": "oficializado",
        }).json
        item, = dados["itens"]
        self.assertEqual(dados["totais"]["visitas"], 1)
        self.assertIn("Agente da Dupla", item["equipe"])
        self.assertEqual(item["coletas"][-1]["num_tubo"], "9876")
        self.assertEqual(item["morador"], "Morador de Ensaio")
        self.assertEqual(self.client.get(url, query_string={"tipo": "kobo_TB", "coleta": "sem"}).json["total"], 0)
        copia = self.client.get("/api/formularios/kobo/pacote-offline").json["minhas_visitas"]["itens"]
        self.assertNotIn("Morador de Ensaio", json.dumps(copia))

    def test_mapa_ovitrampas_respeita_setor_e_diarios_exatos(self):
        self.f.sql("UPDATE usuarios SET nivel='usuario', id_agente=1 WHERE id_usuario=5")
        for ident, nome in [(100, "Tranqueira 1"), (101, "Tranqueira 2")]:
            self.f.sql("INSERT INTO ovitrampas_diarios(id_diario,nome,ativo,criado_em) VALUES(?,?,1,'2026-12-01')",
                       (ident,nome))
            trap = "CAMPO-" + str(ident)
            self.f.sql("""INSERT INTO ovitrampas_armadilhas
                (ovitrampa_id,localidade,latitude,longitude,ativo,atualizado_em)
                VALUES(?,'Tranqueira',-25.32,-49.31,1,'2026-12-01')""", (trap,))
            self.f.sql("""INSERT INTO ovitrampas_diario_armadilhas
                (id_diario,ovitrampa_id,ordem,criado_em) VALUES(?,?,1,'2026-12-01')""", (ident,trap))
        self.f.sql("INSERT INTO ovitrampas_armadilhas(ovitrampa_id,ativo,atualizado_em) VALUES('SEM-GPS',1,'2026-12-01')")
        with mock.patch("app_core.mapa_ovitrampas_campo.geovsatt.quarteiroes", return_value={"features": []}):
            url = "/api/formularios/campo/mapa-ovitrampas"
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, response.json)
            self.assertIn("no-store", response.headers["Cache-Control"])
            dados = response.json
            self.assertGreaterEqual(dados["sem_coordenadas"], 1)
            armadilhas = {f["properties"]["ovitrampa_id"]: f["properties"]["diarios"]
                         for f in dados["ovitrampas"]["features"]}
            self.assertNotIn("SEM-GPS", armadilhas)
            self.assertEqual(armadilhas["CAMPO-100"], [{"id": 100, "nome": "Tranqueira 1", "ordem": 1}])
            self.assertEqual(armadilhas["CAMPO-101"], [{"id": 101, "nome": "Tranqueira 2", "ordem": 1}])
            self.assertTrue(dados["ruas"]["features"])
            self.assertEqual(self.f.client("ambiental", 1).get(url).status_code, 403)
            self.assertEqual(self.f.client("endemias", 2).get(url).status_code, 403)
            self.assertEqual(self.f.client("endemias", 1).get(url).status_code, 200)
        page = self.client.get("/formularios/campo-offline/mapa-ovitrampas")
        self.assertEqual(page.headers["X-Endemias-Campo-Offline"], "1")
        self.assertIn("geolocation=(self)", page.headers["Permissions-Policy"])

    def test_ortofoto_campo_respeita_permissoes_e_versao_publicada(self):
        self.f.sql("UPDATE usuarios SET nivel='usuario', id_agente=1 WHERE id_usuario=5")
        url = "/api/formularios/campo/mapa-ovitrampas/ortofoto"
        orto = {"id": "ortofoto-amep-2023", "versao": 13}
        with mock.patch("app_core.geovsatt.catalogo", return_value={"ortofotos": [orto]}):
            resposta = self.client.get(url)
            self.assertEqual(resposta.json, orto)
            self.assertIn("no-store", resposta.headers["Cache-Control"])
        with mock.patch("app_core.geovsatt.catalogo", return_value={"ortofotos": []}):
            self.assertIsNone(self.client.get(url).json)
        self.assertEqual(self.f.client("ambiental", 1).get(url).status_code, 403)
        self.assertEqual(self.f.client("endemias", 2).get(url).status_code, 403)
        with mock.patch("blueprints.geovsatt._obter", side_effect=__import__(
                "app_core.geovsatt_catalogo", fromlist=["CamadaAusente"]).CamadaAusente()):
            self.assertEqual(self.client.get(url + "/13/mosaicos?tiles=12/1/1").status_code, 404)
        self.assertEqual(self.f.client("ambiental", 1).get(url + "/13/mosaicos?tiles=12/1/1").status_code, 403)

    def test_ortofoto_offline_pagina_e_revalida_permissao(self):
        import sqlite3
        from contextlib import closing
        self.f.sql("UPDATE usuarios SET nivel='usuario', id_agente=1 WHERE id_usuario=5")
        arquivo = Path(self.f.path).parent / 'ortofoto-ficticia.mbtiles'
        with closing(sqlite3.connect(arquivo)) as conn:
            conn.execute('CREATE TABLE tiles(zoom_level INTEGER, tile_column INTEGER, tile_row INTEGER, tile_data BLOB)')
            conn.executemany('INSERT INTO tiles VALUES(?,?,?,?)',
                             [(10, i, 3, b'\xff\xd8\xfffake') for i in range(257)])
            conn.commit()
        camada = {'origem': 'ortofoto', 'id_versao': 13, 'sha256': 'a' * 64,
                  'total': 257, 'metadados': json.dumps({'mbtiles': {'formato': 'jpg'}})}
        url = '/api/formularios/campo/mapa-ovitrampas/ortofoto/13/pacote'
        with mock.patch('app_core.geovsatt_catalogo.obter', return_value=camada), \
             mock.patch('app_core.geovsatt.pode_ver_camada', return_value=True), \
             mock.patch('app_core.geovsatt_ortofotos.caminho', return_value=arquivo):
            primeiro = self.client.get(url)
            self.assertEqual(primeiro.status_code, 200)
            self.assertEqual(len(primeiro.json['mosaicos']), 256)
            self.assertEqual(primeiro.json['mosaicos'][0][:3], [10, 0, 1020])
            segundo = self.client.get(url, query_string={'apos': primeiro.json['proximo']})
            self.assertEqual(len(segundo.json['mosaicos']), 1)
            self.assertIsNone(segundo.json['proximo'])
            self.assertEqual(self.client.get(url, query_string={'apos': 'errado'}).status_code, 400)
            self.assertEqual(self.client.get(url.replace('/13/', '/12/')).status_code, 404)
            self.assertEqual(self.f.client('ambiental', 1).get(url).status_code, 403)
        with mock.patch('app_core.geovsatt_catalogo.obter', return_value=camada), \
             mock.patch('app_core.geovsatt.pode_ver_camada', return_value=False):
            self.assertEqual(self.client.get(url).status_code, 404)

    def test_agenda_campo_inclui_atividades_e_feriados_e_respeita_acesso(self):
        self.f.sql("UPDATE usuarios SET nivel='usuario', id_agente=1 WHERE id_usuario=5")
        url = '/api/formularios/campo/agenda'
        dados = {'eventos': [
            {'data': '2026-12-10', 'movimento': 'troca', 'movimento_label': 'Troca',
             'grupo_nome': 'Grupo fictício', 'grupo_localidades': 'Localidade fictícia',
             'agentes_nomes': 'Agente fictício', 'agentes': [{'id_agente': 1}], 'ciclo': '14', 'observacoes': 'Ensaio'},
            {'data': '2026-12-25', 'movimento': 'feriado', 'movimento_label': 'Feriado',
             'grupo_nome': 'Natal'},
        ]}
        with mock.patch('app_core.ovitrampas.calendario_dados', return_value=dados) as consulta:
            resposta = self.client.get(url, query_string={'ano': 2026})
            self.assertEqual(resposta.status_code, 200)
            self.assertEqual(resposta.json['usuario'], 5)
            self.assertEqual([item['movimento'] for item in resposta.json['eventos']], ['troca', 'feriado'])
            self.assertEqual(resposta.json['eventos'][0]['observacoes'], 'Ensaio')
            self.assertEqual(resposta.json['eventos'][0]['agentes_ids'], [1])
            self.assertEqual(consulta.call_args.args[1], 2026)
            self.assertIn('no-store', resposta.headers['Cache-Control'])
            self.assertEqual(self.client.get(url, query_string={'ano': 'abc'}).status_code, 400)
            self.assertEqual(self.f.client('ambiental', 1).get(url).status_code, 403)
            self.assertEqual(self.f.client('endemias', 2).get(url).status_code, 403)
            self.assertEqual(self.f.client('endemias', 1).get(url).status_code, 200)
        pagina = self.client.get('/formularios/campo-offline/agenda')
        self.assertEqual(pagina.status_code, 200)
        self.assertEqual(pagina.headers['X-Endemias-Campo-Offline'], '1')
        self.assertIn('campo-agenda', pagina.get_data(as_text=True))
        self.assertIn('/formularios/campo-offline/agenda', self.client.get('/formularios/campo-offline').get_data(as_text=True))

    def test_openfreemap_reutiliza_o_plano_completo_e_detecta_publicacao_nova(self):
        from app_core import geovsatt_openfreemap as base

        recorte = [-49.5, -25.5, -49.4, -25.4]
        estilo = {"version": 8}
        plano = [("tile/9/1/2", "/planet/primeira/9/1/2.pbf", True)]
        with mock.patch.object(base, "_estilo_e_recursos", return_value=(estilo, plano, 1)) as origem, \
                mock.patch.object(base, "_recurso", return_value=b"mosaico") as baixar:
            inicial = list(map(json.loads, base.transmitir(recorte, base.MAX_BYTES)))
            versao = inicial[1]["versao"]
            self.assertEqual(baixar.call_count, 1)
            igual = list(map(json.loads, base.transmitir(recorte, base.MAX_BYTES, versao_local=versao)))
            self.assertEqual(igual[-1], {"reutilizar": versao})
            self.assertEqual(baixar.call_count, 1)
            origem.return_value = (estilo, [("tile/9/1/2", "/planet/nova/9/1/2.pbf", True)], 1)
            novo = list(map(json.loads, base.transmitir(recorte, base.MAX_BYTES, versao_local=versao)))
            self.assertNotEqual(novo[1]["versao"], versao)
            self.assertEqual(baixar.call_count, 2)

    def test_base_offline_campo_exige_permissao_e_valida_recorte(self):
        url = "/api/formularios/campo/mapa-ovitrampas/openfreemap"
        self.f.sql("UPDATE usuarios SET nivel='usuario', id_agente=1 WHERE id_usuario=5")
        with mock.patch("app_core.geovsatt_openfreemap.transmitir", return_value=iter([b'{}\n'])):
            self.assertEqual(self.client.post(url, json={"recorte": [-49.4,-25.4,-49.3,-25.3]}).status_code, 200)
        self.assertEqual(self.client.post(url, json={"recorte": [0,0,0,1]}).status_code, 400)
        self.assertEqual(self.client.post(url, json={"recorte": [-180,-80,180,80]}).status_code, 400)
        self.assertEqual(self.f.client("ambiental", 1).post(url, json={"recorte": [-49.4,-25.4,-49.3,-25.3]}).status_code, 403)
        self.assertEqual(self.f.client("endemias", 2).post(url, json={"recorte": [-49.4,-25.4,-49.3,-25.3]}).status_code, 403)

    def test_migracao_recoloca_ficha_na_gestao_preservando_historico(self):
        from pathlib import Path
        ident = self.send().json["id"]
        original = self.client.get(f"/api/formularios/kobo/BRI/{ident}").json
        self.f.sql("UPDATE formularios SET status='devolvido', motivo_devolucao='Conferir número' WHERE id_formulario=?", (ident,))
        script = (Path(__file__).resolve().parents[1] /
                  "migrations/postgresql/0069_formularios_devolvidos_em_revisao.sql").read_text(encoding="utf-8")
        conn = __import__("sqlite3").connect(self.f.path)
        try:
            conn.executescript(script.replace("json_build_object", "json_object").replace("::text",""))
        finally:
            conn.close()
        migrado = self.client.get(f"/api/formularios/kobo/BRI/{ident}").json
        self.assertEqual(migrado["status"],"em_revisao")
        self.assertEqual(migrado["motivo"],"Conferir número")
        self.assertEqual(migrado["captura"],original["captura"])
        self.assertEqual(migrado["payload"],original["payload"])
        resposta = self.client.post("/api/formularios/kobo/BRI", json={
            "usuario": 5, "uuid": original["uuid"], "status": "enviado", "payload": original["payload"],
            "captura": {"versao": 1, "revisao": 2, "dispositivo": original["captura"]["dispositivo"]}})
        self.assertEqual(resposta.status_code,409)
        self.assertEqual(self.revisar_envio(ident).status_code,200)
        self.assertEqual(forms.obter(str(self.f.path), ident)["motivo_devolucao"],"Conferir número")

    def test_minhas_visitas_pagina_sem_perder_o_historico(self):
        for _ in range(22):
            forms.salvar(str(self.f.path), "kobo_BRI", self.payload, {"id_usuario": 5},
                         uuid_cliente=str(uuid4()), status="rascunho")
        url = "/api/formularios/campo/minhas-visitas?tipo=kobo_BRI"
        primeira, segunda = (self.client.get(url + f"&pagina={p}").json for p in (1, 2))
        self.assertEqual(primeira["total"], 22)
        self.assertEqual(len(primeira["itens"]), 20)
        self.assertEqual(len(segunda["itens"]), 2)
        self.assertGreater(primeira["itens"][-1]["id"], segunda["itens"][0]["id"])
        with mock.patch("app_core.minhas_visitas.LIMITE_OFFLINE", 2):
            copia = self.client.get("/api/formularios/kobo/pacote-offline").json["minhas_visitas"]
        self.assertEqual(copia["total"], 22)
        self.assertEqual([item["id"] for item in copia["itens"]],
                         [item["id"] for item in primeira["itens"][:2]])

    def test_rg_consulta_distingue_quarteiroes_e_prepara_os_mesmos_dados_offline(self):
        base = "/api/formularios/campo/rg"
        consulta = "/formularios/campo-offline/registro-geografico"
        self.f.sql("UPDATE usuarios SET nivel='usuario', id_agente=1 WHERE id_usuario=5")
        self.f.sql("INSERT INTO localidades(id_localidade,nome,cod_localidade) VALUES(2,'Outra localidade fictícia',778)")
        self.f.sql("""INSERT INTO registro_geografico_quarteiroes
            (id_quarteirao,id_localidade,localidade,quarteirao,criado_em,atualizado_em)
            VALUES(2,2,'Outra localidade fictícia','0001','2026-06-01','2026-06-01')""")
        self.f.sql("""UPDATE registro_geografico_imoveis
                      SET sequencia='03', observacao='Entrada ao lado do portão.', data_atualizacao='2026-06-04'
                      WHERE id_imovel=1""")
        self.f.sql("INSERT INTO registro_geografico_imovel_agentes(id_imovel,id_agente) VALUES (1,2)")

        html = self.client.get("/formularios/campo-offline").get_data(as_text=True)
        self.assertIn('href="' + consulta + '"', html)
        self.assertIn("Atualização de RG", html)
        self.assertEqual(self.client.get(consulta).headers["X-Endemias-Campo-Offline"], "1")
        indice = self.client.get(base)
        self.assertEqual(indice.status_code, 200)
        self.assertIn("no-store", indice.headers["Cache-Control"])
        blocos = indice.json["blocos"]
        self.assertEqual({(b["id"], b["id_localidade"], b["quarteirao"], b["imoveis"]) for b in blocos},
                         {(1, 1, "1", 1), (2, 2, "1", 0)})
        detalhe = self.client.get(base + "/1").json
        linha, = detalhe["linhas"]
        self.assertEqual((linha["logradouro"], linha["numero"], linha["lado"], linha["sequencia"]),
                         ("Rua Ficticia", "10", "1", "03"))
        self.assertEqual(linha["condominio"], 4)
        self.assertEqual(linha["observacao"], "Entrada ao lado do portão.")
        self.assertEqual(linha["data_atualizacao"], "2026-06-04")
        self.assertIn("Agente Ficticio", linha["agentes"])
        self.assertNotIn("Outro Agente", linha["agentes"])
        self.assertIn("Outro Agente", self.f.client("endemias").get(base + "/1").json["linhas"][0]["agentes"])
        self.assertEqual(self.client.get(base + "/2").json["linhas"], [])
        self.assertEqual(self.client.get(base + "/999").status_code, 404)
        self.assertEqual(self.client.post(base + "/1", json={}).status_code, 403)
        copia = self.client.get(base + "/pacote-offline").json
        self.assertEqual(copia["blocos"], blocos)
        self.assertEqual(copia["linhas"], {"1": detalhe["linhas"], "2": []})
        self.assertTrue(self.client.get("/api/formularios/kobo/pacote-offline").json["rg_consulta"])

        ambiental = self.f.client("ambiental", 4)
        self.assertNotIn(consulta, ambiental.get("/formularios/campo-offline").get_data(as_text=True))
        self.assertFalse(ambiental.get("/api/formularios/kobo/pacote-offline").json["rg_consulta"])
        for rota in (consulta, base, base + "/1", base + "/pacote-offline"):
            self.assertEqual(ambiental.get(rota).status_code, 403)
            self.assertEqual(self.f.client("endemias", 2).get(rota).status_code, 403)

    def test_rg_comum_usa_referencias_da_central_sem_preparacao_antiga(self):
        with mock.patch.dict("os.environ", {"ENDEMIAS_FORMULARIOS_OFFLINE_USUARIO": "outro"}):
            self.f.sql("UPDATE usuarios SET nivel='usuario', id_agente=1 WHERE id_usuario=5")
            cliente = self.f.client("endemias", 5)
            tela = cliente.get("/formularios/rg-campo")
            self.assertEqual(tela.status_code, 200)
            self.assertIn('data-piloto="1"', tela.text)
            self.assertNotIn('data-view="preparar"', tela.text)
            self.assertIn('rg_campo_offline.js', cliente.get('/formularios/campo-offline').text)
            refs = cliente.get("/api/formularios/rg/referencias").json
            self.assertIn("1:0001", refs["rg"]["versoes"])

    def test_acompanhamento_separa_recebimentos_e_informe_por_conta_e_setor(self):
        from app_core import campo_acompanhamento
        endpoint = "/api/formularios/campo/acompanhamento"
        ident = self.send().json["id"]
        data = campo_acompanhamento.hoje().isoformat()
        self.f.sql("UPDATE formularios SET enviado_em=? WHERE id_formulario=?", (data + "T10:15:00", ident))
        self.f.sql("UPDATE usuarios SET nivel='usuario', id_agente=1 WHERE id_usuario=5")
        agente = self.f.client('endemias', 5)
        inicio = agente.get("/formularios/campo-offline")
        self.assertIn("geolocation=(self)", inicio.headers["Permissions-Policy"])
        self.assertIn("geolocation=()", agente.get(endpoint).headers["Permissions-Policy"])
        dados = dict(usuario=5, versao="2.66.1", pendentes=3, rascunhos=2)
        self.assertEqual(agente.post(endpoint, json={**dados, "usuario": 3}).status_code, 400)
        self.assertEqual(agente.post(endpoint, json={**dados, "pendentes": -1}).status_code, 400)
        self.assertEqual(agente.post(endpoint, json=dados).json["recebidos"], 1)
        self.assertEqual(agente.get(endpoint).json["recebidos"], 1)
        self.assertIn("3 para enviar", self.f.client('endemias', 1).get(
            "/formularios?aba=acompanhamento").text)
        self.assertNotIn("3 para enviar", agente.get("/formularios?aba=acompanhamento").text)
        self.assertNotIn("3 para enviar", self.f.client('ambiental', 1).get(
            "/formularios?aba=acompanhamento").text)
        self.f.sql("UPDATE formularios SET enviado_em='2026-01-01T10:00:00' WHERE id_formulario=?", (ident,))
        self.assertEqual(agente.get(endpoint).json["recebidos"], 0)

    def test_fila_celular_preservada_quando_tablet_comunica_zero(self):
        endpoint = "/api/formularios/campo/acompanhamento"
        self.f.sql("UPDATE usuarios SET nivel='usuario', id_agente=1 WHERE id_usuario=5")
        cliente = self.f.client("endemias", 5)
        celular = dict(usuario=5, aparelho="a"*32, versao="2.67.0", pendentes=3, rascunhos=2,
                       falhas=1, pendente_desde=1700000000000)
        tablet = dict(usuario=5, aparelho="b"*32, versao="2.67.0", pendentes=0, rascunhos=1)
        for dados in (celular, tablet, tablet):
            self.assertEqual(cliente.post(endpoint, json=dados).status_code, 200)
        gestor = self.f.client("endemias", 1)
        pagina = gestor.get("/formularios?aba=acompanhamento").text
        for texto in ("3 para enviar · 3 rascunho(s)", "AAAAAAAA", "BBBBBBBB",
                      "Fila há 24 h", "Envios com falha · 1", "Atualização disponível"):
            self.assertIn(texto, pagina)
        self.assertEqual(cliente.post(endpoint, json={**tablet, "falhas":1}).status_code, 400)
        self.assertEqual(cliente.post(endpoint, json={**tablet, "aparelho":"inválido"}).status_code, 400)

    def test_preparacao_reutiliza_componentes_e_envia_so_quarteirao_alterado(self):
        url = "/api/formularios/kobo/pacote-offline"
        inicial = self.client.get(url, query_string={"partes": "1"}).json
        with mock.patch("app_core.campo_release.APP_VERSION", "9.9.9"):
            atual = self.client.get(url, query_string={"partes": "1", **inicial["versoes"]}).json
        self.assertEqual(atual["release"]["versao"], "9.9.9")
        self.assertEqual(atual["versoes"], inicial["versoes"])
        self.assertNotIn("esquemas", atual)
        self.assertNotIn("minhas_visitas", atual)

        rg = "/api/formularios/campo/rg/pacote-offline"
        original = self.client.get(rg).json
        base = {k: original[k] for k in ("assinaturas", "versao")}
        self.assertTrue(self.client.post(rg, json=base).json["inalterado"])
        self.f.sql("UPDATE registro_geografico_imoveis SET observacao='Revisado' WHERE id_imovel=1")
        diferenca = self.client.post(rg, json=base).json
        self.assertEqual(set(diferenca["linhas"]), {"1"})
        self.assertEqual(diferenca["linhas"]["1"][0]["observacao"], "Revisado")
        self.f.sql("DELETE FROM registro_geografico_imoveis WHERE id_quarteirao=1")
        vazio = self.client.post(rg, json=base).json
        self.assertEqual(vazio["linhas"]["1"], [])

    def test_pacote_offline_dos_diarios_permitidos_por_conta_e_setor(self):
        route = '/api/formularios/kobo/pacote-offline'
        endemias = {'PE', 'PE_CADASTRO', 'TB', 'TBO', 'PVE', 'BRI', 'RECOLHIMENTO', 'LIRAA'}
        with mock.patch.dict('os.environ', {'ENDEMIAS_FORMULARIOS_OFFLINE_USUARIO': ''}):
            for uid in (1, 3, 5):
                response = self.f.client('endemias', uid).get(route)
                self.assertEqual(response.status_code, 200, response.json)
                self.assertEqual(set(response.json['esquemas']), endemias)
                self.assertEqual(response.json['esquemas']['BRI']['responsavel']['usuario_id'], uid)
            referencias = response.json['referencias']
            self.assertEqual(len(referencias['equipamento']), 110)
            self.assertNotIn('AT-024', {row['id'] for row in referencias['equipamento']})
            for uid in (1, 4):
                response = self.f.client('ambiental', uid).get(route)
                self.assertEqual(response.status_code, 200, response.json)
                self.assertEqual(set(response.json['esquemas']), {'ESPOROTRICOSE', 'AMOSTRA_ANIMAIS'})
                self.assertEqual(response.json['referencias'], {})
            self.assertEqual(self.f.client('ambiental', 3).get(route).status_code, 403)
            self.assertEqual(self.f.client('endemias', 2).get(route).status_code, 403)
        self.assertEqual(self.client.get('/formularios/kobo/LARVAS').headers['Location'], '/laboratorio/lancamentos')
        self.assertEqual(self.client.post('/api/formularios/kobo/LARVAS', json={}).status_code, 403)

    def test_setor_conta_e_api_legada_nao_burlam_validacao(self):
        response=self.send();ident=response.json['id']
        self.assertEqual(self.f.client('ambiental',5).get(f'/api/formularios/kobo/BRI/{ident}').status_code,403)
        self.assertEqual(self.f.client('endemias',3).get(f'/api/formularios/kobo/BRI/{ident}').status_code,404)
        self.assertEqual(self.client.post('/api/formularios',json={'tipo':'kobo_BRI','payload':self.payload}).status_code,400)
        self.assertEqual(self.client.get(f'/api/formularios/{ident}').status_code,404)

    def test_laboratorio_exclusivo_e_visualizador_sem_permissao(self):
        self.assertEqual(self.f.client('endemias',2).get('/api/formularios/kobo/BRI/esquema').status_code,403)
        self.f.sql('UPDATE usuarios SET acesso_laboratorio=1,somente_laboratorio=1 WHERE id_usuario=2')
        client=self.f.client('endemias',2)
        self.assertEqual(client.get('/api/formularios/kobo/LARVAS/esquema').status_code,200)
        self.assertEqual(client.get('/api/formularios/kobo/PE/esquema').status_code,403)

    def test_fila_filtra_situacao_e_mostra_pendencias_mais_antigas_primeiro(self):
        actor={'id_usuario':5,'nome':'Gestor fictício'}
        a=forms.salvar(str(self.f.path),'kobo_BRI',self.payload,actor,uuid_cliente=str(uuid4()))
        b=forms.salvar(str(self.f.path),'kobo_BRI',self.payload,actor,uuid_cliente=str(uuid4()))
        approved=forms.salvar(str(self.f.path),'kobo_BRI',self.payload,actor,uuid_cliente=str(uuid4()))
        forms.revisar(str(self.f.path),approved,self.payload,'aprovado',actor)
        rows=self.client.get('/api/formularios/kobo/BRI?status=enviado').json['itens']
        self.assertEqual([r['id'] for r in rows],[a,b])
        self.assertEqual(self.client.get('/api/formularios/kobo/BRI?status=invalido').status_code,400)

    def test_perfil_basico_pode_escolher_colegas_apenas_no_formulario(self):
        self.f.sql("UPDATE usuarios SET nivel='usuario',id_agente=1 WHERE id_usuario=3")
        definition=definicao()
        definition['survey'].append({'name':'Nome_do_s_agente_s','type':'select_multiple','select_from_list_name':'agentes'})
        definition['choices'] += [{'list_name':'agentes','name':'ficticio','label':['Agente Ficticio']},
                                  {'list_name':'agentes','name':'outro-colega','label':['Outro Agente Ficticio']}]
        tree=core.compilar(definition);payload=preenchimento(tree);payload['values']['Nome_do_s_agente_s']='ficticio outro-colega'
        ident=forms.salvar(str(self.f.path),'kobo_BRI',payload,{'id_usuario':3,'nome':'Autor fictício'},uuid_cliente=str(uuid4()))
        with mock.patch.object(core,'carregar',return_value=definition):
            response=self.f.client('endemias',3).get(f'/api/formularios/kobo/BRI/{ident}')
        self.assertEqual(response.status_code,200,response.json)
        self.assertEqual(response.json['payload']['values']['Nome_do_s_agente_s'],'ficticio outro-colega')

    def equipe_ficticia(self):
        definition=definicao()
        definition['survey'].append({'name':'Agentes','type':'select_multiple','select_from_list_name':'agentes','required':True})
        definition['choices'] += [{'list_name':'agentes','name':'eu','label':['Agente Ficticio']},
                                  {'list_name':'agentes','name':'colega','label':['Outro Agente Ficticio']}]
        core.carregar.side_effect=None;core.carregar.return_value=definition
        self.tree=core.compilar(definition);self.payload=preenchimento(self.tree)
        self.f.sql('UPDATE usuarios SET id_agente=1 WHERE id_usuario=5')

    def test_autoria_permanece_ao_corrigir_a_equipe(self):
        self.equipe_ficticia();self.payload['values']['Agentes']='eu colega'
        self.payload['responsavel']={'usuario_id':999,'nome':'Falso','campos':{}}
        response=self.send();self.assertEqual(response.status_code,200,response.json)
        ident=response.json['id'];saved=self.client.get(f'/api/formularios/kobo/BRI/{ident}').json
        self.assertEqual(saved['autor']['usuario_id'],5)
        self.assertEqual(saved['payload']['responsavel']['id_agente'],1)
        self.assertEqual(saved['payload']['responsavel']['campos'],{'Agentes':'eu'})
        saved['payload']['values']['Agentes']='colega'
        response=self.client.post(f'/api/formularios/kobo/BRI/{ident}/revisar',json={'payload':saved['payload'],'etag':saved['etag'],'decisao':'aprovado'})
        self.assertEqual(response.status_code,200,response.json)
        revised=forms.obter(str(self.f.path),ident)
        self.assertEqual(revised['payload']['values']['Agentes'],'colega')
        self.assertEqual(revised['payload']['responsavel']['usuario_id'],5)

    def test_ausencia_na_visita_e_vinculo_opcional_preservam_autoria(self):
        self.equipe_ficticia();self.payload['values']['Agentes']='colega'
        saved=self.send()
        self.assertEqual(saved.status_code,200)
        self.assertEqual(forms.obter(str(self.f.path),saved.json['id'])['payload']['values']['Agentes'],'colega')
        self.f.sql('UPDATE usuarios SET id_agente=NULL WHERE id_usuario=5')
        self.assertEqual(self.send().status_code,200)
        self.payload['values']['Agentes']=''
        self.assertEqual(self.send().status_code,400)
        self.payload['values']['Agentes']='nao-cadastrado'
        self.assertEqual(self.send().status_code,400)

    def test_fila_unificada_filtra_participante_e_respeita_setor_e_perfil(self):
        self.equipe_ficticia();self.payload['values']['Agentes']='colega'
        ident=self.send().json['id']
        self.f.sql("INSERT INTO formularios(tipo_formulario,usuario_id,agente_nome,status,payload_json,criado_em)"
                   "VALUES('rg_atualizacao',5,'Gestor ficticio','enviado',?,'2026-06-03')",
                   ('{"localidade":"Localidade do RG","quarteirao":"42","data_atualizacao":"2026-06-03"}',))
        path='/formularios?aba=revisao'
        html=self.client.get(path).text
        self.assertIn(f'#{ident}',html)
        self.assertIn('Localidade do RG',html)
        self.assertIn('Equipe da visita',html)
        self.assertNotIn('Localidade do RG',self.client.get(path+'&agente=outro+agente').text)
        self.assertNotIn(f'/formularios/kobo/BRI/revisao?envio={ident}',self.f.client('ambiental',5).get(path).text)
        self.assertNotIn('fila-revisao',self.f.client('endemias',3).get(path).text)
        endpoint=f'/api/formularios/kobo/BRI/{ident}/aceitar'
        self.assertEqual(self.f.client('endemias',3).post(endpoint,json={}).status_code,403)
        row=self.client.get(f'/api/formularios/kobo/BRI/{ident}').json
        self.assertIn(self.client.post(endpoint,json={'etag':'0'*64}).status_code,(400,409))
        self.assertEqual(self.client.post(endpoint,json={'etag':row['etag']}).status_code,200)
        self.assertEqual(forms.obter(str(self.f.path),ident)['status'],'oficializado')

    def test_lote_previa_edicao_conflito_e_aplicacao_independente(self):
        url="/api/formularios/kobo/revisao/lote"
        ids=[self.send().json["id"] for _ in range(2)]
        def entrada(i):
            r=self.client.get(f"/api/formularios/kobo/BRI/{i}").json
            return dict(id=i,tipo="BRI",etag=r["etag"])
        itens=list(map(entrada,ids))
        def lote(acao,lista=itens,**kw):
            return self.client.post(url,json=dict(acao=acao,itens=lista,**kw)).json["itens"]
        self.assertEqual(self.f.client("endemias",3).post(url,json=dict(acao="aceitar",itens=itens)).status_code,403)
        campos=lote("campos",itens[:1])[0]
        self.assertIn("Digite_a_data",[c["path"] for c in campos["campos"]])
        mudanca=dict(tipo="BRI",campo="Digite_a_data",valor="2026-06-10",versao=campos["versao"])
        self.assertFalse(lote("editar",itens[:1],alteracao=dict(mudanca,campo="group_pt6ft99/N_mero"))[0]["ok"])
        self.assertTrue(lote("conferir",alteracao=mudanca)[0]["ok"])
        self.assertEqual(forms.obter(str(self.f.path),ids[0])["status"],"enviado")
        self.assertTrue(lote("editar",itens[:1],alteracao=mudanca)[0]["ok"])
        editado=forms.obter(str(self.f.path),ids[0])
        self.assertEqual(editado["status"],"em_revisao")
        self.assertEqual(editado["usuario_id"],5)
        self.assertEqual(editado["payload"]["values"]["Digite_a_data"],"2026-06-10")
        alteracoes=db.scalar(str(self.f.path),"SELECT alteracoes_json FROM formularios_edicoes WHERE id_formulario=?", (ids[0],))
        self.assertEqual(json.loads(alteracoes)["values"]["Digite_a_data"],["2026-06-03","2026-06-10"])
        self.assertEqual([r["ok"] for r in lote("aceitar")],[False,True])
        self.assertFalse(lote("aceitar",itens[1:])[0]["ok"])
        self.assertTrue(lote("aceitar",[entrada(ids[0])])[0]["ok"])
        self.assertEqual(forms.obter(str(self.f.path),ids[0])["status"],"oficializado")

    def test_lote_respeita_filtros_paginas_setor_e_rascunhos(self):
        from app_core import formulario_revisao
        from werkzeug.datastructures import MultiDict
        ids=[self.send().json['id'] for _ in range(3)]
        self.payload['values']['Digite_a_data']='2026-06-04'
        self.send()
        actor={'id_usuario':5,'nivel':'admin'}
        forms.salvar(str(self.f.path),'kobo_BRI',self.payload,actor,status='rascunho')
        forms.salvar(str(self.f.path),'rg_atualizacao',{'linhas':[]},actor)
        with self.f.apps['endemias'].test_request_context('/formularios'), mock.patch.object(formulario_revisao,'POR_PAGINA',1):
            lote=[]
            pagina,_,total,_=formulario_revisao.listar(str(self.f.path),actor,MultiDict({'fim':'2026-06-03','tipo':'kobo_BRI'}),lote=lote)
            self.assertEqual(len(pagina),1)
            self.assertEqual(total,3)
            self.assertEqual([r['id'] for r in lote],ids[::-1])
            todos=[]
            formulario_revisao.listar(str(self.f.path),actor,MultiDict(),lote=todos)
            self.assertEqual(len(todos),4)
        endpoint='/api/formularios/kobo/revisao/lote'
        self.assertEqual(self.client.post(endpoint,json=dict(acao='aceitar',itens=lote*7)).status_code,400)
        self.assertFalse(self.f.client('ambiental',5).post(endpoint,json=dict(acao='aceitar',itens=lote)).json['itens'][0]['ok'])
        self.assertEqual(forms.obter(str(self.f.path),ids[0])['status'],'enviado')

    def test_aceite_rg_confere_versao_e_aplica_imoveis(self):
        ident=forms.salvar(str(self.f.path),'rg_atualizacao', {
            'id_localidade':1,'quarteirao':'0042','data_atualizacao':'2026-06-03','agentes_ids':[1],
            'linhas':[{'logradouro':'Rua da revisão','numero':'12','tipo':'R','condominio':0}],
        },{'id_usuario':5,'nome':'Gestor ficticio'})
        item=self.client.get(f'/api/formularios/{ident}').json
        endpoint=f'/api/formularios/{ident}/aceitar'
        self.assertEqual(self.client.post(endpoint,json={'etag':'0'*64}).status_code,409)
        self.assertEqual(forms.obter(str(self.f.path),ident)['status'],'enviado')
        applied=self.client.post(endpoint,json={'etag':item['etag']})
        self.assertEqual(applied.status_code,200,applied.json)
        self.assertEqual(forms.obter(str(self.f.path),ident)['status'],'oficializado')
        self.assertEqual(db.scalar(str(self.f.path),"SELECT COUNT(*) FROM registro_geografico_imoveis WHERE logradouro='Rua da revisão'"),1)

    def test_revisor_preserva_autor_e_nao_se_acrescenta_como_participante(self):
        self.equipe_ficticia();self.payload['values']['Agentes']='eu colega'
        ident=self.send().json['id']
        self.f.sql('UPDATE usuarios SET id_agente=2 WHERE id_usuario=1')
        reviewer=self.f.client('endemias',1)
        saved=reviewer.get(f'/api/formularios/kobo/BRI/{ident}').json
        saved['payload']['responsavel']={'usuario_id':1,'nome':'Alterado','campos':{'Agentes':'colega'}}
        response=reviewer.post(f'/api/formularios/kobo/BRI/{ident}/revisar',json={'payload':saved['payload'],'etag':saved['etag'],'decisao':'aprovado'})
        self.assertEqual(response.status_code,200,response.json)
        official=forms.obter(str(self.f.path),ident)
        self.assertEqual(official['usuario_id'],5)
        self.assertEqual(official['payload']['responsavel']['usuario_id'],5)

    def test_referencias_territoriais_sem_informacoes_de_moradores(self):
        response=self.client.get('/api/formularios/kobo/BRI/referencias?localidade=Localidade+Ficticia&quarteirao=1')
        self.assertEqual(response.status_code,200,response.json)
        self.assertIn('1',response.json['quarteiroes'])
        self.assertIn('Rua Ficticia',response.json['logradouros'])
        self.assertEqual(set(response.json),{'quarteiroes','logradouros'})
        self.assertEqual(self.client.get('/api/formularios/kobo/BRI/referencias?localidade=inexistente').json,{'quarteiroes':[],'logradouros':[]})
        self.assertEqual(self.f.client('ambiental',5).get('/api/formularios/kobo/BRI/referencias').status_code,403)

    def revisar_envio(self,ident,decision='aprovado',correcoes=None):
        saved=self.client.get(f'/api/formularios/kobo/BRI/{ident}').json
        return self.client.post(f'/api/formularios/kobo/BRI/{ident}/revisar',json={
            'payload':saved['payload'],'etag':saved['etag'],'decisao':decision,
            'motivo':'Conferir os campos','correcoes':correcoes or []})

    def test_bloqueia_novas_devolucoes_pelas_apis_e_remove_os_controles(self):
        ident = self.send().json["id"]
        self.assertEqual(self.revisar_envio(ident,"devolvido").status_code,400)
        self.assertEqual(forms.obter(str(self.f.path),ident)["status"],"enviado")
        rg = forms.salvar(str(self.f.path),"rg_atualizacao",{},{"id_usuario":5})
        self.assertEqual(self.client.post(f"/api/formularios/{rg}/revisar",json={"decisao":"devolvido"}).status_code,400)
        for url in ("/formularios?aba=revisao", "/formularios/kobo/BRI/revisao", "/formularios/rg-revisao",
                    "/formularios/campo-offline/minhas-visitas"):
            self.assertNotRegex(self.client.get(url).text, r"Ver devolvidos|>Devolver|value=\x22devolvido\x22")

    def test_rascunho_atualizado_nao_e_marcado_como_enviado(self):
        from app_core import campo_protocolo
        uid=str(uuid4());device=str(uuid4());actor={'id_usuario':5,'nome':'Fictício'}
        for revision in (1,2):
            forms.salvar(str(self.f.path),'kobo_BRI',self.payload,actor,uuid_cliente=uid,status='rascunho',
                captura={'versao':1,'revisao':revision,'dispositivo':device})
        row=db.query(str(self.f.path),'SELECT enviado_em FROM formularios WHERE uuid_cliente=?',(uid,))[0]
        self.assertIsNone(row['enviado_em'])

    def test_retorno_so_e_criado_por_gestor_apos_aprovar_e_sem_duplicar(self):
        self.payload['acompanhamento']={'retorno':{'data':'2026-12-01','hora':'09:00','observacao':'Nova conferência'}}
        ident=self.send().json['id'];url=f'/api/formularios/kobo/BRI/{ident}/confirmar-retorno'
        self.assertEqual(self.client.post(url,json={}).status_code,400)
        self.assertEqual(self.revisar_envio(ident).status_code,200)
        self.assertEqual(self.f.client('endemias',3).post(url,json={}).status_code,403)
        before=db.scalar(str(self.f.path),'SELECT COUNT(*) FROM agenda_eventos')
        first=self.client.post(url,json={});self.assertEqual(first.status_code,200,first.json)
        second=self.client.post(url,json={});self.assertEqual(first.json,second.json)
        self.assertEqual(db.scalar(str(self.f.path),'SELECT COUNT(*) FROM agenda_eventos'),before+1)
        self.assertEqual(forms.obter(str(self.f.path),ident)['status'],'aprovado')

    def test_falha_auditoria_retorno_reverte_evento_e_vinculo(self):
        from app_core import formulario_fluxo
        self.payload['acompanhamento']={'retorno':{'data':'2026-12-01'}}
        ident=self.send().json['id'];self.revisar_envio(ident)
        before=db.scalar(str(self.f.path),'SELECT COUNT(*) FROM agenda_eventos')
        def fail(*args):raise RuntimeError('Falha fictícia de auditoria')
        with self.client.application.app_context():
            with self.assertRaises(RuntimeError):
                formulario_fluxo.confirmar_retorno(str(self.f.path),ident,{'id_usuario':5,'nivel':'admin'},fail)
        self.assertEqual(db.scalar(str(self.f.path),'SELECT COUNT(*) FROM agenda_eventos'),before)
        self.assertNotIn('retorno_evento',forms.obter(str(self.f.path),ident)['payload']['acompanhamento'])

    def test_agenda_vinculada_por_setor_e_ocorrencia_sem_concluir_tarefa(self):
        event=self.client.post('/api/agenda/eventos',json={'titulo':'Campo fictício','tipo':'campo','data_inicio':'2026-12-01T09:00'}).json['id_evento']
        self.payload['acompanhamento']={'agenda':event,'ocorrencia':'2026-12-01'}
        ident=self.send().json['id']
        events=self.client.get('/api/agenda/eventos?start=2026-12-01&end=2026-12-02').json
        linked=next(e for e in events if e['extendedProps'].get('id_evento')==event)['extendedProps']
        self.assertEqual(linked['formularios_vinculados'][0]['id'],ident)
        self.assertEqual(linked['formularios_vinculados'][0]['status'],'enviado')
        self.assertTrue(any('agenda='+str(event) in f['href'] for f in linked['formularios_disponiveis']))
        self.payload['acompanhamento']['ocorrencia']='2026-12-03'
        self.assertEqual(self.send().status_code,400)
        self.f.sql("UPDATE agenda_eventos SET setor='ambiental' WHERE id_evento="+str(event))
        self.payload['acompanhamento']['ocorrencia']='2026-12-01'
        self.assertEqual(self.send().status_code,400)
