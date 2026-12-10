"""Cadastro de condomínios e acompanhamento dos imóveis vinculados ao RG."""

from datetime import date, datetime, timezone
import json
import math
import sqlite3
import uuid

from app_core import db


def ensure_schema(target):
    conn = db.connect(target)
    try:
        if getattr(conn, "backend", "sqlite") == "postgresql":
            return
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS condominios (
                id_condominio INTEGER PRIMARY KEY AUTOINCREMENT,
                id_origem TEXT UNIQUE,
                nome TEXT NOT NULL,
                localidade TEXT,
                quarteirao TEXT,
                endereco TEXT,
                bairro TEXT,
                cep TEXT,
                tipologia TEXT,
                blocos INTEGER CHECK (blocos >= 0),
                pavimentos INTEGER CHECK (pavimentos >= 0),
                responsavel TEXT,
                previsao TEXT,
                observacoes TEXT,
                situacao TEXT NOT NULL DEFAULT 'desconhecida'
                    CHECK (situacao IN ('obra', 'operacao', 'desconhecida')),
                unidades_publicadas INTEGER CHECK (unidades_publicadas >= 0),
                unidades_liberadas INTEGER CHECK (unidades_liberadas >= 0),
                unidades_ocupadas INTEGER CHECK (unidades_ocupadas >= 0),
                moradores INTEGER CHECK (moradores >= 0),
                latitude REAL,
                longitude REAL,
                confianca_localizacao TEXT,
                dados_origem TEXT NOT NULL DEFAULT '{}',
                criado_em TEXT NOT NULL,
                atualizado_em TEXT NOT NULL,
                atualizado_por INTEGER REFERENCES usuarios(id_usuario),
                CHECK ((latitude IS NULL AND longitude IS NULL) OR
                       (latitude IS NOT NULL AND longitude IS NOT NULL AND
                        latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180))
            );
            CREATE TABLE IF NOT EXISTS condominios_imoveis_rg (
                id_condominio INTEGER NOT NULL REFERENCES condominios(id_condominio),
                id_imovel_rg INTEGER NOT NULL UNIQUE REFERENCES registro_geografico_imoveis(id_imovel) ON DELETE CASCADE,
                unidades_ocupadas INTEGER CHECK (unidades_ocupadas >= 0),
                moradores INTEGER CHECK (moradores >= 0),
                PRIMARY KEY (id_condominio, id_imovel_rg)
            );
            CREATE TABLE IF NOT EXISTS condominios_acompanhamentos (
                id_acompanhamento INTEGER PRIMARY KEY AUTOINCREMENT,
                id_condominio INTEGER NOT NULL REFERENCES condominios(id_condominio),
                data_visita DATE NOT NULL,
                descricao TEXT NOT NULL,
                proximo_retorno DATE,
                criado_por INTEGER REFERENCES usuarios(id_usuario),
                criado_em TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS condominios_importacoes (
                id_importacao TEXT PRIMARY KEY,
                usuario_id INTEGER NOT NULL REFERENCES usuarios(id_usuario),
                arquivo_nome TEXT NOT NULL,
                conteudo TEXT NOT NULL,
                criado_em TEXT NOT NULL,
                concluido_em TEXT
            );
            CREATE TABLE IF NOT EXISTS condominios_historico (
                id_historico INTEGER PRIMARY KEY AUTOINCREMENT,
                id_condominio INTEGER NOT NULL REFERENCES condominios(id_condominio),
                acao TEXT NOT NULL,
                dados_antes TEXT,
                dados_depois TEXT,
                usuario_id INTEGER REFERENCES usuarios(id_usuario),
                criado_em TEXT NOT NULL
            );
        """)
        conn.commit()
    finally:
        conn.close()


def importar_novos(target, registros, usuario_id):
    """Inclui somente registros explicitamente selecionados, em uma transação."""
    ensure_schema(target)
    conn = db.connect(target)
    criados = []
    try:
        agora = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        criados = _inserir_novos(conn, registros, usuario_id, agora)
        conn.commit()
        return criados
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _inserir_novos(conn, registros, usuario_id, agora):
    criados = []
    for registro in registros:
        origem = registro["id_origem"]
        dados = registro["cadastro"]
        geo = registro["geolocalizacao"]
        nome = dados.get("denominacao pesquisada") or dados.get("entrada da lista")
        if not nome:
            raise ValueError(f"Informe o nome do condomínio {origem}.")
        latitude = geo.get("latitude (epsg:4674)")
        longitude = geo.get("longitude (epsg:4674)")
        if (latitude is None) != (longitude is None):
            raise ValueError(f"As coordenadas de {origem} estão incompletas.")
        if latitude is not None and (
            isinstance(latitude, bool) or isinstance(longitude, bool)
            or not isinstance(latitude, (int, float)) or not isinstance(longitude, (int, float))
            or not math.isfinite(latitude) or not math.isfinite(longitude)
            or not (-90 <= latitude <= 90 and -180 <= longitude <= 180)
        ):
            raise ValueError(f"As coordenadas de {origem} são inválidas.")
        situacao = registro.get("situacao_confirmada", "desconhecida")
        if situacao not in {"obra", "operacao", "desconhecida"}:
            raise ValueError(f"Situação inválida para {origem}.")
        resultado = conn.execute(
            """INSERT INTO condominios
               (id_origem,nome,localidade,quarteirao,endereco,bairro,cep,tipologia,blocos,pavimentos,
                responsavel,previsao,situacao,unidades_publicadas,unidades_liberadas,
                latitude,longitude,confianca_localizacao,
                dados_origem,criado_em,atualizado_em,atualizado_por)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT (id_origem) DO NOTHING""",
            (origem, nome, dados.get("area da ubs"), dados.get("quarteirao"),
             dados.get("endereco / acesso"), dados.get("bairro nas fontes"), dados.get("cep"),
             dados.get("tipologia"), _quantidade(dados.get("blocos / torres"), "Blocos"),
             _quantidade(dados.get("pavimentos"), "Pavimentos"), dados.get("responsavel pela obra"),
             dados.get("marco / previsao"), situacao, _quantidade(dados.get("total publicado"), "Unidades"),
             _quantidade(dados.get("unidades liberadas documentadas"), "Unidades liberadas"),
             latitude, longitude, geo.get("confianca da localizacao"),
             json.dumps(registro, ensure_ascii=False), agora, agora, usuario_id),
        )
        if resultado.rowcount:
            criados.append(origem)
            ident = conn.execute("SELECT id_condominio FROM condominios WHERE id_origem=?", (origem,)).fetchone()[0]
            _historico(conn, ident, "importacao", usuario_id, depois={"id_origem": origem}, agora=agora)
    return criados


def _historico(conn, ident, acao, usuario_id, *, antes=None, depois=None, agora=None):
    serializar = lambda valor: json.dumps(valor, ensure_ascii=False, default=str) if valor is not None else None
    conn.execute("""INSERT INTO condominios_historico
        (id_condominio,acao,dados_antes,dados_depois,usuario_id,criado_em)
        VALUES (?,?,?,?,?,?)""", (ident, acao, serializar(antes), serializar(depois),
        usuario_id, agora or datetime.now(timezone.utc).isoformat(timespec="microseconds")))


def _instantaneo(conn, ident):
    row = conn.execute("""SELECT nome,localidade,quarteirao,endereco,situacao,
        unidades_publicadas,unidades_liberadas,unidades_ocupadas,moradores,
        blocos,pavimentos,latitude,longitude,confianca_localizacao,
        bairro,cep,tipologia,responsavel,previsao,observacoes
        FROM condominios WHERE id_condominio=?""", (ident,)).fetchone()
    return db.serialize_row(row) if row else None

def preparar_importacao(target, conteudo, nome, usuario_id):
    from app_core.condominios_importacao import ler_planilha

    registros = ler_planilha(conteudo)
    ensure_schema(target)
    ident = str(uuid.uuid4())
    conn = db.connect(target)
    try:
        existentes = {row["id_origem"]: db.serialize_row(row) for row in conn.execute(
            "SELECT id_origem,id_condominio,atualizado_em FROM condominios WHERE id_origem IS NOT NULL"
        ).fetchall()}
        for registro in registros:
            registro["_existente"] = existentes.get(registro["id_origem"])
        conn.execute("""INSERT INTO condominios_importacoes
            (id_importacao,usuario_id,arquivo_nome,conteudo,criado_em)
            VALUES (?,?,?,?,?)""",
            (ident, usuario_id, nome[:255], json.dumps(registros, ensure_ascii=False),
             datetime.now(timezone.utc).isoformat(timespec="seconds")))
        conn.commit()
        return ident
    finally:
        conn.close()


def obter_importacao(target, ident, usuario_id):
    ensure_schema(target)
    row = db.query_one(target, """SELECT * FROM condominios_importacoes
        WHERE id_importacao=? AND usuario_id=?""", (ident, usuario_id))
    if not row:
        return None
    resultado = db.serialize_row(row)
    resultado["registros"] = json.loads(resultado.pop("conteudo"))
    existentes = {r["id_origem"]: r for r in db.query(target,
        "SELECT id_origem,id_condominio,atualizado_em FROM condominios WHERE id_origem IS NOT NULL")}
    for item in resultado["registros"]:
        item["existente"] = item["id_origem"] in existentes
        item["divergente"] = item.get("_existente") != existentes.get(item["id_origem"])
    return resultado


def confirmar_importacao(target, ident, usuario_id, selecionados, situacoes=None, atualizar_localizacao=()):
    ensure_schema(target)
    conn = db.connect(target)
    try:
        sufixo = " FOR UPDATE" if getattr(conn, "backend", "sqlite") == "postgresql" else ""
        row = conn.execute("""SELECT conteudo,concluido_em FROM condominios_importacoes
            WHERE id_importacao=? AND usuario_id=?""" + sufixo, (ident, usuario_id)).fetchone()
        if not row or row["concluido_em"]:
            raise ValueError("Esta importação não está disponível para confirmação.")
        registros = json.loads(row["conteudo"])
        escolhidos = set(selecionados)
        if not escolhidos or not escolhidos.issubset({item["id_origem"] for item in registros}):
            raise ValueError("Selecione os condomínios que deseja importar.")
        situacoes = situacoes or {}
        if set(situacoes) - escolhidos or any(
            valor not in {"obra", "operacao", "desconhecida", ""} for valor in situacoes.values()
        ):
            raise ValueError("Confira a situação dos condomínios selecionados.")
        coordenadas = set(atualizar_localizacao)
        if not coordenadas.issubset(escolhidos):
            raise ValueError("Confira as localizações selecionadas.")
        for registro in registros:
            if registro["id_origem"] in escolhidos:
                registro["situacao_confirmada"] = situacoes.get(registro["id_origem"]) or "desconhecida"
        agora = datetime.now(timezone.utc).isoformat(timespec="seconds")
        escolhidos_novos = [r for r in registros if r["id_origem"] in escolhidos and not r.get("_existente")]
        criados = _inserir_novos(conn, escolhidos_novos,
                                 usuario_id, agora)
        atualizados = []
        for registro in registros:
            if registro["id_origem"] not in escolhidos or not registro.get("_existente"):
                continue
            _atualizar_importado(conn, registro, usuario_id,
                situacoes.get(registro["id_origem"], ""), registro["id_origem"] in coordenadas)
            atualizados.append(registro["id_origem"])
        conn.execute("UPDATE condominios_importacoes SET concluido_em=? WHERE id_importacao=?",
                     (agora, ident))
        conn.commit()
        return {"criados": criados, "atualizados": atualizados,
                "ignorados": len(escolhidos) - len(criados) - len(atualizados)}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _atualizar_importado(conn, registro, usuario_id, situacao, atualizar_localizacao):
    """Atualiza somente valores presentes na fonte e campos autorizados na revisão."""
    existente = registro["_existente"]
    ident = existente["id_condominio"]
    antes = _instantaneo(conn, ident)
    row = conn.execute("SELECT dados_origem FROM condominios WHERE id_condominio=?", (ident,)).fetchone()
    if not antes or not row:
        raise ValueError(f"O cadastro {registro['id_origem']} não existe mais. Refaça a prévia.")
    original = row["dados_origem"]
    dados, geo = registro["cadastro"], registro["geolocalizacao"]
    pares = {
        "nome": dados.get("denominacao pesquisada") or dados.get("entrada da lista"),
        "localidade": dados.get("area da ubs"), "quarteirao": dados.get("quarteirao"),
        "endereco": dados.get("endereco / acesso"), "bairro": dados.get("bairro nas fontes"),
        "cep": dados.get("cep"), "tipologia": dados.get("tipologia"),
        "responsavel": dados.get("responsavel pela obra"), "previsao": dados.get("marco / previsao"),
        "blocos": _quantidade(dados.get("blocos / torres"), "Blocos"),
        "pavimentos": _quantidade(dados.get("pavimentos"), "Pavimentos"),
        "unidades_publicadas": _quantidade(dados.get("total publicado"), "Unidades"),
        "unidades_liberadas": _quantidade(dados.get("unidades liberadas documentadas"), "Unidades liberadas"),
    }
    valores = {chave: valor for chave, valor in pares.items() if valor is not None and valor != ""}
    if situacao:
        valores["situacao"] = situacao
    if atualizar_localizacao:
        lat, lon = geo.get("latitude (epsg:4674)"), geo.get("longitude (epsg:4674)")
        if any(isinstance(v, bool) or not isinstance(v, (float, int)) or not math.isfinite(v)
               for v in (lat, lon)) or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError(f"A localização de {registro['id_origem']} não possui coordenadas válidas.")
        valores.update(latitude=lat, longitude=lon,
                       confianca_localizacao=geo.get("confianca da localizacao"))
    valores["dados_origem"] = json.dumps({k: v for k, v in registro.items() if not k.startswith("_")},
                                         ensure_ascii=False)
    agora = datetime.now(timezone.utc).isoformat(timespec="microseconds")
    valores["atualizado_em"] = agora
    valores["atualizado_por"] = usuario_id
    atribuicoes = ", ".join(campo + "=?" for campo in valores)
    result = conn.execute(f"UPDATE condominios SET {atribuicoes} WHERE id_condominio=? AND atualizado_em=?",
                          (*valores.values(), ident, existente["atualizado_em"]))
    if not result.rowcount:
        raise ValueError(f"O cadastro {registro['id_origem']} mudou após a prévia. Refaça a importação.")
    anterior = dict(antes)
    anterior["_dados_origem"] = original
    _historico(conn, ident, "atualizacao_importacao", usuario_id, antes=anterior,
               depois=_instantaneo(conn, ident), agora=agora)


def camada(target):
    """Camada de pontos com informações úteis para consulta no mapa."""
    ensure_schema(target)
    rows = db.query(target, """SELECT id_condominio,nome,localidade,quarteirao,endereco,
        situacao,unidades_publicadas,unidades_liberadas,unidades_ocupadas,
        moradores,latitude,longitude,confianca_localizacao
        FROM condominios WHERE latitude IS NOT NULL AND longitude IS NOT NULL
        ORDER BY nome""")
    features = []
    for row in rows:
        data = db.serialize_row(row)
        latitude = data.pop("latitude")
        longitude = data.pop("longitude")
        data["situacao"] = {"obra": "Em obra", "operacao": "Em operação",
                             "desconhecida": "A conferir"}[data["situacao"]]
        features.append({"type": "Feature", "geometry": {"type": "Point",
                         "coordinates": [longitude, latitude]}, "properties": data})
    return {"type": "FeatureCollection", "features": features}


def obras_sem_vinculo(target):
    ensure_schema(target)
    return db.scalar(target, """SELECT COUNT(*) FROM condominios c
        WHERE c.situacao='obra' AND NOT EXISTS (
            SELECT 1 FROM condominios_imoveis_rg v WHERE v.id_condominio=c.id_condominio
        )""")


def _quantidade(valor, campo):
    if valor is None or valor == "":
        return None
    if isinstance(valor, bool) or not str(valor).isdigit():
        raise ValueError(f"{campo} deve ser um inteiro não negativo.")
    quantidade = int(valor)
    if quantidade > 2147483647:
        raise ValueError(f"{campo} excede o limite permitido.")
    return quantidade


def salvar(target, dados, usuario_id, ident=None, atualizado_em=None):
    nome = str(dados.get("nome") or "").strip()
    situacao = dados.get("situacao") or "desconhecida"
    if not nome or len(nome) > 200:
        raise ValueError("Informe o nome do condomínio, com até 200 caracteres.")
    if situacao not in {"obra", "operacao", "desconhecida"}:
        raise ValueError("Situação inválida.")
    campos = ("unidades_publicadas", "unidades_liberadas", "unidades_ocupadas", "moradores",
              "blocos", "pavimentos")
    quantidades = [_quantidade(dados.get(campo), campo) for campo in campos]
    lat, lon = dados.get("latitude"), dados.get("longitude")
    if (lat in (None, "")) != (lon in (None, "")):
        raise ValueError("Informe latitude e longitude juntas.")
    if lat not in (None, ""):
        try:
            lat, lon = float(lat), float(lon)
        except (TypeError, ValueError) as exc:
            raise ValueError("Coordenadas inválidas.") from exc
        if not math.isfinite(lat) or not math.isfinite(lon) or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("Coordenadas inválidas.")
    else:
        lat = lon = None
    texto = [str(dados.get(campo) or "").strip() for campo in
             ("localidade", "quarteirao", "endereco", "confianca_localizacao",
              "bairro", "cep", "tipologia", "responsavel", "previsao", "observacoes")]
    if any(len(valor) > 300 for valor in texto):
        raise ValueError("Um dos campos de texto é longo demais.")
    ensure_schema(target)
    conn = db.connect(target)
    try:
        agora = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        valores = (nome, texto[0], texto[1], texto[2], situacao, *quantidades,
                   lat, lon, texto[3], *texto[4:], agora, usuario_id)
        if ident is None:
            ident = db.insert_and_get_id(conn, """INSERT INTO condominios
                (nome,localidade,quarteirao,endereco,situacao,unidades_publicadas,
                 unidades_liberadas,unidades_ocupadas,moradores,blocos,pavimentos,latitude,longitude,
                 confianca_localizacao,bairro,cep,tipologia,responsavel,previsao,observacoes,
                 atualizado_em,atualizado_por,criado_em)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (*valores, agora), "id_condominio")
            antes = None
        else:
            antes = _instantaneo(conn, ident)
            if not atualizado_em:
                raise ValueError("Reabra o cadastro antes de salvar.")
            cur = conn.execute("""UPDATE condominios SET nome=?,localidade=?,quarteirao=?,
                endereco=?,situacao=?,unidades_publicadas=?,unidades_liberadas=?,
                unidades_ocupadas=?,moradores=?,blocos=?,pavimentos=?,latitude=?,longitude=?,
                confianca_localizacao=?,bairro=?,cep=?,tipologia=?,responsavel=?,previsao=?,observacoes=?,
                atualizado_em=?,atualizado_por=?
                WHERE id_condominio=? AND atualizado_em=?""",
                (*valores, ident, atualizado_em))
            if not cur.rowcount:
                raise ValueError("O cadastro mudou. Reabra a ficha antes de salvar.")
        _historico(conn, ident, "cadastro" if antes is None else "edicao", usuario_id,
                   antes=antes, depois=_instantaneo(conn, ident), agora=agora)
        conn.commit()
        return ident
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def vincular_rg(target, condominio, imovel, *, unidades_ocupadas=None, moradores=None, usuario_id=None):
    unidades = _quantidade(unidades_ocupadas, "Unidades ocupadas")
    pessoas = _quantidade(moradores, "Moradores")
    ensure_schema(target)
    conn = db.connect(target)
    try:
        row = conn.execute("SELECT tipo FROM registro_geografico_imoveis WHERE id_imovel=?", (imovel,)).fetchone()
        if not row or row["tipo"] != "R":
            raise ValueError("Selecione um imóvel residencial do Registro Geográfico.")
        if not conn.execute("SELECT 1 FROM condominios WHERE id_condominio=?", (condominio,)).fetchone():
            raise ValueError("Condomínio não encontrado.")
        anterior = conn.execute("SELECT id_condominio FROM condominios_imoveis_rg WHERE id_imovel_rg=?",
                                (imovel,)).fetchone()
        if anterior and anterior["id_condominio"] != condominio:
            raise ValueError("Este imóvel já está vinculado a outro condomínio.")
        anterior_dados = conn.execute("""SELECT unidades_ocupadas,moradores FROM condominios_imoveis_rg
            WHERE id_condominio=? AND id_imovel_rg=?""", (condominio, imovel)).fetchone()
        conn.execute("""INSERT INTO condominios_imoveis_rg
            (id_condominio,id_imovel_rg,unidades_ocupadas,moradores) VALUES (?,?,?,?)
            ON CONFLICT (id_condominio,id_imovel_rg) DO UPDATE SET
            unidades_ocupadas=excluded.unidades_ocupadas,moradores=excluded.moradores""",
            (condominio, imovel, unidades, pessoas))
        _historico(conn, condominio, "vinculo_rg", usuario_id,
                   antes=db.serialize_row(anterior_dados) if anterior_dados else None,
                   depois={"imovel": imovel, "unidades_ocupadas": unidades, "moradores": pessoas})
        conn.commit()
    except Exception as exc:
        conn.rollback()
        if isinstance(exc, sqlite3.IntegrityError) or getattr(exc, "pgcode", None) == "23505":
            raise ValueError("O imóvel já está vinculado a outro condomínio. Atualize a página.") from exc
        raise
    finally:
        conn.close()


