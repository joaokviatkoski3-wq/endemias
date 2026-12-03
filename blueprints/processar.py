import json
import logging
import os
import queue
import shutil
import threading
import time
import uuid

from flask import Blueprint, Response, current_app, jsonify, render_template, request, session, stream_with_context

from app_core import setores
from app_core import audit
from app_core import auth as auth_core
from app_core import backup as backup_core
from app_core import blueprint_helpers as bh
from app_core import db as db_core
from app_core import import_history
from app_core import kobo_api
from app_core import kobo_conciliacao
from app_core import larvas as larvas_core
from app_core import visitas as visitas_core
from app_core import uploads
import etl


bp = Blueprint("processar", __name__)
login_required = auth_core.login_required

KOBO_DUPLICATE_TABLES = {
    "LIRAA": "liraa_visitas",
    "PE": "visitas",
    "TB": "visitas",
    "TBO": "visitas",
    "PVE": "visitas",
    "LARVAS": "resultados_laboratorio",
    "ESPOROTRICOSE": "esporotricose_visitas",
    "BRI": "bri_registros",
    "AMOSTRA_ANIMAIS": "amostras_animais",
    "RECOLHIMENTO": "recolhimentos",
}


def _db_path():
    return bh.db_target()


def _config_path():
    return current_app.config["CONFIG_PATH"]


def _kobo_config_path():
    if setores.atual()=='ambiental':
        from pathlib import Path
        return str(Path(current_app.config['KOBO_CONFIG_PATH']).with_name('kobo_ambiental.json'))
    return current_app.config["KOBO_CONFIG_PATH"]


def _atualizar_catalogo_acs_pve(cfg, asset_uid):
    """Atualiza nomes de ACS ao importar PVE, sem interferir na importação."""
    try:
        itens = kobo_api.obter_catalogo_acs_pve(cfg, asset_uid)
        resumo = visitas_core.sincronizar_catalogo_acs(_db_path(), itens)
        audit.registrar_evento(
            get_db,
            "acs_catalogo_atualizado_importacao_pve",
            entidade="acs_catalogo",
            detalhes=resumo,
        )
        return resumo
    except (kobo_api.KoboError, visitas_core.VisitaInvalida):
        logging.warning(
            "Não foi possível atualizar o catálogo de ACS durante a importação PVE.",
            exc_info=True,
        )
        return None


def _atualizar_catalogo_acs_esporotricose(cfg, asset_uid):
    """Atualiza rótulos dos ACS da Esporotricose sem bloquear a importação."""
    try:
        itens = kobo_api.obter_catalogo_acs_formulario(cfg, asset_uid, "Esporotricose")
        resumo = visitas_core.sincronizar_catalogo_acs(_db_path(), itens)
        audit.registrar_evento(
            get_db,
            "acs_catalogo_atualizado_importacao_esporotricose",
            entidade="acs_catalogo",
            detalhes=resumo,
        )
        return resumo
    except (kobo_api.KoboError, visitas_core.VisitaInvalida):
        logging.warning(
            "Não foi possível atualizar o catálogo de ACS durante a importação de Esporotricose.",
            exc_info=True,
        )
        return None


def _upload_temp():
    root=current_app.config['UPLOAD_TEMP']
    return os.path.join(root,setores.atual()) if setores.atual() else root


def limpar_uploads_antigos(max_age_hours=24):
    upload_root = os.path.abspath(_upload_temp())
    os.makedirs(upload_root, exist_ok=True)
    cutoff = time.time() - (max_age_hours * 3600)
    removidos = 0
    for entry in os.scandir(upload_root):
        if not entry.is_dir():
            continue
        try:
            uuid.UUID(entry.name)
        except ValueError:
            continue
        if entry.stat().st_mtime >= cutoff:
            continue
        job_path = os.path.abspath(entry.path)
        if os.path.commonpath([upload_root, job_path]) != upload_root:
            continue
        shutil.rmtree(job_path, ignore_errors=True)
        removidos += 1
    return removidos


def _job_dir(job_id):
    try:
        normalized = str(uuid.UUID(str(job_id)))
    except (ValueError, TypeError, AttributeError):
        return None
    if normalized != str(job_id).lower():
        return None

    upload_root = os.path.abspath(_upload_temp())
    job_path = os.path.abspath(os.path.join(upload_root, normalized))
    if os.path.commonpath([upload_root, job_path]) != upload_root:
        return None
    return job_path


def _cache_invalidator():
    return current_app.extensions.get("invalidar_cache_globals")


def get_db():
    return db_core.connect(_db_path())


def q1(sql, params=()):
    return db_core.query_one(_db_path(), sql, params)


def usuario_atual():
    return auth_core.usuario_atual(q1)


def nivel_min(nivel):
    return auth_core.nivel_min(nivel, usuario_atual)


def registrar_importacao(job_id, arquivos, status="upload", usuario=None):
    usuario = usuario or session.get("nome", "")
    return import_history.registrar_importacao(get_db, job_id, arquivos, status, usuario, setor=setores.atual())


def atualizar_importacao(job_id, status, dry_run_ok=None, commit_ok=None, sumario=None, erro=None):
    return import_history.atualizar_importacao(
        get_db,
        job_id,
        status,
        dry_run_ok=dry_run_ok,
        commit_ok=commit_ok,
        sumario=sumario,
        erro=erro,
    )


