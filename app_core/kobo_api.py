import json
import os
from collections import Counter
from datetime import datetime
from pathlib import Path
from urllib import error, parse, request
import unicodedata

import pandas as pd

from app_core import agentes as agentes_core
from app_core import normalizadores
from app_core import work_types


DEFAULT_SERVER_URL = "https://kf.kobotoolbox.org"
VISIT_TYPES = ("PE", "TB", "TBO", "PVE", "LIRAA")
EXTRA_TYPES = ("LARVAS", "ESPOROTRICOSE", "BRI", "AMOSTRA_ANIMAIS", "RECOLHIMENTO")
ALL_TYPES = VISIT_TYPES + EXTRA_TYPES
CONFIG_TYPES = ALL_TYPES
TYPE_LABELS = {
    "PE": "Ponto Estratégico",
    "TB": "Tratamento/Bloqueio",
    "TBO": "Ovitrampas",
    "PVE": "Pesquisa Vetorial Especial",
    "LIRAA": "LIRAa",
    "LARVAS": "Resultados de laboratório",
    "ESPOROTRICOSE": "Esporotricose",
    "BRI": "Borrifamento residual",
    "AMOSTRA_ANIMAIS": "Amostra de animais",
    "RECOLHIMENTO": "Recolhimento",
}

TUBE_FIELD_CANDIDATES = [
    "NÃºmero do tubito", "Numero do tubito", "N_mero_do_tubito",
    "num_tubo", "Numero_tubo", "tubo", "tubito",
]
COLLECTION_CODE_CANDIDATES = [
    "CÃ³digo do depÃ³sito", "Codigo do deposito", "C_digo_do_dep_sito",
    "codigo_deposito",
]
COLLECTION_DEPOSIT_CANDIDATES = [
    "DepÃ³sito", "Deposito", "Dep_sito", "tipo_deposito",
]
COLLECTION_ELIMINATED_CANDIDATES = [
    "O DepÃ³sito onde foi feita a coleta foi eliminado?",
    "O Deposito onde foi feita a coleta foi eliminado?",
    "O_Dep_sito_onde_foi_coleta_foi_eliminado",
    "deposito_eliminado",
]
LAB_RESULT_CANDIDATES = {
    "Aegypt Larvas": ["Aegypt Larvas", "Aegypt_Larvas"],
    "Aegypt Pupas": ["Aegypt Pupas", "Aegypt_Pupas"],
    "Aegypt ExÃºvias": ["Aegypt Exuvias", "Aegypt ExÃºvias", "Aegypt_Exuvias", "Aegypt_ExÃºvias", "Aegypt_Ex_vias"],
    "Aegypt Adulto": ["Aegypt Adulto", "Aegypt_Adulto"],
    "Albopictus Larvas": ["Albopictus Larvas", "Albopictus_Larvas"],
    "Albopictus Pupas": ["Albopictus Pupas", "Albopictus_Pupas"],
    "Albopictus ExÃºvias": ["Albopictus Exuvias", "Albopictus ExÃºvias", "Albopictus_Exuvias", "Albopictus_ExÃºvias", "Albopictus_Ex_vias"],
    "Albopictus Adulto": ["Albopictus Adulto", "Albopictus_Adulto"],
    "Outra EspÃ©cie Larvas": ["Outra Especie Larvas", "Outra EspÃ©cie Larvas", "Outra_Especie_Larvas", "Outra_EspÃ©cie_Larvas", "Outra_Esp_cie_Larvas"],
    "Outra EspÃ©cie Pupas": ["Outra Especie Pupas", "Outra EspÃ©cie Pupas", "Outra_Especie_Pupas", "Outra_EspÃ©cie_Pupas", "Outra_Esp_cie_Pupas"],
    "Outra EspÃ©cie ExÃºvias": ["Outra Especie Exuvias", "Outra EspÃ©cie ExÃºvias", "Outra_Especie_Exuvias", "Outra_EspÃ©cie_ExÃºvias", "Outra_Esp_cie_Ex_vias", "Outra_Esp_cie_Exuvias"],
    "Outra EspÃ©cie Adulto": ["Outra Especie Adulto", "Outra EspÃ©cie Adulto", "Outra_Especie_Adulto", "Outra_EspÃ©cie_Adulto", "Outra_Esp_cie_Adulto"],
}


LAB_RESULT_CANDIDATES_BY_NORM = {
    "aegyptexuvias": ["Aegypt Exuvias", "Aegypt_Exuvias", "Aegypt_Ex_vias"],
    "albopictusexuvias": ["Albopictus Exuvias", "Albopictus_Exuvias", "Albopictus_Ex_vias"],
    "outraespecielarvas": ["Outra Especie Larvas", "Outra_Especie_Larvas", "Outra_Esp_cie_Larvas"],
    "outraespeciepupas": ["Outra Especie Pupas", "Outra_Especie_Pupas", "Outra_Esp_cie_Pupas"],
    "outraespecieexuvias": ["Outra Especie Exuvias", "Outra_Especie_Exuvias", "Outra_Esp_cie_Exuvias", "Outra_Esp_cie_Ex_vias"],
    "outraespecieadulto": ["Outra Especie Adulto", "Outra_Especie_Adulto", "Outra_Esp_cie_Adulto"],
}


TABELAS_VISITAS_EXCLUIDAS = {
    "LIRAA": "liraa_visitas_excluidas",
    "ESPOROTRICOSE": "esporotricose_visitas_excluidas",
}

class KoboError(RuntimeError):
    pass


def default_config():
    return {
        "server_url": DEFAULT_SERVER_URL,
        "api_token": "",
        "assets": {codigo: "" for codigo in CONFIG_TYPES},
        "last_sync": {},
    }


def normalize_server_url(value):
    url = (value or DEFAULT_SERVER_URL).strip().rstrip("/")
    if not url.startswith(("https://", "http://")):
        url = "https://" + url
    return url


