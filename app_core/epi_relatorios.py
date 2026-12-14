"""Uma matriz comum para PDF e Excel, com os valores históricos da entrega."""

from collections import Counter
from datetime import datetime
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from flask import send_file
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, LongTable, Paragraph, Spacer


from app_core.epi import formatar_data as data


def matriz(rows, rel, p):
    if rel == 4:
        return [
            "Material",
            "Categoria",
            "Descrição",
            "Tamanho",
            "Unidade",
            "CA",
            "Orientações",
        ], [
            [
                m[k]
                for k in (
                    "nome",
                    "categoria",
                    "descricao",
                    "tamanho",
                    "unidade",
                    "ca",
                    "orientacoes",
                )
            ]
            for m in rows
        ]
    if rel in (1, 2, 3):
        grupos = Counter()
        for r in rows:
            for i in r["itens"]:
                servidor = (r["nome"], r["matricula"], r["conta"]) if rel == 2 else ()
                grupos[servidor + (i["nome"], i["tamanho"], i["unidade"])] += (
                    1 if rel == 3 else i["quantidade"]
                )
        cab = (["Servidor", "Matrícula", "Conta"] if rel == 2 else []) + [
            "Material",
            "Tamanho",
            "Unidade",
            "Retiradas" if rel == 3 else "Quantidade",
        ]
        return cab, [
            list(k) + [v]
            for k, v in (grupos.most_common() if rel == 3 else sorted(grupos.items()))
        ]
    cab = [
        "Retirada",
        "Quant.",
        "Und.",
        "Descrição do equipamento",
        "Nº CA",
        "Confirmação eletrônica",
        "Situação",
    ]
    if not p:
        cab.insert(1, "Servidor")
    linhas = []
    for r in rows:
        status = "Confirmado"
        if r["anulada"]:
            status = f"Anulado em {data(r['anulada'])} por {r['gestor']} (#{r['autor']}) · {r['motivo']} · {r['justificativa']}"
        for i in r["itens"]:
            descricao = " · ".join(
                filter(None, [i["nome"], i["tamanho"], i["descricao"]])
            )
            linha = [
                data(r["dia"]),
                i["quantidade"],
                i["unidade"],
                descricao,
                i["ca"],
                f"{r['numero']} · {data(r['confirmado'])} · {r['conta']} (#{r['uid']}) · Termo {r['versao']}",
                status,
            ]
            if not p:
                linha.insert(1, r["nome"] + " · " + r["matricula"])
            linhas.append(linha)
    return cab, linhas


def excel(buf, titulo, cab, linhas, notas):
    wb = Workbook()

    def folha(ws, headers, values):
        ws.append(headers)
        for row in values:
            ws.append(row)
        for idx, col in enumerate(ws.columns, 1):
            ws.column_dimensions[get_column_letter(idx)].width = min(
                65, max(14, max(len(str(c.value)) for c in col) + 3)
            )
            for c in col:
                if isinstance(c.value, str):
                    c.data_type = "s"
                c.alignment = Alignment(vertical="top", wrap_text=True)
                if c.row == 1:
                    c.font = Font(bold=True, color="FFFFFF")
                    c.fill = PatternFill("solid", fgColor="153E73")
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions

    wb.active.title = "Dados"
    folha(wb.active, cab, linhas)
    folha(wb.create_sheet("Identificação"), [titulo], [[s] for s in notas])
    wb.save(buf)


