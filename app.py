"""
Endemias - Sistema de Gestao Integrado
Setor de Endemias / Vigilancia Ambiental - Almirante Tamandare-PR

Servidor unico: rode em um computador e os demais acessam pela porta configurada
(5000 por padrao).
"""
import logging
import logging.handlers
import os
from datetime import timedelta

from flask import Flask, current_app, has_app_context, request, session
from flask_wtf.csrf import CSRFProtect

from app_core import app_setup
from app_core import agentes as agentes_core
from app_core import auth as auth_core
from app_core import db as db_core
from app_core import import_history
from app_core import laboratorio_lancamentos as laboratorio_lancamentos_core
from app_core import meteorologia as meteorologia_core
from app_core import ovitrampas_laboratorio as ovitrampas_laboratorio_core
from app_core import sqlite_maintenance
from app_core import uploads as uploads_core
from app_core import utils as utils_core
from app_core import version as version_core
from app_core import web_security
from app_core.logging_seguranca import FormatoTecnicoSeguro
from app_core import presenca
from blueprints.acoes_setor import bp as acoes_setor_bp
from blueprints.admin import bp as admin_bp
from blueprints.agenda import bp as agenda_bp
from blueprints.ajuda import bp as ajuda_bp
from blueprints.amostras_animais import bp as amostras_animais_bp
from blueprints.auth import bp as auth_bp
from blueprints.bri import bp as bri_bp
from blueprints.boletim_mensal import bp as boletim_mensal_bp
from blueprints.consultas import bp as consultas_bp
from blueprints.conta_ovos_sispncd import bp as conta_ovos_sispncd_bp
from blueprints.controle_pessoal import bp as controle_pessoal_bp
from blueprints.epi import bp as epi_bp
from blueprints.condominios import bp as condominios_bp
from blueprints.esporotricose import bp as esporotricose_bp
from blueprints.exportacoes import bp as exportacoes_bp
from blueprints.formularios import bp as formularios_bp
from blueprints.formularios_kobo import bp as formularios_kobo_bp
from blueprints.geovsatt import bp as geovsatt_bp
from blueprints.home import bp as home_bp
from blueprints.laboratorio_lancamentos import bp as laboratorio_lancamentos_bp
from blueprints.liraa import bp as liraa_bp
from blueprints.mapa import bp as mapa_bp
from blueprints.meteorologia import bp as meteorologia_bp
from blueprints.notificacoes import bp as notificacoes_bp
from blueprints.ovitrampas import bp as ovitrampas_bp
from blueprints.processar import bp as processar_bp
from blueprints.pontos_estrategicos import bp as pontos_estrategicos_bp
from blueprints.recolhimentos import bp as recolhimentos_bp
from blueprints.registro_geografico import bp as registro_geografico_bp
from blueprints.relatorio_agente import bp as relatorio_agente_bp


BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _env_bool(env, name, default=False):
    value = env.get(name)
    if value is None:
        return default
    return str(value).strip().lower() in ("1", "true", "yes", "on", "sim")


def _env_port(env, name="ENDEMIAS_PORT", default=5000):
    try:
        port = int(env.get(name, default))
    except (TypeError, ValueError):
        return default
    return port if 1 <= port <= 65535 else default