def load_config(path):
    cfg = default_config()
    arquivo = Path(path)
    if arquivo.exists():
        try:
            raw = json.loads(arquivo.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raw = {}
        cfg.update({k: v for k, v in raw.items() if k in cfg})
        assets = dict(default_config()["assets"])
        assets.update((raw.get("assets") or {}) if isinstance(raw.get("assets"), dict) else {})
        cfg["assets"] = assets
        cfg["last_sync"] = raw.get("last_sync") if isinstance(raw.get("last_sync"), dict) else {}
    cfg["server_url"] = normalize_server_url(cfg.get("server_url"))
    return cfg


def save_config(path, data, keep_token=True):
    atual = load_config(path)
    token = (data.get("api_token") or "").strip()
    if keep_token and not token:
        token = atual.get("api_token") or ""
    cfg = {
        "server_url": normalize_server_url(data.get("server_url") or atual.get("server_url")),
        "api_token": token,
        "assets": {codigo: (data.get("assets") or {}).get(codigo, atual["assets"].get(codigo, "")).strip() for codigo in CONFIG_TYPES},
        "last_sync": atual.get("last_sync") or {},
    }
    arquivo = Path(path)
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(arquivo, 0o600)
    except OSError:
        pass
    return public_config(cfg)


def public_config(cfg):
    assets = cfg.get("assets") or {}
    return {
        "server_url": cfg.get("server_url") or DEFAULT_SERVER_URL,
        "has_token": bool(cfg.get("api_token")),
        "assets": {codigo: assets.get(codigo, "") for codigo in CONFIG_TYPES},
        "last_sync": cfg.get("last_sync") or {},
        "tipos_visita": list(VISIT_TYPES),
        "tipos_extra": list(EXTRA_TYPES),
        "tipos": [{"codigo": codigo, "label": TYPE_LABELS.get(codigo, codigo)} for codigo in ALL_TYPES],
    }


def _headers(cfg):
    token = (cfg.get("api_token") or "").strip()
    if not token:
        raise KoboError("Configure o token da API do Kobo antes de conectar.")
    return {
        "Authorization": f"Token {token}",
        "Accept": "application/json",
        "User-Agent": "Endemias/KoBo-Preview",
    }


def _url(cfg, path, params=None):
    base = normalize_server_url(cfg.get("server_url"))
    query = parse.urlencode(params or {}, doseq=True)
    return f"{base}{path}{'?' + query if query else ''}"


def _get_json(cfg, path, params=None, timeout=30):
    url = _url(cfg, path, params)
    req = request.Request(url, headers=_headers(cfg), method="GET")
    try:
        with request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
    except error.HTTPError as exc:
        if exc.code in (401, 403):
            raise KoboError("Token recusado pelo Kobo. Confira o token e permissões do formulário.") from exc
        raise KoboError(f"Kobo retornou erro HTTP {exc.code}.") from exc
    except error.URLError as exc:
        raise KoboError(f"Falha de conexão com o Kobo: {exc.reason}") from exc
    try:
        return json.loads(body.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise KoboError("Resposta do Kobo não veio em JSON válido.") from exc


def test_connection(cfg):
    data = _get_json(cfg, "/api/v2/assets/", {"format": "json", "limit": 1})
    return {
        "ok": True,
        "count": data.get("count"),
        "server_url": normalize_server_url(cfg.get("server_url")),
    }


def _choice_label(value):
    """Extrai um rótulo de escolha da resposta multilíngue do Kobo."""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (list, tuple)):
        for item in value:
            label = _choice_label(item)
            if label:
                return label
    if isinstance(value, dict):
        for item in value.values():
            label = _choice_label(item)
            if label:
                return label
    return ""


def catalogo_acs_do_conteudo(content, formulario="PVE"):
    """Lê código e nome dos ACS da definição do XLSForm informado."""
    if not isinstance(content, dict):
        raise KoboError(f"A definição do formulário {formulario} não é válida.")
    survey = content.get("survey") or []
    choices = content.get("choices") or []
    pergunta = next(
        (
            item for item in survey
            if isinstance(item, dict)
            and str(item.get("type") or "").casefold() == "select_multiple"
            and str(
                item.get("$autoname") or item.get("name") or ""
            ).casefold() in {"qual_quais_acs", "acs_nome"}
        ),
        None,
    )
    if not pergunta:
        raise KoboError(
            f"Não foi encontrada a pergunta de seleção de ACS no formulário {formulario}."
        )
    lista = str(
        pergunta.get("select_from_list_name")
        or pergunta.get("select_from_list")
        or ""
    ).strip()
    if not lista:
        raise KoboError(
            f"A pergunta de ACS do formulário {formulario} não informa sua lista de opções."
        )

    catalogo = {}
    for escolha in choices:
        if not isinstance(escolha, dict):
            continue
        if str(escolha.get("list_name") or "").strip() != lista:
            continue
        codigo = str(escolha.get("name") or "").strip()
        nome = _choice_label(escolha.get("label"))
        if codigo and nome:
            catalogo[codigo.casefold()] = {"codigo": codigo, "nome": nome}
    if not catalogo:
        raise KoboError(
            f"A lista de ACS do formulário {formulario} não possui códigos e nomes válidos."
        )
    return sorted(catalogo.values(), key=lambda item: item["nome"].casefold())


def catalogo_acs_pve_do_conteudo(content):
    return catalogo_acs_do_conteudo(content, "PVE")


def obter_catalogo_acs_formulario(cfg, asset_uid, formulario):
    asset_uid = (asset_uid or "").strip()
    if not asset_uid:
        raise KoboError(f"UID do formulário {formulario} não configurado.")
    asset = _get_json(cfg, f"/api/v2/assets/{asset_uid}/")
    if not isinstance(asset, dict):
        raise KoboError(f"O Kobo não retornou a definição do formulário {formulario}.")
    return catalogo_acs_do_conteudo(asset.get("content"), formulario)


def obter_catalogo_acs_pve(cfg, asset_uid):
    return obter_catalogo_acs_formulario(cfg, asset_uid, "PVE")


def _submissions_request(asset_uid, limit, start, end):
    asset_uid = (asset_uid or "").strip()
    if not asset_uid:
        raise KoboError("Informe o UID do formulário Kobo.")
    limit = max(1, min(int(limit or 100), 5000))
    params = {"format": "json", "limit": limit}
    query = {}
    if start:
        query["$and"] = query.get("$and", []) + [{"_submission_time": {"$gte": f"{start}T00:00:00"}}]
    if end:
        query["$and"] = query.get("$and", []) + [{"_submission_time": {"$lte": f"{end}T23:59:59"}}]
    if query:
        params["query"] = json.dumps(query, ensure_ascii=False)
    return f"/api/v2/assets/{asset_uid}/data/", params


def fetch_submissions(cfg, asset_uid, limit=100, start=None, end=None):
    path, params = _submissions_request(asset_uid, limit, start, end)
    data = _get_json(cfg, path, params)
    results = data.get("results") if isinstance(data, dict) else None
    if results is None and isinstance(data, list):
        results = data
    if results is None:
        raise KoboError("Resposta do Kobo não contém lista de registros.")
    return results[:params["limit"]], data


class KoboPaginaRepetida(KoboError):
    pass


def fetch_complete_submissions(cfg, asset_uid, limit=5000, start=None, end=None):
    """Retry once when the same submission appears twice during pagination."""
    try:
        return _fetch_complete_submissions(cfg, asset_uid, limit, start, end)
    except KoboPaginaRepetida:
        return _fetch_complete_submissions(cfg, asset_uid, limit, start, end)


def _fetch_complete_submissions(cfg, asset_uid, limit, start, end):
    """Collect a complete, bounded batch from the Kobo v2 data endpoint."""
    path, params = _submissions_request(asset_uid, limit, start, end)
    max_records = params["limit"]
    params = dict(params, limit=min(max_records, 1000), sort='{"_id":1}')
    records = []
    seen = set()
    expected = None
    incomplete = "Kobo não confirmou uma resposta completa. Consulte novamente."
    while True:
        page = _get_json(cfg, path, params)
        if not isinstance(page, dict) or "next" not in page or not isinstance(page.get("results"), list):
            raise KoboError(incomplete)
        count = page.get("count")
        if type(count) is int and count >= 0:
            if count > max_records:
                raise KoboError(f"O período tem {count} envios, acima do limite de {max_records}. Reduza o período ou aumente o limite.")
            if expected is not None and count != expected:
                raise KoboError("O total de envios do Kobo mudou durante a consulta. Consulte novamente.")
            expected = count
        elif count not in ("many", "unknown"):
            raise KoboError(incomplete)

        results = page["results"]
        next_page = page["next"]
        total = len(records) + len(results)
        if total > max_records or (total == max_records and next_page is not None):
            raise KoboError(f"A consulta passou do limite de {max_records} envios. Reduza o período ou aumente o limite.")
        for row in results:
            if not isinstance(row, dict):
                raise KoboError(incomplete)
            ident = record_id(row)
            # Edições e conflitos no UUID não alteram a identidade da linha
            # paginada. Para respostas antigas sem ID, detecte cópias exatas.
            key = ("id", ident) if ident is not None else ("linha", json.dumps(row, sort_keys=True))
            if key in seen:
                raise KoboPaginaRepetida("O Kobo repetiu a mesma linha entre os resultados. Consulte novamente ou reduza o período.")
            seen.add(key)
            records.append(row)

        if next_page is None:
            if expected is not None and total != expected:
                raise KoboError(f"Kobo retornou {total} de {expected} envios. Consulte novamente.")
            if not results and total:
                raise KoboError(incomplete)
            return records
        if not isinstance(next_page, str) or not results or (expected is not None and total >= expected):
            raise KoboError(incomplete)
        # Use only the expected offset. Keep the configured host, project and filters.
        try:
            next_offset = parse.parse_qs(parse.urlsplit(next_page).query).get("start")
        except ValueError:
            raise KoboError(incomplete) from None
        if next_offset != [str(total)]:
            raise KoboError(incomplete)
        params = dict(params, start=total)


def record_uuid(record):
    value = record.get("_uuid") or record.get("meta/instanceID") or record.get("instanceID") or ""
    return str(value).replace("uuid:", "").strip()


def record_id(record):
    value = str(record.get("_id") or "").strip()
    if value.isascii() and value.isdigit() and len(value) <= 19:
        ident = int(value)
        if 0 < ident <= 2**63 - 1:
            return ident
    return None


def liraa_problemas_identidade(records):
    uuids = [record_uuid(row) if isinstance(row, dict) else "" for row in records]
    frequencia = Counter(uuids)
    return [
        "Envio sem UUID válido." if not uuid or len(uuid) > 100
        else "Mesmo UUID em mais de um envio. Confira os IDs no Kobo." if frequencia[uuid] > 1
        else None
        for uuid in uuids
    ]


def record_date(record):
    for key in ("data", "Data", "Digite_a_data", "Digite a data", "data_visita", "Data da visita", "start", "_submission_time"):
        value = record.get(key)
        if not value:
            continue
        text = str(value)
        try:
            return datetime.fromisoformat(text[:19].replace("Z", "")).date().isoformat()
        except ValueError:
            if len(text) >= 10 and text[4:5] == "-" and text[7:8] == "-":
                return text[:10]
    return None


def _date_value(value):
    if not value:
        return None
    text = str(value)
    try:
        return datetime.fromisoformat(text[:19].replace("Z", "")).date().isoformat()
    except ValueError:
        if len(text) >= 10 and text[4:5] == "-" and text[7:8] == "-":
            return text[:10]
    return None


def _norm(value):
    text = unicodedata.normalize("NFD", str(value or ""))
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return "".join(ch for ch in text.casefold() if ch.isalnum())


def _value(record, candidates):
    record = _flatten_record(record)
    wanted = {_norm(c) for c in candidates}
    for key, value in record.items():
        if _norm(key) in wanted and value not in (None, ""):
            return str(value).strip()
    for key, value in record.items():
        key_norm = _norm(key)
        if value not in (None, "") and any(c in key_norm for c in wanted):
            return str(value).strip()
    return ""


def _leaf_value(record, candidates):
    record = _flatten_record(record)
    wanted = {_norm(c) for c in candidates}
    for key, value in record.items():
        leaf = str(key).rsplit("/", 1)[-1]
        if _norm(leaf) in wanted and value not in (None, ""):
            return str(value).strip()
    for key, value in record.items():
        leaf_norm = _norm(str(key).rsplit("/", 1)[-1])
        if value not in (None, "") and any(c in leaf_norm for c in wanted):
            return str(value).strip()
    return _value(record, candidates)


def _leaf_exact_value(record, candidates):
    record = _flatten_record(record)
    wanted = {_norm(c) for c in candidates if c}
    for key, value in record.items():
        leaf = str(key).rsplit("/", 1)[-1]
        if _norm(leaf) in wanted and value not in (None, ""):
            return str(value).strip()
    return ""


def situacao_visita_tbo(record):
    """Lê somente a pergunta de situação, inclusive dentro do grupo Kobo."""
    campos = {"visita", "situacaodavisita"}
    situacoes = {
        _norm(value) for key, value in _flatten_record(record).items()
        if _norm(str(key).rsplit("/", 1)[-1]) in campos and value not in (None, "")
    }
    if len(situacoes) == 1:
        situacao = situacoes.pop()
        if situacao in work_types.SITUACOES_TBO:
            return situacao
    return ""


def pve_acs_values(record):
    """Extrai as respostas ACS da estrutura atual e das versoes anteriores da PVE.

    O formulario originalmente previsto usava ``acs_nome``. A versao publicada
    no Kobo usa o rotulo tecnico ``Qual_quais_ACS`` para a pergunta multipla,
    dentro de um grupo. Os dois nomes sao aceitos para que um novo ajuste do
    XLSForm nao apague o historico ja recebido.
    """
    return (
        _leaf_exact_value(record, ["acs_presente"]),
        _leaf_exact_value(record, ["acs_nome", "Qual_quais_ACS"]),
    )


def _lab_result_candidates(column_name):
    return (
        LAB_RESULT_CANDIDATES_BY_NORM.get(_norm(column_name))
        or LAB_RESULT_CANDIDATES.get(column_name)
        or [column_name]
    )


def _iter_dict_nodes(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _iter_dict_nodes(child)
    elif isinstance(value, list):
        for child in value:
            yield from _iter_dict_nodes(child)


def record_tubes(record, fallback_date=None):
    fallback_date = _date_value(fallback_date) or record_date(record)
    tubes = []
    seen = set()
    for node in _iter_dict_nodes(record):
        tubo = _leaf_exact_value(node, TUBE_FIELD_CANDIDATES)
        if not tubo:
            continue
        data = _date_value(_leaf_exact_value(node, ["Data da coleta", "data_coleta", "Data_da_coleta"])) or fallback_date
        key = (tubo.strip(), data or "")
        if key in seen:
            continue
        seen.add(key)
        tubes.append({
            "tubo": key[0],
            "data": key[1],
            "codigo_deposito": _leaf_exact_value(node, COLLECTION_CODE_CANDIDATES),
            "deposito": _leaf_exact_value(node, COLLECTION_DEPOSIT_CANDIDATES),
            "deposito_eliminado": _leaf_exact_value(node, COLLECTION_ELIMINATED_CANDIDATES),
        })
    return tubes


def _collect_values(record, tokens, limit=4):
    result = []
    tokens_norm = [_norm(t) for t in tokens]
    for key, value in record.items():
        if value in (None, ""):
            continue
        key_norm = _norm(key)
        if any(token in key_norm for token in tokens_norm):
            text = str(value).strip()
            if text and text.lower() not in ("nan", "none") and text not in result:
                result.append(text)
        if len(result) >= limit:
            break
    return ", ".join(result)


def _marked(value):
    text = str(value or "").strip().casefold()
    return text in {"1", "true", "sim", "yes", "x", "on"}


def _split_agent_text(value):
    text = str(value or "").strip()
    if not text or _marked(text) or text.casefold() in {"nan", "none", "0", "false", "nao", "não"}:
        return []
    partes = []
    for parte in text.replace("\n", ",").replace(";", ",").split(","):
        parte = parte.strip()
        if not parte:
            continue
        chave = agentes_core.chave_nome(parte)
        if " " in chave and not (
            agentes_core.AGENTE_ALIASES.get(chave)
            or agentes_core.AGENTE_ALIASES.get(chave.replace(" ", "_"))
        ):
            candidatos = parte.split()
        else:
            candidatos = [parte]
        for candidato in candidatos:
            nome = agentes_core.normalizar_nome(candidato)
            if nome and nome not in partes:
                partes.append(nome)
    return partes


def _agent_names(record):
    nomes = []
    for key, value in _flatten_record(record).items():
        if value in (None, "") or "agente" not in _norm(key):
            continue
        if "/" in str(key) and _marked(value):
            nome = agentes_core.normalizar_nome(str(key).rsplit("/", 1)[-1])
            if nome and _norm(nome) not in {"agente", "agentes", "nomedoagente", "nomedosagentes"} and nome not in nomes:
                nomes.append(nome)
            continue
        for nome in _split_agent_text(value):
            if nome not in nomes:
                nomes.append(nome)
    return nomes


def record_details(tipo, record, larvas_links=None):
    if tipo == "LIRAA":
        from app_core import liraa_kobo, visitas_integradas
        try:
            item = liraa_kobo._normalizar(record)
        except liraa_kobo.LiraaKoboError as exc:
            detalhe = record_details("",record,larvas_links)
            detalhe["erro_liraa"] = str(exc)
            return detalhe
        nomes = dict(visitas_integradas.catalogo_agentes())
        return dict(data=item["data_visita"],enviado_em=item["enviado_em"],
            agentes=", ".join(nomes.get(c,c) for c in item["agentes_codigos"].split() if c!="no-ace"),
            localidade=item["localidade_informada"],endereco=item["logradouro"],numero=item["numero"],
            quarteirao=item["quarteirao"],morador=item["morador"],tipo_imovel=item["tipo_imovel"],
            hora_inicio=item["hora_inicio"],hora_fim="",visita="",observacoes=item["observacoes"],
            tubo=", ".join(t["numero"] for t in item["tubitos"]),data_coleta=item["data_visita"],
            laboratorio="",resultado="",vinculo_visita="",tubos=[dict(tubo=t["numero"],data=item["data_visita"],
                codigo_deposito=t["codigo_deposito"],deposito=t["deposito"]) for t in item["tubitos"]])
    larvas_links = larvas_links or {}
    tubos = record_tubes(record)
    tubo = _value(record, ["Número do tubito", "Numero do tubito", "num_tubo", "tubo", "tubito"])
    if not tubo and tubos:
        tubo = tubos[0]["tubo"]
    data = record_date(record)
    data_coleta = _value(record, ["Data da coleta", "data_coleta", "Data_da_coleta"]) or (tubos[0]["data"] if tubos else "") or data
    detalhes = {
        "data": data or data_coleta or "-",
        "enviado_em": record.get("_submission_time") or "-",
        "agentes": ", ".join(_agent_names(record)) or _collect_values(record, ["agente"]),
        "localidade": normalizadores.normalizar_localidade(_value(record, ["Localidade", "localidade", "bairro"])),
        "endereco": _value(record, ["Logradouro", "Endereco", "Endereço", "Rua"]),
        "numero": _value(record, ["Número", "Numero", "N_mero"]),
        "quarteirao": _value(record, ["Quarteirão", "Quarteirao", "Quarteir_o"]),
        "morador": _value(record, ["Morador", "Responsável", "Responsavel"]),
        "tipo_imovel": _value(record, ["Tipo do imóvel", "Tipo do imovel", "Imóvel", "Imovel", "Tipo_do_im_vel"]),
        "hora_inicio": _leaf_exact_value(record, ["Digite a hora", "Hora", "hora_inicio"]),
        "hora_fim": _leaf_exact_value(record, ["Hora final", "hora_fim"]),
        "visita": (situacao_visita_tbo(record) if tipo == "TBO" else
                   _value(record, ["Visita", "Situação da visita", "Situacao da visita"])),
        "observacoes": _value(record, ["Observações", "observacoes", "Observa_es"]),
        "tubo": tubo,
        "data_coleta": data_coleta,
        "laboratorio": _collect_values(record, ["laboratorista", "leitura"]),
        "resultado": _collect_values(record, ["aegypt", "albopictus", "outra especie", "outra espécie"], limit=6),
        "vinculo_visita": "",
        "tubos": tubos,
    }
    if tipo == "LARVAS" and tubo and data_coleta:
        link = larvas_links.get((tubo.strip(), data_coleta[:10]))
        if link is True:
            link = "banco"
        detalhes["vinculo_visita"] = link or "pendente"
    return detalhes


def summarize_submissions(records, existing_uuids=None, sample_size=20, tipo=None, larvas_links=None,
                          amostra_filtro=None, edicoes_para_revisao=None):
    existing_uuids = existing_uuids or set()
    edicoes_para_revisao = edicoes_para_revisao or set()
    amostra_filtro = (amostra_filtro or "").strip().lower()
    rows = []
    rows_identidade = []
    novos = duplicados = sem_uuid = 0
    pendencias = 0
    identidade = liraa_problemas_identidade(records) if tipo == "LIRAA" else [None] * len(records)
    for record, problema_identidade in zip(records, identidade):
        uuid = record_uuid(record)
        revisar = uuid in edicoes_para_revisao
        duplicado = bool(uuid and uuid in existing_uuids)
        detalhes = record_details(tipo or "", record, larvas_links=larvas_links)
        problemas = []
        if detalhes.get("erro_liraa"):
            problemas.append(detalhes["erro_liraa"])
        if problema_identidade:
            problemas.append(problema_identidade)
            sem_uuid += not uuid or len(uuid) > 100
        elif not uuid:
            sem_uuid += 1
            problemas.append("Sem identificador interno do Kobo")
        elif revisar:
            from app_core.liraa_kobo import AVISO_EDICAO_KOBO
            problemas.append(AVISO_EDICAO_KOBO)
        elif duplicado:
            duplicados += 1
        else:
            novos += 1
        if detalhes["data"] == "-":
            problemas.append("Sem data identificada")
        if tipo == "LARVAS":
            if not detalhes["tubo"]:
                problemas.append("Sem número do tubo")
            if not detalhes["data_coleta"] or detalhes["data_coleta"] == "-":
                problemas.append("Sem data da coleta")
            if detalhes["vinculo_visita"] == "pendente":
                problemas.append("Tubo sem visita/coleta correspondente no sistema")
        if tipo in ("PE", "TB", "TBO", "PVE"):
            campos_vazios = []
            if not detalhes.get("hora_inicio") or detalhes["hora_inicio"] == "-":
                campos_vazios.append("hora")
            visita_norm = _norm(detalhes.get("visita"))
            sem_atendimento = visita_norm in {
                "fechado", "fechada", "imovelfechado", "recusa", "recusado", "recusada",
            }
            if tipo != "PE" and not sem_atendimento and (
                not detalhes.get("morador") or detalhes["morador"] == "-"
            ):
                campos_vazios.append("morador")
            if not detalhes.get("quarteirao") or detalhes["quarteirao"] == "-":
                campos_vazios.append("quarteirão")
            if not detalhes.get("numero") or detalhes["numero"] == "-":
                campos_vazios.append("número")
            if campos_vazios:
                problemas.append(f"Campos obrigatórios vazios: {', '.join(campos_vazios)}")
        if problemas:
            pendencias += 1
        status = "revisao" if problema_identidade or revisar else "sem_uuid" if not uuid else "duplicado" if duplicado else "novo"
        incluir_na_amostra = amostra_filtro != "novos" or status == "novo"
        amostra = rows_identidade if problema_identidade else rows
        if incluir_na_amostra and len(amostra) < sample_size:
            amostra.append({
                "uuid": uuid or "-",
                "id": record.get("_id") or record.get("_xform_id_string") or "-",
                "data": detalhes["data"],
                "submission_time": record.get("_submission_time") or "-",
                "status": status,
                "status_label": "Precisa de atenção" if problemas else ("Já existe" if duplicado else "Pronto para importar"),
                "problemas": problemas,
                "detalhes": detalhes,
            })
    return {
        "total": len(records),
        "novos": novos,
        "duplicados": duplicados,
        "sem_uuid": sem_uuid,
        "pendencias": pendencias,
        "amostra_filtro": amostra_filtro,
        "amostra": (rows_identidade + rows)[:sample_size],
    }


def _flat_record(record):
    flat = {}
    for key, value in record.items():
        if isinstance(value, (dict, list)):
            continue
        flat[key] = value
    return flat


def _flatten_record(record, prefix=""):
    flat = {}
    if not isinstance(record, dict):
        return flat
    for key, value in record.items():
        name = f"{prefix}/{key}" if prefix else str(key)
        if isinstance(value, dict):
            flat.update(_flatten_record(value, name))
        elif not isinstance(value, list):
            flat[name] = value
    return flat


def _repeat_group_rows(record, parent_uuid, parent_index="0"):
    """Extrai apenas repeats de animais, sem confundir anexos/metadados.

    O indice e sequencial por envio, inclusive quando existem varios grupos.
    """
    rows = []
    if not isinstance(record, dict):
        return rows

    def visit(node):
        for key, value in node.items():
            if str(key).startswith("_"):
                continue
            if isinstance(value, list):
                for item in value:
                    if not isinstance(item, dict):
                        continue
                    row = _flatten_record(item)
                    if not _leaf_exact_value(row, [
                        "Escolha_o_animal_a_ser_cadastr", "Escolha o animal a ser cadastrado",
                        "Nome_do_animal", "Nome do animal",
                    ]):
                        continue
                    _set_if_empty(row, "Dados do animal/Qual animal?", _leaf_exact_value(row, ["Qual_animal", "Qual animal"]))
                    _set_if_empty(row, "Dados do animal/Raça:", _leaf_exact_value(row, ["Esp_cie", "Raça", "Raca", "Ra_a"]))
                    row["_submission__uuid"] = parent_uuid
                    row["_parent_index"] = parent_index
                    row["_index"] = str(len(rows) + 1)
                    rows.append(row)
            elif isinstance(value, dict):
                visit(value)

    visit(record)
    return rows


def _esporotricose_workbook_rows(records):
    visitas = []
    animais = []
    for pos, record in enumerate(records, start=1):
        uuid = record_uuid(record)
        visita = _flatten_record(record)
        visita.setdefault("_uuid", uuid)
        visita.setdefault("_id", record.get("_id"))
        visita.setdefault("_index", str(pos))
        visita.setdefault("_submission_time", record.get("_submission_time"))
        visita.setdefault("meta/rootUuid", uuid)
        # Cabeçalhos da estrutura nova devem existir mesmo quando campos opcionais estão vazios.
        visita.setdefault('start',record.get('start'))
        visita.setdefault('end',record.get('end'))
        visita.setdefault('Dados do morador/Hora Inicio',_leaf_value(record,['Hora_inicio','Hora Inicio']))
        visita.setdefault('Hora Final',_leaf_value(record,['Hora_fim','Hora Final']))
        visita.setdefault('Dados do morador/Agentes',', '.join(_agent_names(record)))
        visitas.append(visita)
        animais.extend(_repeat_group_rows(record, uuid, str(pos)))
    return visitas, animais


def _ensure_visit_columns(row, tipo, cfg_tipo, record):
    detalhes = record_details(tipo, record)
    data = detalhes.get("data") if detalhes.get("data") != "-" else record_date(record)
    col_data = cfg_tipo.get("col_data") or "Data"
    col_localidade = cfg_tipo.get("col_localidade") or "Localidade"
    row.setdefault("_uuid", record_uuid(record))
    row.setdefault("_id", record.get("_id"))
    row.setdefault("_submission_time", record.get("_submission_time"))
    if data:
        row.setdefault(col_data, data)
        row.setdefault("Data", data)
        if tipo == "PE":
            row.setdefault("Digite a data", data)
    row.setdefault(col_localidade, detalhes.get("localidade"))
    row.setdefault("Localidade", detalhes.get("localidade"))
    row.setdefault("localidade", detalhes.get("localidade"))
    row.setdefault("Logradouro", detalhes.get("endereco"))
    row.setdefault("Número", detalhes.get("numero"))
    row.setdefault("Quarteirão", detalhes.get("quarteirao"))
    row.setdefault("Morador", detalhes.get("morador"))
    row.setdefault("Tipo do imóvel", detalhes.get("tipo_imovel"))
    if tipo == "TBO":
        row["Visita"] = detalhes["visita"]
    else:
        row.setdefault("Visita", detalhes.get("visita"))
    row.setdefault("Observações", detalhes.get("observacoes"))
    row.setdefault("Observa_es", detalhes.get("observacoes"))
    _set_if_empty(row, "Ciclo", _leaf_exact_value(record, ["Ciclo"]))
    _set_if_empty(row, "Lado", _leaf_exact_value(record, ["Lado"]))
    _set_if_empty(row, "O imóvel possui água encanada fornecida pela Sanepar?", _leaf_exact_value(record, [
        "O imóvel possui água encanada fornecida pela Sanepar?",
        "O_im_vel_possui_gua_rnecida_pela_Sanepar", "Sanepar",
    ]))
    if tipo == "PVE":
        acs_presente, acs_nome = pve_acs_values(record)
        _set_if_empty(row, "acs_presente", acs_presente)
        _set_if_empty(row, "acs_nome", acs_nome)
    fields = work_types.etl_fields_for(tipo)
    if fields.get("tratamentos_em_depositos"):
        for deposito in ("A1", "A2", "B", "C", "D1", "D2", "E"):
            _set_if_empty(
                row,
                f"Inspecionado {deposito}",
                _leaf_exact_value(record, [f"Inspecionado {deposito}", deposito]),
            )
            _set_if_empty(row, f"Eliminado {deposito}", _leaf_exact_value(record, [f"Eliminado {deposito}"]))
            _set_if_empty(row, f"Tratado {deposito}", _leaf_exact_value(record, [f"Tratado {deposito}"]))
            _set_if_empty(row, f"Tipo de tratamento {deposito}", _leaf_exact_value(record, [f"Tipo de tratamento {deposito}"]))
            _set_if_empty(row, f"Quantidade de carga usada {deposito}", _leaf_exact_value(record, [f"Quantidade de carga usada {deposito}"]))
    else:
        for deposito in ("A1", "A2", "B", "C", "D1", "D2", "E"):
            _set_if_empty(row, deposito, _leaf_exact_value(record, [deposito]))

    eliminados = _leaf_value(record, [
        "Depósitos eliminados", "Depósitos Eliminados",
        "Total de Depósitos eliminados", "Dep_sitos_Eliminados",
    ])
    _set_if_empty(row, fields.get("depositos_eliminados_col"), eliminados)
    _set_if_empty(row, "Depósitos Eliminados", eliminados)
    _set_if_empty(row, "Dep_sitos_Eliminados", eliminados)

    houve_col = fields.get("tratamento_houve_col")
    houve_candidatos = [
        houve_col,
        "O imóvel foi Tratado com Larvicida?",
        "O imóvel foi Tratado com Larvicidaou BRI?",
        "Houve tratamento químico?",
        "O_im_vel_foi_Tratado_com_Larvi",
    ]
    houve = _leaf_value(record, [item for item in houve_candidatos if item])
    _set_if_empty(row, houve_col, houve)
    _set_if_empty(row, "O imóvel foi Tratado com Larvicidaou BRI?", houve)
    _set_if_empty(row, "O_im_vel_foi_Tratado_com_Larvi", houve)

    for indice, tratamento in enumerate(fields.get("tratamentos", ())):
        tipo_col = tratamento.get("tipo_col")
        carga_col = tratamento.get("carga_col")
        qtd_col = tratamento.get("qtd_depositos_col")
        tipo_tratamento = _leaf_exact_value(record, [tipo_col])
        if (
            not tipo_tratamento
            and tipo == "PE"
            and indice == 0
            and _norm(houve) not in {"", "nao", "no", "sim", "yes"}
        ):
            tipo_tratamento = houve
        carga = _leaf_exact_value(record, [carga_col])
        if not carga and indice == 0:
            carga = _leaf_exact_value(record, ["Quantidade usada", "Quantidade carga (gr)", "Quantidade carga"])
        quantidade = _leaf_exact_value(record, [
            qtd_col,
            "Quantidade depósitos tratados",
            "Quantidade dep_sitos tratados",
            "Quantidade_dep_sitos_tratados",
        ])
        _set_if_empty(row, tipo_col, tipo_tratamento)
        _set_if_empty(row, carga_col, carga)
        _set_if_empty(row, qtd_col, quantidade)
    hora_col = cfg_tipo.get("hora_inicio_col") or "Hora"
    if detalhes.get("hora_inicio"):
        row.setdefault(hora_col, detalhes.get("hora_inicio"))
        row.setdefault("Hora", detalhes.get("hora_inicio"))
        if tipo == "PE":
            row.setdefault("Digite a hora", detalhes.get("hora_inicio"))
    if detalhes.get("hora_fim"):
        row.setdefault("Hora final", detalhes.get("hora_fim"))
    prefixo_agente = cfg_tipo.get("prefixo_agente")
    if prefixo_agente:
        for nome in _agent_names(record):
            row.setdefault(f"{prefixo_agente}{nome}", 1)
    if cfg_tipo.get("col_sequencia"):
        _set_if_empty(row, cfg_tipo["col_sequencia"], _leaf_exact_value(record, ["Sequência", "Sequencia", "Sequ_ncia"]))
        row.setdefault(cfg_tipo["col_sequencia"], "")
    return row


def _coleta_row(record, tubo, cfg_tipo):
    uuid = record_uuid(record)
    col_tubo = cfg_tipo.get("col_numero_tubo_coletas") or "Numero do tubito"
    codigo_col = cfg_tipo.get("col_codigo_deposito_coletas") or "Codigo do deposito"
    deposito_col = cfg_tipo.get("col_nome_deposito_coletas") or "Deposito"
    eliminado_col = cfg_tipo.get("col_deposito_eliminado_coletas") or "Deposito eliminado"
    return {
        "_uuid": uuid,
        "submission__uuid": uuid,
        col_tubo: tubo.get("tubo"),
        codigo_col: tubo.get("codigo_deposito") or "",
        deposito_col: tubo.get("deposito") or "",
        eliminado_col: tubo.get("deposito_eliminado") or "",
    }


def _larva_row(record, cfg_larvas):
    row = _flat_record(record)
    detalhes = record_details("LARVAS", record)
    row.setdefault("_uuid", record_uuid(record))
    row.setdefault("_id", record.get("_id"))
    row.setdefault("_submission_time", record.get("_submission_time"))
    _set_if_empty(row, cfg_larvas.get("col_numero_tubo", "Número do tubito"), detalhes.get("tubo"))
    _set_if_empty(row, cfg_larvas.get("col_data_coleta", "Data da coleta"), detalhes.get("data_coleta"))
    _set_if_empty(row, "Nome do laboratorista", _value(record, ["Nome do laboratorista", "Nome_do_laboratorista", "laboratorista"]))
    _set_if_empty(row, "Data da leitura", _value(record, ["Data da leitura", "Data_leitura"]))
    result_candidates = {
        "Aegypt Larvas": ["Aegypt Larvas", "Aegypt_Larvas"],
        "Aegypt Pupas": ["Aegypt Pupas", "Aegypt_Pupas"],
        "Aegypt Exúvias": ["Aegypt Exuvias", "Aegypt Exúvias", "Aegypt_Exuvias", "Aegypt_Exúvias"],
        "Aegypt Adulto": ["Aegypt Adulto", "Aegypt_Adulto"],
        "Albopictus Larvas": ["Albopictus Larvas", "Albopictus_Larvas"],
        "Albopictus Pupas": ["Albopictus Pupas", "Albopictus_Pupas"],
        "Albopictus Exúvias": ["Albopictus Exuvias", "Albopictus Exúvias", "Albopictus_Exuvias", "Albopictus_Exúvias"],
        "Albopictus Adulto": ["Albopictus Adulto", "Albopictus_Adulto"],
        "Outra Espécie Larvas": ["Outra Especie Larvas", "Outra Espécie Larvas", "Outra_Especie_Larvas", "Outra_Espécie_Larvas"],
        "Outra Espécie Pupas": ["Outra Especie Pupas", "Outra Espécie Pupas", "Outra_Especie_Pupas", "Outra_Espécie_Pupas"],
        "Outra Espécie Exúvias": ["Outra Especie Exuvias", "Outra Espécie Exúvias", "Outra_Especie_Exuvias", "Outra_Espécie_Exúvias"],
        "Outra Espécie Adulto": ["Outra Especie Adulto", "Outra Espécie Adulto", "Outra_Especie_Adulto", "Outra_Espécie_Adulto"],
    }
    for col in cfg_larvas.get("colunas_resultado", []):
        _set_if_empty(row, col, _leaf_value(record, _lab_result_candidates(col)))
    return row


def _set_if_empty(row, key, value):
    if key and value not in (None, "") and row.get(key) in (None, ""):
        row[key] = value


def _extra_row(record):
    row = _flat_record(record)
    detalhes = record_details("", record)
    row.setdefault("_uuid", record_uuid(record))
    row.setdefault("_id", record.get("_id"))
    row.setdefault("_submission_time", record.get("_submission_time"))
    row.setdefault("start", record.get("start"))
    row.setdefault("end", record.get("end"))

    _set_if_empty(row, "Data", detalhes.get("data"))
    _set_if_empty(row, "Digite a data", detalhes.get("data"))
    _set_if_empty(row, "Hora", detalhes.get("hora_inicio"))
    _set_if_empty(row, "Digite a hora", detalhes.get("hora_inicio"))
    _set_if_empty(row, "Nome do(s) agente(s)", detalhes.get("agentes"))
    _set_if_empty(row, "Agentes", detalhes.get("agentes"))
    _set_if_empty(row, "Localidade", detalhes.get("localidade"))
    _set_if_empty(row, "Logradouro", detalhes.get("endereco"))
    _set_if_empty(row, "Número", detalhes.get("numero"))
    _set_if_empty(row, "Quarteirão", detalhes.get("quarteirao"))
    _set_if_empty(row, "Morador", detalhes.get("morador"))
    _set_if_empty(row, "Tipo do imóvel", detalhes.get("tipo_imovel"))
    _set_if_empty(row, "Visita", detalhes.get("visita"))
    _set_if_empty(row, "Observações", detalhes.get("observacoes"))
    return row


def _bri_row(record):
    """Converte destinos e grupos BRI para o contrato XLSX historico."""
    from app_core import bri

    flat = {key: value for key, value in _flatten_record(record).items() if not pd.isna(value) and value != ""}

    def field(*names, exact_leaf=False):
        # Grupos explicitos tem precedencia; campos ocultos antigos nao
        # podem fornecer o endereco de outro destino.
        for name in names:
            if "/" in name:
                value = flat.get(name)
            elif exact_leaf:
                value = next((v for k, v in flat.items() if k.rsplit("/", 1)[-1] == name), None)
            else:
                value = _leaf_exact_value(flat, [name])
            if value not in (None, ""):
                return value
        return ""

    record = flat
    row = _extra_row(record)
    data = field("Digite a data", "Digite_a_data", "Data")
    if data not in (None, ""):
        row["Digite a data"] = data
        row["Data"] = data
    destino = bri.normalizar_destino(_leaf_exact_value(record, [
        "Onde vai ser realizado o tratamento?", "Onde_vai_ser_realizado_o_trata",
        "Onde_vai_ser_realizado_o_tratamento",
    ]))
    _set_if_empty(row, "Onde vai ser realizado o tratamento?", destino)
    campos = {
        "Quantidade de carga": ["Quantidade_de_carga"],
        "Quantidade de carga.1": ["Quantidade_carga"],
        "Onde foi realizado o tratamento?": ["Onde_foi_realizado_o_tratamento"],
        "Número da Ovitrampa": ["N_mero_da_Ovitrampa", "Numero_da_Ovitrampa"],
        "Foi tratado algum imóvel além do PE ou da Ovitrampa?": ["Foi_tratado_algum_im_vel_al_m_"],
        "Qual imóvel?": ["Qual_im_vel"],
        "Quantidade depósitos tratados": ["Quantidade_depositos_tratados", "Quantidade_dep_sitos_tratados"],
    }
    for label, aliases in campos.items():
        _set_if_empty(row, label, _leaf_exact_value(record, [label, *aliases]))
    flag = row.get("Foi tratado algum imóvel além do PE ou da Ovitrampa?")
    if _norm(flag) in {"sim", "yes"}:
        row["Foi tratado algum imóvel além do PE ou da Ovitrampa?"] = "Sim"
    elif _norm(flag) in {"nao", "no"}:
        row["Foi tratado algum imóvel além do PE ou da Ovitrampa?"] = "Não"

    if destino == "Ovitrampa":
        address = {
            "Localidade.1": ["group_cu8sh31/localidade_001_002", "localidade_001_002", "Localidade.1"],
            "Logradouro.1": ["group_cu8sh31/Logradouro_002", "Logradouro_002", "Logradouro.1"],
            "Quarteirão.1": ["group_cu8sh31/Quarteir_o_001", "Quarteir_o_001", "Quarteirão.1"],
            "Número.1": ["group_cu8sh31/N_mero_001", "N_mero_001", "Número.1"],
        }
    elif destino == "Ponto Estratégico":
        # Os nomes sem sufixo pertencem exclusivamente ao grupo de PE.
        address = {name: ["group_zn1kq42/" + name, name] for name in ("localidade", "logradouro", "quarteirao", "numero")}
    else:
        address = {
            "Localidade": ["group_pt6ft99/localidade_001", "localidade_001", "Localidade"],
            "Logradouro": ["group_pt6ft99/Logradouro_001", "Logradouro_001", "Logradouro"],
            "Quarteirão": ["group_pt6ft99/Quarteir_o", "Quarteir_o", "Quarteirão"],
            "Número": ["group_pt6ft99/N_mero", "N_mero", "Número"],
        }
    for label, aliases in address.items():
        value = field(*aliases, exact_leaf=True)
        # Nao reutilizar o endereco que o extrator generico inferiu de um
        # grupo inativo quando o destino selecionado esta sem esse campo.
        row[label] = value if value not in (None, "") else None
    return row


_AMOSTRA_ANIMAL_ESPECIE_COLS = (
    "Qual a espécie da serpente?",
    "Qual a espécie do escorpião?",
    "Qual a espécie da lagarta?",
    "Qual a espécie da aranha?",
    "Qual a espécie do carrapato?",
)


def _amostra_animal_row(record):
    """Traduz os campos do Kobo (API) para os rotulos que o ETL de amostras
    de animais espera, garantindo a coluna ``Motivo da visita`` que determina
    o formato ``nova`` (e preserva o ``_uuid`` para deduplicacao)."""
    row = _flat_record(record)
    detalhes = record_details("", record)
    row.setdefault("_uuid", record_uuid(record))
    row.setdefault("_id", record.get("_id"))
    row.setdefault("_submission_time", record.get("_submission_time"))
    row.setdefault("start", record.get("start"))
    row.setdefault("end", record.get("end"))

    # Campos compartilhados (mesma base do _extra_row, com nomes corretos).
    _set_if_empty(row, "Data", detalhes.get("data"))
    _set_if_empty(row, "Digite a data", detalhes.get("data"))
    _set_if_empty(row, "Hora", detalhes.get("hora_inicio"))
    _set_if_empty(row, "Digite a hora", detalhes.get("hora_inicio"))
    _set_if_empty(row, "Nome do(s) agente(s)", detalhes.get("agentes"))
    _set_if_empty(row, "Agentes", detalhes.get("agentes"))
    _set_if_empty(row, "Localidade", detalhes.get("localidade"))
    _set_if_empty(row, "Logradouro", detalhes.get("endereco"))
    _set_if_empty(row, "Número", detalhes.get("numero"))
    _set_if_empty(row, "Quarteirão", detalhes.get("quarteirao"))
    _set_if_empty(row, "Morador", _value(record, ["Morador", "morador"]))
    _set_if_empty(row, "Tipo do imóvel", detalhes.get("tipo_imovel"))
    _set_if_empty(row, "Visita", detalhes.get("visita"))
    _set_if_empty(row, "Observações", detalhes.get("observacoes"))

    # Campos especificos de Amostra de Animais.
    _set_if_empty(row, "Motivo da visita", _leaf_exact_value(record, ["Motivo da visita", "Motivo"]))
    _set_if_empty(row, "Tipo de animal que motivou a visita:", _leaf_exact_value(record, ["Tipo de animal que motivou a visita", "Tipo_de_animal_001"]))
    _set_if_empty(row, "Digite o animal:", _leaf_exact_value(record, ["Digite o animal", "digite_o_animal"]))
    _set_if_empty(row, "Tipo de animal:", _leaf_exact_value(record, ["Tipo de animal", "tipo_animal", "Animal"]))
    _set_if_empty(row, "Quantidade:", _leaf_exact_value(record, ["Quantidade", "quantidade"]))
    _set_if_empty(row, "Ocorrência da residência", _leaf_exact_value(record, ["Ocorrência da residência", "Ocorrencia da residencia", "Ocorr_ncia_da_resid_ncia"]))
    _set_if_empty(row, "Onde?", _value(record, ["Onde", "onde"]))
    _set_if_empty(row, "Houve acidente?", _value(record, ["Houve acidente", "houve_acidente"]))
    _set_if_empty(row, "Houve captura?", _value(record, ["Houve captura", "houve_captura"]))
    _set_if_empty(row, "Local da captura", _value(record, ["Local da captura", "local_captura"]))
    _set_if_empty(row, "Qual animal foi capturado?", _value(record, ["Qual animal foi capturado"]))
    _set_if_empty(row, "Sequência", _leaf_exact_value(record, ["Sequência", "Sequencia", "Sequ_ncia"]))
    for label, alias in zip(_AMOSTRA_ANIMAL_ESPECIE_COLS, (
        "Qual_a_esp_cie_da_serpente", "Qual_a_esp_cie_do_escorpi_o",
        "Qual_a_esp_cie_da_lagarta", "Qual_a_esp_cie_da_aranha", "Qual_a_esp_cie_do_carrapato",
    )):
        _set_if_empty(row, label, _leaf_exact_value(record, [label, alias]))
    row.setdefault('Motivo da visita','')
    row.setdefault('Hora','')
    return row


def _recolhimento_row(record):
    """Traduz campos do Kobo para nomes que o ETL espera."""
    row = _flat_record(record)
    row.setdefault("_uuid", record_uuid(record))
    row.setdefault("_id", record.get("_id"))
    row.setdefault("_submission_time", record.get("_submission_time"))
    row.setdefault("start", record.get("start"))
    row.setdefault("end", record.get("end"))
    # Traduzir campos de materiais (nomes genéricos do Kobo → nomes legíveis)
    row.setdefault("Pneu", _value(record, ["Pneu", "A1", "group_cw8wz69/A1"]))
    row.setdefault("Louça Sanitária", _value(record, ["Louça Sanitária", "Louca Sanitaria", "A2", "group_cw8wz69/A2"]))
    row.setdefault("TV (tubo, carcaça, plástico)", _value(record, ["TV (tubo, carcaça, plástico)", "TV", "B", "group_cw8wz69/B"]))
    row.setdefault("Parachoque", _value(record, ["Parachoque", "E", "group_cw8wz69/E"]))
    row.setdefault("Outros", _value(record, ["Outros", "D2", "group_cw8wz69/D2"]))
    # Traduzir agentes
    row.setdefault("Nome do(s) agente(s)", _value(record, ["Nome do(s) agente(s)", "Nome_do_s_agente_s"]))
    return row


def write_etl_workbooks(registros_por_tipo, config_path, output_dir, prefix="kobo_api"):
    with open(config_path, "r", encoding="utf-8") as fh:
        cfg = json.load(fh)
    tipos_cfg = cfg.get("tipos_trabalho") or {}
    cfg_larvas = cfg.get("larvas") or {}

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    arquivos = []

    for tipo in VISIT_TYPES:
        records = registros_por_tipo.get(tipo) or []
        if tipo == "LIRAA":
            if records:
                from openpyxl import Workbook
                book = Workbook()
                sheet = book.active
                sheet.title = "liraa_envios"
                conteudos = [json.dumps(r, ensure_ascii=False) for r in records]
                largura = max((len(c)+11999)//12000 for c in conteudos)
                sheet.append([f"parte_{i}" for i in range(largura)])
                for texto in conteudos:
                    sheet.append([texto[i:i+12000] for i in range(0,len(texto),12000)])
                    for cell in sheet[sheet.max_row]:
                        cell.data_type = "s"
                path = out / f"LIRAA_{prefix}.xlsx"
                book.save(path)
                book.close()
                arquivos.append(str(path))
            continue
        if not records or tipo not in tipos_cfg:
            continue
        cfg_tipo = tipos_cfg[tipo]
        visitas = [_ensure_visit_columns(_flat_record(record), tipo, cfg_tipo, record) for record in records]
        coletas = []
        for record in records:
            data_visita = record_date(record)
            for tubo in record_tubes(record, fallback_date=data_visita):
                coletas.append(_coleta_row(record, tubo, cfg_tipo))
        path = out / f"{tipo}_{prefix}.xlsx"
        with pd.ExcelWriter(path, engine="openpyxl") as writer:
            pd.DataFrame(visitas).to_excel(writer, sheet_name="dados", index=False)
            pd.DataFrame(coletas).to_excel(writer, sheet_name="coletas", index=False)
        arquivos.append(str(path))

    larvas = registros_por_tipo.get("LARVAS") or []
    if larvas:
        path = out / f"LARVAS_{prefix}.xlsx"
        pd.DataFrame([_larva_row(record, cfg_larvas) for record in larvas]).to_excel(path, index=False, engine="openpyxl")
        arquivos.append(str(path))

    esporo = registros_por_tipo.get("ESPOROTRICOSE") or []
    if esporo:
        path = out / f"ESPOROTRICOSE_{prefix}.xlsx"
        visitas, animais = _esporotricose_workbook_rows(esporo)
        with pd.ExcelWriter(path, engine="openpyxl") as writer:
            pd.DataFrame(visitas).to_excel(writer, sheet_name="dados", index=False)
            pd.DataFrame(animais).to_excel(writer, sheet_name="Dados do animal", index=False)
            origem = writer.book.create_sheet("Origem Kobo")
            origem.append(("UUID", "Parte", "Envio JSON"))
            for envio in esporo:
                conteudo = json.dumps(envio, ensure_ascii=False, separators=(",", ":"))
                for parte, inicio in enumerate(range(0, len(conteudo), 30000), start=1):
                    origem.append((record_uuid(envio), parte, conteudo[inicio:inicio + 30000]))
            # Preserva respostas iniciadas por "=" como texto, inclusive na planilha transitória.
            for planilha in writer.book.worksheets:
                for linha in planilha.iter_rows():
                    for celula in linha:
                        if celula.data_type == "f":
                            celula.data_type = "s"
        arquivos.append(str(path))

    for tipo in ("BRI", "AMOSTRA_ANIMAIS"):
        records = registros_por_tipo.get(tipo) or []
        if not records:
            continue
        if tipo == "AMOSTRA_ANIMAIS":
            linhas = [_amostra_animal_row(record) for record in records]
        else:
            linhas = [_bri_row(record) for record in records]
        path = out / f"{tipo}_{prefix}.xlsx"
        pd.DataFrame(linhas).to_excel(path, index=False, engine="openpyxl")
        arquivos.append(str(path))
    
    rec = registros_por_tipo.get("RECOLHIMENTO") or []
    if rec:
        path = out / f"RECOLHIMENTO_{prefix}.xlsx"
        pd.DataFrame([_recolhimento_row(record) for record in rec]).to_excel(path, index=False, engine="openpyxl")
        arquivos.append(str(path))

    return arquivos
