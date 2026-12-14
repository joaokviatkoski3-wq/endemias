import io
import logging
from datetime import datetime
from pathlib import Path
from threading import Lock

import pymupdf

import openpyxl
from flask import Blueprint, jsonify, render_template, request, send_file
from openpyxl.styles import Alignment, Font, PatternFill

from app_core import audit
from app_core import auth as auth_core
from app_core import blueprint_helpers as bh
from app_core.excel import excel_safe
from app_core import pontos_estrategicos as pe_core
from app_core import sispncd


bp = Blueprint("pontos_estrategicos", __name__)
login_required = auth_core.login_required


def get_db():
    return bh.get_db()


def usuario_atual():
    return auth_core.usuario_atual(bh.q1)


def nivel_min(nivel):
    return auth_core.nivel_min(nivel, usuario_atual)


@bp.route("/pontos-estrategicos")
@login_required
def page():
    default_ano, default_semana = sispncd.epidemiological_week_for_date(datetime.now().date())
    return render_template(
        "pontos_estrategicos.html",
        opcoes=pe_core.opcoes(bh.db_target()),
        default_ano=default_ano,
        default_semana=default_semana,
    )


_termo_lock = Lock()


def _pdf_termo_bri(pe, emissao, agendada, periodo):
    modelo = Path(__file__).resolve().parents[1] / "templates" / "pe_termo_bri.pdf"
    endereco = ", ".join(str(v) for v in (
        pe.get("logradouro_exibicao") or pe.get("logradouro"), pe.get("numero")
    ) if v is not None and str(v).strip())
    with _termo_lock, pymupdf.open(modelo) as documento:
        pagina = documento[0]

        def linha(y, texto, tamanho=11.2, fonte="helv", alinhar="esquerda"):
            texto = " ".join(texto.split())
            largura = pymupdf.get_text_length(texto, fontname=fonte, fontsize=1)
            tamanho = min(tamanho, 509 / max(1, largura))
            sobra = 509 - largura * tamanho
            x = 43 + {"esquerda": 0, "direita": sobra, "centro": sobra / 2}[alinhar]
            pagina.insert_text((x, y), texto, fontname=fonte, fontsize=tamanho)

        nome = pe.get("nome") or pe.get("razao_social") or pe.get("codigo_pe")
        localidade = pe.get("localidade") or "não informada"
        quadra = pe.get("quarteirao")
        linha(165, f"Almirante Tamandaré, {emissao}.", alinhar="direita")
        linha(191, "Ao responsável pelo estabelecimento")
        linha(210, nome, 13, "hebo")
        linha(228, endereco or "Endereço não cadastrado")
        linha(245, f"Localidade {localidade}  ·  Quarteirão {quadra if quadra is not None else 'não informado'}")
        linha(452, f"O tratamento está agendado para {agendada}, no período da {periodo}.",
              11.2, "hebo", "centro")
        return io.BytesIO(documento.tobytes(deflate=True))


@bp.get("/pontos-estrategicos/<int:id_pe>/termo-bri")
@login_required
def termo_bri(id_pe):
    try:
        agendada = datetime.strptime(request.args.get("data", ""), "%Y-%m-%d")
    except ValueError:
        return "Informe uma data de aplicação válida.", 400
    periodo = {"manha": "manhã", "tarde": "tarde"}.get(request.args.get("periodo", "manha"))
    if not periodo:
        return "Período inválido.", 400
    pe = pe_core.obter(bh.db_target(), id_pe)
    if not pe:
        return "Ponto estratégico não encontrado.", 404
    hoje = datetime.now()
    meses = ("janeiro", "fevereiro", "março", "abril", "maio", "junho",
             "julho", "agosto", "setembro", "outubro", "novembro", "dezembro")
    def por_extenso(dia):
        return f"{dia.day} de {meses[dia.month - 1]} de {dia.year}"

    arquivo = _pdf_termo_bri(pe, por_extenso(hoje), por_extenso(agendada), periodo)
    return send_file(arquivo, mimetype="application/pdf",
                     download_name=f"Termo-BRI-{id_pe}-{agendada:%Y-%m-%d}.pdf")


