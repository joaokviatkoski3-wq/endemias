"""Ficha de Esporotricose animal para impressão em A4."""

from datetime import date
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Table, TableStyle

from app_core.esporotricose_anexos_pdf import adicionar_anexos


VERDE = HexColor("#176441")
FUNDO = HexColor("#EDF5F0")
LINHA = HexColor("#D5E3DA")
TEXTO = HexColor("#172B22")
MUTED = HexColor("#466256")

CORPO = ParagraphStyle("Ficha corpo", fontName="Helvetica", fontSize=9.5, leading=13, textColor=TEXTO)
TITULO = ParagraphStyle("Ficha título", parent=CORPO, fontName="Helvetica-Bold", fontSize=23,
                        leading=27, textColor=VERDE, spaceAfter=10, keepWithNext=True)
SECAO = ParagraphStyle("Ficha seção", parent=CORPO, fontName="Helvetica-Bold", fontSize=12,
                       leading=16, textColor=VERDE, spaceBefore=12, spaceAfter=5, keepWithNext=True)
RECEITA = ParagraphStyle("Ficha receita", parent=CORPO, fontName="Helvetica-Bold", textColor=VERDE,
                         spaceBefore=8, spaceAfter=4, keepWithNext=True)
CAMPO = ParagraphStyle("Ficha campo", parent=CORPO, spaceBefore=5)
PENDENCIA = ParagraphStyle("Ficha pendência", parent=CAMPO, fontName="Helvetica-Bold",
                           textColor=HexColor("#9C2927"))
CABECALHO_TABELA = ParagraphStyle("Ficha cabeçalho de tabela", parent=CORPO,
                                  fontName="Helvetica-Bold", textColor=white)


def _texto(valor):
    if valor is None or valor == "":
        return "—"
    return escape(str(valor)).replace("\n", "<br/>")


def _data(valor):
    if not valor:
        return None
    try:
        return date.fromisoformat(str(valor)[:10]).strftime("%d/%m/%Y")
    except ValueError:
        return valor


def _campo(rotulo, valor, estilo=CORPO):
    return Paragraph(f'<font color="{MUTED.hexval()}">{rotulo}</font><br/><b>{_texto(valor)}</b>', estilo)


def _grade(linhas):
    return Table([[_campo(rotulo, valor) for rotulo, valor in linha] for linha in linhas],
                 colWidths=["33.33%", "33.33%", "33.34%"], splitInRow=1, style=TableStyle([
                     ("BACKGROUND", (0, 0), (-1, -1), FUNDO),
                     ("BOX", (0, 0), (-1, -1), 0.5, LINHA),
                     ("INNERGRID", (0, 0), (-1, -1), 0.5, LINHA),
                     ("VALIGN", (0, 0), (-1, -1), "TOP"),
                     ("TOPPADDING", (0, 0), (-1, -1), 4),
                     ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                 ]))


def _tabela_entregas(entregas):
    if not entregas:
        return Paragraph("Nenhuma entrega cadastrada.", CAMPO)
    linhas = [[Paragraph(rotulo, CABECALHO_TABELA)
               for rotulo in ("Data da entrega", "Cápsulas", "Fonte", "Baixa ZooMed")]]
    for entrega in entregas:
        baixa = entrega.get("baixa_zoomed")
        situacao = {"Sim": "Confirmada", "Não se aplica": "Não se aplica"}.get(baixa, "Pendente")
        valores = (_data(entrega.get("data_entrega")), entrega.get("quantidade"),
                   entrega.get("fonte_medicacao") or "SESA", situacao)
        linhas.append([Paragraph(_texto(valor), CORPO) for valor in valores])
    return LongTable(linhas, colWidths=["26%", "18%", "26%", "30%"], repeatRows=1, spaceBefore=7, style=TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), VERDE),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [white, FUNDO]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, -1), (-1, -1), 0.5, LINHA),
    ]))


