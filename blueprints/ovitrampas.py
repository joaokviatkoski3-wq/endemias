import io
import logging
import os
import tempfile
from datetime import date, timedelta
from pathlib import Path

from flask import Blueprint, abort, current_app, jsonify, render_template, request, send_file, url_for
from shapely.geometry import Point, shape

from app_core import audit
from app_core import auth as auth_core
from app_core import blueprint_helpers as bh
from app_core import contaovos_client
from app_core import contaovos_cadastro
from app_core import contaovos_credencial
from app_core import contaovos_fila
from app_core import contaovos_registro
from app_core import contaovos_sync
from app_core import contaovos_tbo
from app_core import contaovos_tbo_territorio
from app_core import esporotricose_bloqueio
from app_core import geovsatt as geo
from app_core import geovsatt_bloqueios as bloqueios
from app_core import geovsatt_catalogo
from app_core import geovsatt_enderecos
from app_core import geovsatt_vigilancia
from app_core import ovitrampas as ovitrampas_core
from app_core import ovitrampas_export
from app_core import ovitrampas_kml
from app_core import ovitrampas_laboratorio as ovi_lab_core
from app_core import ovitrampas_risco as risco
from app_core import permissoes
from app_core import setores


bp = Blueprint("ovitrampas", __name__)
login_required = auth_core.login_required


def _db_path():
    return bh.db_target()


def get_db():
    return ovitrampas_core.db_core.connect(_db_path())


def _q1(sql, params=()):
    conn = get_db()
    try:
        row = conn.execute(sql, params).fetchone()
        return row
    finally:
        conn.close()


def _usuario_atual():
    return auth_core.usuario_atual(_q1)


def nivel_min(nivel):
    return auth_core.nivel_min(nivel, _usuario_atual)


@bp.before_request
@login_required
def restringir_a_gestao():
    """Todas as abas deste módulo são da gestão. Campo e Laboratório têm rotas próprias."""
    if permissoes.gerencia(_usuario_atual()):
        return None
    if request.path.startswith("/api/"):
        return jsonify({"erro": "Somente administradores podem acessar Ovitrampas."}), 403
    return render_template("403.html"), 403


@bp.route("/ovitrampas")
@login_required
def page():
    destino_geo = setores.url_setor(_usuario_atual(), "geo")
    return render_template(
        "ovitrampas.html",
        distritos=ovitrampas_core.distritos(_db_path()),
        agentes=bh.catalogo_agentes(ovitrampas_core.agentes(_db_path())),
        previa_risco_2026=date.today().isoformat() < risco.FIM_PREVIA_2026,
        mapa_prioridades=destino_geo + url_for("geovsatt.mapa_prioridades_ovitrampas") if destino_geo else None,
    )


@bp.get("/api/ovitrampas/risco")
def api_risco():
    filas = risco.listar(_db_path())
    pendentes = sum(bool(fila["acao"] or fila["revisar"]) for fila in filas)
    if request.args.get("contador") == "1":
        return jsonify({"pendentes": pendentes})
    detalhes = []
    for fila in filas:
        dados = {k: v for k, v in fila.items() if k not in {"pendentes", "revisoes", "revisaveis", "posicao"}}
        dados["pode_confirmar_revisao"] = bool(fila["revisaveis"])
        dados["faixa_label"] = risco.FAIXAS[fila["faixa"]]
        dados["ocorrencia_label"] = ovi_lab_core.OCORRENCIAS.get(fila["ocorrencia"])
        acao = dados["acao"]
        dados["reforco"] = None
        if acao and acao["codigo"] != "amarelo":
            reforcos = (item for item in fila["pendentes"] if item["codigo"] == "amarelo")
            dados["reforco"] = max(reforcos, key=lambda item: (item["data"], item["id_item"]), default=None)
        for ativa in (acao, dados["reforco"]):
            if not ativa or ativa["raio"] is None:
                continue
            ativa["mapa"] = url_for("ovitrampas.page_risco_mapa", id_item=ativa["id_item"],
                                   armadilha=fila["ovitrampa_id"])
            if ativa["raio"] == 0 and not (ativa["quarteirao"] and ativa["localidade"]):
                ativa["pendencia_mapa"] = "Confira a localidade e o quarteirão da armadilha."
            elif ativa["raio"] and not esporotricose_bloqueio.coordenadas(ativa):
                ativa["pendencia_mapa"] = "Confira as coordenadas da armadilha."
        for anterior in dados["historico"]:
            if anterior["raio"] is not None:
                anterior["mapa"] = url_for("ovitrampas.page_risco_mapa", id_item=anterior["id_item"],
                                          armadilha=fila["ovitrampa_id"],
                                          historico="arquivada" if anterior["situacao"] == "arquivada" else "1")
        detalhes.append(dados)
    return jsonify({"armadilhas": detalhes, "pendentes": pendentes})


@bp.put("/api/ovitrampas/risco/<path:ovitrampa_id>")
def api_risco_atualizar(ovitrampa_id):
    dados = request.get_json(silent=True)
    if not isinstance(dados, dict):
        return jsonify({"erro": "Informe a situação da ação."}), 400
    try:
        risco.atualizar(_db_path(), ovitrampa_id, dados.get("situacao"), dados.get("versao"),
                       _usuario_atual())
    except ValueError as exc:
        return jsonify({"erro": str(exc)}), 409
    audit.registrar_evento(get_db, "ovitrampa_risco_situacao", "ovitrampas", ovitrampa_id,
                          detalhes={"situacao": dados["situacao"]})
    return jsonify({"ok": True})