@bp.route("/api/pontos-estrategicos")
@login_required
def api_listar():
    try:
        filtros = _filtros()
    except sispncd.ValidationError as exc:
        return jsonify({"erro": str(exc)}), 400
    return jsonify(pe_core.listar(bh.db_target(), filtros))


@bp.route("/api/pontos-estrategicos/exportar")
@login_required
def api_exportar():
    try:
        filtros = _filtros()
    except sispncd.ValidationError as exc:
        return jsonify({"erro": str(exc)}), 400
    try:
        dados = pe_core.listar(bh.db_target(), filtros, limite=None)
        registros = dados.get("registros") or []
        formato = (request.args.get("formato") or "xlsx").lower()
        if formato == "pdf":
            return render_template(
                "pontos_estrategicos_pdf.html",
                registros=registros,
                totais=dados.get("totais") or {},
                filtros=_filtros_legiveis(filtros),
                now=datetime.now().strftime("%d/%m/%Y %H:%M"),
            )
        return _gerar_xlsx(registros)
    except Exception:
        logging.exception("Erro em api_exportar pontos estrategicos")
        return jsonify({"erro": "Erro interno. Verifique endemias.log"}), 500


@bp.route("/api/pontos-estrategicos/opcoes")
@login_required
def api_opcoes():
    return jsonify(pe_core.opcoes(bh.db_target()))


@bp.route("/api/pontos-estrategicos/<int:id_pe>")
@login_required
def api_obter(id_pe):
    registro = pe_core.obter(bh.db_target(), id_pe)
    if not registro:
        return jsonify({"erro": "Ponto estrategico nao encontrado."}), 404
    return jsonify(registro)


@bp.route("/api/pontos-estrategicos", methods=["POST"])
@login_required
@nivel_min("operador")
def api_criar():
    payload = request.get_json(silent=True) or {}
    if not _payload_valido(payload):
        return jsonify({"erro": "Informe ao menos o nome/local do PE."}), 400
    try:
        criado = pe_core.salvar(bh.db_target(), payload)
    except pe_core.DataValidationError as exc:
        return jsonify({"erro": str(exc)}), 400
    audit.registrar_evento(
        get_db,
        "pe_criado",
        entidade="pontos_estrategicos",
        detalhes={"nome": payload.get("nome"), "localidade": payload.get("localidade")},
    )
    return jsonify({"ok": bool(criado)})


@bp.route("/api/pontos-estrategicos/<int:id_pe>", methods=["POST"])
@login_required
@nivel_min("operador")
def api_atualizar(id_pe):
    payload = request.get_json(silent=True) or {}
    if not _payload_valido(payload):
        return jsonify({"erro": "Informe ao menos o nome/local do PE."}), 400
    try:
        atualizado = pe_core.salvar(bh.db_target(), payload, id_pe=id_pe)
    except pe_core.DataValidationError as exc:
        return jsonify({"erro": str(exc)}), 400
    if not atualizado:
        return jsonify({"erro": "Ponto estrategico nao encontrado."}), 404
    audit.registrar_evento(
        get_db,
        "pe_atualizado",
        entidade="pontos_estrategicos",
        entidade_id=id_pe,
        detalhes={"nome": payload.get("nome"), "localidade": payload.get("localidade")},
    )
    return jsonify({"ok": True})


@bp.route("/api/pontos-estrategicos/<int:id_pe>/situacao", methods=["POST"])
@login_required
@nivel_min("operador")
def api_situacao(id_pe):
    payload = request.get_json(silent=True) or {}
    try:
        situacao = int(payload.get("situacao", 1))
    except (TypeError, ValueError):
        return jsonify({"erro": "Situacao invalida."}), 400
    if situacao not in (0, 1):
        return jsonify({"erro": "Situacao invalida."}), 400
    atualizado = pe_core.definir_situacao(
        bh.db_target(), id_pe, situacao
    )
    if not atualizado:
        return jsonify({"erro": "Ponto estrategico nao encontrado."}), 404
    audit.registrar_evento(
        get_db,
        "pe_situacao",
        entidade="pontos_estrategicos",
        entidade_id=id_pe,
        detalhes={"situacao": situacao},
    )
    return jsonify({"ok": True})


