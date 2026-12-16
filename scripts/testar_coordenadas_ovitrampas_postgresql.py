"""Ensaia coordenadas com tabelas temporárias no banco endemias_teste."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app_core import contaovos_registro, db, postgresql
from scripts.testar_registro_ovitrampas_postgresql import _create_temp_schema, _fetcher


def main():
    raw = postgresql.connect(database="endemias_teste")
    try:
        _create_temp_schema(raw)
        with raw.cursor() as cursor:
            cursor.execute("""CREATE TEMP TABLE ovitrampas_armadilhas (
                ovitrampa_id text PRIMARY KEY, latitude double precision, longitude double precision)""")
            cursor.execute("""CREATE TEMP TABLE ovitrampas_armadilhas_historico (
                ovitrampa_id text, campo text, valor_anterior text, valor_novo text,
                motivo text, agentes text, usuario text, arquivo_origem text, criado_em text)""")
            cursor.execute("INSERT INTO ovitrampas_armadilhas VALUES ('97', NULL, NULL)")
        raw.commit()
        conn = db.PostgreSQLConnection(raw)
        primeiro = contaovos_registro.synchronize(connection=conn, page_fetcher=_fetcher,
                                                   atualizar_coordenadas=True, usuario="ensaio")
        segundo = contaovos_registro.synchronize(connection=conn, page_fetcher=_fetcher,
                                                  atualizar_coordenadas=True, usuario="ensaio")
        row = conn.execute("SELECT latitude, longitude FROM ovitrampas_armadilhas WHERE ovitrampa_id='97'").fetchone()
        historico = conn.execute("SELECT COUNT(*) FROM ovitrampas_armadilhas_historico").fetchone()[0]
        assert (row[0], row[1]) == (-25.31, -49.29)
        assert primeiro['coordenadas']['atualizadas'] == 1
        assert segundo['coordenadas']['inalteradas'] == 1
        assert historico == 2
        print("OK: coordenadas, histórico e repetição em tabelas temporárias de endemias_teste")
    finally:
        raw.close()


if __name__ == '__main__':
    main()