def _suspeitas_no_bloqueio(target, base, usuario, mapa, malha):
    if not current_app.config.get("SETORES_ENABLED"):
        return None
    camada = geovsatt_catalogo.obter(target, "dengue", geo.BASES)
    if not camada["disponivel"] or not geo.pode_ver_camada(target, camada, usuario):
        return None
    hoje = date.today()
    try:
        inicio = date.fromisoformat(request.args.get("inicio") or (hoje - timedelta(days=29)).isoformat())
        fim = date.fromisoformat(request.args.get("fim") or hoje.isoformat())
    except ValueError:
        abort(400, "Informe datas válidas para o cruzamento.")
    if inicio > fim:
        abort(400, "A data inicial deve ser anterior ou igual à data final.")
    localizador = geovsatt_enderecos.Localizador(
        target, geo.BASES, malha, current_app.config["GEOVSATT_CNEFE_CSV"],
        bases_cartograficas_db=geo.bases_cartograficas.arquivo(base),
    )
    area = shape(mapa["circulo"])
    pontos = []
    for caso in geovsatt_vigilancia.preparar_dengue(target, localizador):
        data_caso = str(caso["data_notificacao"] or "")[:10]
        if (caso["situacao"] == "Suspeito ou em investigação" and caso["centro"]
                and inicio.isoformat() <= data_caso <= fim.isoformat()
                and area.covers(Point(caso["centro"][::-1]))):
            pontos.append(caso["centro"])
    mapa["suspeitos"] = pontos
    return {"inicio": inicio.isoformat(), "fim": fim.isoformat(), "total": len(pontos)}


@bp.get("/ovitrampas/risco/mapa/<int:id_item>")
def page_risco_mapa(id_item):
    target, usuario = _db_path(), _usuario_atual()
    historico = request.args.get("historico")
    acao = risco.consultar_acao(target, request.args.get("armadilha", ""), id_item,
                               historico=historico if historico in {"1", "arquivada"} else None)
    if acao is None:
        abort(404)
    base = current_app.config["BASE_DIR"]
    malha = geo.malha_bloqueios(target, base, usuario)
    mapa = bloqueios.folha_risco_ovitrampa(target, base, acao, malha)
    if mapa:
        mapa["priorizar_quarteiroes"] = True
    cruzamento = _suspeitas_no_bloqueio(target, base, usuario, mapa, malha) if mapa and acao["raio"] == 300 else None
    titulo = ("Prévia de bloqueio de ovitrampa" if acao["data"] < risco.FIM_PREVIA_2026
              else "Mapa de bloqueio de ovitrampa")
    return render_template(
        "esporotricose_mapa_bloqueio.html", mapa=mapa, animal=None, raio_fixo=True, cruzamento=cruzamento,
        layout_risco=True,
        armadilha=acao["ovitrampa_id"], voltar=url_for("ovitrampas.page", aba="risco"),
        titulo=titulo, setor_titulo="Vigilância de Endemias",
        mensagem_sem_mapa="Confira o quarteirão e as coordenadas no cadastro da armadilha.",
        referencia=[("Armadilha", acao["ovitrampa_id"]), ("Localidade", acao["localidade"]),
                    ("Quarteirão", acao["quarteirao"]), ("Coleta", acao["data"]), ("Ovos", acao["ovos"]),
                    ("Ação", acao["descricao"])],
    ), 200, {"Cache-Control": "private, no-store"}


@bp.get("/api/ovitrampas/tbo/grupos")
@login_required
@nivel_min("operador")
def api_tbo_grupos():
    return jsonify({"grupos": contaovos_tbo.grupos(_db_path())})


@bp.get("/api/ovitrampas/tbo/previa")
@login_required
@nivel_min("operador")
def api_tbo_previa():
    try:
        return jsonify(contaovos_tbo.previa(
            _db_path(), request.args.get("data"), request.args.get("localidade"),
            request.args.get("quarteirao"),
        ))
    except ValueError as exc:
        return jsonify({"erro": str(exc)}), 400


@bp.post("/api/ovitrampas/tbo/<acao>")
@login_required
@nivel_min("admin")
def api_tbo_operar(acao):
    if acao not in {"iniciar", "bloco", "territorio", "enviar", "conciliar"}:
        abort(404)
    dados = request.get_json(silent=True)
    if not isinstance(dados, dict):
        return jsonify({"erro": "Dados inválidos."}), 400
    usuario = str(_usuario_atual()["id_usuario"])
    territorio = (dados.get("localidade"), dados.get("quarteirao"))
    grupo = (dados.get("data"), *territorio)
    try:
        if acao == "iniciar" and dados.get("confirmado") is True:
            if grupo[0] != contaovos_tbo.DATA_INICIAL:
                raise ValueError("Selecione um grupo de 01/12/2026.")
            contaovos_tbo.iniciar(_db_path(), *territorio, usuario)
        elif acao == "bloco":
            return jsonify(contaovos_tbo.consultar_bloco(
                contaovos_credencial.read_key(), dados.get("bloco"),
            ))
        elif acao == "territorio":
            _, localidade, quarteirao = contaovos_tbo._chave(*grupo)
            return jsonify(contaovos_tbo_territorio.preparar(
                _db_path(), current_app.config["BASE_DIR"], _usuario_atual(), localidade, quarteirao,
            ))
        elif acao == "enviar" and dados.get("confirmado") is True:
            cadastro = None
            if dados.get("modo") == "codigo":
                _, localidade, quarteirao = contaovos_tbo._chave(*grupo)
                territorio = contaovos_tbo_territorio.preparar(
                    _db_path(), current_app.config["BASE_DIR"], _usuario_atual(), localidade, quarteirao,
                )
                if territorio["hash"] != dados.get("hash_territorio"):
                    raise ValueError("O cadastro territorial mudou. Confira o quarteirão novamente.")
                cadastro = territorio["dados"]
            return jsonify(contaovos_tbo.enviar(
                _db_path(), *grupo, dados.get("bloco"), dados.get("hash"),
                usuario, contaovos_credencial.read_key(), cadastro=cadastro,
            ))
        elif acao == "conciliar" and dados.get("confirmado") is True:
            contaovos_tbo.conciliar(_db_path(), *grupo, dados.get("referencia"), usuario)
        else:
            raise ValueError("Confirme a operação.")
    except (ValueError, contaovos_client.ContaOvosError,
            contaovos_credencial.ContaOvosCredentialError) as exc:
        return jsonify({"erro": str(exc)}), 400
    return jsonify({"ok": True})