@bp.route("/api/pontos-estrategicos/aliases")
@login_required
def api_aliases_listar():
    try:
        codigo_pe = request.args.get("codigo_pe", "").strip() or None
        return jsonify({"aliases": pe_core.listar_aliases(bh.db_target(), codigo_pe)})
    except Exception:
        logging.exception("Erro em api_aliases_listar")
        return jsonify({"erro": "Erro interno. Verifique endemias.log"}), 500


@bp.route("/api/pontos-estrategicos/aliases", methods=["POST"])
@login_required
@nivel_min("operador")
def api_aliases_criar():
    payload = request.get_json(silent=True) or {}
    try:
        pe_core.salvar_alias_manual(
            bh.db_target(),
            payload.get("codigo_pe"),
            payload.get("alias"),
            payload.get("localidade"),
        )
    except ValueError as exc:
        return jsonify({"erro": str(exc)}), 400
    audit.registrar_evento(
        get_db,
        "alias_criado",
        entidade="pontos_estrategicos_alias",
        detalhes={"codigo_pe": payload.get("codigo_pe"), "alias": payload.get("alias")},
    )
    return jsonify({"ok": True})


@bp.route("/api/pontos-estrategicos/aliases/<int:id_alias>", methods=["POST"])
@login_required
@nivel_min("operador")
def api_aliases_editar(id_alias):
    payload = request.get_json(silent=True) or {}
    try:
        pe_core.salvar_alias_manual(
            bh.db_target(),
            payload.get("codigo_pe"),
            payload.get("alias"),
            payload.get("localidade"),
            id_alias=id_alias,
        )
    except ValueError as exc:
        return jsonify({"erro": str(exc)}), 400
    audit.registrar_evento(
        get_db,
        "alias_editado",
        entidade="pontos_estrategicos_alias",
        entidade_id=id_alias,
        detalhes={"codigo_pe": payload.get("codigo_pe"), "alias": payload.get("alias")},
    )
    return jsonify({"ok": True})


@bp.route("/api/pontos-estrategicos/aliases/<int:id_alias>", methods=["DELETE"])
@login_required
@nivel_min("operador")
def api_aliases_excluir(id_alias):
    try:
        pe_core.excluir_alias_manual(bh.db_target(), id_alias)
    except ValueError as exc:
        return jsonify({"erro": str(exc)}), 400
    audit.registrar_evento(
        get_db,
        "alias_excluido",
        entidade="pontos_estrategicos_alias",
        entidade_id=id_alias,
    )
    return jsonify({"ok": True})


@bp.route("/api/pontos-estrategicos/aliases/<int:id_alias>/ativo", methods=["POST"])
@login_required
@nivel_min("operador")
def api_aliases_alternar(id_alias):
    payload = request.get_json(silent=True) or {}
    ativo = payload.get("ativo") in (True, 1, "1")
    try:
        pe_core.alternar_alias_manual(bh.db_target(), id_alias, ativo)
    except ValueError as exc:
        return jsonify({"erro": str(exc)}), 400
    return jsonify({"ok": True})


def _filtros():
    filtros = {
        "situacao": request.args.get("situacao", ""),
        "localidade": request.args.get("localidade", ""),
        "tipo": request.args.get("tipo", ""),
        "atrasados": request.args.get("atrasados", ""),
        "pendencias": request.args.get("pendencias", ""),
        "pendentes_periodo": request.args.get("pendentes_periodo", ""),
        "pendencias_cadastro": [
            codigo for codigo in request.args.getlist("pendencia")
            if codigo in pe_core.PENDENCIAS_POR_CODIGO
        ],
        "busca": request.args.get("busca", "").strip(),
    }
    ano = request.args.get("ano", "").strip()
    semana = request.args.get("semana", "").strip()
    if ano and semana:
        inicio, fim = sispncd.epidemiological_week_range(ano, semana)
        filtros["ano"] = int(ano)
        filtros["semana"] = int(semana)
        filtros["periodo_inicio"] = inicio
        filtros["periodo_fim"] = fim
    return filtros


