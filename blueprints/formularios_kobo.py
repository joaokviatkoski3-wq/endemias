"""Captura online em piloto, revisão humana e aplicação pelos importadores existentes."""
import json
import hashlib
import math
import sqlite3
from base64 import b64encode
from contextlib import closing
from pathlib import Path

from flask import Blueprint,jsonify,render_template,request,current_app,redirect,url_for,stream_with_context
from app_core import auth,blueprint_helpers as bh,formularios as forms,formularios_kobo as core
from app_core import audit,db,permissoes,setores,campo_protocolo,formulario_campo,formulario_fluxo,formulario_piloto
from app_core.formulario_revisao import versao as etag
from app_core import ajuda, campo_acompanhamento, campo_push, campo_release, mapa_ovitrampas_campo, minhas_visitas, rg_consulta_campo
from app_core import geovsatt_openfreemap, release_notes

bp=Blueprint('formularios_kobo',__name__)


def user():return bh.usuario_atual() or {}


def versao_componente(conteudo):
    serializado = current_app.json.dumps(conteudo, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serializado.encode("utf-8")).hexdigest()


def componentes_alterados(usuario, partes):
    """Assina cada parte pelo conteúdo entregue e pela conta autenticada."""
    versoes = {}
    for nome, conteudo in partes.items():
        estavel = {k: v for k, v in conteudo.items() if k != "baixado_em"}
        versoes[nome] = versao_componente([usuario, nome, estavel])
    return {"versoes": versoes, **{nome: conteudo for nome, conteudo in partes.items()
                                    if versoes[nome] != request.args.get(nome)}}


def componente_offline(conteudo):
    resposta = jsonify(conteudo)
    resposta.headers["Cache-Control"] = "private, no-store"
    resposta.set_etag(versao_componente(conteudo))
    return resposta.make_conditional(request)


def mostrar_avisos_campo(usuario):
    return setores.atual() in (None, "endemias") and not usuario.get("somente_laboratorio")


def tree(tipo,payload=None):
    return core.esquema(tipo,user(),bh.db_target(),(payload or {}).get('versao'))


def item(tipo,ident):
    if not core.permitido(tipo,user()):return None
    row=forms.obter(bh.db_target(),ident)
    if not row or row['tipo_formulario']!=core.KIND_PREFIX+tipo:return None
    if row['usuario_id']!=user().get('id_usuario') and not permissoes.gerencia(user()):return None
    return row


@bp.before_request
def guard():
    if not user():return jsonify({'erro':'Entre novamente para continuar.'}),401
    tipo=(request.view_args or {}).get('tipo')
    if tipo and (not core.permitido(tipo,user()) or
                 tipo == 'LARVAS' and permissoes.central_campo_exclusiva(user())):return jsonify({'erro':'Formulário não permitido neste setor/perfil.'}),403


@bp.errorhandler(ValueError)
def invalid(error):return jsonify({'erro':str(error)}),400


@bp.errorhandler(campo_protocolo.ConflitoCampo)
def conflict(error):return jsonify({'erro':str(error)}),409


@bp.get('/formularios/kobo/<tipo>')
def campo(tipo):
    if tipo=='LARVAS':
        return redirect(url_for('laboratorio_lancamentos.page'))
    usuario = user()
    offline = formulario_piloto.habilitado(usuario)
    response=current_app.make_response(render_template(
        'formulario_kobo.html',tipo=tipo,titulo=core.TITULOS[tipo],revisao=False,offline=offline,
        avisos_campo=mostrar_avisos_campo(usuario), avisos_push_campo=campo_push.modo(usuario),
        ajuda_campo=ajuda.orientacoes_campo() if offline else None))
    if offline:response.headers['X-Endemias-Campo-Offline']='1'
    return response


@bp.get('/formularios/kobo/<tipo>/revisao')
def revisao(tipo):
    if not permissoes.gerencia(user()):return jsonify({'erro':'Revisão reservada à gestão.'}),403
    return render_template('formulario_kobo.html',tipo=tipo,titulo=core.TITULOS[tipo],revisao=True,
                           embutido=request.args.get('embutido')=='1')


@bp.get('/api/formularios/kobo/<tipo>/esquema')
def esquema(tipo):
    ident=request.args.get('envio',type=int)
    row=item(tipo,ident) if ident else None
    if ident and not row:return jsonify({'erro':'Envio não encontrado.'}),404
    try:return jsonify(tree(tipo,row['payload'] if row else None))
    except (OSError,KeyError):return jsonify({'erro':'Definições ainda não instaladas. Avise o responsável pelo sistema.'}),503


@bp.get('/api/formularios/kobo/<tipo>/sessao')
def sessao(tipo):
    from flask_wtf.csrf import generate_csrf
    return jsonify({'usuario':user()['id_usuario'],'csrf':generate_csrf(),
                    'offline':formulario_piloto.habilitado(user())})