def _conteudo_receita(receita):
    dia = _data(receita.get("data_receita"))
    titulo = f"Receita de {dia}" if dia else "Receita sem data registrada"
    if not receita["pendencia_ativa"]:
        titulo = f"Histórico · {titulo}"
    prescritas = "A definir" if receita["receita_pendente"] else receita.get("capsulas_total")
    restante = receita["capsulas_restantes"] if receita["pendencia_ativa"] and not receita["receita_pendente"] else None
    conteudo = [
        Paragraph(_texto(titulo), RECEITA),
        _grade([
            [("Início dos sintomas", _data(receita.get("inicio_sintomas"))),
             ("Visita VA + veterinário", _data(receita.get("visita_va_veterinario"))),
             ("Cápsulas por dia", str(receita.get("capsulas_por_dia") or 1).replace(".", ","))],
            [("Cápsulas prescritas", prescritas), ("Cápsulas entregues", receita["capsulas_entregues"]),
             ("Cápsulas a entregar", restante)],
        ]),
    ]
    if receita["pendencia_ativa"] and receita["receita_pendente"]:
        conteudo.append(Paragraph(_texto(receita["receita_pendente_rotulo"]), PENDENCIA))
    if receita["capsulas_excedentes"]:
        conteudo.append(_campo("Cápsulas entregues acima do prescrito", receita["capsulas_excedentes"], CAMPO))
    if receita.get("posologia"):
        conteudo.append(_campo("Posologia", receita["posologia"], CAMPO))
    if receita.get("observacoes"):
        conteudo.append(_campo("Observações da receita", receita["observacoes"], CAMPO))
    conteudo.append(_tabela_entregas(receita["entregas"]))
    return conteudo


def _margens(canvas, doc):
    esquerda, direita = doc.leftMargin + 6, A4[0] - doc.rightMargin - 6
    canvas.setFillColor(VERDE)
    canvas.setFont("Helvetica-Bold", 9)
    canvas.drawString(esquerda, A4[1] - 36, "VIGILÂNCIA AMBIENTAL  ·  ESPOROTRICOSE")
    canvas.setStrokeColor(LINHA)
    canvas.line(esquerda, A4[1] - 44, direita, A4[1] - 44)
    canvas.line(esquerda, 40, direita, 40)
    canvas.setFillColor(MUTED)
    canvas.setFont("Helvetica", 8)
    canvas.drawString(esquerda, 27, "VSATT  ·  Ficha do animal")
    canvas.drawRightString(direita, 27, f"Página {doc.page}")


def gerar(animal, *, anexos=()):
    arquivo = BytesIO()
    doc = SimpleDocTemplate(arquivo, pagesize=A4, leftMargin=32, rightMargin=32,
                            topMargin=52, bottomMargin=49, title="Ficha do animal - Esporotricose",
                            author="VSATT - Vigilância Ambiental")
    coordenadas = ", ".join(str(valor) if valor is not None else "—"
                            for valor in (animal.get("latitude"), animal.get("longitude")))
    conteudo = [
        Paragraph(_texto(animal.get("nome")), TITULO),
        Paragraph("Identificação e situação", SECAO),
        _grade([
            [("Espécie", animal.get("especie")), ("Sexo", animal.get("sexo")), ("Situação", animal.get("status"))],
            [("Data da notificação", _data(animal.get("data_notificacao"))),
             ("Pedido ZooMed", animal.get("pedido_zoomed")), ("SINAN", animal.get("sinan"))],
            [("Tutor", animal.get("tutor")), ("Telefone", animal.get("telefone")), ("CPF do tutor", animal.get("cpf"))],
            [("Localidade", animal.get("localidade")), ("Quarteirão", animal.get("quarteirao")),
             ("Endereço", animal.get("endereco"))],
        ]),
    ]
    if animal.get("observacoes_entomologica"):
        conteudo.append(_campo("Observações entomológicas", animal["observacoes_entomologica"], CAMPO))
    for origem in animal["origens_visita"]:
        visita = [f"Visita de {_data(origem.get('data')) or 'data desconhecida'}", origem.get("localidade")]
        if origem.get("quarteirao"):
            visita.append(f"Q. {origem['quarteirao']}")
        visita.append(origem.get("agentes_texto"))
        conteudo.append(_campo("Origem do cadastro", " · ".join(filter(None, visita)), CAMPO))
    conteudo.extend([
        Paragraph("Bloqueio", SECAO),
        _grade([[("Situação do bloqueio", animal.get("bloqueio")),
                 ("Data do bloqueio", _data(animal.get("data_bloqueio"))), ("Coordenadas", coordenadas)]]),
        Paragraph("Receitas e entregas", SECAO),
    ])
    if animal["receitas"]:
        for receita in animal["receitas"]:
            conteudo.extend(_conteudo_receita(receita))
    else:
        conteudo.append(Paragraph("Nenhuma receita cadastrada.", CORPO))
    doc.build(conteudo, onFirstPage=_margens, onLaterPages=_margens)
    arquivo.seek(0)
    return adicionar_anexos(arquivo, anexos) if anexos else arquivo
