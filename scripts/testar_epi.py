"""Catálogo fictício em SQLite temporário ou tabelas temporárias de endemias_teste."""

from pathlib import Path
import sys
from unittest.mock import patch
from datetime import date
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app_core import db, epi

EXEMPLOS = [
    ("Luva de proteção", "Par", 0, "M"),
    ("Protetor solar FPS 50", "Frasco", 4, ""),
    ("Álcool em gel 70%", "Frasco", 1, ""),
    ("Máscara de proteção", "Unidade", 0, ""),
    ("Bota de segurança", "Par", 0, "40"),
    ("Óculos de proteção", "Unidade", 0, ""),
    ("Chapéu de proteção", "Unidade", 3, ""),
    ("Repelente", "Frasco", 4, ""),
    ("Colete de identificação", "Unidade", 3, "G"),
    ("Capa de chuva", "", 2, ""),
]


def exemplos(target):
    for i, (nome, unidade, cat, tamanho) in enumerate(EXEMPLOS):
        epi.salvar(
            target,
            dict(
                nome=nome,
                unidade=unidade,
                categoria=epi.CATEGORIAS[cat],
                tamanho=tamanho,
                estado=epi.ESTADOS[int(i in (4, 7))],
            ),
        )


def postgres():
    target = db.DatabaseTarget("postgresql", "endemias_teste")
    c = db.connect(target)
    try:
        assert c.execute("SELECT current_database()").fetchone()[0] == "endemias_teste"
        sql = (ROOT / "migrations/postgresql/0064_epi.sql").read_text(
            encoding="utf-8-sig"
        )
        c.execute(sql.replace("CREATE TABLE", "CREATE TEMP TABLE"))
        c.commit()
        with patch.object(c, "close"), patch.object(db, "connect", return_value=c):
            exemplos(target)
            assert len(epi.catalogo(target, True)) == 8
            p = epi.identidade(
                target, dict(usuario="teste", nome="Teste", id_usuario=1)
            )
            op = str(uuid4())
            args = (target, p, op, date.today().isoformat(), [(1, 1, 3)])
            ident = epi.confirmar(*args)
            assert epi.confirmar(*args) == ident
            assert (
                epi.consultar(target, {"material": "Luva"}, 1, pagina=1)[0][0]["itens"][
                    0
                ]["quantidade"]
                == 3
            )
            epi.anular(
                target,
                ident,
                dict(usuario="teste", id_usuario=1),
                dict(motivo="Outro", justificativa="Teste"),
            )
            assert not epi.consultar(target, {}, rel=1)[0]
        print("PostgreSQL temporário OK")
    finally:
        c.close()


def web():
    """Ensaio local descartável. Nunca aceita um caminho de banco existente."""
    import os
    import tempfile
    from werkzeug.serving import make_server
    from scripts.preparar_massa_web_teste import preparar

    with tempfile.TemporaryDirectory(dir=ROOT / ".venv", prefix="epi-") as pasta:
        arquivo = Path(pasta) / "teste.db"
        preparar(arquivo)
        os.environ.update(
            ENDEMIAS_INSTANCE_DIR=pasta,
            ENDEMIAS_DB_PATH=str(arquivo),
            ENDEMIAS_DB_BACKEND="sqlite",
            ENDEMIAS_AMBIENTE="teste",
            ENDEMIAS_SETORES_ENABLED="1",
            ENDEMIAS_PORT="5002",
            ENDEMIAS_SECRET_KEY_PATH=str(Path(pasta) / "secret.key"),
        )
        import app

        alvo = db.configured_target(app.app.config)
        if not db.is_sqlite(alvo) or Path(alvo.location).resolve() != arquivo.resolve():
            raise RuntimeError("Banco temporário não selecionado.")
        from contextlib import closing

        with closing(db.connect(alvo)) as c, c:
            c.execute(
                "UPDATE usuarios SET nivel='superadmin',usuario='gestorepi' WHERE id_usuario=1"
            )
            c.execute("UPDATE usuarios SET id_agente=1 WHERE id_usuario=4")
            c.execute("UPDATE agentes SET matricula='TESTE-04' WHERE id_agente=1")
        exemplos(alvo)
        app.app.config.update(TERMOS_USO_ENABLED=False)
        with make_server("127.0.0.1", 5002, app.app, threaded=True) as servidor:
            print(
                "Homologação local em http://127.0.0.1:5002/login · ficticio4 e gestorepi",
                flush=True,
            )
            try:
                servidor.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                import logging

                logging.shutdown()


if __name__ == "__main__":
    if sys.argv[1:] == ["--web"]:
        web()
    else:
        postgres()