@bp.get('/api/formularios/kobo/<tipo>/contexto-recente')
def contexto_recente(tipo):
    campos = tree(tipo)['sequencia']
    if not campos:
        return jsonify({'valores': {}, 'enviado_em': None})
    row = bh.q1("""SELECT payload_json, enviado_em FROM formularios
        WHERE tipo_formulario=? AND usuario_id=? AND enviado_em IS NOT NULL
          AND status IN ('enviado','em_revisao','aprovado','oficializado')
        ORDER BY enviado_em DESC, id_formulario DESC LIMIT 1""", (core.KIND_PREFIX + tipo, user()['id_usuario']))
    if not row:
        return jsonify({'valores': {}, 'enviado_em': None})
    dados = json.loads(row['payload_json']).get('values', {})
    return jsonify({'valores': {campo: dados[campo] for campo in campos if campo in dados},
                    'enviado_em': row['enviado_em']})


@bp.get('/formularios/campo-offline/avisos')
@bp.get('/formularios/campo-offline')
def campo_offline():
    usuario = user()
    offline = formulario_piloto.habilitado(usuario)
    from app_core.epi import permitido
    catalogo = core.catalogo(usuario)
    response = current_app.make_response(render_template(
        'formularios_offline.html', formularios=catalogo, offline=offline, central_campo=True, pode_retirar=permitido(usuario),
        rg=setores.atual() != 'ambiental' and not usuario.get('somente_laboratorio'),
        rg_consulta=rg_consulta_campo.permitido(usuario),
        mapa_ovitrampas=mapa_ovitrampas_campo.permitido(usuario),
        avisos_campo=mostrar_avisos_campo(usuario), avisos_push_campo=campo_push.modo(usuario),
        ajuda_campo=ajuda.orientacoes_campo(rg_consulta=rg_consulta_campo.permitido(usuario)) if offline else None,
    ))
    if offline:
        response.headers['X-Endemias-Campo-Offline'] = '1'
    return response


@bp.get('/formularios/campo-offline/agenda')
def agenda_campo_page():
    usuario = user()
    if not mapa_ovitrampas_campo.permitido(usuario):
        return render_template('403.html'), 403
    response = current_app.make_response(render_template(
        'agenda_campo.html', central_campo=True, agente_agenda=usuario.get('id_agente'),
        avisos_campo=mostrar_avisos_campo(usuario), avisos_push_campo=campo_push.modo(usuario),
        ajuda_campo=ajuda.orientacoes_campo(),
    ))
    response.headers['X-Endemias-Campo-Offline'] = '1'
    return response


@bp.get('/api/formularios/campo/agenda')
def agenda_campo_dados():
    usuario = user()
    if not mapa_ovitrampas_campo.permitido(usuario):
        return jsonify({'erro': 'Agenda indisponível para esta conta.'}), 403
    from datetime import date
    from app_core import ovitrampas
    try:
        ano = int(request.args.get('ano', date.today().year))
        if not 1900 <= ano <= 2100:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({'erro': 'Informe um ano entre 1900 e 2100.'}), 400
    dados = ovitrampas.calendario_dados(bh.db_target(), ano)
    campos = ('data', 'movimento', 'movimento_label', 'grupo_nome', 'grupo_localidades',
              'grupo_cor', 'agentes_nomes', 'ciclo', 'observacoes')
    return componente_offline({'usuario': usuario['id_usuario'], 'ano': ano,
                        'eventos': [{**{campo: evento.get(campo) for campo in campos},
                                     'agentes_ids': [a['id_agente'] for a in evento.get('agentes', [])]}
                                    for evento in dados['eventos']]})


@bp.get('/formularios/campo-offline/minhas-visitas')
def minhas_visitas_page():
    usuario = user()
    if not formulario_piloto.habilitado(usuario):
        return render_template("403.html"), 403
    response = current_app.make_response(render_template(
        "minhas_visitas.html", central_campo=True, atividades=minhas_visitas.atividades(usuario),
        situacoes=minhas_visitas.SITUACOES, rg=setores.atual() != "ambiental",
        avisos_campo=mostrar_avisos_campo(usuario), avisos_push_campo=campo_push.modo(usuario),
        ajuda_campo=ajuda.orientacoes_campo(),
    ))
    response.headers["X-Endemias-Campo-Offline"] = "1"
    return response


@bp.route('/api/formularios/campo/minhas-visitas', methods=['GET', 'POST'])
def minhas_visitas_dados():
    usuario = user()
    if not formulario_piloto.habilitado(usuario):
        return jsonify({"erro": "Minhas visitas está disponível para contas de campo."}), 403
    return jsonify({"usuario": usuario["id_usuario"],
                    **minhas_visitas.pesquisar(bh.db_target(), usuario, request.form if request.method == 'POST' else request.args)})