@bp.get("/ovitrampas/mapa-bloqueio/<leitura>")
@login_required
def page_mapa_bloqueio(leitura):
    registros = ovitrampas_core.leituras_para_bloqueio(_db_path(), leitura=leitura)
    if not registros or (registros[0]["ovos"] or 0) <= 0:
        abort(404)
    row = registros[0]
    base = current_app.config["BASE_DIR"]
    malha = geo.malha_bloqueios(_db_path(), base, _usuario_atual())
    evento = bloqueios.evento_ovitrampa(row)
    try:
        mapa = bloqueios.folha(_db_path(), base, "ovitrampas", evento, request.args, malha)
    except ValueError as exc:
        abort(400, str(exc))
    return render_template("esporotricose_mapa_bloqueio.html", mapa=mapa, animal=None,
        voltar=url_for("ovitrampas.page"), titulo="Mapa de bloqueio de ovitrampa positiva",
        setor_titulo="Vigilância de Endemias", mensagem_sem_mapa="Cadastre as coordenadas da armadilha.",
        referencia=[("Armadilha", row["ovitrampa_id"]), ("Localidade", row["localidade"]),
                    ("Data da coleta", row["data_coleta"]), ("Ovos", row["ovos"])])


@bp.route("/api/ovitrampas/sincronizar-conta-ovos", methods=["POST"])
@login_required
@nivel_min("admin")
def api_sincronizar_conta_ovos():
    """Atualiza os espelhos GET do Conta Ovos sob demanda do administrador.

    A rota nunca chama endpoints de escrita remota. As contagens usam a janela
    operacional de 45 dias, enquanto o cadastro publico e sincronizado por
    completo. Cada fluxo e independente para que uma falha de credencial ou
    rede nao esconda o resultado do outro.
    """
    hoje = date.today()
    data_inicial = hoje - timedelta(days=45)
    resultado = {
        "ok": True,
        "janela_contagens": {
            "data_inicial": data_inicial.isoformat(),
            "data_final": hoje.isoformat(),
        },
        "contagens": None,
        "cadastro": None,
        "avisos": [],
    }
    key = None

    try:
        resultado["cadastro"] = contaovos_registro.synchronize(
            _db_path(), max_pages=100, atualizar_coordenadas=True,
            usuario=str(_usuario_atual()["id_usuario"]),
        )
    except Exception as exc:
        resultado["ok"] = False
        resultado["avisos"].append(
            "Cadastro remoto: "
            + contaovos_client.sanitize_message(exc, key)
        )

    if not contaovos_credencial.configured():
        resultado["ok"] = False
        resultado["avisos"].append(
            "Contagens: credencial privada do Conta Ovos nao configurada."
        )
    else:
        try:
            key = contaovos_credencial.read_key()
            resultado["contagens"] = contaovos_sync.synchronize_countings(
                _db_path(),
                key=key,
                date_start=data_inicial.isoformat(),
                date_end=hoje.isoformat(),
                max_pages=100,
            )
            ignorados = resultado["contagens"].get("registros_ignorados", 0)
            if ignorados:
                resultado["avisos"].append(
                    f"Contagens: {ignorados} registro(s) remoto(s) sem vinculo seguro com uma ovitrampa foram ignorado(s)."
                )
                resultado["ok"] = False
        except Exception as exc:
            resultado["ok"] = False
            resultado["avisos"].append(
                "Contagens: "
                + contaovos_client.sanitize_message(exc, key)
            )

    audit.registrar_evento(
        get_db,
        "ovitrampas_espelhos_conta_ovos_sincronizados",
        entidade="conta_ovos",
        detalhes={
            "ok": resultado["ok"],
            "janela_contagens": resultado["janela_contagens"],
            "contagens": resultado["contagens"],
            "cadastro": resultado["cadastro"],
            "avisos": resultado["avisos"],
        },
    )
    return jsonify(resultado)


@bp.route("/ovitrampas/calendario/imprimir")
@login_required
def imprimir_calendario():
    dados = ovitrampas_core.calendario_impressao(_db_path(), request.args.get("ano"))
    return render_template("ovitrampas_calendario_impressao.html", **dados)


@bp.route("/ovitrampas/diarios/imprimir")
@login_required
def imprimir_diario():
    dados = ovitrampas_core.diario_impressao(
        _db_path(),
        request.args.get("id_diario"),
        {
            "ano": request.args.get("ano"),
            "semana": request.args.get("semana"),
        },
    )
    return render_template("ovitrampas_diario_impressao.html", **dados)


@bp.route("/api/ovitrampas")
@login_required
def api_resumo():
    return jsonify(ovitrampas_core.resumo_contagens_api_para_aba(_db_path(), _filtros()))


