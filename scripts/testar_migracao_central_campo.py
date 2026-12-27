"""Reproduz a atualização do esquema 0067 para 0071 em transação descartável."""
import json
import sys
from pathlib import Path
from uuid import uuid4

from psycopg2 import sql

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app_core import postgresql
from app_core.postgresql_migrations import discover
from scripts.ativar_interface_setores_windows import historico_devolucoes
from scripts.ativar_setores_windows import fingerprints


def conferir():
    conn = postgresql.connect(database="endemias_teste")
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT current_database()")
            if cursor.fetchone()[0] != "endemias_teste":
                raise RuntimeError("O ensaio exige endemias_teste.")
            nome_esquema = "ensaio_campo_" + uuid4().hex
            esquema = sql.Identifier(nome_esquema)
            cursor.execute(sql.SQL("CREATE SCHEMA {}").format(esquema))
            cursor.execute(sql.SQL("SET LOCAL search_path TO {}, pg_catalog").format(esquema))
            migrations = discover(ROOT / "migrations" / "postgresql")
            for migration in migrations:
                if migration.version > "0067":
                    break
                cursor.execute(migration.sql)
            cursor.execute('''INSERT INTO usuarios(usuario,nome,senha_hash,nivel,criado_em,setor)
                              VALUES ('campo_ensaio','Agente fictício','sem-login','usuario','2026-12-17','endemias')
                              RETURNING id_usuario''')
            uid = cursor.fetchone()[0]
            payload = json.dumps({"correcoes": [{"campo": "numero", "mensagem": "Conferir"}],
                                  "_captura_campo": {"revisao": 1}, "linhas": [{"numero": "10"}]})
            for estado in ("rascunho", "enviado", "devolvido", "oficializado"):
                cursor.execute('''INSERT INTO formularios(tipo_formulario,usuario_id,status,payload_json,
                              uuid_cliente,motivo_devolucao,criado_em,enviado_em)
                              VALUES ('rg_atualizacao',%s,%s,%s,%s,%s,'2026-12-17',%s)''',
                               (uid, estado, payload, str(uuid4()), "Conferir" if estado == "devolvido" else None,
                                None if estado == "rascunho" else "2026-12-17T09:00:00"))

            def formularios():
                cursor.execute('''SELECT id_formulario,usuario_id,uuid_cliente,payload_json,motivo_devolucao,status
                                  FROM formularios ORDER BY id_formulario''')
                return cursor.fetchall()

            antes = formularios()
            esperado = fingerprints(conn, schema=nome_esquema, reclassificar_devolvidos=True)
            historico = historico_devolucoes(conn, migrado=False)
            assert len(historico) == 1
            cursor.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema=current_schema()")
            tabelas_antes = cursor.fetchone()[0]
            novas = [m for m in migrations if "0067" < m.version <= "0070"]
            assert [m.version for m in novas] == ["0068", "0069", "0070"]
            for migration in novas:
                cursor.execute(migration.sql)
            esperados = [(*row[:-1], "em_revisao" if row[-1] == "devolvido" else row[-1]) for row in antes]
            assert formularios() == esperados
            assert fingerprints(conn, esperado, schema=nome_esquema) == esperado
            assert historico_devolucoes(conn, migrado=True) == historico
            cursor.execute("SELECT alteracoes_json FROM formularios_edicoes")
            registro, = cursor.fetchall()
            assert json.loads(registro[0])["devolucao_anterior"]["motivo"] == "Conferir"
            cursor.execute("SELECT count(*) FROM campo_acompanhamento")
            assert cursor.fetchone()[0] == 0
            cursor.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema=current_schema()")
            tabelas_depois = cursor.fetchone()[0]
            assert tabelas_depois == tabelas_antes + 2
            cursor.execute("SELECT indexname FROM pg_indexes WHERE schemaname=current_schema()")
            assert "idx_formularios_recebimentos" in {row[0] for row in cursor.fetchall()}
            cursor.execute("""INSERT INTO campo_acompanhamento
                (id_usuario,setor,comunicado_em,versao,pendentes,rascunhos)
                VALUES (%s,'endemias','2026-12-27T10:00:00-03:00','2.67.0',3,1)""", (uid,))
            cursor.execute("""INSERT INTO campo_push_aparelhos
                (id_usuario,sessao_hash,senha_vinculo,endpoint,inscrito_em)
                VALUES (%s,'teste','teste','primeiro','2026-12-27')""", (uid,))
            anterior = fingerprints(conn, schema=nome_esquema)
            aparelhos = next(m for m in migrations if m.version == "0071")
            cursor.execute(aparelhos.sql)
            assert fingerprints(conn, anterior, schema=nome_esquema) == anterior
            cursor.execute("""INSERT INTO campo_push_aparelhos
                (id_usuario,sessao_hash,senha_vinculo,endpoint,inscrito_em,destino)
                VALUES (%s,'teste','teste','segundo','2026-12-27','segundo')""", (uid,))
            cursor.execute("SELECT count(*) FROM campo_push_aparelhos")
            assert cursor.fetchone()[0] == 2
            novas.append(aparelhos)
            return {"migracoes": [m.version for m in novas], "formularios_preservados": len(antes),
                    "tabelas_antes": tabelas_antes, "tabelas_depois": tabelas_depois}
    finally:
        conn.rollback()
        conn.close()


if __name__ == "__main__":
    print(json.dumps(conferir(), ensure_ascii=False))