def resolve_paths(env=None, base_dir=BASE_DIR):
    env = env or os.environ
    instance_dir = os.path.abspath(env.get("ENDEMIAS_INSTANCE_DIR", base_dir))
    return {
        "INSTANCE_DIR": instance_dir,
        "DB_PATH": os.path.abspath(env.get("ENDEMIAS_DB_PATH", os.path.join(instance_dir, "endemias.db"))),
        "ANEXOS_DIR": os.path.abspath(env.get("ENDEMIAS_ANEXOS_DIR", os.path.join(instance_dir, "anexos"))),
        "KOBO_CONFIG_PATH": os.path.abspath(env.get("ENDEMIAS_KOBO_CONFIG_PATH", os.path.join(instance_dir, "kobo_config.json"))),
        "CONFIG_PATH": os.path.abspath(env.get("ENDEMIAS_CONFIG_PATH", os.path.join(base_dir, "config.json"))),
        "UPLOAD_TEMP": os.path.abspath(env.get("ENDEMIAS_UPLOAD_TEMP", os.path.join(instance_dir, "uploads_temp"))),
        "LOG_PATH": os.path.abspath(env.get("ENDEMIAS_LOG_PATH", os.path.join(instance_dir, "endemias.log"))),
        "SECRET_KEY_PATH": os.path.abspath(env.get("ENDEMIAS_SECRET_KEY_PATH", os.path.join(instance_dir, "secret.key"))),
        "BACKUP_DIR": os.path.abspath(env.get("ENDEMIAS_BACKUP_DIR", r"D:\BackupsEndemias\backups_banco")),
        "BACKUP_COMPLETO_DIR": os.path.abspath(env.get("ENDEMIAS_BACKUP_COMPLETO_DIR", r"D:\BackupsEndemias\backups_completos")),
    }


PATHS = resolve_paths()
INSTANCE_DIR = PATHS["INSTANCE_DIR"]
DB_PATH = PATHS["DB_PATH"]
CONFIG_PATH = PATHS["CONFIG_PATH"]
UPLOAD_TEMP = PATHS["UPLOAD_TEMP"]
LOG_PATH = PATHS["LOG_PATH"]
SECRET_KEY_PATH = PATHS["SECRET_KEY_PATH"]
BACKUP_DIR = PATHS["BACKUP_DIR"]
BACKUP_COMPLETO_DIR = PATHS["BACKUP_COMPLETO_DIR"]
ANEXOS_DIR = PATHS["ANEXOS_DIR"]
KOBO_CONFIG_PATH = PATHS["KOBO_CONFIG_PATH"]
SESSION_COOKIE_SECURE_DEFAULT = _env_bool(os.environ, "ENDEMIAS_SESSION_COOKIE_SECURE", False)
TRUST_PROXY_HEADERS_DEFAULT = _env_bool(os.environ, "ENDEMIAS_TRUST_PROXY_HEADERS", False)
CSP_REPORT_ONLY_DEFAULT = _env_bool(os.environ, "ENDEMIAS_CSP_REPORT_ONLY", True)
CSP_ALLOW_INLINE_DEFAULT = _env_bool(os.environ, "ENDEMIAS_CSP_ALLOW_INLINE", True)
DB_BACKEND_DEFAULT = os.environ.get("ENDEMIAS_DB_BACKEND", "sqlite")
PG_DATABASE_DEFAULT = os.environ.get("ENDEMIAS_PG_DATABASE", "endemias_teste")
SERVER_PORT_DEFAULT = _env_port(os.environ)
AMBIENTE_DEFAULT = (
    str(os.environ.get("ENDEMIAS_AMBIENTE") or "producao").strip().lower()
    or "producao"
)

csrf = CSRFProtect()


# Validacao de upload de arquivos (mantem wrapper compativel com testes/codigo antigo).
def _validar_arquivo_xlsx(file_storage):
    return uploads_core.validar_arquivo_xlsx(file_storage)