@bp.route("/api/ovitrampas/listar")
@login_required
def api_listar():
    filtros = _filtros()
    filtros["busca"] = request.args.get("busca", "")
    return jsonify(ovitrampas_core.listar_contagens_api_para_aba(
        _db_path(), filtros, limite=request.args.get("limite") or 500
    ))


@bp.route("/api/ovitrampas/leituras/exportar.csv")
@login_required
def api_exportar_leituras_csv():
    filtros = _filtros()
    filtros["busca"] = request.args.get("busca", "")
    conteudo, _total = ovitrampas_export.gerar_leituras_positivas_csv(
        _db_path(), filtros
    )
    return send_file(
        io.BytesIO(conteudo),
        as_attachment=True,
        download_name="ovitrampas_positivas.csv",
        mimetype="text/csv; charset=utf-8",
    )


@bp.route("/api/ovitrampas/armadilhas")
@login_required
def api_armadilhas():
    filtros = {"distrito": request.args.get("distrito", ""), "busca": request.args.get("busca", "")}
    return jsonify(ovitrampas_core.listar_armadilhas(_db_path(), filtros, limite=request.args.get("limite") or 500))


@bp.route("/api/ovitrampas/armadilhas/exportar.kml", methods=["POST"])
@login_required
def api_exportar_armadilhas_kml():
    filtros = {"distrito": request.args.get("distrito", ""), "busca": request.args.get("busca", "")}
    try:
        conteudo, resumo = ovitrampas_kml.gerar_kml(_db_path(), filtros)
    except (contaovos_client.ContaOvosError, contaovos_registro.ContaOvosRegistroError):
        return jsonify(erro="Não foi possível consultar o cadastro atual do Conta Ovos. Tente novamente."), 502
    except ValueError as exc:
        return jsonify(erro=str(exc)), 422
    audit.registrar_evento(
        get_db, "ovitrampas_kml_exportado", entidade="ovitrampas",
        detalhes={**resumo, "filtro_localidade": filtros["distrito"], "com_pesquisa": bool(filtros["busca"])},
    )
    resposta = send_file(
        io.BytesIO(conteudo), as_attachment=True,
        download_name=f"ovitrampas_campo_{date.today():%Y%m%d}.kml",
        mimetype="application/vnd.google-earth.kml+xml",
    )
    resposta.headers["X-Ovitrampas-Pontos"] = str(resumo["pontos"])
    resposta.headers["X-Ovitrampas-Ignoradas"] = str(resumo["ignoradas"])
    resposta.headers["X-Ovitrampas-Apenas-Locais"] = str(resumo["apenas_locais"])
    resposta.headers["Cache-Control"] = "private, no-store"
    return resposta


@bp.route("/api/ovitrampas/monitoramento")
@login_required
def api_monitoramento():
    dados = ovitrampas_core.monitoramento_contagens(
        _db_path(), _monitoramento_filtros()
    )
    return jsonify(dados)


@bp.route("/api/ovitrampas/monitoramento/opcoes-armadilhas")
@login_required
def api_monitoramento_opcoes_armadilhas():
    localidades = request.args.getlist("localidade") or request.args.getlist("distrito")
    return jsonify(
        ovitrampas_core.opcoes_armadilhas_monitoramento(_db_path(), localidades)
    )


def _monitoramento_filtros():
    localidades = request.args.getlist("localidade") or request.args.getlist("distrito")
    return {
        "ano": request.args.get("ano", ""),
        "semana_ini": request.args.get("semana_ini", ""),
        "semana_fim": request.args.get("semana_fim", ""),
        "data_ini": request.args.get("data_ini", ""),
        "data_fim": request.args.get("data_fim", ""),
        "ultimas": request.args.get("ultimas", ""),
        "localidades": localidades,
        "ovitrampas": request.args.getlist("ovitrampa_id"),
        "ovitrampa": request.args.get("ovitrampa", ""),
        "min_leituras": request.args.get("min_leituras", ""),
        "min_ipo": request.args.get("min_ipo", ""),
        "min_ido": request.args.get("min_ido", ""),
        "min_imo": request.args.get("min_imo", ""),
        "ordenar": request.args.get("ordenar", ""),
    }