@bp.get('/formularios/campo-offline/mapa-ovitrampas')
def mapa_ovitrampas_page():
    usuario = user()
    if not mapa_ovitrampas_campo.permitido(usuario):
        return render_template("403.html"), 403
    response = current_app.make_response(render_template(
        "mapa_ovitrampas_campo.html", central_campo=True, avisos_campo=mostrar_avisos_campo(usuario),
        avisos_push_campo=campo_push.modo(usuario), ajuda_campo=ajuda.orientacoes_campo(rg_consulta=True),
    ))
    response.headers["X-Endemias-Campo-Offline"] = "1"
    return response


@bp.get('/api/formularios/campo/mapa-ovitrampas')
def mapa_ovitrampas_dados():
    usuario = user()
    if not mapa_ovitrampas_campo.permitido(usuario):
        return jsonify({"erro": "Mapa disponível para contas de campo do Endemias."}), 403
    try:
        dados = mapa_ovitrampas_campo.pacote(bh.db_target(), current_app.config["BASE_DIR"], usuario)
        if request.args.get("partes") == "1":
            partes = {nome: dados.pop(nome) for nome in ("ruas", "quarteiroes", "ovitrampas")}
            return jsonify({**dados, **componentes_alterados(usuario["id_usuario"], partes)})
        return componente_offline(dados)
    except (OSError, ValueError):
        current_app.logger.exception("Base cartográfica indisponível no mapa de ovitrampas.")
        return jsonify({"erro": "Base cartográfica temporariamente indisponível."}), 503


@bp.get('/api/formularios/campo/mapa-ovitrampas/ortofoto')
def mapa_ovitrampas_ortofoto():
    if not mapa_ovitrampas_campo.permitido(user()):
        return jsonify({'erro': 'Mapa indisponível para esta conta.'}), 403
    from app_core import geovsatt
    catalogo = geovsatt.catalogo(bh.db_target(), user(), current_app.config['BASE_DIR'])
    orto = next((item for item in catalogo['ortofotos'] if item['id'] == 'ortofoto-amep-2023'), None)
    resposta = jsonify(orto)
    resposta.headers['Cache-Control'] = 'private, no-store'
    return resposta


@bp.get('/api/formularios/campo/mapa-ovitrampas/ortofoto/<int:versao>/mosaicos')
def mapa_ovitrampas_ortofoto_mosaicos(versao):
    if not mapa_ovitrampas_campo.permitido(user()):
        return jsonify({'erro': 'Mapa indisponível para esta conta.'}), 403
    from blueprints.geovsatt import mosaicos_ortofoto
    return mosaicos_ortofoto('ortofoto-amep-2023', versao)


@bp.get('/api/formularios/campo/mapa-ovitrampas/ortofoto/<int:versao>/pacote')
def mapa_ovitrampas_ortofoto_pacote(versao):
    if not mapa_ovitrampas_campo.permitido(user()):
        return jsonify({'erro': 'Mapa indisponível para esta conta.'}), 403
    from app_core import geovsatt, geovsatt_catalogo, geovsatt_ortofotos
    try:
        camada = geovsatt_catalogo.obter(bh.db_target(), 'ortofoto-amep-2023', geovsatt.BASES)
    except geovsatt_catalogo.CamadaAusente:
        return jsonify({'erro': 'Ortofoto indisponível.'}), 404
    if (camada['origem'] != 'ortofoto' or camada['id_versao'] != versao
            or not geovsatt.pode_ver_camada(bh.db_target(), camada, user())):
        return jsonify({'erro': 'Ortofoto indisponível.'}), 404
    cursor = request.args.get('apos', '')
    try:
        anterior = tuple(map(int, cursor.split('/'))) if cursor else (-1, -1, -1)
        if len(anterior) != 3 or (cursor and any(v < 0 for v in anterior)):
            raise ValueError
    except ValueError:
        return jsonify({'erro': 'Posição inválida.'}), 400
    metadados = json.loads(camada['metadados'])['mbtiles']
    arquivo = geovsatt_ortofotos.caminho(current_app.config['ANEXOS_DIR'], camada['sha256'])
    try:
        with closing(geovsatt_ortofotos._abrir(arquivo)) as conn:
            linhas = conn.execute("""SELECT zoom_level, tile_column, tile_row, tile_data FROM tiles
                WHERE (zoom_level, tile_column, tile_row) > (?, ?, ?)
                ORDER BY zoom_level, tile_column, tile_row LIMIT 257""", anterior).fetchall()
        tipo, assinatura = geovsatt_ortofotos.IMAGENS[metadados['formato']]
        lote = []
        for z, x, tms, imagem in linhas[:256]:
            if not isinstance(imagem, bytes) or len(imagem) > geovsatt_ortofotos.MAX_TILE or not imagem.startswith(assinatura):
                raise ValueError('Mosaico inválido.')
            lote.append([z, x, (1 << z) - 1 - tms, b64encode(imagem).decode('ascii')])
        proximo = '/'.join(map(str, linhas[255][:3])) if len(linhas) > 256 else None
    except (OSError, sqlite3.Error, ValueError):
        return jsonify({'erro': 'Ortofoto temporariamente indisponível.'}), 503
    resposta = jsonify({'mosaicos': lote, 'proximo': proximo, 'total': camada['total'], 'tipo': tipo})
    resposta.headers['Cache-Control'] = 'private, no-store'
    return resposta


