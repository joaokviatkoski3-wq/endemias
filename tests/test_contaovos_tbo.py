import os
import sqlite3
import tempfile
import unittest

from app_core import contaovos_tbo


class GruposTboTest(unittest.TestCase):
    def test_recorte_agrupamento_e_status_sem_alterar_visitas(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "teste.db")
            conn = sqlite3.connect(path)
            conn.execute("""CREATE TABLE visitas (
                id_visita TEXT PRIMARY KEY, data TEXT, id_localidade INTEGER,
                localidade TEXT, quarteirao INTEGER, tipo TEXT, CONTAOVOS_STATUS INTEGER
            )""")
            rows = [
                ('anterior', '2026-11-30', 1, 'A', 10, 'TBO', 0),
                ('a', '2026-12-01', 1, 'A', 10, 'TBO', 0),
                ('b', '2026-12-01', 1, 'A antiga', 10, 'TBO', 1),
                ('c', '2026-12-01', 2, 'B', 10, 'TBO', None),
                ('d', '2026-12-02', 1, 'A', 10, 'TBO', 0),
                ('outro', '2026-12-01', 1, 'A', 10, 'TB', 0),
            ]
            conn.executemany('INSERT INTO visitas VALUES (?,?,?,?,?,?,?)', rows)
            conn.commit()
            conn.close()

            result = contaovos_tbo.grupos(path)
            self.assertEqual(len(result), 3)
            self.assertEqual((result[0]['visitas'], result[0]['pendentes'], result[0]['sem_status']), (2, 1, 0))
            self.assertEqual((result[1]['id_localidade'], result[1]['sem_status']), (2, 1))
            conn = sqlite3.connect(path)
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM visitas').fetchone()[0], len(rows))
            self.assertEqual(conn.execute("SELECT CONTAOVOS_STATUS FROM visitas WHERE id_visita='a'").fetchone()[0], 0)
            conn.close()


if __name__ == '__main__':
    unittest.main()