@bp.route("/api/ovitrampas/monitoramento/exportar")
@login_required
def api_monitoramento_exportar():
    try:
        arquivo, nome = ovitrampas_export.gerar_monitoramento_xlsx(
            _db_path(), _monitoramento_filtros()
        )
        return send_file(
            arquivo,
            as_attachment=True,
            download_name=nome,
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    except Exception:
        logging.exception("Erro ao exportar o monitoramento de ovitrampas")
        return jsonify({"erro": "Não foi possível gerar a planilha de ovitrampas."}), 500


@bp.route("/api/ovitrampas/armadilhas/<path:ovitrampa_id>")
@login_required
def api_historico_armadilha(ovitrampa_id):
    data = ovitrampas_core.historico_armadilha(_db_path(), ovitrampa_id)
    if not data["armadilha"] and not data["leituras"]:
        return jsonify({"erro": "Ovitrampa nao encontrada."}), 404
    return jsonify(data)


@bp.route("/api/ovitrampas/ocorrencias-api")
@login_required
def api_ocorrencias_api():
    filtros = {
        "ano": request.args.get("ano", ""),
        "ovitrampa_id": request.args.get("ovitrampa_id", ""),
    }
    return jsonify(ovitrampas_core.contagens_api_para_aba(
        _db_path(), filtros, limite=request.args.get("limite") or 200
    ))


@bp.route("/api/ovitrampas/diarios")
@login_required
def api_diarios():
    return jsonify(ovitrampas_core.diarios_dados(_db_path()))


@bp.route("/api/ovitrampas/diarios/<int:id_diario>")
@login_required
def api_diario_detalhe(id_diario):
    try:
        return jsonify(ovitrampas_core.diario_detalhe(_db_path(), id_diario))
    except ValueError as exc:
        return jsonify({"erro": str(exc)}), 404


@bp.route("/api/ovitrampas/diarios", methods=["POST"])
@login_required
@nivel_min("operador")
def api_diario_criar():
    try:
        diario = ovitrampas_core.salvar_diario(_db_path(), request.get_json(silent=True) or {})
    except ValueError as exc:
        return jsonify({"erro": str(exc)}), 400
    audit.registrar_evento(get_db, "ovitrampas_diario_criou", entidade="ovitrampas", entidade_id=diario["id_diario"], detalhes=diario)
    return jsonify({"ok": True, "diario": diario}), 201


@bp.route("/api/ovitrampas/diarios/<int:id_diario>", methods=["PUT"])
@login_required
@nivel_min("operador")
def api_diario_atualizar(id_diario):
    try:
        diario = ovitrampas_core.salvar_diario(_db_path(), request.get_json(silent=True) or {}, id_diario=id_diario)
    except ValueError as exc:
        return jsonify({"erro": str(exc)}), 400
    audit.registrar_evento(get_db, "ovitrampas_diario_atualizou", entidade="ovitrampas", entidade_id=id_diario, detalhes=diario)
    return jsonify({"ok": True, "diario": diario})


@bp.route("/api/ovitrampas/diarios/vincular", methods=["POST"])
@login_required
@nivel_min("operador")
def api_diario_vincular():
    try:
        data = ovitrampas_core.vincular_armadilha_diario(_db_path(), request.get_json(silent=True) or {})
    except ValueError as exc:
        return jsonify({"erro": str(exc)}), 400
    audit.registrar_evento(get_db, "ovitrampas_diario_vinculou", entidade="ovitrampas", detalhes=request.get_json(silent=True) or {})
    return jsonify({"ok": True, **data})


@bp.route("/api/ovitrampas/diarios/<int:id_diario>/armadilhas/<path:ovitrampa_id>", methods=["DELETE"])
@login_required
@nivel_min("operador")
def api_diario_remover_armadilha(id_diario, ovitrampa_id):
    try:
        data = ovitrampas_core.remover_armadilha_diario(_db_path(), id_diario, ovitrampa_id)
    except ValueError as exc:
        return jsonify({"erro": str(exc)}), 400
    audit.registrar_evento(get_db, "ovitrampas_diario_removeu", entidade="ovitrampas", entidade_id=id_diario, detalhes={"ovitrampa_id": ovitrampa_id})
    return jsonify({"ok": True, **data})


@bp.route("/api/ovitrampas/diarios/<int:id_diario>/armadilhas/<path:ovitrampa_id>/mover", methods=["POST"])
@login_required
@nivel_min("operador")
def api_diario_mover_armadilha(id_diario, ovitrampa_id):
    direcao = (request.get_json(silent=True) or {}).get("direcao")
    try:
        data = ovitrampas_core.mover_armadilha_diario(_db_path(), id_diario, ovitrampa_id, direcao)
    except ValueError as exc:
        return jsonify({"erro": str(exc)}), 400
    return jsonify({"ok": True, **data})


@bp.route("/api/ovitrampas/diarios/<int:id_diario>/reordenar", methods=["POST"])
@login_required
@nivel_min("operador")
def api_diario_reordenar_armadilhas(id_diario):
    payload = request.get_json(silent=True) or {}
    try:
        data = ovitrampas_core.reordenar_armadilhas_diario(_db_path(), id_diario, payload.get("ordem") or [])
    except ValueError as exc:
        return jsonify({"erro": str(exc)}), 400
    audit.registrar_evento(
        get_db,
        "ovitrampas_diario_reordenou",
        entidade="ovitrampas",
        entidade_id=id_diario,
        detalhes={"ordem": payload.get("ordem") or []},
    )
    return jsonify({"ok": True, **data})


@bp.route("/api/ovitrampas/armadilhas/<path:ovitrampa_id>", methods=["PUT"])
@login_required
@nivel_min("operador")
def api_armadilha_atualizar(ovitrampa_id):
    usuario = _usuario_atual() or {}
    usuario_nome = usuario["nome"] if usuario and "nome" in usuario.keys() else "sistema"
    try:
        armadilha = ovitrampas_core.atualizar_armadilha_local(
            _db_path(),
            ovitrampa_id,
            request.get_json(silent=True) or {},
            usuario=usuario_nome,
        )
    except ValueError as exc:
        return jsonify({"erro": str(exc)}), 400
    audit.registrar_evento(get_db, "ovitrampas_armadilha_atualizou", entidade="ovitrampas", entidade_id=ovitrampa_id, detalhes=armadilha)
    return jsonify({"ok": True, "armadilha": armadilha})


@bp.route("/api/ovitrampas/calendario")
@login_required
def api_calendario():
    return jsonify(ovitrampas_core.calendario_dados(_db_path(), request.args.get("ano")))


@bp.route("/api/ovitrampas/laboratorio")
@login_required
@nivel_min("operador")
def api_laboratorio_lotes():
    result = ovi_lab_core.listar_para_administracao(
        _db_path(), status=request.args.get("status", "pendente"),
    )
    conn = get_db()
    try:
        for lote in result["registros"]:
            lote["fila_conta_ovos"] = contaovos_fila.lot_queue_status(
                conn, lote["id_lote"]
            )
            lote["fila_cadastro_conta_ovos"] = contaovos_cadastro.lot_queue_status(
                conn, lote["id_lote"]
            )
    finally:
        conn.close()
    return jsonify(result)


@bp.route("/api/ovitrampas/laboratorio/<int:id_lote>")
@login_required
@nivel_min("operador")
def api_laboratorio_lote(id_lote):
    try:
        lote = ovi_lab_core.obter_lote(_db_path(), id_lote)
    except ValueError as exc:
        return jsonify({"erro": str(exc)}), 404
    conn = get_db()
    try:
        lote["fila_conta_ovos"] = contaovos_fila.lot_queue_status(conn, id_lote)
        lote["fila_cadastro_conta_ovos"] = contaovos_cadastro.lot_queue_status(conn, id_lote)
    finally:
        conn.close()
    return jsonify(lote)


@bp.route(
    "/api/ovitrampas/laboratorio/<int:id_lote>/cadastro-conta-ovos",
    methods=["POST"],
)
@login_required
@nivel_min("admin")
def api_laboratorio_preparar_cadastro_conta_ovos(id_lote):
    """Guarda alteracoes locais e cria a fila de edicao remota por ovitrampa."""
    payload = request.get_json(silent=True) or {}
    usuario = dict(_usuario_atual() or {})
    conn = get_db()
    try:
        result = contaovos_cadastro.prepare_lot_updates(
            conn, id_lote, payload.get("alteracoes") or [],
            user_name=usuario.get("nome") or "sistema",
        )
        audit.registrar_evento(
            get_db, "conta_ovos_cadastro_lote_preparado",
            entidade="ovitrampas_laboratorio_lotes", entidade_id=id_lote,
            detalhes=result, conn=conn,
        )
        conn.commit()
    except contaovos_cadastro.ContaOvosCadastroError as exc:
        conn.rollback()
        return jsonify({"erro": str(exc), "tipo": "cadastro_invalido"}), 400
    except Exception as exc:
        conn.rollback()
        if ovitrampas_core.db_core.is_concurrency_error(exc):
            return jsonify({"erro": "O banco esta ocupado. Tente novamente em instantes."}), 503
        raise
    finally:
        conn.close()
    return jsonify({"ok": True, "resultado": result})


@bp.route(
    "/api/ovitrampas/laboratorio/<int:id_lote>/preparar-conta-ovos",
    methods=["POST"],
)
@login_required
@nivel_min("operador")
def api_laboratorio_preparar_conta_ovos(id_lote):
    conn = get_db()
    try:
        result = contaovos_fila.prepare_and_reconcile(conn, id_lote)
        audit.registrar_evento(
            get_db,
            "conta_ovos_fila_contagens_preparada",
            entidade="ovitrampas_laboratorio_lotes",
            entidade_id=id_lote,
            detalhes=result,
            conn=conn,
        )
        conn.commit()
    except contaovos_fila.ContaOvosQueueError as exc:
        conn.rollback()
        return jsonify(
            {"erro": str(exc), "tipo": exc.kind, "pendencias": exc.issues}
        ), 400
    except Exception as exc:
        conn.rollback()
        if ovitrampas_core.db_core.is_concurrency_error(exc):
            return jsonify(
                {"erro": "O banco esta ocupado. Tente novamente em instantes."}
            ), 503
        raise
    finally:
        conn.close()
    return jsonify({"ok": True, "fila": result})


@bp.route("/api/ovitrampas/laboratorio/<int:id_lote>/enviado", methods=["POST"])
@login_required
@nivel_min("operador")
def api_laboratorio_marcar_enviado(id_lote):
    usuario = dict(_usuario_atual() or {})
    try:
        lote = ovi_lab_core.marcar_enviado_conta_ovos(_db_path(), id_lote, usuario)
    except ValueError as exc:
        return jsonify({"erro": str(exc)}), 400
    audit.registrar_evento(
        get_db,
        "ovitrampas_leitura_lote_enviado_conta_ovos",
        entidade="ovitrampas_laboratorio_lotes",
        entidade_id=id_lote,
        detalhes={
            "diario": lote["diario_nome"],
            "data_movimento": lote["data_movimento"],
            "armadilhas": lote["armadilhas"],
            "ovos": lote["ovos"],
            "enviado_por": lote["enviado_por_nome"],
        },
    )
    return jsonify({"ok": True, "lote": lote})


@bp.route(
    "/api/ovitrampas/laboratorio/<int:id_lote>/enviar-conta-ovos",
    methods=["POST"],
)
@login_required
@nivel_min("operador")
def api_laboratorio_enviar_conta_ovos(id_lote):
    """Envia um lote concluido ao Conta Ovos via POST /postcounting."""
    if not contaovos_credencial.configured():
        return jsonify({"erro": "Credencial do Conta Ovos nao configurada."}), 400
    try:
        key = contaovos_credencial.read_key()
    except contaovos_credencial.ContaOvosCredentialError as exc:
        return jsonify({"erro": str(exc)}), 400

    usuario = dict(_usuario_atual() or {})
    conn = get_db()
    try:
        if usuario.get("nivel") not in {"admin", "superadmin"} and contaovos_cadastro.lot_has_unconfirmed(conn, id_lote):
            return jsonify({"erro": "Este lote possui atualizacoes cadastrais pendentes do Conta Ovos. Um administrador deve confirmar o envio."}), 403
        result = contaovos_fila.send_lot(
            conn, id_lote, key, user_name=usuario.get("nome") or "sistema"
        )
        audit.registrar_evento(
            get_db,
            "conta_ovos_lote_enviado",
            entidade="ovitrampas_laboratorio_lotes",
            entidade_id=id_lote,
            detalhes={
                "total": result["total"],
                "enviados": result["enviados"],
                "ja_enviados": result["ja_enviados"],
                "falhas": result["falhas"],
                "cadastros_confirmados": result.get("cadastros_confirmados", 0),
                "cadastros_falhas": result.get("cadastros_falhas", 0),
            },
            conn=conn,
        )
        conn.commit()
    except contaovos_fila.ContaOvosQueueError as exc:
        conn.rollback()
        return jsonify({"erro": str(exc), "tipo": exc.kind}), 400
    except contaovos_client.ContaOvosError as exc:
        conn.rollback()
        return jsonify(
            {"erro": str(exc), "tipo": getattr(exc, "kind", "error")}
        ), 502
    except Exception as exc:
        conn.rollback()
        if ovitrampas_core.db_core.is_concurrency_error(exc):
            return jsonify(
                {"erro": "O banco esta ocupado. Tente novamente em instantes."}
            ), 503
        raise
    finally:
        conn.close()
    return jsonify({"ok": True, "resultado": result})


@bp.route("/api/ovitrampas/calendario/grupos", methods=["POST"])
@login_required
@nivel_min("operador")
def api_calendario_grupo_criar():
    try:
        grupo = ovitrampas_core.salvar_grupo(_db_path(), request.get_json(silent=True) or {})
    except ValueError as exc:
        return jsonify({"erro": str(exc)}), 400
    return jsonify({"ok": True, "grupo": grupo}), 201


@bp.route("/api/ovitrampas/calendario/grupos/<int:id_grupo>", methods=["PUT", "DELETE"])
@login_required
@nivel_min("operador")
def api_calendario_grupo(id_grupo):
    try:
        if request.method == "DELETE":
            ovitrampas_core.excluir_grupo(_db_path(), id_grupo)
            return jsonify({"ok": True})
        grupo = ovitrampas_core.salvar_grupo(_db_path(), request.get_json(silent=True) or {}, id_grupo=id_grupo)
    except ValueError as exc:
        return jsonify({"erro": str(exc)}), 400
    return jsonify({"ok": True, "grupo": grupo})


@bp.route("/api/ovitrampas/calendario/eventos", methods=["POST"])
@login_required
@nivel_min("operador")
def api_calendario_evento_criar():
    usuario = _usuario_atual() or {}
    usuario_nome = usuario["nome"] if usuario and "nome" in usuario.keys() else "sistema"
    try:
        evento = ovitrampas_core.salvar_evento_calendario(
            _db_path(),
            request.get_json(silent=True) or {},
            usuario_nome=usuario_nome,
        )
    except ValueError as exc:
        return jsonify({"erro": str(exc)}), 400
    audit.registrar_evento(get_db, "ovitrampas_calendario_criou", entidade="ovitrampas", entidade_id=evento["id_evento"], detalhes=evento)
    return jsonify({"ok": True, "evento": evento}), 201


@bp.route("/api/ovitrampas/calendario/eventos/<int:id_evento>", methods=["PUT", "DELETE"])
@login_required
@nivel_min("operador")
def api_calendario_evento(id_evento):
    try:
        if request.method == "DELETE":
            ovitrampas_core.excluir_evento_calendario(_db_path(), id_evento)
            audit.registrar_evento(get_db, "ovitrampas_calendario_excluiu", entidade="ovitrampas", entidade_id=id_evento)
            return jsonify({"ok": True})
        usuario = _usuario_atual() or {}
        usuario_nome = usuario["nome"] if usuario and "nome" in usuario.keys() else "sistema"
        evento = ovitrampas_core.salvar_evento_calendario(
            _db_path(),
            request.get_json(silent=True) or {},
            usuario_nome=usuario_nome,
            id_evento=id_evento,
        )
    except ValueError as exc:
        return jsonify({"erro": str(exc)}), 400
    audit.registrar_evento(get_db, "ovitrampas_calendario_atualizou", entidade="ovitrampas", entidade_id=id_evento, detalhes=evento)
    return jsonify({"ok": True, "evento": evento})


@bp.route("/api/ovitrampas/leituras/lote", methods=["PUT"])
@login_required
@nivel_min("operador")
def api_atualizar_leituras_lote():
    filtros = _filtros()
    filtros["busca"] = request.args.get("busca", "")
    payload = request.get_json(silent=True) or {}
    usuario = dict(_usuario_atual() or {})
    if "id_laboratorista" in payload and usuario.get("nivel") not in {"admin", "superadmin"}:
        return jsonify({
            "erro": "Somente administradores podem alterar o laboratorista da leitura."
        }), 403
    try:
        resultado = ovitrampas_core.atualizar_leituras_lote(_db_path(), filtros, payload)
    except ValueError as exc:
        return jsonify({"erro": str(exc)}), 400
    audit.registrar_evento(
        get_db,
        "ovitrampas_leituras_lote_atualizadas",
        entidade="ovitrampas",
        detalhes={"filtros": filtros, **payload, **resultado},
    )
    return jsonify({"ok": True, **resultado})


@bp.route("/api/ovitrampas/leituras/<id_leitura>", methods=["PUT"])
@login_required
@nivel_min("operador")
def api_atualizar_leitura(id_leitura):
    payload = request.get_json(silent=True) or {}
    usuario = dict(_usuario_atual() or {})
    if "id_laboratorista" in payload and usuario.get("nivel") not in {"admin", "superadmin"}:
        return jsonify({
            "erro": "Somente administradores podem alterar o laboratorista da leitura."
        }), 403
    try:
        row = ovitrampas_core.atualizar_leitura(_db_path(), id_leitura, payload)
    except ValueError as exc:
        return jsonify({"erro": str(exc)}), 400

    audit.registrar_evento(
        get_db,
        "ovitrampas_leitura_atualizada",
        entidade="ovitrampas",
        entidade_id=id_leitura,
        detalhes={"id_laboratorista": row.get("id_laboratorista"), "data_leitura": row.get("data_leitura")},
    )
    return jsonify({"ok": True, "registro": row})


@bp.route("/api/ovitrampas/importar", methods=["POST"])
@login_required
@nivel_min("admin")
def api_importar():
    arquivos = request.files.getlist("arquivos")
    if not arquivos:
        return jsonify({"erro": "Nenhum arquivo CSV enviado."}), 400

    total = {"arquivos": 0, "linhas": 0, "inseridos": 0, "duplicados": 0, "erros": []}
    with tempfile.TemporaryDirectory() as tmpdir:
        for arquivo in arquivos:
            nome = os.path.basename(arquivo.filename or "")
            if not nome.lower().endswith(".csv"):
                total["erros"].append(f"{nome or 'arquivo'}: formato inválido")
                continue
            destino = Path(tmpdir) / nome
            arquivo.save(destino)
            result = ovitrampas_core.importar_csv(_db_path(), destino)
            total["arquivos"] += 1
            total["linhas"] += result["linhas"]
            total["inseridos"] += result["inseridos"]
            total["duplicados"] += result["duplicados"]
            total["erros"].extend(f"{nome}: {erro}" for erro in result["erros"])

    audit.registrar_evento(
        get_db,
        "ovitrampas_importacao",
        entidade="ovitrampas",
        detalhes=total,
    )
    return jsonify({"ok": not total["erros"], **total})


@bp.route("/api/ovitrampas/armadilhas/importar", methods=["POST"])
@login_required
@nivel_min("admin")
def api_importar_armadilhas():
    arquivo = request.files.get("arquivo")
    if not arquivo:
        return jsonify({"erro": "Nenhum CSV enviado."}), 400
    nome = os.path.basename(arquivo.filename or "")
    if not nome.lower().endswith(".csv"):
        return jsonify({"erro": "Envie um arquivo CSV do cadastro de ovitrampas."}), 400

    with tempfile.TemporaryDirectory() as tmpdir:
        destino = Path(tmpdir) / nome
        arquivo.save(destino)
        usuario = _usuario_atual() or {}
        usuario_nome = usuario["nome"] if usuario and "nome" in usuario.keys() else "sistema"
        result = ovitrampas_core.importar_armadilhas_csv(
            _db_path(),
            destino,
            motivo=request.form.get("motivo"),
            usuario=usuario_nome,
        )

    audit.registrar_evento(
        get_db,
        "ovitrampas_armadilhas_importacao",
        entidade="ovitrampas",
        detalhes=result,
    )
    return jsonify({"ok": not result["erros"], **result})


@bp.route("/api/ovitrampas/diarios/importar", methods=["POST"])
@login_required
@nivel_min("admin")
def api_importar_diarios():
    arquivo = request.files.get("arquivo")
    if not arquivo:
        return jsonify({"erro": "Nenhum XLSX enviado."}), 400
    nome = os.path.basename(arquivo.filename or "")
    if not nome.lower().endswith(".xlsx"):
        return jsonify({"erro": "Envie a planilha XLSX dos diarios de ovitrampas."}), 400

    with tempfile.TemporaryDirectory() as tmpdir:
        destino = Path(tmpdir) / nome
        arquivo.save(destino)
        usuario = _usuario_atual() or {}
        usuario_nome = usuario["nome"] if usuario and "nome" in usuario.keys() else "sistema"
        result = ovitrampas_core.importar_diarios_xlsx(_db_path(), destino, usuario=usuario_nome)

    audit.registrar_evento(
        get_db,
        "ovitrampas_diarios_importacao",
        entidade="ovitrampas",
        detalhes=result,
    )
    return jsonify({"ok": not result["erros"], **result})


@bp.route("/api/ovitrampas/ocorrencias/importar", methods=["POST"])
@login_required
@nivel_min("admin")
def api_importar_ocorrencias():
    arquivos = request.files.getlist("arquivos")
    if not arquivos:
        return jsonify({"erro": "Nenhum CSV enviado."}), 400

    total = {
        "arquivos": 0,
        "linhas": 0,
        "inseridos": 0,
        "atualizados": 0,
        "sem_alteracao": 0,
        "ocorrencias": 0,
        "erros": [],
    }
    with tempfile.TemporaryDirectory() as tmpdir:
        for arquivo in arquivos:
            nome = os.path.basename(arquivo.filename or "")
            if not nome.lower().endswith(".csv"):
                total["erros"].append(f"{nome or 'arquivo'}: formato invalido")
                continue
            destino = Path(tmpdir) / nome
            arquivo.save(destino)
            result = ovitrampas_core.importar_ocorrencias_csv(_db_path(), destino)
            total["arquivos"] += 1
            total["linhas"] += result["linhas"]
            total["inseridos"] += result["inseridos"]
            total["atualizados"] += result["atualizados"]
            total["sem_alteracao"] += result["sem_alteracao"]
            total["ocorrencias"] += result["ocorrencias"]
            total["erros"].extend(f"{nome}: {erro}" for erro in result["erros"])

    audit.registrar_evento(
        get_db,
        "ovitrampas_ocorrencias_importacao",
        entidade="ovitrampas",
        detalhes=total,
    )
    return jsonify({"ok": not total["erros"], **total})


def _filtros():
    return {
        "ano": request.args.get("ano", ""),
        "semana": request.args.get("semana", ""),
        "data_ini": request.args.get("data_ini", ""),
        "data_fim": request.args.get("data_fim", ""),
        "distrito": request.args.get("distrito", ""),
        "positivas": request.args.get("positivas", ""),
    }