@bp.post('/api/formularios/campo/mapa-ovitrampas/openfreemap')
def mapa_ovitrampas_base_offline():
    if not mapa_ovitrampas_campo.permitido(user()):
        return jsonify({'erro': 'Mapa indisponível para esta conta.'}), 403
    request.max_content_length = 2048
    dados = request.get_json(silent=True)
    recorte = dados.get('recorte') if isinstance(dados, dict) else None
    if (not isinstance(recorte, list) or len(recorte) != 4
            or any(type(v) not in (int, float) or not math.isfinite(v) for v in recorte)):
        return jsonify({'erro': 'Confira a área selecionada.'}), 400
    oeste, sul, leste, norte = recorte
    if not (-180 <= oeste < leste <= 180 and -85 <= sul < norte <= 85):
        return jsonify({'erro': 'Confira a área selecionada.'}), 400
    zoom = geovsatt_openfreemap.ZOOM_FINAL
    try:
        if dados.get('automatico') is True:
            zoom = geovsatt_openfreemap.ZOOM_INICIAL
            for nivel in range(zoom + 1, geovsatt_openfreemap.ZOOM_FINAL + 1):
                if len(geovsatt_openfreemap.planejar(recorte, nivel)) > 120:
                    break
                zoom = nivel
        geovsatt_openfreemap.planejar(recorte, zoom)
    except ValueError as exc:
        return jsonify({'erro': str(exc)}), 400
    versao_local = dados.get("versao_local")
    if not isinstance(versao_local, str) or len(versao_local) != 64:
        versao_local = None
    return current_app.response_class(
        stream_with_context(geovsatt_openfreemap.transmitir(
            recorte, geovsatt_openfreemap.MAX_BYTES, zoom=zoom, versao_local=versao_local)),
        mimetype='application/x-ndjson')


@bp.get('/formularios/campo-offline/registro-geografico')
def rg_consulta_page():
    usuario = user()
    if not rg_consulta_campo.permitido(usuario):
        return render_template("403.html"), 403
    response = current_app.make_response(render_template(
        "rg_consulta_campo.html", central_campo=True, avisos_campo=mostrar_avisos_campo(usuario),
        avisos_push_campo=campo_push.modo(usuario), ajuda_campo=ajuda.orientacoes_campo(rg_consulta=True),
    ))
    response.headers["X-Endemias-Campo-Offline"] = "1"
    return response


@bp.get('/api/formularios/campo/rg')
def rg_consulta_indice():
    usuario = user()
    if not rg_consulta_campo.permitido(usuario):
        return jsonify({"erro": "Consulta ao RG disponível para contas de campo do Endemias."}), 403
    return jsonify({"usuario": usuario["id_usuario"], "blocos": rg_consulta_campo.indice(bh.db_target())})


@bp.get('/api/formularios/campo/rg/<int:ident>')
def rg_consulta_detalhe(ident):
    usuario = user()
    if not rg_consulta_campo.permitido(usuario):
        return jsonify({"erro": "Consulta ao RG disponível para contas de campo do Endemias."}), 403
    bloco = rg_consulta_campo.detalhe(bh.db_target(), ident)
    if bloco is None:
        return jsonify({"erro": "Quarteirão não encontrado no RG."}), 404
    return jsonify({"usuario": usuario["id_usuario"], **bloco})


@bp.route('/api/formularios/campo/rg/pacote-offline', methods=['GET', 'POST'])
def rg_consulta_pacote():
    usuario = user()
    if not rg_consulta_campo.permitido(usuario):
        return jsonify({"erro": "Consulta ao RG disponível para contas de campo do Endemias."}), 403
    base = None
    if request.method == "POST":
        request.max_content_length = 2_000_000
        dados = request.get_json(silent=True)
        if not isinstance(dados, dict) or not isinstance(dados.get("assinaturas"), dict):
            raise ValueError("Informe as versões dos quarteirões deste aparelho.")
        base = dados["assinaturas"]
    pacote = rg_consulta_campo.pacote(bh.db_target())
    linhas = pacote["linhas"]
    assinaturas = {str(bloco["id"]): versao_componente(linhas[bloco["id"]]) for bloco in pacote["blocos"]}
    resposta = {"usuario": usuario["id_usuario"], **pacote, "assinaturas": assinaturas}
    versao = versao_componente([resposta["usuario"], pacote["blocos"], assinaturas])
    if base is None:
        return componente_offline({**resposta, "versao": versao})
    if base == assinaturas and dados.get("versao") == versao:
        return jsonify(usuario=usuario["id_usuario"], inalterado=True)
    resposta["versao"] = versao
    resposta["linhas"] = {ident: itens for ident, itens in linhas.items()
                          if assinaturas[str(ident)] != base.get(str(ident))}
    return jsonify(resposta)


