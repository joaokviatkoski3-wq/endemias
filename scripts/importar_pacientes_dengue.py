"""Confere o CSV Geral de 2026 e, com --aplicar, carrega no banco indicado."""

import argparse
from collections import Counter
from contextlib import closing
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app_core import db, pacientes_dengue


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    destino = parser.add_mutually_exclusive_group()
    destino.add_argument("--sqlite", type=Path)
    destino.add_argument("--postgresql")
    parser.add_argument("--aplicar", action="store_true")
    args = parser.parse_args()
    if args.aplicar and not (args.sqlite or args.postgresql):
        parser.error("Informe o banco explicitamente para aplicar a carga.")
    try:
        with args.csv.open(encoding="utf-8-sig", newline="") as arquivo:
            registros = pacientes_dengue.ler_geral(arquivo)
        numeros = Counter(item["notificacao"] for item in registros)
        print(f"Registros: {len(registros)} | números distintos: {len(numeros)} | repetidos: {sum(n > 1 for n in numeros.values())}")
        print(f"Fichas com pendências de preenchimento: {sum(bool(r['revisar_importacao']) for r in registros)}")
        if args.aplicar:
            if args.sqlite and args.sqlite.resolve() == Path("C:/endemias/endemias.db").resolve():
                parser.error("O SQLite oficial é um arquivo de rollback. Use um banco de ensaio.")
            target = db.DatabaseTarget("postgresql", args.postgresql) if args.postgresql else str(args.sqlite)
            with closing(db.connect(target)) as conn:
                total = pacientes_dengue.importar(conn, registros)
                conn.commit()
            print(f"Fichas inseridas: {total}")
        return 0
    except Exception as exc:
        # Erros SQL podem trazer dados pessoais na mensagem do servidor.
        print(str(exc) if isinstance(exc, ValueError) else type(exc).__name__, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