def pdf(buf, titulo, cab, linhas, notas, emissao):
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        topMargin=79,
        bottomMargin=42,
        leftMargin=33,
        rightMargin=33,
        title=titulo,
    )
    w, h = doc.pagesize
    azul = "#153e73"

    def pagina(c, d):
        c.drawImage(
            str(Path(__file__).resolve().parents[1] / "static/img/logo_prefeitura.png"),
            33,
            h - 64,
            76,
            46,
            preserveAspectRatio=True,
            mask="auto",
        )
        c.setFillColor(colors.HexColor(azul))
        c.setFont("Helvetica-Bold", 10)
        c.drawString(
            120,
            h - 32,
            "PREFEITURA MUNICIPAL DE ALMIRANTE TAMANDARÉ   /   SETOR DE ENDEMIAS",
        )
        c.setFont("Helvetica-Bold", 16)
        c.drawString(120, h - 54, titulo)
        c.setFont("Helvetica", 8)
        c.drawString(39, 24, "VSATT   ·   Emitido em " + emissao)
        c.drawRightString(w - 39, 24, "Página " + str(d.page))

    normal = ParagraphStyle(
        "celula", fontSize=8.5, leading=11, textColor=colors.HexColor("#203958")
    )
    header = ParagraphStyle(
        "cabecalho", parent=normal, fontName="Helvetica-Bold", textColor=colors.white
    )

    def par(t, style=normal):
        return Paragraph(escape(str(t or "—")).replace("\n", "<br/>"), style)

    story = []
    for s in notas:
        story.extend([par(s), Spacer(1, 8)])
    pesos = {
        "Descrição do equipamento": 3.6,
        "Confirmação eletrônica": 2.9,
        "Situação": 2.3,
        "Servidor": 2,
        "Material": 2,
        "Quant.": 0.85,
        "Nº CA": 0.85,
        "Orientações": 3,
        "Descrição": 3,
    }
    larguras = [pesos.get(k, 1.2) for k in cab]
    valores = [[par(k, header) for k in cab]] + [
        [par(v) for v in row] for row in linhas
    ]
    tabela = LongTable(
        valores,
        colWidths=[(doc.width - 12) * v / sum(larguras) for v in larguras],
        repeatRows=1,
        splitInRow=1,
        style=[
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(azul)),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            (
                "ROWBACKGROUNDS",
                (0, 1),
                (-1, -1),
                [colors.white, colors.HexColor("#f0f5fa")],
            ),
            ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#b6c9d9")),
            ("TOPPADDING", (0, 0), (-1, -1), 7),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ],
    )
    story.append(tabela)
    if not linhas:
        story.append(par("Nenhum registro encontrado."))
    doc.build(story, onFirstPage=pagina, onLaterPages=pagina)


def documento(formato, titulo, rows, rel, p, f):
    emissao = datetime.now().strftime("%d/%m/%Y às %H:%M")
    notas = []
    if p:
        notas.append(
            f"Servidor: {p['nome']}   |   Matrícula: {p['matricula'] or '—'}   |   Função: {p['cargo'] or '—'}   |   Admissão: {data(p['admissao'])}   |   Desligamento: {data(p['saida'])}"
        )
        if rel == 0:
            for v, t in dict.fromkeys((r["versao"], r["termo"]) for r in rows):
                notas.append(
                    "Termo de recebimento e responsabilidade · "
                    + v
                    + "\n"
                    + t.replace("\n\n", " ")
                )
    rotulos = {
        "inicio": "De",
        "fim": "Até",
        "nome": "Servidor",
        "matricula": "Matrícula",
        "material": "Material",
        "categoria": "Categoria",
        "numero": "Nº",
        "situacao": "Situação",
    }
    filtros = [
        rotulos[k] + " " + (data(f[k]) if k in ("inicio", "fim") else f[k])
        for k in rotulos
        if f.get(k)
        and (rel != 4 or k in ("material", "categoria"))
        and (k != "situacao" or rel == 0)
    ]
    if filtros:
        notas.append("Filtros · " + "   |   ".join(filtros))
    cab, linhas = matriz(rows, rel, p)
    buf = BytesIO()
    if formato == "pdf":
        pdf(buf, titulo, cab, linhas, notas, emissao)
    else:
        excel(buf, titulo, cab, linhas, notas + ["Emitido em " + emissao])
    buf.seek(0)
    return send_file(
        buf, download_name="equipamentos." + formato, as_attachment=formato != "pdf"
    )