@bp.get('/api/formularios/kobo/pacote-offline')
def pacote_offline():
    usuario = user()
    if not formulario_piloto.habilitado(usuario):
        return jsonify({'erro': 'Uso offline indisponível para esta conta.'}), 403
    try:
        tipos = (form['tipo'].removeprefix(core.KIND_PREFIX) for form in core.catalogo(usuario))
        definitions = {tipo: core.esquema(tipo, usuario, bh.db_target()) for tipo in tipos}
    except (OSError, KeyError, ValueError):
        return jsonify({'erro': 'Os diários de campo estão indisponíveis para preparação.'}), 503
    referencias = (formulario_piloto.catalogos(bh.db_target())
                   if setores.atual() != 'ambiental' else {})
    partes = {
        'esquemas': definitions,
        'referencias': referencias,
        'minhas_visitas': minhas_visitas.pacote(bh.db_target(), usuario),
    }
    resposta = {
        'usuario': usuario['id_usuario'],
        'release': campo_release.atual(),
        'rg_consulta': rg_consulta_campo.permitido(usuario),
        'mapa_ovitrampas_disponivel': mapa_ovitrampas_campo.permitido(usuario),
    }
    if request.args.get("partes") == "1":
        partes = componentes_alterados(resposta["usuario"], partes)
    return jsonify({**resposta, **partes})


@bp.route('/api/formularios/campo/acompanhamento', methods=['GET', 'POST'])
def campo_acompanhamento_dados():
    usuario = user()
    if not formulario_piloto.habilitado(usuario):
        return jsonify(erro="Acompanhamento indisponível para esta conta."), 403
    if request.method == "POST":
        campo_acompanhamento.comunicar(bh.db_target(), usuario, request.get_json(silent=True))
    dia=campo_acompanhamento.hoje()
    return jsonify(usuario=usuario["id_usuario"], data=dia.isoformat(),
                   recebidos=campo_acompanhamento.recebidos_no_dia(bh.db_target(), usuario, dia))


@bp.get('/api/formularios/kobo/versao-offline')
def versao_offline():
    if not formulario_piloto.habilitado(user()):
        return jsonify({'erro': 'Uso offline indisponível para esta conta.'}), 403
    usuario = user()['id_usuario']
    desde = request.args.get('desde')
    popup_ativo = release_notes.POPUPS_ATIVOS
    if desde is not None and not popup_ativo and request.args.get('controle_popup') != '1':
        # Cópias antigas abrem o modal ao detectar uma diferença de versão.
        return jsonify(usuario=usuario, **({'versao': desde} if desde else {}))
    info = campo_release.atual()
    if desde is not None and popup_ativo:
        info['atualizacoes'] = campo_release.historico(desde)
    return jsonify(usuario=usuario, popup_ativo=popup_ativo, **info)


@bp.get('/api/formularios/kobo/<tipo>/catalogos')
def catalogos(tipo):
    if tipo not in formulario_piloto.TIPOS:return jsonify({'erro':'Catálogo indisponível.'}),404
    return jsonify(formulario_piloto.catalogos(bh.db_target()))


@bp.get('/api/formularios/kobo/<tipo>')
def listar(tipo):
    actor=user()
    if request.args.get('proprios')=='1':actor={**actor,'nivel':'usuario'}
    status=request.args.get('status') or None
    if status is not None and status not in forms.STATUS_VALIDOS:raise ValueError('Filtro de situação inválido.')
    rows=forms.listar(bh.db_target(),tipo=core.KIND_PREFIX+tipo,usuario=actor,status=status,
        mais_antigos=permissoes.gerencia(actor) and status in ('enviado','aprovado'))
    return jsonify({'itens':[{'id':r['id_formulario'],'status':r['status'],'criado_em':r['criado_em'],
        'autor':r['agente_nome'],'motivo':r.get('motivo_devolucao'),
        'etag_rascunho':etag(r) if forms.rascunho_apagavel(r,actor['id_usuario']) else None} for r in rows]})