def listar(target, busca="", situacao="", localidade=""):
    ensure_schema(target)
    if situacao and situacao not in {"obra", "operacao", "desconhecida"}:
        raise ValueError("Situação inválida.")
    sql = "SELECT * FROM condominios WHERE 1=1"
    params = []
    if busca:
        sql += " AND (LOWER(nome) LIKE ? OR LOWER(COALESCE(endereco,'')) LIKE ?)"
        termo = "%" + busca.strip().lower() + "%"
        params.extend((termo, termo))
    if situacao:
        sql += " AND situacao=?"
        params.append(situacao)
    if localidade:
        sql += " AND localidade=?"
        params.append(localidade)
    return [db.serialize_row(row) for row in db.query(target, sql + " ORDER BY nome", params)]


def obter(target, ident):
    ensure_schema(target)
    row = db.query_one(target, "SELECT * FROM condominios WHERE id_condominio=?", (ident,))
    if not row:
        return None
    item = db.serialize_row(row)
    item["dados_origem"] = json.loads(item["dados_origem"])
    item["vinculos"] = [db.serialize_row(r) for r in db.query(target, """
        SELECT v.*, i.localidade, i.quarteirao, i.logradouro, i.numero, i.tipo, i.condominio
          FROM condominios_imoveis_rg v
          JOIN registro_geografico_imoveis i ON i.id_imovel=v.id_imovel_rg
         WHERE v.id_condominio=? ORDER BY i.localidade, i.quarteirao, i.logradouro
    """, (ident,))]
    item["acompanhamentos"] = [db.serialize_row(r) for r in db.query(target, """
        SELECT * FROM condominios_acompanhamentos WHERE id_condominio=?
         ORDER BY data_visita DESC, id_acompanhamento DESC
    """, (ident,))]
    item["historico"] = [db.serialize_row(r) for r in db.query(target, """
        SELECT h.acao,h.dados_antes,h.dados_depois,h.criado_em,u.nome AS usuario
          FROM condominios_historico h LEFT JOIN usuarios u ON u.id_usuario=h.usuario_id
         WHERE h.id_condominio=? ORDER BY h.id_historico DESC
    """, (ident,))]
    for evento in item["historico"]:
        antes = json.loads(evento.pop("dados_antes") or "{}")
        depois = json.loads(evento.pop("dados_depois") or "{}")
        evento["alteracoes"] = [
            {"campo": chave, "antes": antes.get(chave), "depois": depois.get(chave)}
            for chave in sorted(set(antes) | set(depois))
            if not chave.startswith("_") and antes.get(chave) != depois.get(chave)
        ]
    return item