def listar_importacoes_recentes(limite=8):
    return import_history.listar_importacoes_recentes(get_db, limite, setor=setores.atual())


def _arquivos_do_job(job_dir):
    arquivos_trabalho = []
    arquivos_larvas = []
    for nome in os.listdir(job_dir):
        caminho = os.path.join(job_dir, nome)
        if nome.upper().startswith("LARVAS"):
            arquivos_larvas.append(caminho)
        else:
            arquivos_trabalho.append(caminho)
    return arquivos_trabalho, arquivos_larvas


def _sse_response(gerar):
    return Response(
        stream_with_context(gerar()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _stream_log(q_log, done, heartbeat_seconds=15):
    # Envia cabecalhos imediatamente e mantem a conexao durante etapas silenciosas.
    yield ": conectado\n\n"
    last_send = time.monotonic()
    while not done.is_set() or not q_log.empty():
        try:
            msg, tag = q_log.get(timeout=0.2)
        except queue.Empty:
            if time.monotonic() - last_send >= heartbeat_seconds:
                yield ": keepalive\n\n"
                last_send = time.monotonic()
            continue
        payload = json.dumps({"msg": msg, "tag": tag}, ensure_ascii=False)
        yield f"data: {payload}\n\n"
        last_send = time.monotonic()


@bp.route("/processar")
@login_required
@nivel_min("admin")
def processar_page():
    try:
        limpar_uploads_antigos()
    except Exception:
        logging.exception("Falha ao limpar uploads temporarios antigos")
    importacoes = listar_importacoes_recentes(10)
    kobo_config = _config_publica_area(kobo_api.public_config(kobo_api.load_config(_kobo_config_path())))
    return render_template("processar.html", importacoes=importacoes, kobo_config=kobo_config)


@bp.route("/api/kobo/conferencia-correcao", methods=["POST"])
@login_required
@nivel_min("admin")
def kobo_conferencia_correcao():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or set(data) != {"tipo", "inicio", "fim"}:
        return jsonify({"erro": "Informe formulário e período para a conferência."}), 400
    tipo = data.get("tipo")
    if not isinstance(tipo, str) or tipo not in kobo_conciliacao.CONTRATOS or tipo not in setores.tipos_kobo():
        return jsonify({"erro": "Formulário indisponível neste setor."}), 403
    try:
        inicio, fim = kobo_conciliacao.validar_periodo(data["inicio"], data["fim"])
        cfg = kobo_api.load_config(_kobo_config_path())
        uid = (cfg.get("assets") or {}).get(tipo)
        if not uid:
            raise kobo_conciliacao.ConferenciaInvalida("Configure esse formulário antes de conferir alterações.")
        records, resposta = kobo_api.fetch_submissions(cfg, uid, limit=5000, start=inicio, end=fim)
        try:
            total = int(resposta.get("count", len(records))) if isinstance(resposta, dict) else len(resposta)
        except (ValueError, TypeError):
            total = -1
        if (total != len(records) or isinstance(resposta, dict) and resposta.get("next")
                or len(records) >= 5000 and (not isinstance(resposta, dict) or "count" not in resposta)):
            raise kobo_conciliacao.ConferenciaInvalida("A consulta não está completa. Reduza o período e gere outra prévia.")
        result = kobo_conciliacao.preparar(
            _db_path(), tipo, records, _config_path(), _upload_temp(), session["uid"],
            setores.atual(), current_app.secret_key,
        )
        return jsonify(result)
    except kobo_conciliacao.ConferenciaInvalida as exc:
        return jsonify({"erro": str(exc)}), exc.status
    except kobo_api.KoboError:
        return jsonify({"erro": "Não foi possível consultar o Kobo. Confira a conexão e tente novamente."}), 400
    except Exception:
        logging.exception("Falha na conferencia manual Kobo")
        return jsonify({"erro": "Não foi possível preparar a conferência. Nenhuma alteração foi aplicada."}), 500


@bp.route("/api/kobo/conferencia-correcao/aplicar", methods=["POST"])
@login_required
@nivel_min("admin")
def kobo_conferencia_correcao_aplicar():
    if setores.atual() == "ambiental":
        return jsonify({"erro": "Operação disponível no setor de Endemias."}), 403
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or set(data) != {"token", "selecoes"}:
        return jsonify({"erro": "Confirme os campos selecionados de uma prévia válida."}), 400

    def registrar(conn, tipo, changes):
        audit.registrar_evento(get_db, "kobo_correcao_campos_aprovados", entidade=tipo,
            detalhes={"registros": changes}, conn=conn)

    try:
        result = kobo_conciliacao.aplicar(
            _db_path(), _upload_temp(), data["token"], data["selecoes"], session["uid"],
            setores.atual(), current_app.secret_key, registrar,
        )
        invalidar = _cache_invalidator()
        if invalidar:
            try:
                invalidar()
            except Exception:
                logging.exception("Falha ao invalidar cache apos conferencia Kobo concluida")
        return jsonify(result)
    except kobo_conciliacao.ConferenciaInvalida as exc:
        return jsonify({"erro": str(exc)}), exc.status
    except Exception:
        logging.exception("Falha na aplicacao da conferencia manual Kobo")
        return jsonify({"erro": "Não foi possível concluir a operação. Gere uma nova prévia antes de tentar novamente."}), 500


@bp.route("/api/kobo/config", methods=["GET", "POST"])
@login_required
@nivel_min("superadmin")
def kobo_config():
    if request.method == "GET":
        return jsonify(_config_publica_area(kobo_api.public_config(kobo_api.load_config(_kobo_config_path()))))
    data = request.json or {}
    if setores.atual() and any(k not in setores.tipos_kobo() for k in (data.get('assets') or {})):
        return jsonify({'erro':'Formulário pertence a outro setor.'}),403
    cfg = _config_publica_area(kobo_api.save_config(_kobo_config_path(), data, keep_token=True))
    audit.registrar_evento(
        get_db,
        "kobo_config_atualizada",
        entidade="kobo",
        detalhes={"server_url": cfg.get("server_url"), "assets": cfg.get("assets")},
    )
    return jsonify({"ok": True, "config": cfg})


@bp.route("/api/kobo/testar", methods=["POST"])
@login_required
@nivel_min("superadmin")
def kobo_testar():
    cfg = kobo_api.load_config(_kobo_config_path())
    try:
        result = kobo_api.test_connection(cfg)
    except kobo_api.KoboError as exc:
        return jsonify({"ok": False, "erro": str(exc)}), 400
    return jsonify(result)


@bp.route("/api/kobo/previa", methods=["POST"])
@login_required
@nivel_min("admin")
def kobo_previa():
    data = request.json or {}
    tipo = (data.get("tipo") or "").strip().upper()
    cfg = kobo_api.load_config(_kobo_config_path())
    assets = cfg.get("assets") or {}
    asset_uid = (data.get("asset_uid") or assets.get(tipo) or "").strip()
    if tipo not in setores.tipos_kobo():
        return jsonify({"erro": "Tipo de formulário inválido."}), 400
    if setores.atual() and data.get('asset_uid') and data['asset_uid'] != assets.get(tipo):
        return jsonify({'erro':'Use o formulário configurado para este setor.'}),403
    try:
        if tipo == "LIRAA":
            from app_core import liraa_integracao
            records,bruto=liraa_integracao.buscar_kobo(cfg,_db_path(),data.get("inicio"),data.get("fim"),
                data.get("limite") or 100,uid=data.get("asset_uid"),incluir_encerrados=False)
        else:
            records, bruto = kobo_api.fetch_submissions(cfg,asset_uid,limit=data.get("limite") or 100,
                start=data.get("inicio") or None,end=data.get("fim") or None)
    except kobo_api.KoboError as exc:
        return jsonify({"erro": str(exc)}), 400

    uuids = [kobo_api.record_uuid(r) for r in records if kobo_api.record_uuid(r)]
    existentes = set()
    larvas_links = {}
    if uuids:
        tabela = KOBO_DUPLICATE_TABLES.get(tipo, "visitas")
        campo = "kobo_uuid"
        placeholders = ",".join("?" for _ in uuids)
        try:
            conn = get_db()
            rows = conn.execute(
                f"SELECT DISTINCT {campo} FROM {tabela} WHERE {campo} IN ({placeholders})",
                uuids,
            ).fetchall()
            existentes = {row[0] for row in rows}
        except Exception:
            existentes = set()
        finally:
            try:
                conn.close()
            except Exception:
                pass

    if tipo == "LARVAS":
        chaves = set()
        for record in records:
            detalhes = kobo_api.record_details(tipo, record)
            tubo = (detalhes.get("tubo") or "").strip()
            data_coleta = (detalhes.get("data_coleta") or "").strip()[:10]
            if tubo and data_coleta:
                chaves.add((tubo, data_coleta))
        larvas_links = _larvas_links_banco(chaves)

    amostra_filtro = "novos" if data.get("apenas_novos") else ""
    resumo = kobo_api.summarize_submissions(
        records,
        existentes,
        tipo=tipo,
        larvas_links=larvas_links,
        amostra_filtro=amostra_filtro,
        edicoes_para_revisao=_kobo_edicoes_para_revisao(tipo, records),
    )
    if tipo == "LIRAA":
        resumo["reenvios_ignorados"] = (bruto or {}).get("reenvios_ignorados", 0)
    audit.registrar_evento(
        get_db,
        "kobo_previa",
        entidade="kobo",
        entidade_id=tipo,
        detalhes={"asset_uid": asset_uid, "total": resumo["total"], "novos": resumo["novos"]},
    )
    return jsonify({
        "ok": True,
        "tipo": tipo,
        "asset_uid": asset_uid,
        "resumo": resumo,
        "next": bruto.get("next") if isinstance(bruto, dict) else None,
    })


@bp.route("/api/kobo/pendentes", methods=["POST"])
@login_required
@nivel_min("admin")
def kobo_pendentes():
    data = request.json or {}
    cfg = kobo_api.load_config(_kobo_config_path())
    assets = cfg.get("assets") or {}
    inicio = data.get("inicio") or None
    fim = data.get("fim") or None
    limite = data.get("limite") or 5000
    itens = []

    for tipo in kobo_api.ALL_TYPES:
        if tipo not in setores.tipos_kobo():continue
        asset_uid = (assets.get(tipo) or "").strip()
        item = {
            "tipo": tipo,
            "label": kobo_api.TYPE_LABELS.get(tipo, tipo),
            "asset_uid": asset_uid,
            "configurado": bool(asset_uid),
            "total": 0,
            "novos": 0,
            "duplicados": 0,
            "pendencias": 0,
            "erro": "",
        }
        if not asset_uid and tipo != "LIRAA":
            item["erro"] = "UID nao configurado"
            itens.append(item)
            continue
        try:
            if tipo == "LIRAA":
                from app_core import liraa_integracao
                records,meta=liraa_integracao.buscar_kobo(cfg,_db_path(),inicio,fim,limite,incluir_encerrados=False)
                item["configurado"]=meta is not None
                item["reenvios_ignorados"] = (meta or {}).get("reenvios_ignorados", 0)
            else:
                records, _ = kobo_api.fetch_submissions(cfg,asset_uid,limit=limite,start=inicio,end=fim)
            larvas_links = None
            if tipo == "LARVAS":
                chaves = set()
                for record in records:
                    detalhes = kobo_api.record_details(tipo, record)
                    tubo = (detalhes.get("tubo") or "").strip()
                    data_coleta = (detalhes.get("data_coleta") or "").strip()[:10]
                    if tubo and data_coleta:
                        chaves.add((tubo, data_coleta))
                larvas_links = _larvas_links_banco(chaves)
            resumo = kobo_api.summarize_submissions(
                records,
                _kobo_existing_uuids(tipo, records),
                tipo=tipo,
                larvas_links=larvas_links,
                sample_size=0,
                edicoes_para_revisao=_kobo_edicoes_para_revisao(tipo, records),
            )
            item.update({
                "total": resumo.get("total", 0),
                "novos": resumo.get("novos", 0),
                "duplicados": resumo.get("duplicados", 0),
                "pendencias": resumo.get("pendencias", 0),
            })
        except kobo_api.KoboError as exc:
            item["erro"] = str(exc)
        itens.append(item)

    audit.registrar_evento(
        get_db,
        "kobo_pendentes",
        entidade="kobo",
        detalhes={
            "inicio": inicio,
            "fim": fim,
            "limite": limite,
            "novos": sum(item["novos"] for item in itens),
        },
    )
    return jsonify({
        "ok": True,
        "periodo": {"inicio": inicio, "fim": fim},
        "limite": limite,
        "itens": itens,
        "total_novos": sum(item["novos"] for item in itens),
        "total_recebidos": sum(item["total"] for item in itens),
    })


def _kobo_edicoes_para_revisao(tipo, records):
    if tipo != "LIRAA" or not records:
        return set()
    from app_core import liraa_kobo
    problemas = kobo_api.liraa_problemas_identidade(records)
    validos = [record for record, problema in zip(records, problemas) if not problema]
    conn = get_db()
    try:
        return liraa_kobo.edicoes_kobo_para_revisao(conn, validos)
    finally:
        conn.close()


def _kobo_existing_uuids(tipo, records):
    uuids = [kobo_api.record_uuid(r) for r in records if kobo_api.record_uuid(r)]
    if not uuids:
        return set()
    tabela = KOBO_DUPLICATE_TABLES.get(tipo, "visitas")
    placeholders = ",".join("?" for _ in uuids)
    try:
        conn = get_db()
        if tipo == "LARVAS":
            from app_core import visitas_integradas
            conn=visitas_integradas.integrar(conn)
        rows = conn.execute(
            f"SELECT DISTINCT kobo_uuid FROM {tabela} WHERE kobo_uuid IN ({placeholders})",
            uuids,
        ).fetchall()
        encontrados = {row[0] for row in rows}
        tabela_excluidas = kobo_api.TABELAS_VISITAS_EXCLUIDAS.get(tipo)
        if tabela_excluidas and db_core.table_exists(conn, tabela_excluidas):
            encontrados.update(r[0] for r in conn.execute(
                f"SELECT kobo_uuid FROM {tabela_excluidas} WHERE kobo_uuid IN ({placeholders})", uuids,
            ))
        return encontrados
    except Exception:
        return set()
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _registros_acs_pve(records):
    return [
        (kobo_api.record_uuid(record), *kobo_api.pve_acs_values(record))
        for record in records
        if kobo_api.record_uuid(record)
    ]


def _larvas_links_banco(chaves):
    if not chaves:
        return {}
    try:
        conn = get_db()
        return {chave: "banco" for chave in larvas_core.resolver_coletas(conn, chaves)}
    except Exception:
        return {}
    finally:
        try:
            conn.close()
        except Exception:
            pass
    return links


def _kobo_fetch_registros_vetores_larvas(data):
    cfg = kobo_api.load_config(_kobo_config_path())
    assets = cfg.get("assets") or {}
    limite = data.get("limite") or 100
    inicio = data.get("inicio") or None
    fim = data.get("fim") or None

    registros_por_tipo = {}
    erros = []
    for tipo in list(kobo_api.VISIT_TYPES) + ["LARVAS"]:
        asset_uid = (assets.get(tipo) or "").strip()
        if tipo == "LIRAA":
            from app_core import liraa_integracao
            try:
                registros_por_tipo[tipo],_=liraa_integracao.buscar_kobo(cfg,_db_path(),inicio,fim,limite,incluir_encerrados=False)
            except kobo_api.KoboError as exc:
                erros.append(f"LIRAa: {exc}")
                registros_por_tipo[tipo]=[]
            continue
        if not asset_uid:
            if tipo == "LIRAA":
                registros_por_tipo[tipo] = []
                continue
            erros.append(f"{tipo}: UID não configurado")
            registros_por_tipo[tipo] = []
            continue
        try:
            registros_por_tipo[tipo], _ = kobo_api.fetch_submissions(
                cfg,
                asset_uid,
                limit=limite,
                start=inicio,
                end=fim,
            )
        except kobo_api.KoboError as exc:
            erros.append(f"{tipo}: {exc}")
            registros_por_tipo[tipo] = []
    return registros_por_tipo, erros


@bp.route("/api/kobo/lote-vetores-larvas", methods=["POST"])
@login_required
@nivel_min("admin")
def kobo_lote_vetores_larvas():
    data = request.json or {}
    inicio = data.get("inicio") or None
    fim = data.get("fim") or None
    limite = data.get("limite") or 100
    registros_por_tipo, erros = _kobo_fetch_registros_vetores_larvas(data)
    registros_liraa = registros_por_tipo.get("LIRAA", [])
    revisoes_liraa = _kobo_edicoes_para_revisao("LIRAA", registros_liraa)
    bloqueios_liraa = revisoes_liraa | {
        kobo_api.record_uuid(record)
        for record, problema in zip(registros_liraa, kobo_api.liraa_problemas_identidade(registros_liraa))
        if problema
    }

    tubos_lote = {}
    for tipo in kobo_api.VISIT_TYPES:
        for record in registros_por_tipo.get(tipo, []):
            if tipo == "LIRAA" and kobo_api.record_uuid(record) in bloqueios_liraa:
                continue
            data_visita = kobo_api.record_date(record)
            for tubo in kobo_api.record_tubes(record, fallback_date=data_visita):
                key = (tubo["tubo"], tubo["data"])
                tubos_lote.setdefault(key, []).append({
                    "tipo": tipo,
                    "data": data_visita or tubo["data"],
                    "uuid": kobo_api.record_uuid(record),
                })

    larvas_chaves = set()
    for record in registros_por_tipo.get("LARVAS", []):
        detalhes = kobo_api.record_details("LARVAS", record)
        tubo = (detalhes.get("tubo") or "").strip()
        data_coleta = (detalhes.get("data_coleta") or "").strip()[:10]
        if tubo and data_coleta:
            larvas_chaves.add((tubo, data_coleta))

    larvas_links = _larvas_links_banco(larvas_chaves)
    vinculadas_lote = 0
    for key in larvas_chaves:
        if key not in larvas_links and len(tubos_lote.get(key,[]))==1:
            larvas_links[key] = "lote"
            vinculadas_lote += 1

    resumos = {}
    for tipo, records in registros_por_tipo.items():
        links = larvas_links if tipo == "LARVAS" else None
        resumos[tipo] = kobo_api.summarize_submissions(
            records,
            _kobo_existing_uuids(tipo, records),
            tipo=tipo,
            larvas_links=links,
            edicoes_para_revisao=revisoes_liraa if tipo == "LIRAA" else None,
        )

    larvas_resumo = resumos.get("LARVAS", {})
    vinculadas_banco = sum(1 for value in larvas_links.values() if value == "banco")
    audit.registrar_evento(
        get_db,
        "kobo_lote_vetores_larvas",
        entidade="kobo",
        detalhes={
            "inicio": inicio,
            "fim": fim,
            "limite": limite,
            "tubos_lote": len(tubos_lote),
            "larvas": larvas_resumo.get("total", 0),
            "pendencias": larvas_resumo.get("pendencias", 0),
        },
    )
    return jsonify({
        "ok": not erros,
        "erros": erros,
        "periodo": {"inicio": inicio, "fim": fim},
        "resumos": resumos,
        "tubos_lote": len(tubos_lote),
        "larvas_vinculadas_banco": vinculadas_banco,
        "larvas_vinculadas_lote": vinculadas_lote,
        "larvas_pendentes": larvas_resumo.get("pendencias", 0),
    })


@bp.route("/api/kobo/importar-vetores-larvas/iniciar", methods=["POST"])
@login_required
@nivel_min("admin")
def kobo_importar_vetores_larvas_iniciar():
    data = request.json or {}
    registros_por_tipo, erros = _kobo_fetch_registros_vetores_larvas(data)
    if erros:
        return jsonify({"erro": "Não foi possível preparar a importação.", "detalhes": erros}), 400

    total = sum(len(registros_por_tipo.get(tipo) or []) for tipo in list(kobo_api.VISIT_TYPES) + ["LARVAS"])
    if total <= 0:
        return jsonify({"erro": "Nenhum registro encontrado no Kobo para preparar a importação."}), 400

    job_id = str(uuid.uuid4())
    job_dir = _job_dir(job_id)
    os.makedirs(job_dir, exist_ok=True)
    try:
        caminhos = kobo_api.write_etl_workbooks(
            registros_por_tipo,
            _config_path(),
            job_dir,
            prefix=job_id[:8],
        )
    except Exception as exc:
        shutil.rmtree(job_dir, ignore_errors=True)
        logging.exception("Falha ao gerar arquivos temporarios da importacao Kobo")
        return jsonify({"erro": f"Falha ao preparar arquivos temporários: {exc}"}), 400

    nomes = [os.path.basename(caminho) for caminho in caminhos]
    if not nomes:
        shutil.rmtree(job_dir, ignore_errors=True)
        return jsonify({"erro": "Nenhum arquivo temporário foi gerado para a importação."}), 400

    try:
        registrar_importacao(job_id, nomes, status="kobo_preparado")
        audit.registrar_evento(
            get_db,
            "kobo_importacao_preparada",
            entidade="importacoes",
            entidade_id=job_id,
            detalhes={
                "arquivos": nomes,
                "total": total,
                "inicio": data.get("inicio") or None,
                "fim": data.get("fim") or None,
            },
        )
    except Exception:
        logging.exception("Falha ao registrar historico da importacao Kobo")

    return jsonify({
        "ok": True,
        "job_id": job_id,
        "arquivos": nomes,
        "total": total,
        "por_tipo": {tipo: len(registros_por_tipo.get(tipo) or []) for tipo in list(kobo_api.VISIT_TYPES) + ["LARVAS"]},
    })


@bp.route("/api/kobo/importar-formulario/iniciar", methods=["POST"])
@login_required
@nivel_min("admin")
def kobo_importar_formulario_iniciar():
    data = request.json or {}
    tipo = (data.get("tipo") or "").strip().upper()
    if tipo not in setores.tipos_kobo():
        return jsonify({"erro": "Tipo de formulário inválido."}), 400

    cfg = kobo_api.load_config(_kobo_config_path())
    asset_uid = ((cfg.get("assets") or {}).get(tipo) or "").strip()
    if not asset_uid and tipo != "LIRAA":
        return jsonify({"erro": f"UID do formulário {tipo} não configurado."}), 400

    try:
        if tipo == "LIRAA":
            from app_core import liraa_integracao
            records,_=liraa_integracao.buscar_kobo(cfg,_db_path(),data.get("inicio"),data.get("fim"),
                data.get("limite") or 100,incluir_encerrados=False)
        else:
            records, _ = kobo_api.fetch_submissions(cfg,asset_uid,limit=data.get("limite") or 100,
                start=data.get("inicio") or None,end=data.get("fim") or None)
    except kobo_api.KoboError as exc:
        return jsonify({"erro": str(exc)}), 400

    catalogo_acs = None
    if tipo == "PVE":
        catalogo_acs = _atualizar_catalogo_acs_pve(cfg, asset_uid)
    elif tipo == "ESPOROTRICOSE":
        catalogo_acs = _atualizar_catalogo_acs_esporotricose(cfg, asset_uid)

    existentes = _kobo_existing_uuids(tipo, records)
    revisoes = _kobo_edicoes_para_revisao(tipo, records)
    existentes.update(revisoes)
    problemas = kobo_api.liraa_problemas_identidade(records) if tipo == "LIRAA" else [None] * len(records)
    records = [
        record for record, problema in zip(records, problemas)
        if not problema and kobo_api.record_uuid(record) not in existentes
    ]
    if not records:
        mensagem = f"Nenhum registro novo encontrado no Kobo para {tipo}."
        if revisoes:
            mensagem += f" Há {len(revisoes)} versão(ões) aguardando revisão."
        if any(problemas):
            mensagem += " Consulte a prévia para localizar os envios com problema de identificação."
        resposta = {"erro": mensagem}
        if catalogo_acs:
            resposta["catalogo_acs"] = catalogo_acs
        return jsonify(resposta), 400

    job_id = str(uuid.uuid4())
    job_dir = _job_dir(job_id)
    os.makedirs(job_dir, exist_ok=True)
    try:
        caminhos = kobo_api.write_etl_workbooks(
            {tipo: records},
            _config_path(),
            job_dir,
            prefix=job_id[:8],
        )
    except Exception as exc:
        shutil.rmtree(job_dir, ignore_errors=True)
        logging.exception("Falha ao gerar arquivos temporarios da importacao Kobo")
        return jsonify({"erro": f"Falha ao preparar arquivos temporários: {exc}"}), 400

    nomes = [os.path.basename(caminho) for caminho in caminhos]
    if not nomes:
        shutil.rmtree(job_dir, ignore_errors=True)
        return jsonify({"erro": "Nenhum arquivo temporário foi gerado para a importação."}), 400

    try:
        registrar_importacao(job_id, nomes, status="kobo_preparado")
        audit.registrar_evento(
            get_db,
            "kobo_importacao_formulario_preparada",
            entidade="importacoes",
            entidade_id=job_id,
            detalhes={"tipo": tipo, "arquivos": nomes, "total": len(records)},
        )
    except Exception:
        logging.exception("Falha ao registrar historico da importacao Kobo")

    return jsonify({
        "ok": True,
        "job_id": job_id,
        "arquivos": nomes,
        "total": len(records),
        "por_tipo": {tipo: len(records)},
    })


@bp.route("/api/kobo/reconciliar-acs-pve", methods=["POST"])
@login_required
@nivel_min("admin")
def kobo_reconciliar_acs_pve():
    data = request.json or {}
    confirmacao = str(data.get("confirmacao") or "").strip().upper()
    if confirmacao != "RECONCILIAR ACS PVE":
        return jsonify({
            "erro": "Confirmação obrigatória: RECONCILIAR ACS PVE."
        }), 400

    cfg = kobo_api.load_config(_kobo_config_path())
    asset_uid = ((cfg.get("assets") or {}).get("PVE") or "").strip()
    if not asset_uid:
        return jsonify({"erro": "UID do formulário PVE não configurado."}), 400
    try:
        records, resposta = kobo_api.fetch_submissions(cfg, asset_uid, limit=5000)
    except kobo_api.KoboError as exc:
        return jsonify({"erro": str(exc)}), 400
    total_kobo = resposta.get("count") if isinstance(resposta, dict) else None
    if total_kobo is not None and int(total_kobo) > len(records):
        return jsonify({
            "erro": "O Kobo retornou somente parte das PVE; nenhuma alteração foi feita."
        }), 409

    conn = get_db()
    try:
        resumo = etl.reconciliar_acs_pve_registros(conn, _registros_acs_pve(records))
        resumo["pve_kobo"] = len(records)
        audit.registrar_evento(
            get_db,
            "visitas_acs_reconciliadas",
            entidade="visitas",
            detalhes={**resumo, "origem": "kobo_pve_acs_reconciliacao_autorizada"},
            conn=conn,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        logging.exception("Falha na reconciliacao de ACS das PVE Kobo")
        return jsonify({"erro": "Falha ao reconciliar os ACS das PVE."}), 500
    finally:
        conn.close()

    invalidar = _cache_invalidator()
    if invalidar:
        invalidar()
    return jsonify({"ok": True, "resumo": resumo})


@bp.route("/processar/iniciar", methods=["POST"])
@login_required
@nivel_min("admin")
def processar_iniciar():
    try:
        limpar_uploads_antigos()
    except Exception:
        logging.exception("Falha ao limpar uploads temporarios antigos")
    arquivos = request.files.getlist("arquivos")
    if not arquivos:
        return jsonify({"erro": "Nenhum arquivo enviado."}), 400

    job_id = str(uuid.uuid4())
    job_dir = _job_dir(job_id)
    os.makedirs(job_dir, exist_ok=True)

    salvos = []
    rejeitados = []
    for arquivo in arquivos:
        valido, nome_seguro, motivo = uploads.validar_arquivo_xlsx(arquivo)
        if not valido:
            rejeitados.append(motivo)
            logging.warning("Upload rejeitado: %s | IP: %s", motivo, request.remote_addr)
            continue
        if setores.atual() and _tipo_planilha(nome_seguro) not in setores.tipos_kobo():
            shutil.rmtree(job_dir,ignore_errors=True)
            return jsonify({'erro':'Envie apenas planilhas do setor atual.'}),403
        dest = os.path.join(job_dir, nome_seguro)
        arquivo.save(dest)
        salvos.append(nome_seguro)

    if not salvos:
        shutil.rmtree(job_dir, ignore_errors=True)
        msg = "Nenhum arquivo XLSX valido enviado."
        if rejeitados:
            msg += " Rejeitados: " + "; ".join(rejeitados)
        return jsonify({"erro": msg}), 400

    try:
        registrar_importacao(job_id, salvos, status="upload")
        audit.registrar_evento(
            get_db,
            "importacao_upload",
            entidade="importacoes",
            entidade_id=job_id,
            detalhes={"arquivos": salvos},
        )
    except Exception:
        logging.exception("Falha ao registrar historico de importacao")

    return jsonify({"job_id": job_id, "arquivos": salvos})


@bp.route("/processar/stream/<job_id>", methods=["POST"])
@login_required
@nivel_min("admin")
def processar_stream(job_id):
    job_dir = _job_dir(job_id)
    if not job_dir or not os.path.isdir(job_dir):
        return "Job nao encontrado.", 404

    arquivos_trabalho, arquivos_larvas = _arquivos_do_job(job_dir)

    def gerar():
        from etl import Logger, processar_upload

        db_path = _db_path()
        config_path = _config_path()
        etl_options={"tipos_permitidos":setores.tipos_kobo()} if setores.atual() else {}
        q_log = queue.Queue()
        done = threading.Event()
        result = [None]

        def cb(msg, tag):
            q_log.put((msg, tag))

        def worker():
            try:
                lg = Logger(callback=cb)
                result[0] = processar_upload(
                    arquivos_trabalho,
                    arquivos_larvas,
                    db_path,
                    config_path,
                    lg,
                    dry_run=True,
                    **etl_options,
                )
            except Exception as exc:
                logging.exception("Falha no dry-run de importacao")
                q_log.put((f"Erro inesperado no processamento: {exc}", "erro"))
                result[0] = (False, [])
            finally:
                done.set()

        threading.Thread(target=worker, daemon=True).start()

        yield from _stream_log(q_log, done)

        ok, sumario = result[0] if isinstance(result[0], tuple) else (result[0], [])
        try:
            atualizar_importacao(
                job_id,
                "dry_run_ok" if ok else "dry_run_erro",
                dry_run_ok=ok,
                sumario=sumario,
            )
            audit.registrar_evento(
                get_db,
                "importacao_verificada",
                entidade="importacoes",
                entidade_id=job_id,
                detalhes={"ok": ok, "itens": len(sumario or [])},
            )
        except Exception:
            logging.exception("Falha ao atualizar historico de importacao")
        yield f"data: {json.dumps({'done': True, 'ok': ok, 'sumario': sumario, 'dry_run': True})}\n\n"

    return _sse_response(gerar)


@bp.route("/processar/confirmar/<job_id>", methods=["POST"])
@login_required
@nivel_min("admin")
def processar_confirmar(job_id):
    job_dir = _job_dir(job_id)
    if not job_dir or not os.path.isdir(job_dir):
        return jsonify({"erro": "Job nao encontrado ou expirado."}), 404

    arquivos_trabalho, arquivos_larvas = _arquivos_do_job(job_dir)

    def gerar():
        from etl import Logger, processar_upload

        db_path = _db_path()
        config_path = _config_path()
        etl_options={"tipos_permitidos":setores.tipos_kobo()} if setores.atual() else {}
        cache_invalidator = _cache_invalidator()
        backup_dir = current_app.config["BACKUP_DIR"]
        q_log = queue.Queue()
        done = threading.Event()
        result = [None]
        backup_pre_import = [None]

        def cb(msg, tag):
            q_log.put((msg, tag))

        def worker():
            try:
                lg = Logger(callback=cb)
                with backup_core.operacao_exclusiva():
                    if db_core.is_sqlite(db_path):
                        backup_info = backup_core.criar_backup_sqlite(
                            db_path.location,
                            destino_dir=backup_dir,
                            prefixo="pre_import",
                            manter=20,
                        )
                        cb(
                            f"Backup de seguranca criado antes da importacao: {os.path.basename(backup_info['arquivo'])}",
                            "ok",
                        )
                        backup_pre_import[0] = os.path.basename(backup_info["arquivo"])
                    else:
                        cb(
                            "Importacao PostgreSQL protegida por transacao atomica.",
                            "ok",
                        )
                    result[0] = processar_upload(
                        arquivos_trabalho,
                        arquivos_larvas,
                        db_path,
                        config_path,
                        lg,
                        dry_run=False,
                        backup_confirmado=True,
                        **etl_options,
                    )
            except Exception as exc:
                logging.exception("Falha na confirmacao de importacao")
                q_log.put((f"Erro inesperado ao gravar no banco: {exc}", "erro"))
                result[0] = (False, [])
            finally:
                done.set()

        threading.Thread(target=worker, daemon=True).start()

        yield from _stream_log(q_log, done)

        try:
            shutil.rmtree(job_dir)
        except Exception:
            pass

        ok, sumario = result[0] if isinstance(result[0], tuple) else (result[0], [])
        if ok and cache_invalidator:
            cache_invalidator()
        try:
            atualizar_importacao(
                job_id,
                "confirmado" if ok else "erro_confirmacao",
                commit_ok=ok,
                sumario=sumario,
            )
            audit.registrar_evento(
                get_db,
                "importacao_confirmada",
                entidade="importacoes",
                entidade_id=job_id,
                detalhes={
                    "ok": ok,
                    "itens": len(sumario or []),
                    "backup_pre_import": backup_pre_import[0],
                },
            )
        except Exception:
            logging.exception("Falha ao atualizar historico de importacao")
        yield f"data: {json.dumps({'done': True, 'ok': ok})}\n\n"

    return _sse_response(gerar)


@bp.route("/processar/cancelar/<job_id>", methods=["POST"])
@login_required
@nivel_min("admin")
def processar_cancelar(job_id):
    job_dir = _job_dir(job_id)
    if not job_dir:
        return jsonify({"erro": "Job nao encontrado ou expirado."}), 404
    try:
        shutil.rmtree(job_dir)
    except Exception:
        pass
    try:
        atualizar_importacao(job_id, "cancelado")
        audit.registrar_evento(get_db, "importacao_cancelada", entidade="importacoes", entidade_id=job_id)
    except Exception:
        logging.exception("Falha ao atualizar historico de importacao")
    return jsonify({"ok": True})


def _tipo_planilha(nome):
    for tipo in sorted(kobo_api.ALL_TYPES,key=len,reverse=True):
        if nome.upper().startswith(tipo+'_'):return tipo
    return None


def _config_publica_area(cfg):
    if not setores.atual():return cfg
    tipos=setores.tipos_kobo()
    cfg=dict(cfg)
    cfg['assets']={k:v for k,v in cfg.get('assets',{}).items() if k in tipos}
    cfg['last_sync']={k:v for k,v in cfg.get('last_sync',{}).items() if k in tipos}
    cfg['tipos']=[t for t in cfg.get('tipos',[]) if t['codigo'] in tipos]
    for key in ('tipos_visita','tipos_extra'):
        cfg[key]=[t for t in cfg.get(key,[]) if t in tipos]
    return cfg


@bp.before_request
def fronteira_importacao():
    if setores.atual()=='ambiental' and request.endpoint in {
        'processar.kobo_lote_vetores_larvas',
        'processar.kobo_importar_vetores_larvas_iniciar',
        'processar.kobo_reconciliar_acs_pve',
    }:
        return jsonify({'erro':'Operação disponível no setor de Endemias.'}),403