@bp.get('/api/formularios/kobo/<tipo>/<int:ident>')
def obter(tipo,ident):
    row=item(tipo,ident)
    if not row:return jsonify({'erro':'Envio não encontrado.'}),404
    meta=row['payload'].pop('_captura_campo',{})
    return jsonify({'id':ident,'uuid':row['uuid_cliente'],'payload':row['payload'],'status':row['status'],
        'autor':{'usuario_id':row['usuario_id'],'nome':row['agente_nome'],'enviado_em':row['enviado_em']},
        'captura':meta,'etag':etag(row),'apagavel':forms.rascunho_apagavel(row,user()['id_usuario']),
        'motivo':row['motivo_devolucao']})


@bp.delete('/api/formularios/kobo/<tipo>/<int:ident>')
def apagar_rascunho(tipo,ident):
    body=request.get_json(silent=True)
    if not isinstance(body,dict) or not isinstance(body.get('etag'),str) or len(body['etag'])!=64:
        raise ValueError('Reabra o rascunho para conferir a versão antes de apagar.')
    if body.get('usuario')!=user()['id_usuario']:
        return jsonify({'erro':'A conta mudou. Reabra o formulário.'}),403

    def event(conn):
        audit.registrar_evento(bh.get_db,'formulario_interno_rascunho_apagado',entidade='formularios',
            entidade_id=ident,detalhes={'tipo':tipo},conn=conn)

    if not forms.excluir_rascunho(bh.db_target(),core.KIND_PREFIX+tipo,ident,user()['id_usuario'],
                                  body['etag'],auditar=event):
        return jsonify({'erro':'Rascunho não encontrado.'}),404
    return jsonify({'ok':True})


@bp.post('/api/formularios/kobo/<tipo>')
def salvar(tipo):
    if tipo=='LARVAS':
        return jsonify({'erro':'Registre a leitura na área do Laboratório.'}),403
    body=request.get_json(silent=True)
    if not isinstance(body,dict):raise ValueError('Envio inválido.')
    if not isinstance(body.get('captura'),dict):raise ValueError('Identificação da captura ausente.')
    if body.get('usuario')!=user()['id_usuario']:return jsonify({'erro':'A conta mudou. Reabra o formulário.'}),403
    status=body.get('status')
    if status not in ('rascunho','enviado'):raise ValueError('Situação de envio inválida.')
    payload=body.get('payload')
    if not isinstance(payload,dict):raise ValueError('Preenchimento inválido.')
    definition=tree(tipo,payload)
    formulario_campo.conferir_responsavel(definition,payload)
    conn=bh.get_db()
    try:
        old=conn.execute('SELECT payload_json FROM formularios WHERE uuid_cliente=? AND usuario_id=? AND tipo_formulario=?',(body.get('uuid'),user()['id_usuario'],core.KIND_PREFIX+tipo)).fetchone() if db.table_exists(conn,'formularios') else None
    finally:conn.close()
    import json
    previous=json.loads(old['payload_json']) if old else {}
    payload['correcoes']=previous.get('correcoes',[])
    preparar(definition,payload,previous,publicar=status=='enviado')
    core.validar(definition,payload,publicar=status=='enviado')
    def event(conn,ident,metadata):
        audit.registrar_evento(bh.get_db,'formulario_interno_salvo',entidade='formularios',entidade_id=ident,
            detalhes={'tipo':tipo,'status':status,'revisao':metadata['revisao']},conn=conn)
    ident=forms.salvar(bh.db_target(),core.KIND_PREFIX+tipo,payload,user(),uuid_cliente=body.get('uuid'),
        status=status,captura=body.get('captura'),auditar=event)
    return jsonify({'ok':True,'id':ident,'revisao':body['captura']['revisao']})


def preparar(definition,payload,previous,publicar):
    if definition.get('campo_v2'):
        flow=payload.setdefault('acompanhamento',{})
        if isinstance(flow,dict):
            for key in ('retorno','retorno_evento'):
                flow.pop(key,None)
    formulario_fluxo.preparar(bh.db_target(),definition,payload,previous)
    formulario_piloto.enriquecer(bh.db_target(),definition,payload,previous,publicar)


@bp.post('/api/formularios/kobo/<tipo>/<int:ident>/revisar')
def revisar(tipo,ident):
    if not permissoes.gerencia(user()):return jsonify({'erro':'Revisão reservada à gestão.'}),403
    row=item(tipo,ident)
    if not row:return jsonify({'erro':'Envio não encontrado.'}),404
    body=request.get_json(silent=True)
    if not isinstance(body,dict):raise ValueError('Revisão inválida.')
    return decidir_revisao(tipo,ident,row,body,rapida=body.get('registrar') is True)


@bp.post('/api/formularios/kobo/<tipo>/<int:ident>/aceitar')
def aceitar(tipo,ident):
    if not permissoes.gerencia(user()):return jsonify({'erro':'Revisão reservada à gestão.'}),403
    row=item(tipo,ident)
    if not row:return jsonify({'erro':'Envio não encontrado.'}),404
    body=request.get_json(silent=True) or {}
    if not isinstance(body,dict):raise ValueError('Revisão inválida.')
    payload={key: value for key,value in row['payload'].items() if key!='_captura_campo'}
    return decidir_revisao(tipo,ident,row,{**body,'payload':payload,'decisao':'aprovado'},rapida=True)