def _filtros_legiveis(filtros):
    partes = []
    if filtros.get("busca"):
        partes.append(f"Pesquisa: {filtros['busca']}")
    if filtros.get("localidade"):
        partes.append(f"Localidade: {filtros['localidade']}")
    if filtros.get("tipo"):
        partes.append(f"Tipo: {filtros['tipo']}")
    if filtros.get("situacao") == "1":
        partes.append("Situacao: Ativos")
    elif filtros.get("situacao") == "0":
        partes.append("Situacao: Inativos")
    if filtros.get("atrasados"):
        partes.append("Revisao: Atrasados")
    if filtros.get("pendencias"):
        partes.append("Revisao: Com pendencia")
    if filtros.get("ano") and filtros.get("semana"):
        partes.append(f"Semana epidemiologica: {filtros['semana']}/{filtros['ano']}")
    if filtros.get("pendentes_periodo"):
        partes.append("Somente pendentes na semana")
    marcadas = [
        pe_core.PENDENCIAS_POR_CODIGO[codigo][0]
        for codigo in (filtros.get("pendencias_cadastro") or [])
        if codigo in pe_core.PENDENCIAS_POR_CODIGO
    ]
    if marcadas:
        partes.append("Pendencias: " + ", ".join(marcadas))
    return partes or ["Todos os registros"]


def _valor(row, chave, padrao=""):
    value = row.get(chave)
    return padrao if value is None else value


def _pendencias(row):
    itens = []
    if row.get("visita_atrasada"):
        itens.append("visita atrasada")
    itens.extend(row.get("pendencias_cadastro") or [])
    return ", ".join(itens)


def _gerar_xlsx(registros):
    cabecalho = [
        "Codigo", "Local", "Localidade", "Quarteirao", "Logradouro", "Numero",
        "Tipo", "Situacao", "Telefone", "CNPJ", "Razao social", "Latitude",
        "Longitude", "Data inclusao", "Data desativacao", "Ultima PE",
        "Dias sem visita", "Total visitas PE", "Ultimo BRI", "Total BRI",
        "Focos", "Semana selecionada", "Pendencias", "Observacoes",
    ]
    campos = [
        "codigo_pe", "nome", "localidade", "quarteirao", "logradouro_exibicao", "numero",
        "tipo", "situacao_label", "telefone", "cnpj", "razao_social", "latitude",
        "longitude", "data_inclusao", "data_desativacao", "ultima_visita_pe",
        "dias_sem_visita", "visitas_pe_total", "ultimo_bri", "bri_total",
        "focos_total", "status_periodo_label", "pendencias", "observacoes",
    ]

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Pontos Estrategicos"
    fill = PatternFill("solid", fgColor="166534")
    for ci, col in enumerate(cabecalho, 1):
        cell = ws.cell(1, ci, col)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = fill
        cell.alignment = Alignment(horizontal="center")

    for ri, row in enumerate(registros, 2):
        linha = dict(row)
        linha["situacao_label"] = "Ativo" if int(linha.get("situacao") or 0) == 1 else "Inativo"
        linha["pendencias"] = _pendencias(linha)
        visitado = linha.get("visitado_periodo_selecionado")
        linha["status_periodo_label"] = (
            "" if visitado is None else ("Feito" if visitado else "Pendente")
        )
        for ci, campo in enumerate(campos, 1):
            ws.cell(ri, ci, excel_safe(_valor(linha, campo)))

    for col in ws.columns:
        width = max((len(str(cell.value or "")) for cell in col), default=8)
        ws.column_dimensions[col[0].column_letter].width = min(width + 2, 42)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(
        buf,
        as_attachment=True,
        download_name=f"pontos_estrategicos_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


def _payload_valido(payload):
    return bool(str(payload.get("nome") or "").strip())