def buscar_imoveis_rg(target, termo):
    termo = str(termo or "").strip()
    if len(termo) < 2:
        return []
    return [db.serialize_row(row) for row in db.query(target, """
        SELECT i.id_imovel,i.localidade,i.quarteirao,i.logradouro,i.numero,i.tipo,i.condominio
          FROM registro_geografico_imoveis i
         WHERE i.tipo='R' AND (LOWER(i.logradouro) LIKE ? OR i.quarteirao LIKE ?)
         ORDER BY i.localidade,i.quarteirao,i.logradouro,i.numero LIMIT 100
    """, ("%" + termo.lower() + "%", "%" + termo + "%"))]


def desvincular_rg(target, condominio, imovel, usuario_id=None):
    conn = db.connect(target)
    try:
        anterior = conn.execute("SELECT * FROM condominios_imoveis_rg WHERE id_condominio=? AND id_imovel_rg=?",
                                (condominio, imovel)).fetchone()
        if anterior:
            conn.execute("DELETE FROM condominios_imoveis_rg WHERE id_condominio=? AND id_imovel_rg=?",
                         (condominio, imovel))
            _historico(conn, condominio, "remocao_vinculo_rg", usuario_id, antes=db.serialize_row(anterior))
        conn.commit()
    finally:
        conn.close()


