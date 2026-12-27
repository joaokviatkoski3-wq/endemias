import json
import logging
import secrets
import time

from flask import (
    current_app,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_wtf.csrf import CSRFError

from app_core import auth as auth_core
from app_core import permissoes
from app_core import db as db_core
from app_core import visitas_integradas as integradas
from app_core import escopo_agente
from app_core import modules as modules_core
from app_core import utils as utils_core
from app_core import version as version_core
from app_core import work_types
from app_core.web_security import APP_ASSET_ENDPOINTS


_glob_cache = {}
_CACHE_TTL = 60


def _cached_q(key, sql, params=()):
    now = time.monotonic()
    target = db_core.configured_target(current_app.config)
    cache_key = (target, key)
    if cache_key not in _glob_cache or now - _glob_cache[cache_key][0] > _CACHE_TTL:
        _glob_cache[cache_key] = (now, integradas.query(target, sql, params))
    return _glob_cache[cache_key][1]


def invalidar_cache_globals():
    _glob_cache.clear()


def register_error_handlers(app):
    def _quer_json():
        return request.path.startswith("/api/") or request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest"

    @app.errorhandler(CSRFError)
    def handle_csrf_error(e):
        logging.warning("CSRFError rejeitado")
        if _quer_json():
            return jsonify({"erro": "Token de seguranca expirado. Recarregue a pagina e tente novamente."}), 400
        return render_template("erro_csrf.html"), 400

    @app.errorhandler(404)
    def err404(e):
        if _quer_json():
            return jsonify({"erro": "Recurso nao encontrado."}), 404
        return render_template("404.html"), 404

    @app.errorhandler(500)
    def err500(e):
        if _quer_json():
            return jsonify({"erro": "Erro interno do servidor."}), 500
        return render_template("500.html"), 500

    @app.errorhandler(403)
    def err403(e):
        if _quer_json():
            return jsonify({"erro": "Sem permissao para fazer esta acao."}), 403
        return render_template("403.html"), 403

    @app.errorhandler(413)
    def err413(e):
        mensagem = "Arquivo ou envio muito grande. Divida os arquivos em lotes menores e tente novamente."
        if _quer_json():
            return jsonify({"erro": mensagem}), 413
        return mensagem, 413


def register_template_filters(app):
    @app.template_filter("data_br")
    def filtro_data_br(valor):
        meses = [
            "janeiro",
            "fevereiro",
            "marco",
            "abril",
            "maio",
            "junho",
            "julho",
            "agosto",
            "setembro",
            "outubro",
            "novembro",
            "dezembro",
        ]
        try:
            from datetime import datetime as _dt

            d = _dt.strptime(str(valor)[:10], "%Y-%m-%d")
            return f"{d.day} de {meses[d.month - 1]} de {d.year}"
        except (ValueError, TypeError, AttributeError):
            return str(valor) if valor else "______"


def register_security_headers(app):
    def nonce():
        if not getattr(g, '_csp_nonce', None):
            g._csp_nonce = secrets.token_urlsafe(24)
        return g._csp_nonce

    app.context_processor(lambda: {'csp_nonce': nonce})

    def _csp():
        inline = " 'unsafe-inline'" if current_app.config.get("CSP_ALLOW_INLINE", True) else ""
        # Migracao gradual dos manipuladores inline; estas telas ja usam listeners.
        strict = request.endpoint in {'bri.page', 'amostras_animais.page', 'auth.login', 'auth.recuperar_senha', 'auth.esqueci_senha', 'admin.admin_baixar_backup', 'admin.admin_baixar_backup_completo'}
        strict = strict or request.blueprint in {"ambiental","formularios_kobo","geovsatt"} or request.endpoint in {
            'consultas.laboratorio', 'laboratorio.page', 'recolhimentos.page', 'pontos_estrategicos.page', 'formularios.rg_campo_page'
        }
        attributes = "'none'" if strict or not inline else "'unsafe-inline'"
        mapa_geo = request.endpoint in {"geovsatt.page", "geovsatt.mapa_offline", "formularios_kobo.mapa_ovitrampas_page"}
        worker_geo = (request.endpoint == "static" and
                      (request.view_args or {}).get("filename") == "vendor/maplibre/maplibre-gl-worker.mjs")
        imagens_geo = " https://tiles.maps.eox.at https://tiles.openfreemap.org" if mapa_geo else ""
        conexoes_geo = " https://tiles.openfreemap.org" if mapa_geo or worker_geo else ""
        workers_geo = "worker-src 'self'; " if mapa_geo else ""
        agenda_pessoal = request.endpoint == "controle_pessoal.page" and request.args.get("aba") == "folgas"
        # FullCalendar usa o nonce do documento ao inserir sua folha de estilos.
        estilo_agenda = f" 'nonce-{nonce()}'" if agenda_pessoal and not inline else ""
        return (
            "default-src 'self'; "
            f"script-src 'self' https://cdn.jsdelivr.net 'nonce-{nonce()}' 'strict-dynamic'; "
            f"script-src-attr {attributes}; "
            f"style-src 'self' https://cdn.jsdelivr.net{inline}{estilo_agenda}; "
            "object-src 'none'; "
            f"img-src 'self' data: blob: https://server.arcgisonline.com{imagens_geo}; "
            "font-src 'self'; "
            f"connect-src 'self'{conexoes_geo}; "
            f"{workers_geo}"
            "frame-ancestors 'self'; "
            "base-uri 'self'; "
            "form-action 'self'"
        )

    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault(
            "Permissions-Policy",
            "camera=(), microphone=(), geolocation=(self), payment=()"
            if request.endpoint in {"geovsatt.page", "geovsatt.mapa_offline",
                                    "formularios_kobo.mapa_ovitrampas_page", "formularios_kobo.campo_offline"}
            else "camera=(), microphone=(), geolocation=(), payment=()",
        )
        csp = _csp()
        if current_app.config.get("CSP_REPORT_ONLY", True):
            response.headers.setdefault("Content-Security-Policy-Report-Only", csp)
        else:
            response.headers.setdefault("Content-Security-Policy", csp)
        return response


def register_access_guards(app):
    @app.before_request
    def restringir_acessos_exclusivos():
        if not session.get("uid"):
            return None

        endpoint = request.endpoint or ""
        usuario = _usuario_atual_db()
        if permissoes.epidemiologia_exclusiva(usuario):
            from app_core import setores
            if setores.atual() in (None, "endemias"):
                if endpoint in {"auth.login", "home.page"}:
                    return redirect(url_for("geovsatt.pacientes_dengue"))
                if endpoint in {"static", "auth.login_epidemiologia", "auth.logout", "auth.minha_senha",
                                "auth.termos", "auth.aceitar_termos", "auth.esqueci_senha", "auth.recuperar_senha"}:
                    return None
                if endpoint in permissoes.ENDPOINTS_DENGUE and request.path.startswith("/pacientes-dengue"):
                    return None
            if request.path.startswith("/api/"):
                return jsonify({"erro": "Esta conta tem acesso exclusivo à Vigilância Epidemiológica."}), 403
            return "Acesso exclusivo à Vigilância Epidemiológica.", 403
        if endpoint in {
            "static", "auth.login", "auth.login_epidemiologia", "auth.logout", "auth.minha_senha", "auth.termos",
            "auth.aceitar_termos", "auth.esqueci_senha", "auth.recuperar_senha",
            "auth.presenca", "ajuda.api_ajuda",
        }:
            return None

        from app_core import setores
        setor = setores.atual()
        if permissoes.central_campo_exclusiva(usuario):
            if setor in {"endemias", "ambiental"} and (
                not setores.pode_entrar(usuario) or not setores.permite_endpoint(request.endpoint)
            ):
                return None  # A fronteira de setor responde com 403.
            destino = url_for("formularios_kobo.campo_offline")
            if setor != "geo" and (endpoint.startswith(("formularios_kobo.", "epi.")) or endpoint in {
                "formularios.sw_js", "formularios.manifest", "formularios.manifest_campo",
                "formularios.rg_campo_page", "formularios.api_salvar", "formularios.api_listar",
                "formularios.api_obter", "formularios.api_excluir", "formularios.api_rg_snapshot",
                "formularios.api_rg_referencias", "formularios.campo_sessao",
                "formularios.campo_avisos", "formularios.campo_push_api",
            }):
                return None
            if request.path.startswith("/api/") or request.method not in {"GET", "HEAD"}:
                return jsonify({"erro": "Esta conta utiliza os recursos da Central de campo."}), 403
            if setor == "geo":
                origem = setores.url_setor(usuario, usuario["setor"] or "endemias")
                return redirect(origem + destino) if origem else (render_template("403.html"), 403)
            return redirect(destino)
        if (endpoint.startswith(("laboratorio_lancamentos.", "formularios_kobo."))
            or endpoint in {"formularios.page", "liraa.laboratorio", "liraa.salvar_leitura"}):
            return None
        if (
            not usuario
            or permissoes.gerencia(usuario)
            or not usuario.get("somente_laboratorio")
        ):
            return None

        if request.path.startswith("/api/"):
            return jsonify({"erro": "Esta conta possui acesso exclusivo ao laboratorio."}), 403
        return redirect(url_for("laboratorio_lancamentos.page"))


def _usuario_atual_db():
    return auth_core.usuario_atual(
        lambda sql, params=(): db_core.query_one(
            db_core.configured_target(current_app.config), sql, params
        )
    )


def register_observability(app):
    from app_core import logging_rastreamento
    logging_rastreamento.registrar(app)


def _chaves_agente_proprio_atual(usuario):
    """Conjunto de nomes normalizados do proprio agente (com cache por request)."""
    if not usuario:
        return set()
    cache = getattr(g, "_escopo_agente_chaves", None)
    if cache is None:
        cache = g._escopo_agente_chaves = {}
    uid = usuario.get("id_usuario")
    if uid in cache:
        return cache[uid]
    agente = escopo_agente.agente_proprio(
        db_core.configured_target(current_app.config), usuario
    )
    chaves = (agente or {}).get("chaves") or set()
    cache[uid] = chaves
    return chaves


def register_response_redaction(app):
    @app.after_request
    def redigir_identidade_agente(response):
        if request.endpoint in APP_ASSET_ENDPOINTS or not response.is_json:
            return response
        if response.status_code != 200:
            return response
        usuario = _usuario_atual_db()
        if not escopo_agente.nivel_restrito(usuario):
            return response
        payload = response.get_json()
        if payload is None:
            return response
        chaves = _chaves_agente_proprio_atual(usuario)
        response.set_data(json.dumps(
            escopo_agente.redigir_agentes(payload, chaves),
            ensure_ascii=False,
            default=str,
        ))
        response.headers["Content-Length"] = str(len(response.get_data()))
        return response


def register_context_processors(app):
    @app.context_processor
    def inject_globals():
        from app_core import release_notes, setores
        target = db_core.configured_target(current_app.config)
        ambiente = str(current_app.config.get("AMBIENTE") or "producao").strip().lower()
        try:
            porta = int(current_app.config.get("SERVER_PORT", 5000))
        except (TypeError, ValueError):
            porta = 0
        ambiente_teste = ambiente != "producao" or porta != 5000
        localidades = _cached_q("localidades", "SELECT nome FROM localidades ORDER BY nome")
        agentes = _cached_q("agentes", "SELECT nome FROM agentes WHERE ativo=1 ORDER BY nome")
        tipos_v = [] if setores.atual()=='ambiental' else _cached_q("tipos_visita", "SELECT DISTINCT tipo FROM visitas WHERE tipo IS NOT NULL ORDER BY tipo")
        pendentes = 0 if setores.atual()=='ambiental' else db_core.scalar(
            target,
            "SELECT COUNT(*) FROM focos_positivos WHERE status_notificacao='pendente' AND gera_notificacao=1",
        )
        usuario = auth_core.usuario_atual(
            lambda sql, params=(): db_core.query_one(target, sql, params)
        )
        restrito = escopo_agente.nivel_restrito(usuario)
        agente_proprio = None
        if restrito:
            agente_proprio = escopo_agente.agente_proprio(target, usuario)
            chaves_proprias = (agente_proprio or {}).get("chaves") or set()
            agentes_glob = escopo_agente.filtrar_agentes(
                [r["nome"] for r in agentes], chaves_proprias
            )
        else:
            agentes_glob = [r["nome"] for r in agentes]
        return dict(
            SETOR_ATUAL=setores.atual(),
            SETOR_TITULO=setores.TITULOS.get(setores.atual(),'Setor de Endemias'),
            SETORES_ENABLED=bool(setores.atual()),
            OUTRO_SETOR=setores.atalho_outro_setor(usuario),
            PORTAL_VSATT_URL=setores.url_portal(usuario),
            localidades_glob=[r["nome"] for r in localidades],
            agentes_glob=agentes_glob,
            tipos_glob=[r["tipo"] for r in tipos_v],
            nivel_restrito=restrito,
            agente_proprio=agente_proprio,
            nav_pendentes=pendentes,
            hoje=utils_core.hoje(),
            STATUS_OPCOES=work_types.STATUS_OPTIONS,
            STATUS_CORES=work_types.STATUS_COLORS,
            TIPO_CORES=work_types.WORK_TYPE_COLORS,
            TIPO_LABELS=work_types.WORK_TYPE_LABELS,
            TIPOS_TRABALHO=work_types.WORK_TYPES,
            AGENDA_TIPO_CORES=work_types.AGENDA_TYPE_COLORS,
            AGENDA_TIPO_LABELS=work_types.AGENDA_TYPE_LABELS,
            AGENDA_TIPOS=work_types.AGENDA_TYPES,
            AGENDA_FORM_LABELS=work_types.AGENDA_FORM_LABELS,
            usuario_atual=usuario,
            EPIDEMIOLOGIA_EXCLUSIVA=permissoes.epidemiologia_exclusiva(usuario),
            CENTRAL_CAMPO_EXCLUSIVA=permissoes.central_campo_exclusiva(usuario),
            tem_permissao=lambda capacidade: permissoes.permite(usuario, capacidade),
            pode_gerenciar_conta=lambda alvo: permissoes.pode_gerenciar_conta(usuario, alvo),
            niveis_atribuiveis=permissoes.niveis_atribuiveis(usuario),
            topbar_modules=modules_core.visible_modules(usuario, area="topbar"),
            sidebar_groups=modules_core.grouped_modules(modules_core.visible_modules(usuario, area="sidebar")),
            home_modules=modules_core.visible_modules(usuario, area="home"),
            APP_VERSION=version_core.APP_VERSION,
            APP_VERSION_DATE=version_core.APP_VERSION_DATE,
            APP_VERSION_LABEL=version_core.APP_VERSION_LABEL,
            release_notice=release_notes.aviso_atual(setores.atual()),
            RELEASE_POPUPS_ATIVOS=release_notes.POPUPS_ATIVOS,
            ACESSO_EXTERNO=current_app.config.get("ACESSO_EXTERNO", False),
            OFFLINE_USER_SCOPED=True,
            AMBIENTE_TESTE=ambiente_teste,
            AMBIENTE_NOME=ambiente,
        )
