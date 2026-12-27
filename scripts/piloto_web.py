"""Origem do piloto em loopback, com banco fictício e recursos isolados."""

import argparse
import json
import os
import secrets
import shutil
import sqlite3
import sys
from pathlib import Path
from contextlib import closing
from datetime import date

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def preparar_central(runtime, database, ortofoto):
    from werkzeug.datastructures import FileStorage, MultiDict
    from app_core import db, formularios, formularios_kobo, geovsatt, geovsatt_catalogo, geovsatt_ortofotos, ovitrampas

    schemas = runtime / "formularios-ficticios.json"
    if not schemas.exists():
        campo = {"type": "date", "name": "Data", "label": "Data da atividade fictícia", "required": True}
        schemas.write_text(json.dumps({"forms": [
            {"tipo": tipo, "survey": [campo], "choices": []}
            for tipo in formularios_kobo.TIPOS_DEFINICOES_KOBO
        ]}, ensure_ascii=False), encoding="utf-8")

    with closing(db.connect(str(database))) as conn, conn:
        geovsatt_catalogo.ensure_schema(conn)
        formularios.ensure_schema(conn)
        ovitrampas.ensure_schema(conn)
        if not conn.execute("SELECT 1 FROM ovitrampas_diarios WHERE nome=?", ("Rota fictícia do piloto",)).fetchone():
            hoje = date.today().isoformat()
            rota = conn.execute("""INSERT INTO ovitrampas_diarios(nome,criado_em,atualizado_em)
                                   VALUES (?,?,?)""", ("Rota fictícia do piloto", hoje, hoje)).lastrowid
            for ordem, (lat, lon) in enumerate([(-25.3237, -49.3066), (-25.3241, -49.3061)], 1):
                codigo = f"PILOTO-{ordem}"
                conn.execute("""INSERT INTO ovitrampas_armadilhas
                                (ovitrampa_id,rua,numero,localidade,quarteirao,latitude,longitude,atualizado_em)
                                VALUES (?,?,?,?,?,?,?,?)""",
                             (codigo, "Rua Ficticia", str(ordem * 10), "Localidade Ficticia", "0001", lat, lon, hoje))
                conn.execute("""INSERT INTO ovitrampas_diario_armadilhas
                                (id_diario,ovitrampa_id,ordem,criado_em,atualizado_em) VALUES (?,?,?,?,?)""",
                             (rota, codigo, ordem, hoje, hoje))

    codigo = "ortofoto-amep-2023"
    target = str(database)
    form = MultiDict([("nome", "Ortofoto AMEP 2023"), ("grupo", "Ortofotos"),
                      ("niveis", "usuario"), ("setores", "endemias"), ("fonte", "AMEP 2023")])
    try:
        camada = geovsatt_catalogo.obter(target, codigo, geovsatt.BASES)
    except geovsatt_catalogo.CamadaAusente:
        with ortofoto.open("rb") as ler:
            arquivo = FileStorage(stream=ler, filename=ortofoto.name)
            geovsatt_ortofotos.importar(target, runtime / "anexos", codigo, arquivo, form,
                                       geovsatt.BASES, 1, 500 * 1024 * 1024, nova=True)
        camada = geovsatt_catalogo.obter(target, codigo, geovsatt.BASES)
    if not camada["disponivel"]:
        versao = geovsatt_catalogo.listar_versoes(target, codigo)[0]["id_versao"]
        geovsatt_catalogo.salvar_camada(target, codigo, form, geovsatt.BASES)
        geovsatt_catalogo.publicar(target, codigo, versao)
        camada = geovsatt_catalogo.obter(target, codigo, geovsatt.BASES)
    arquivo = geovsatt_ortofotos.caminho(runtime / "anexos", camada["sha256"])
    if not arquivo.is_file() or not camada["disponivel"]:
        raise SystemExit("Ortofoto do piloto não está publicada no diretório isolado.")
    print(f"Ortofoto AMEP 2023: {camada['total']} mosaicos em {arquivo.stat().st_size} bytes.", flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Piloto local de acesso web do Endemias")
    parser.add_argument("--validar", action="store_true", help="Prepara massa ficticia sem abrir portas")
    parser.add_argument("--ortofoto", type=Path, help="MBTiles AMEP 2023 para o piloto da Central de Campo")
    args = parser.parse_args(argv)
    central = args.ortofoto is not None
    if central and not args.ortofoto.is_file():
        parser.error("Informe o MBTiles local da ortofoto AMEP 2023.")
    if ROOT == Path(r"C:\endemias"):
        raise SystemExit("Este piloto so pode rodar em worktree separada da producao.")
    runtime = ROOT / ".venv" / ("piloto-campo" if central else "piloto-web")
    runtime.mkdir(parents=True, exist_ok=True)
    database = runtime / "piloto.db"
    official = Path(r"C:\endemias\endemias.db")
    if ROOT not in runtime.resolve().parents or (database.exists() and official.exists() and database.samefile(official)):
        raise SystemExit("Caminho do piloto nao esta isolado do ambiente oficial.")
    marker = runtime / "massa.json"
    if database.exists():
        if not marker.exists() or json.loads(marker.read_text(encoding="utf-8")).get("sintetico") is not True:
            raise SystemExit("Banco existente sem marcador de massa sintetica; nenhuma execucao permitida.")
    else:
        from scripts.preparar_massa_web_teste import preparar
        from app_core import auth
        preparar(database)
        password = secrets.token_urlsafe(20)
        acesso = "PILOTO - SOMENTE DADOS FICTICIOS\nUsuario: admin\nSenha: " + password + "\n"
        with closing(sqlite3.connect(database)) as conn, conn:
            if central:
                senha_campo = secrets.token_urlsafe(20)
                conn.execute("UPDATE usuarios SET senha_hash=?", (auth.hash_senha(secrets.token_urlsafe(32)),))
                conn.execute("UPDATE usuarios SET nivel='superadmin', senha_hash=? WHERE id_usuario=1",
                             (auth.hash_senha(password),))
                conn.execute("""UPDATE usuarios SET usuario='campo-piloto', id_agente=1, senha_hash=?
                                WHERE id_usuario=4 AND nivel='usuario'""", (auth.hash_senha(senha_campo),))
                acesso += "\nUsuario: campo-piloto\nSenha: " + senha_campo + "\n"
            else:
                conn.execute("UPDATE usuarios SET senha_hash=?", (auth.hash_senha(password),))
        (runtime / "acesso.local.txt").write_text(acesso, encoding="utf-8")
        marker.write_text(json.dumps({"sintetico": True}), encoding="utf-8")

    # Mapeamento publico do ETL; sem tokens. Necessario para validar uploads
    # no piloto, inclusive em instalacoes cujo banco ficticio ja existe.
    config_path = runtime / "config.json"
    if not config_path.exists():
        shutil.copyfile(ROOT / "config.json", config_path)

    settings = {
        "ENDEMIAS_DB_BACKEND": "sqlite", "ENDEMIAS_DB_PATH": str(database),
        "ENDEMIAS_AMBIENTE": "teste", "ENDEMIAS_PORT": "5002",
        "ENDEMIAS_INSTANCE_DIR": str(runtime), "ENDEMIAS_ANEXOS_DIR": str(runtime / "anexos"),
        "ENDEMIAS_UPLOAD_TEMP": str(runtime / "uploads"), "ENDEMIAS_LOG_PATH": str(runtime / "piloto.log"),
        "ENDEMIAS_SECRET_KEY_PATH": str(runtime / "secret.key"),
        "ENDEMIAS_CONFIG_PATH": str(runtime / "config.json"),
        "ENDEMIAS_KOBO_CONFIG_PATH": str(runtime / "kobo_config.json"),
        "ENDEMIAS_BACKUP_DIR": str(runtime / "backups/banco"),
        "ENDEMIAS_BACKUP_COMPLETO_DIR": str(runtime / "backups/completos"),
        "ENDEMIAS_ACESSO_EXTERNO": "1", "ENDEMIAS_ALLOWED_HOSTS": "piloto.vsatt.com.br",
        "ENDEMIAS_BIND": "127.0.0.1", "ENDEMIAS_ACESSO_LOCAL": "1",
        "ENDEMIAS_LOCAL_BIND": "127.0.0.1", "ENDEMIAS_LOCAL_PORT": "5002",
        "ENDEMIAS_TUNNEL_PORT": "5003", "ENDEMIAS_THREADS": "8",
        "ENDEMIAS_TEST_BLOCK_CONTAOVOS_NETWORK": "1",
    }
    if central:
        settings.update(
            ENDEMIAS_SETORES_ENABLED="0",
            ENDEMIAS_FORMULARIOS_KOBO_SCHEMA=str(runtime / "formularios-ficticios.json"),
            ENDEMIAS_GEO_CNEFE_CSV="",
        )
    os.environ.update(settings)
    from app import app
    from servir import local_application, local_options, server_options, create_dual_servers
    server_options(app.config)
    local_options(app.config)
    if central:
        from flask import session
        with app.test_request_context():
            session["uid"] = 1
            preparar_central(runtime, database, args.ortofoto)
    local = local_application(app, "127.0.0.1")
    if args.validar:
        print("Piloto preparado: SQLite ficticio, recursos isolados e portas 5002/5003 em loopback; nenhum servidor iniciado.")
        return 0
    external_server, local_server = create_dual_servers(app, local)
    print("PILOTO - SOMENTE DADOS FICTICIOS", flush=True)
    print("Acesso neste computador: http://127.0.0.1:5002", flush=True)
    print("Credenciais de ensaio: " + str(runtime / "acesso.local.txt"), flush=True)
    print("Origem HTTPS do piloto: 127.0.0.1:5003. Use https://piloto.vsatt.com.br se a rota estiver ativa.", flush=True)
    try:
        external_server.run()
    finally:
        external_server.close()
        local_server.close()
        external_server.task_dispatcher.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