def acompanhar(target, condominio, data_visita, descricao, proximo_retorno, usuario_id):
    try:
        data_visita = date.fromisoformat(data_visita).isoformat()
        proximo_retorno = date.fromisoformat(proximo_retorno).isoformat() if proximo_retorno else None
    except (ValueError, TypeError) as exc:
        raise ValueError("Informe datas válidas.") from exc
    descricao = str(descricao or "").strip()
    if not descricao or len(descricao) > 5000:
        raise ValueError("Informe o acompanhamento com até 5.000 caracteres.")
    if proximo_retorno and proximo_retorno < data_visita:
        raise ValueError("O retorno não pode ser anterior à visita.")
    conn = db.connect(target)
    try:
        if not conn.execute("SELECT 1 FROM condominios WHERE id_condominio=?", (condominio,)).fetchone():
            raise ValueError("Condomínio não encontrado.")
        conn.execute("""INSERT INTO condominios_acompanhamentos
            (id_condominio,data_visita,descricao,proximo_retorno,criado_por,criado_em)
            VALUES (?,?,?,?,?,?)""", (condominio, data_visita, descricao, proximo_retorno,
            usuario_id, datetime.now(timezone.utc).isoformat(timespec="seconds")))
        _historico(conn, condominio, "acompanhamento", usuario_id,
                   depois={"data_visita": data_visita, "proximo_retorno": proximo_retorno})
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