def _configure_logging(log_path):
    root_logger = logging.getLogger()
    ja_configurado = any(
        isinstance(handler, logging.handlers.RotatingFileHandler)
        and getattr(handler, "baseFilename", None) == os.path.abspath(log_path)
        for handler in root_logger.handlers
    )
    if not ja_configurado:
        handler = logging.handlers.RotatingFileHandler(
            log_path,
            maxBytes=5 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        handler.setFormatter(FormatoTecnicoSeguro())
        root_logger.addHandler(handler)
    root_logger.setLevel(logging.WARNING)


def _configure_secret_key(flask_app, key_file):
    os.makedirs(os.path.dirname(key_file), exist_ok=True)
    if os.path.exists(key_file):
        with open(key_file, "rb") as f:
            flask_app.secret_key = f.read()
        return

    import secrets as _secrets

    key = _secrets.token_bytes(32)
    with open(key_file, "wb") as f:
        f.write(key)
    flask_app.secret_key = key
    print("[OK] secret.key gerado. Nunca compartilhe ou versione este arquivo.")


def _register_blueprints(flask_app):
    if flask_app.config.get('SETORES_ENABLED'):
        from blueprints.ambiental import bp as ambiental_bp
        flask_app.register_blueprint(ambiental_bp)
    flask_app.register_blueprint(auth_bp)
    flask_app.register_blueprint(acoes_setor_bp)
    flask_app.register_blueprint(ajuda_bp)
    flask_app.register_blueprint(admin_bp)
    flask_app.register_blueprint(agenda_bp)
    flask_app.register_blueprint(amostras_animais_bp)
    flask_app.register_blueprint(bri_bp)
    flask_app.register_blueprint(boletim_mensal_bp)
    flask_app.register_blueprint(conta_ovos_sispncd_bp)
    flask_app.register_blueprint(controle_pessoal_bp)
    flask_app.register_blueprint(epi_bp)
    flask_app.register_blueprint(condominios_bp)
    flask_app.register_blueprint(consultas_bp)
    flask_app.register_blueprint(esporotricose_bp)
    flask_app.register_blueprint(exportacoes_bp)
    flask_app.register_blueprint(formularios_bp)
    flask_app.register_blueprint(formularios_kobo_bp)
    flask_app.register_blueprint(geovsatt_bp)
    flask_app.register_blueprint(home_bp)
    flask_app.register_blueprint(laboratorio_lancamentos_bp)
    flask_app.register_blueprint(liraa_bp)
    flask_app.register_blueprint(mapa_bp)
    flask_app.register_blueprint(meteorologia_bp)
    flask_app.register_blueprint(notificacoes_bp)
    flask_app.register_blueprint(ovitrampas_bp)
    flask_app.register_blueprint(processar_bp)
    flask_app.register_blueprint(pontos_estrategicos_bp)
    flask_app.register_blueprint(recolhimentos_bp)
    flask_app.register_blueprint(registro_geografico_bp)
    flask_app.register_blueprint(relatorio_agente_bp)


# Banco e wrappers de compatibilidade.
def _db_target():
    if has_app_context():
        return db_core.configured_target(current_app.config)
    return db_core.configured_target(
        {
            "DB_BACKEND": DB_BACKEND_DEFAULT,
            "DB_PATH": DB_PATH,
            "PG_DATABASE": PG_DATABASE_DEFAULT,
        }
    )


def get_db():
    return db_core.connect(_db_target())


def q(sql, params=()):
    return db_core.query(_db_target(), sql, params)


def q1(sql, params=()):
    return db_core.query_one(_db_target(), sql, params)


def qval(sql, params=()):
    return db_core.scalar(_db_target(), sql, params)


def invalidar_cache_globals():
    app_setup.invalidar_cache_globals()


def garantir_tabela_importacoes(conn=None):
    return import_history.garantir_tabela_importacoes(get_db, conn)


def registrar_importacao(job_id, arquivos, status="upload", usuario=None):
    usuario = usuario or session.get("nome", "")
    return import_history.registrar_importacao(get_db, job_id, arquivos, status, usuario)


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


def listar_importacoes_recentes(limite=10):
    return import_history.listar_importacoes_recentes(get_db, limite)


LOGIN_MAX_TENTATIVAS = auth_core.LOGIN_MAX_TENTATIVAS
LOGIN_JANELA_SEG = auth_core.LOGIN_JANELA_SEG


def hoje():
    return utils_core.hoje()


def data_n_dias(n=30):
    return utils_core.data_n_dias(n)


def data_ano():
    return utils_core.data_ano()


def safe_int(v, default=0):
    return utils_core.safe_int(v, default)


def request_int_arg(nome, default, minimo=None, maximo=None):
    return utils_core.bounded_int(request.args.get(nome), default, minimo, maximo)


def create_app(config_overrides=None):
    from app_core import setores
    os.makedirs(UPLOAD_TEMP, exist_ok=True)
    os.makedirs(INSTANCE_DIR, exist_ok=True)
    os.makedirs(ANEXOS_DIR, exist_ok=True)

    flask_app = Flask(__name__, instance_path=INSTANCE_DIR)
    flask_app.session_interface = presenca.SessionInterface()
    flask_app.config.update(
        DB_PATH=DB_PATH,
        DB_BACKEND=DB_BACKEND_DEFAULT,
        PG_DATABASE=PG_DATABASE_DEFAULT,
        AMBIENTE=AMBIENTE_DEFAULT,
        SERVER_PORT=SERVER_PORT_DEFAULT,
        CONFIG_PATH=CONFIG_PATH,
        UPLOAD_TEMP=UPLOAD_TEMP,
        ANEXOS_DIR=ANEXOS_DIR,
        KOBO_CONFIG_PATH=KOBO_CONFIG_PATH,
        BASE_DIR=BASE_DIR,
        INSTANCE_DIR=INSTANCE_DIR,
        LOG_PATH=LOG_PATH,
        SECRET_KEY_PATH=SECRET_KEY_PATH,
        BACKUP_DIR=BACKUP_DIR,
        BACKUP_COMPLETO_DIR=BACKUP_COMPLETO_DIR,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=SESSION_COOKIE_SECURE_DEFAULT,
        MAX_CONTENT_LENGTH=220 * 1024 * 1024,
        WTF_CSRF_TIME_LIMIT=8 * 3600,
        WTF_CSRF_CHECK_DEFAULT=True,
        TRUST_PROXY_HEADERS=TRUST_PROXY_HEADERS_DEFAULT,
        CSP_REPORT_ONLY=CSP_REPORT_ONLY_DEFAULT,
        CSP_ALLOW_INLINE=CSP_ALLOW_INLINE_DEFAULT,
        TEMPLATES_AUTO_RELOAD=True,
        SETORES_ENABLED=_env_bool(os.environ,'ENDEMIAS_SETORES_ENABLED',False),
        SETOR='endemias',
        DOMINIO_BASE=os.environ.get('ENDEMIAS_DOMINIO_BASE','vsatt.com.br'),
        ENDEMIAS_LOCAL_PORT=int(os.environ.get('ENDEMIAS_LOCAL_PORT','5000')),
        AMBIENTAL_LOCAL_PORT=int(os.environ.get('ENDEMIAS_AMBIENTAL_LOCAL_PORT','5004')),
        GEO_LOCAL_PORT=int(os.environ.get('ENDEMIAS_GEO_LOCAL_PORT','5005')),
        GEOVSATT_DENGUE_PLANILHA=os.environ.get("ENDEMIAS_GEO_DENGUE_PLANILHA", ""),
        GEOVSATT_DENGUE_CREDENCIAL=os.environ.get("ENDEMIAS_GEO_DENGUE_CREDENCIAL", ""),
        GEOVSATT_CNEFE_CSV=os.environ.get("ENDEMIAS_GEO_CNEFE_CSV", ""),
        GEOVSATT_REDIRIGIR_MAPA_LEGADO=_env_bool(os.environ, "ENDEMIAS_GEO_REDIRIGIR_MAPA_LEGADO", False),
        GEOVSATT_ESRI_LICENSED=_env_bool(os.environ, 'ENDEMIAS_GEO_ESRI_LICENSED', True),
    )
    flask_app.config.update(web_security.external_defaults())
    if config_overrides:
        flask_app.config.update(config_overrides)

    app_setup.register_observability(flask_app)
    web_security.configure(flask_app)

    _configure_logging(flask_app.config["LOG_PATH"])
    _configure_secret_key(flask_app, flask_app.config["SECRET_KEY_PATH"])
    if flask_app.config.get("ACESSO_EXTERNO") and len(flask_app.secret_key) < 32:
        raise ValueError("Acesso externo exige chave de sessao com pelo menos 32 bytes.")
    web_security.scope_session_key(flask_app)
    database_target = db_core.configured_target(flask_app.config)
    if db_core.is_sqlite(database_target):
        agentes_core.ensure_schema(flask_app.config["DB_PATH"])
        laboratorio_lancamentos_core.ensure_schema(flask_app.config["DB_PATH"])
        ovitrampas_laboratorio_core.ensure_schema(flask_app.config["DB_PATH"])
        meteorologia_core.ensure_schema(flask_app.config["DB_PATH"])
        sqlite_maintenance.ensure_schema_compatibility(flask_app.config["DB_PATH"])
        from app_core import formulario_equipamentos, ovitrampas_risco, pessoal_folgas
        conn = db_core.connect(flask_app.config["DB_PATH"])
        try:
            formulario_equipamentos.ensure_sqlite(conn)
            pessoal_folgas.ensure_schema(conn)
            ovitrampas_risco.ensure_sqlite_schema(conn)
            if flask_app.config["SETOR"] == "endemias":
                from app_core import epi
                epi.preparar_sqlite(conn)
            conn.commit()
        finally:
            conn.close()
        sqlite_maintenance.ensure_performance_indexes(flask_app.config["DB_PATH"])
    if flask_app.config['SETORES_ENABLED']:
        connection=db_core.connect(database_target)
        try:
            setores.ensure_schema(connection)
            setor = flask_app.config["SETOR"]
            if setor == "geo" or (setor == "endemias" and db_core.is_sqlite(database_target)):
                from app_core import geovsatt_catalogo
                geovsatt_catalogo.ensure_schema(connection)
            if setor == "geo":
                from app_core import geovsatt_composicoes
                geovsatt_composicoes.ensure_schema(connection)
        finally:
            connection.close()

    @flask_app.before_request
    def limitar_upload_geovsatt():
        if request.endpoint in {"geovsatt.admin_importar", "geovsatt.admin_importar_nova"}:
            from app_core.geovsatt_catalogo import MAX_UPLOAD
            request.max_content_length = MAX_UPLOAD + 256 * 1024

    csrf.init_app(flask_app)

    flask_app.extensions["database_target"] = database_target
    flask_app.extensions["invalidar_cache_globals"] = invalidar_cache_globals
    _register_blueprints(flask_app)
    app_setup.register_error_handlers(flask_app)
    app_setup.register_template_filters(flask_app)
    app_setup.register_security_headers(flask_app)
    app_setup.register_access_guards(flask_app)
    app_setup.register_response_redaction(flask_app)
    app_setup.register_context_processors(flask_app)
    setores.configurar(flask_app)
    return flask_app


app = create_app()


if __name__ == "__main__":
    if app.config.get("ACESSO_EXTERNO"):
        raise SystemExit("Para acesso externo, use python servir.py (Waitress).")
    import socket
    from werkzeug.serving import make_server

    logging.getLogger("werkzeug").setLevel(logging.ERROR)

    hostname = socket.gethostname()
    try:
        ip = socket.gethostbyname(hostname)
    except OSError:
        ip = "127.0.0.1"

    print("=" * 54, flush=True)
    print("  ENDEMIAS - Sistema de Gestao Integrado", flush=True)
    print(f"  {version_core.APP_VERSION_LABEL}", flush=True)
    print("  Setor de Endemias - Almirante Tamandare-PR", flush=True)
    print("=" * 54, flush=True)
    print(f"\n  Banco de dados: {DB_PATH}", flush=True)
    print("\n  Acesse no navegador:", flush=True)
    print(f"    Este computador : http://localhost:{SERVER_PORT_DEFAULT}", flush=True)
    print(f"    Rede local      : http://{ip}:{SERVER_PORT_DEFAULT}", flush=True)
    print("\n  Para encerrar: Ctrl+C ou feche esta janela", flush=True)
    print("=" * 54 + "\n", flush=True)

    servidor = make_server("0.0.0.0", SERVER_PORT_DEFAULT, app, threaded=True)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