def campos_coletivos(definition, payload):
    """Somente campos comuns preenchidos e ativos, sem repetições ou identificadores."""
    ativos=core.validar(definition,payload,publicar=True)
    for node in core.percorrer(definition["nodes"]):
        path=node["path"]
        if path not in ativos or "children" in node:
            continue
        nome=formulario_campo.chave(path.rsplit("/",1)[-1])
        if (nome in {"data","digiteadata","datavisita","datadavisita","datadacoleta"} and node["kind"]=="date"
            or nome.startswith(("quarteir","logradouro","localidade","vsattquarteirao","vsattlogradouro","vsattlocalidade"))
            or formulario_campo.equipe(node)):
            if node["kind"] in ("date","integer","text","select_one","select_multiple"):
                yield node


@bp.post('/api/formularios/kobo/revisao/lote')
def revisao_lote():
    if not permissoes.gerencia(user()):
        return jsonify(erro="Revisão reservada à gestão."),403
    body=request.get_json(silent=True)
    if not isinstance(body,dict) or body.get("acao") not in ("conferir","aceitar","editar","campos"):
        raise ValueError("Ação inválida.")
    entradas=body.get("itens")
    if not isinstance(entradas,list) or not 1<=len(entradas)<=20:
        raise ValueError("Confira o tamanho do lote.")
    acao=body["acao"]
    mudanca=body.get("alteracao")
    if (acao=="editar" and not mudanca) or (acao=="aceitar" and mudanca):
        raise ValueError("Confira a operação solicitada.")
    resultados=[]
    for entrada in entradas:
        if not isinstance(entrada,dict) or type(entrada.get("id")) is not int or not isinstance(entrada.get("tipo"),str):
            raise ValueError("Identificação inválida.")
        tipo,ident=entrada["tipo"],entrada["id"]
        resultado={"id":ident,"ok":False}
        resultados.append(resultado)
        try:
            row=item(tipo,ident) if tipo in core.TITULOS else None
            if not row or row["status"] not in ("enviado","aprovado","em_revisao") or (
                    tipo=="PE_CADASTRO" and row["status"]=="aprovado"):
                raise ValueError("Envio indisponível ou já processado.")
            if etag(row)!=entrada.get("etag"):
                raise ValueError("Registro alterado. Atualize a fila.")
            payload={k:v for k,v in row["payload"].items() if k!="_captura_campo"}
            if acao=="campos" or mudanca:
                definition=tree(tipo,payload)
                campos={n["path"]:n for n in campos_coletivos(definition,payload)}
                if acao=="campos":
                    resultado.update(ok=True,versao=payload["versao"],campos=[
                        dict(path=n["path"],label=n["label"],kind=n["kind"],
                             options=[dict(value=o["value"],label=o["label"]) for o in n.get("options",[])])
                        for n in campos.values()])
                    continue
                if (not isinstance(mudanca,dict) or mudanca.get("tipo")!=tipo
                        or mudanca.get("versao")!=payload.get("versao")
                        or not isinstance(mudanca.get("campo"),str) or mudanca["campo"] not in campos
                        or not isinstance(mudanca.get("valor"),str) or not mudanca["valor"].strip()):
                    raise ValueError("Campo incompatível. Confira este envio individualmente.")
                campo=mudanca["campo"]
                valor=mudanca["valor"].strip()
                anterior=payload["values"][campo]
                if str(anterior)==valor:
                    raise ValueError("Já possui o valor informado.")
                node=campos[campo]
                if node.get("geo")=="localidade" and any(
                        n.get("geo") in ("quarteirao","logradouro") and payload["values"].get(n["path"])
                        for n in core.percorrer(definition["nodes"])):
                    raise ValueError("Confira a localidade e o endereço juntos na edição individual.")
                opcoes={str(o["value"]):o["label"] for o in campos[campo].get("options",[])}
                resultado["antes"]=(" ".join(opcoes.get(v,v) for v in str(anterior).split())
                                    if node["kind"]=="select_multiple" else opcoes.get(str(anterior),str(anterior)))
                payload["values"]={**payload["values"],campo:valor}
                ativos=core.validar(definition,payload)
                if campo not in ativos:
                    raise ValueError("O novo valor desativa o campo.")
            decisao="em_revisao" if mudanca else "aprovado"
            decidir_revisao(tipo,ident,row,dict(payload=payload,etag=entrada["etag"],decisao=decisao),
                            rapida=True,simular=acao=="conferir")
            resultado["ok"]=True
        except ValueError as exc:
            resultado["erro"]=str(exc)
        except Exception:
            current_app.logger.exception("Falha na revisão do envio %s",ident)
            resultado["erro"]="Confira a situação do envio antes de tentar novamente."
    return jsonify(itens=resultados)


