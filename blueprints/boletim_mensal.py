import io
from datetime import datetime, date

import openpyxl
from flask import Blueprint, jsonify, render_template, request, send_file
from openpyxl.styles import Alignment, Font, PatternFill

from app_core import auth as auth_core
from app_core import boletim_mensal as boletim_core
from app_core import blueprint_helpers as bh
from app_core import setores
from app_core.excel import excel_safe


bp = Blueprint("boletim_mensal", __name__)
login_required = auth_core.login_required


@bp.errorhandler(ValueError)
def parametro_invalido(exc):
    return jsonify({"erro": str(exc)}), 400


def _dados():
    inicio = request.args.get("inicio")
    fim = request.args.get("fim")
    if not inicio and not fim:
        periodo = boletim_core.periodo_mes(request.args.get("mes", ""))
    else:
        try:
            if not inicio or not fim:
                raise ValueError
            di, df = date.fromisoformat(inicio), date.fromisoformat(fim)
            if di > df or di.isoformat() != inicio or df.isoformat() != fim:
                raise ValueError
        except ValueError:
            raise ValueError("Informe datas válidas, com início anterior ou igual ao fim.") from None
        periodo = {"d_ini": inicio, "d_fim": fim,
                   "ano_mes": f"{inicio}_a_{fim}",
                   "label": f"{di:%d/%m/%Y} a {df:%d/%m/%Y}"}
    linhas = boletim_core.linhas_automaticas(bh.db_target(), periodo)
    if request.args.get("selecao") == "1":
        selecionados = set(request.args.getlist("indicador"))
        for item in linhas:
            item["ativo"] = item["chave"] in selecionados
    return {"periodo": periodo, "linhas": linhas,
            "total": sum(item["quantidade"] for item in linhas if item["ativo"]),
            "gerado_em": datetime.now().isoformat(timespec="seconds")}


@bp.route("/boletim-mensal")
@login_required
def page():
    return render_template("boletim_mensal.html")


@bp.route("/api/boletim-mensal")
@login_required
def api_boletim():
    return jsonify(_dados())


@bp.route("/boletim-mensal/pdf")
@login_required
def pdf():
    dados = _dados()
    return render_template("boletim_mensal_pdf.html", **dados)


@bp.route("/api/boletim-mensal/exportar")
@login_required
def exportar_xlsx():
    dados = _dados()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Boletim de Produção"

    fill_title = PatternFill("solid", fgColor="14532D")
    fill_head = PatternFill("solid", fgColor="B6D7A8")
    fill_total = PatternFill("solid", fgColor="D9EAD3")

    ws.merge_cells("A1:C1")
    ws["A1"] = "PREFEITURA MUNICIPAL DE ALMIRANTE TAMANDARÉ"
    ws["A1"].font = Font(bold=True, color="FFFFFF", size=14)
    ws["A1"].fill = fill_title
    ws["A1"].alignment = Alignment(horizontal="center")
    ws.merge_cells("A2:C2")
    ws["A2"] = ("SECRETARIA MUNICIPAL DE SAÚDE - SETOR DE ENDEMIAS | BOLETIM DE PRODUÇÃO - ENDEMIAS"
                if setores.atual() == 'endemias' else
                "SECRETARIA MUNICIPAL DE SAÚDE - VIGILÂNCIA AMBIENTAL | BOLETIM DE PRODUÇÃO - ARBOVIROSES E ZOONOSES")
    ws["A2"].font = Font(italic=True, color="1A4FBA")
    ws["A2"].alignment = Alignment(horizontal="center")
    ws.merge_cells("A3:C3")
    ws["A3"] = dados["periodo"]["label"]
    ws["A3"].alignment = Alignment(horizontal="center")

    headers = ["Indicador", "Quantidade", "Unidade"]
    for col, header in enumerate(headers, 1):
        cell = ws.cell(5, col, header)
        cell.font = Font(bold=True)
        cell.fill = fill_head
        cell.alignment = Alignment(horizontal="center")

    row_idx = 6
    for item in dados["linhas"]:
        if not item.get("ativo"):
            continue
        ws.cell(row_idx, 1, excel_safe(item["indicador"]))
        ws.cell(row_idx, 2, int(item.get("quantidade") or 0))
        ws.cell(row_idx, 3, excel_safe(item.get("unidade") or ""))
        ws.cell(row_idx, 1).alignment = Alignment(wrap_text=True, vertical="top")
        ws.cell(row_idx, 2).alignment = Alignment(horizontal="right")
        row_idx += 1

    ws.cell(row_idx, 1, "TOTAL")
    ws.cell(row_idx, 2, dados["total"])
    for col in range(1, 4):
        ws.cell(row_idx, col).font = Font(bold=True)
        ws.cell(row_idx, col).fill = fill_total
    ws.column_dimensions["A"].width = 72
    ws.column_dimensions["B"].width = 14
    ws.column_dimensions["C"].width = 16

    bio = io.BytesIO()
    wb.save(bio)
    bio.seek(0)
    nome = f"boletim_producao_{dados['periodo']['ano_mes']}_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"
    return send_file(
        bio,
        as_attachment=True,
        download_name=nome,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
