"""Cadastro de condomínios e acompanhamento dos imóveis vinculados ao RG."""

from datetime import datetime, timezone
import json
import math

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
        agora = datetime.now(timezone.utc).isoformat(timespec="seconds")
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
            resultado = conn.execute(
                """INSERT INTO condominios
                   (id_origem,nome,localidade,quarteirao,endereco,situacao,
                    unidades_publicadas,latitude,longitude,confianca_localizacao,
                    dados_origem,criado_em,atualizado_em,atualizado_por)
                   VALUES (?,?,?,?,?,'desconhecida',?,?,?,?,?,?,?,?)
                   ON CONFLICT (id_origem) DO NOTHING""",
                (origem, nome, dados.get("area da ubs"), dados.get("quarteirao"),
                 dados.get("endereco / acesso"), dados.get("total publicado"),
                 latitude, longitude, geo.get("confianca da localizacao"),
                 json.dumps(registro, ensure_ascii=False), agora, agora, usuario_id),
            )
            if resultado.rowcount:
                criados.append(origem)
        conn.commit()
        return criados
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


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
        features.append({"type": "Feature", "geometry": {"type": "Point",
                         "coordinates": [longitude, latitude]}, "properties": data})
    return {"type": "FeatureCollection", "features": features}


def _quantidade(valor, campo):
    if valor is None or valor == "":
        return None
    if isinstance(valor, bool) or not str(valor).isdigit():
        raise ValueError(f"{campo} deve ser um inteiro não negativo.")
    return int(valor)


def salvar(target, dados, usuario_id, ident=None):
    nome = str(dados.get("nome") or "").strip()
    situacao = dados.get("situacao") or "desconhecida"
    if not nome or len(nome) > 200:
        raise ValueError("Informe o nome do condomínio, com até 200 caracteres.")
    if situacao not in {"obra", "operacao", "desconhecida"}:
        raise ValueError("Situação inválida.")
    campos = ("unidades_publicadas", "unidades_liberadas", "unidades_ocupadas", "moradores")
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
             ("localidade", "quarteirao", "endereco", "confianca_localizacao")]
    if any(len(valor) > 300 for valor in texto):
        raise ValueError("Um dos campos de texto é longo demais.")
    ensure_schema(target)
    conn = db.connect(target)
    try:
        agora = datetime.now(timezone.utc).isoformat(timespec="seconds")
        valores = (nome, texto[0], texto[1], texto[2], situacao, *quantidades,
                   lat, lon, texto[3], agora, usuario_id)
        if ident is None:
            ident = db.insert_and_get_id(conn, """INSERT INTO condominios
                (nome,localidade,quarteirao,endereco,situacao,unidades_publicadas,
                 unidades_liberadas,unidades_ocupadas,moradores,latitude,longitude,
                 confianca_localizacao,atualizado_em,atualizado_por,criado_em)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (*valores, agora), "id_condominio")
        else:
            cur = conn.execute("""UPDATE condominios SET nome=?,localidade=?,quarteirao=?,
                endereco=?,situacao=?,unidades_publicadas=?,unidades_liberadas=?,
                unidades_ocupadas=?,moradores=?,latitude=?,longitude=?,
                confianca_localizacao=?,atualizado_em=?,atualizado_por=? WHERE id_condominio=?""",
                (*valores, ident))
            if not cur.rowcount:
                raise ValueError("Condomínio não encontrado.")
        conn.commit()
        return ident
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def vincular_rg(target, condominio, imovel, *, unidades_ocupadas=None, moradores=None):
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
        conn.execute("""INSERT INTO condominios_imoveis_rg
            (id_condominio,id_imovel_rg,unidades_ocupadas,moradores) VALUES (?,?,?,?)
            ON CONFLICT (id_condominio,id_imovel_rg) DO UPDATE SET
            unidades_ocupadas=excluded.unidades_ocupadas,moradores=excluded.moradores""",
            (condominio, imovel, unidades, pessoas))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