def decidir_revisao(tipo,ident,row,body,rapida=False,simular=False):
    payload=body.get('payload');decision=body.get('decisao')
    if row['status']=='oficializado' and decision=='aprovado':
        return jsonify({'ok':True,'ja_aplicado':True})
    if not isinstance(body.get('etag'),str) or not body['etag']:raise ValueError('Reabra o envio antes de revisar.')
    if row['status'] not in ('enviado','em_revisao','aprovado'):raise ValueError('Aguarde o envio para revisão pelo agente.')
    if not isinstance(payload,dict):raise ValueError('Preenchimento inválido.')
    definition=tree(tipo,row['payload'])
    original=row['payload'].get('responsavel')
    if original:
        definition['responsavel']=original
        formulario_campo.conferir_responsavel(definition,payload)
    else:payload.pop('responsavel',None)
    if decision not in ('aprovado','em_revisao'):
        raise ValueError('A gestão pode salvar alterações ou aceitar o envio.')
    if 'correcoes' in row['payload']:
        payload['correcoes']=row['payload']['correcoes']
    else:
        payload.pop('correcoes',None)
    preparar(definition,payload,row['payload'],publicar=True)
    core.validar(definition,payload,publicar=True)
    if simular:return
    def event(conn):
        audit.registrar_evento(bh.get_db,'formulario_interno_revisado',entidade='formularios',entidade_id=ident,detalhes={'tipo':tipo,'decisao':decision},conn=conn)
    if decision=='aprovado' and (rapida or definition.get('campo_v2')) and tipo!='PE_CADASTRO':
        return gravar(tipo,ident,{**row,'payload':payload},definition,aprovacao=body['etag'])
    forms.revisar(bh.db_target(),ident,payload,decision,user(),esperado=body.get('etag'),auditar=event)
    return jsonify({'ok':True})


@bp.post('/api/formularios/kobo/<tipo>/<int:ident>/oficializar')
def oficializar(tipo,ident):
    if not permissoes.gerencia(user()):return jsonify({'erro':'Aplicação reservada à gestão.'}),403
    row=item(tipo,ident)
    if not row:return jsonify({'erro':'Envio não encontrado.'}),404
    if row['status']=='oficializado':return jsonify({'ok':True,'ja_aplicado':True})
    if row['status']!='aprovado':raise ValueError('Revise e aprove antes de aplicar.')
    if tipo=='PE_CADASTRO':
        raise ValueError('Proposta de cadastro. Atualize o PE na página Pontos Estratégicos.')
    return gravar(tipo,ident,row,tree(tipo,row['payload']))


def gravar(tipo,ident,row,definition,aprovacao=None):
    def event(conn,summary):
        audit.registrar_evento(bh.get_db,'formulario_interno_oficializado',entidade='formularios',entidade_id=ident,
            detalhes={'tipo':tipo,'itens':len(summary)},conn=conn)
    config=Path(current_app.config.get('CONFIG_PATH',Path(current_app.root_path)/'config.json'))
    temp=Path(current_app.config['UPLOAD_TEMP']);temp.mkdir(parents=True,exist_ok=True)
    summary=core.aplicar(bh.db_target(),row,definition,user(),config,temp,event,
                       backup_dir=current_app.config.get('BACKUP_DIR'),aprovacao=aprovacao)
    from app_core.app_setup import invalidar_cache_globals
    invalidar_cache_globals()
    return jsonify({'ok':True,'resumo':summary})


@bp.get('/api/formularios/kobo/<tipo>/referencias')
def referencias(tipo):
    localidade=request.args.get('localidade','');quarteirao=request.args.get('quarteirao','')
    if len(localidade)>200 or len(quarteirao)>40:raise ValueError('Seleção territorial inválida.')
    return jsonify(formulario_campo.referencias(bh.db_target(),localidade,quarteirao))


@bp.post('/api/formularios/kobo/<tipo>/<int:ident>/confirmar-retorno')
def confirmar_retorno(tipo,ident):
    if not permissoes.gerencia(user()):return jsonify({'erro':'Confirmação reservada à gestão.'}),403
    if not item(tipo,ident):return jsonify({'erro':'Envio não encontrado.'}),404
    def event(conn,evento):
        audit.registrar_evento(bh.get_db,'formulario_retorno_confirmado',entidade='formularios',entidade_id=ident,detalhes={'evento':evento,'tipo':tipo},conn=conn)
    event_id=formulario_fluxo.confirmar_retorno(bh.db_target(),ident,user(),event)
    return jsonify({'ok':True,'id_evento':event_id})
