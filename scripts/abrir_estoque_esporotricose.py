"""Valida e aplica a abertura física com entregas conferidas individualmente."""

import argparse
from collections import Counter
from contextlib import closing
from datetime import date, datetime
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app_core import db, esporotricose as core
from scripts.reconciliar_entregas_zoomed import TABLES, signatures, snapshot


def _quantidade(valor, minimo=0):
    if type(valor) is not int or not minimo <= valor <= 2_147_483_647:
        raise ValueError("Quantidade fora do intervalo permitido.")
    return valor


def conferir(plano, dados):
    corte = datetime.fromisoformat(plano["corte"])
    if corte.utcoffset() is None or not plano["responsavel"].strip():
        raise ValueError("Informe o corte com fuso horário e o responsável pela contagem.")
    if set(plano["saldos"]) != set(core.FONTES_MEDICACAO):
        raise ValueError("Informe o saldo físico de Município e SESA.")
    for quantidade in plano["saldos"].values():
        _quantidade(quantidade)
    if plano["assinaturas_vsatt"] != signatures(dados):
        raise ValueError("Os registros do VSATT mudaram desde a conferência. Atualize a prévia.")

    grupos = Counter()
    totais = Counter()
    referencias = set()
    ids_vsatt = set()
    receitas = {row["id_receita"] for row in dados["receitas"]}
    entregas = {row["id_entrega"]: row for row in dados["entregas"]}
    for linha in plano["entregas"]:
        referencia = linha["referencia"].strip()
        fonte = linha["fonte"]
        dia = date.fromisoformat(linha["data"])
        quantidade = _quantidade(linha["quantidade"], minimo=1)
        id_receita = linha["id_receita"]
        if not referencia or referencia in referencias or fonte not in core.FONTES_MEDICACAO:
            raise ValueError("Há referência duplicada ou fonte inválida no ZooMed.")
        if dia > corte.date() or id_receita not in receitas:
            raise ValueError("Há entrega fora do corte ou sem receita VSATT conferida.")
        referencias.add(referencia)
        id_entrega = linha.get("id_entrega")
        if id_entrega is not None:
            if id_entrega in ids_vsatt or id_entrega not in entregas or entregas[id_entrega]["id_receita"] != id_receita:
                raise ValueError("Há uma correspondência VSATT duplicada ou incoerente.")
            ids_vsatt.add(id_entrega)
        grupos[fonte] += 1
        totais[fonte] += quantidade
    conferido = {fonte: {"registros": grupos[fonte], "capsulas": totais[fonte]} for fonte in core.FONTES_MEDICACAO}
    if conferido != plano["totais_zoomed"]:
        raise ValueError("As linhas conferidas divergem dos totais do relatório ZooMed.")
    return {"saldos": plano["saldos"], "historico_zoomed": conferido,
            "entregas_arquivadas": len(entregas) - len(ids_vsatt),
            "movimentos_arquivados": len(dados["estoque"])}


def abrir(conn, plano, plano_sha256, *, aplicar=False):
    if aplicar:
        if conn.backend == "postgresql":
            conn.execute("SET LOCAL lock_timeout = '5s'")
            conn.execute("""LOCK TABLE esporotricose_doentes_entregas, esporotricose_estoque_medicacao,
                                       esporotricose_doentes_receitas, esporotricose_doentes_animais,
                                       esporotricose_doentes_anexos, esporotricose_estoque_abertura
                            IN SHARE ROW EXCLUSIVE MODE""")
        else:
            conn.execute("BEGIN IMMEDIATE")
    aberturas = conn.execute("SELECT plano_sha256 FROM esporotricose_estoque_abertura").fetchall()
    if aberturas:
        if len(aberturas) == len(core.FONTES_MEDICACAO) and all(r[0] == plano_sha256 for r in aberturas):
            return {"estado": "ja_aplicado"}
        raise ValueError("Há outra abertura registrada.")
    dados = snapshot(conn)
    resultado = conferir(plano, dados)
    if not aplicar:
        return {"estado": "validado", **resultado}

    oficiais = {linha["id_entrega"] for linha in plano["entregas"] if linha.get("id_entrega") is not None}
    remover = [(row["id_entrega"],) for row in dados["entregas"] if row["id_entrega"] not in oficiais]
    if remover:
        conn.executemany("DELETE FROM esporotricose_doentes_entregas WHERE id_entrega=?", remover)
    for linha in plano["entregas"]:
        campos = (linha["quantidade"], linha["data"], linha["fonte"])
        if linha.get("id_entrega") is not None:
            conn.execute(
                """UPDATE esporotricose_doentes_entregas
                      SET quantidade=?, data_entrega=?, fonte_medicacao=?, baixa_zoomed='Sim',
                          estoque_novo=0, baixa_confirmada_por=NULL, baixa_confirmada_em=NULL WHERE id_entrega=?""",
                (*campos, linha["id_entrega"]),
            )
        else:
            conn.execute(
                """INSERT INTO esporotricose_doentes_entregas
                          (quantidade, data_entrega, fonte_medicacao, baixa_zoomed, id_receita, criado_em)
                   VALUES (?, ?, ?, 'Sim', ?, ?)""",
                (*campos, linha["id_receita"], plano["corte"]),
            )
    conn.execute("DELETE FROM esporotricose_estoque_medicacao")
    conn.executemany(
        """INSERT INTO esporotricose_estoque_abertura
                      (fonte_medicacao, quantidade, corte, responsavel, referencia_zoomed, plano_sha256)
           VALUES (?, ?, ?, ?, ?, ?)""",
        [(fonte, quantidade, plano["corte"], plano["responsavel"], plano["zoomed_sha256"], plano_sha256)
         for fonte, quantidade in plano["saldos"].items()],
    )
    depois = snapshot(conn)
    metricas = Counter((row["fonte_medicacao"], str(row["data_entrega"]), row["quantidade"], row["id_receita"])
                       for row in depois["entregas"] if row["baixa_zoomed"] == "Sim" and row["estoque_novo"] == 0)
    esperado = Counter((linha["fonte"], linha["data"], linha["quantidade"], linha["id_receita"])
                       for linha in plano["entregas"])
    if (metricas != esperado or len(depois["entregas"]) != len(plano["entregas"]) or depois["estoque"] or
            any(depois[chave] != dados[chave] for chave in ("animais", "receitas", "anexos"))):
        raise RuntimeError("A verificação da abertura falhou. A transação será revertida.")
    return {"estado": "aplicado", **resultado}


def _sha256(path):
    with path.open("rb") as arquivo:
        return hashlib.file_digest(arquivo, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", default="endemias_teste")
    parser.add_argument("--inventario", action="store_true")
    parser.add_argument("--plano", type=Path)
    parser.add_argument("--origem-zoomed", type=Path)
    parser.add_argument("--aplicar", action="store_true")
    parser.add_argument("--confirmar-banco")
    parser.add_argument("--backup", type=Path)
    parser.add_argument("--pg-restore", default=shutil.which("pg_restore"))
    args = parser.parse_args()
    if not args.inventario and not (args.plano and args.origem_zoomed):
        parser.error("Informe plano e origem ZooMed ou solicite o inventário.")
    if args.aplicar and (args.inventario or args.confirmar_banco != args.database or not args.backup or not args.pg_restore):
        parser.error("Para aplicar, confirme o banco e informe o backup e o pg_restore.")

    try:
        with closing(db.connect(db.DatabaseTarget("postgresql", args.database))) as conn, conn:
            if not args.aplicar:
                conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            if args.inventario:
                dados = snapshot(conn)
                resultado = {"assinaturas_vsatt": signatures(dados), "registros": {k: len(v) for k, v in dados.items()}}
            else:
                plano = json.loads(args.plano.read_text(encoding="utf-8-sig"))
                if _sha256(args.origem_zoomed) != plano["zoomed_sha256"]:
                    raise ValueError("O arquivo ZooMed diverge da origem conferida.")
                if args.aplicar:
                    backup = args.backup.resolve(strict=True)
                    if backup.is_relative_to(ROOT) or backup.is_relative_to(Path("C:/endemias").resolve()):
                        raise ValueError("O backup deve estar fora dos diretórios do sistema.")
                    if _sha256(backup) != plano["backup_sha256"]:
                        raise ValueError("O backup diverge da cópia conferida.")
                    catalogo = subprocess.run(
                        [args.pg_restore, "--list", str(backup)], check=True, capture_output=True,
                    ).stdout
                    if any(f"TABLE DATA public {tabela} ".encode() not in catalogo for tabela in TABLES.values()):
                        raise ValueError("O backup não contém os dados necessários para restaurar o módulo.")
                resultado = abrir(conn, plano, _sha256(args.plano), aplicar=args.aplicar)
        print(json.dumps(resultado, ensure_ascii=False, indent=2))
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
        parser.exit(2, f"Falha na abertura: {exc}\n")


if __name__ == "__main__":
    main()
