"""Ensaio isolado da Central com contas e formulários fictícios."""
import json
import os
from pathlib import Path
import sys
import tempfile
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def preparar_teste(tmp):
    if ROOT == Path("C:/endemias") or ROOT not in tmp.resolve().parents:
        raise RuntimeError("Use uma cópia de trabalho isolada.")
    os.environ.update(ENDEMIAS_INSTANCE_DIR=str(tmp), ENDEMIAS_DB_PATH=str(tmp / "seed.db"),
                      ENDEMIAS_TEST_DB_ISOLATED="1", ENDEMIAS_DB_BACKEND="sqlite",
                      ENDEMIAS_AMBIENTE="teste", ENDEMIAS_TEST_BLOCK_CONTAOVOS_NETWORK="1",
                      ENDEMIAS_FORMULARIOS_KOBO_SCHEMA=str(tmp / "ficticios.json"))
    from scripts.preparar_massa_web_teste import preparar
    preparar(tmp / "seed.db")
    from tests.test_formularios_kobo import ApiFormularioTests
    ApiFormularioTests.setUpClass()
    teste = ApiFormularioTests()
    teste.setUp()
    return teste


def revisar(teste, quantidades=(100, 500, 1000), *, consulta_apenas=False):
    from app_core import db, formulario_revisao
    from werkzeug.datastructures import MultiDict
    from uuid import uuid4
    from contextlib import closing
    alvo = str(teste.f.path)
    url = "/api/formularios/kobo/revisao/lote"
    gestor = db.query_one(alvo, "SELECT * FROM usuarios WHERE id_usuario=5")
    inicial = db.scalar(alvo, "SELECT COUNT(*) FROM bri_registros")

    def executar(acao, itens):
        resposta = teste.client.post(url, json=dict(acao=acao, itens=itens))
        assert resposta.status_code == 200, resposta.status_code
        return [item["ok"] for item in resposta.json["itens"]]

    # Conservar um registro de controle fora do filtro.
    teste.payload["values"]["Digite_a_data"] = "2026-06-08"
    assert teste.send().status_code == 200
    teste.payload["values"]["Digite_a_data"] = "2026-06-03"
    modelo = teste.send().json["id"]
    valores = db.query_one(alvo, "SELECT * FROM formularios WHERE id_formulario=?", (modelo,))
    colunas = [k for k in valores.keys() if k != "id_formulario"]
    inserir = f"INSERT INTO formularios ({','.join(colunas)}) VALUES ({','.join('?' for _ in colunas)})"
    total = 0
    for quantidade in quantidades:
        with closing(db.connect(alvo)) as conn, conn:
            for i in range(1 if not total else 0, quantidade):
                dados = dict(valores)
                dados["uuid_cliente"] = str(uuid4())
                payload = json.loads(dados["payload_json"])
                payload["values"]["group_pt6ft99/N_mero"] = str(1000+total+i)
                dados["payload_json"] = json.dumps(payload)
                conn.execute(inserir, [dados[k] for k in colunas])
        lote = []
        inicio = perf_counter()
        with teste.f.apps["endemias"].app_context():
            pagina, _, encontrados, _ = formulario_revisao.listar(
                alvo, gestor, MultiDict({"tipo":"kobo_BRI", "fim":"2026-06-03"}), lote=lote)
        assert len(pagina) == 30 and len(lote) == encontrados == quantidade, encontrados
        consulta = perf_counter()-inicio
        if consulta_apenas:
            print(dict(filtrada=round(consulta, 4)))
            with teste.f.apps["endemias"].app_context():
                for numero in (1, 2, 34, 35):
                    inicio = perf_counter()
                    todos = []
                    itens, _, n, _ = formulario_revisao.listar(
                        alvo, gestor, MultiDict({"tipo":"kobo_BRI", "pagina":numero}), lote=todos)
                    assert len(todos) == n == quantidade+1
                    assert [i["id"] for i in itens] == [i["id"] for i in todos[(numero-1)*30:numero*30]]
                    print(dict(pagina=numero, tempo=round(perf_counter()-inicio,4)))
            return
        for pos in range(0, quantidade, 20):
            assert all(executar("conferir", lote[pos:pos+20]))
        previa = perf_counter()
        # Uma versão vencida deve falhar sozinha. Repetir o lote simula perda do recibo.
        parcial = [dict(lote[0], etag="desatualizado"), *lote[1:5]]
        assert executar("aceitar", parcial) == [False, True, True, True, True]
        assert executar("aceitar", lote[:5]) == [True, False, False, False, False]
        for pos in range(5, quantidade, 5):
            assert all(executar("aceitar", lote[pos:pos+5])), pos
        fim = perf_counter()
        total += quantidade
        assert db.scalar(alvo, "SELECT COUNT(*) FROM bri_registros") == inicial+total
        assert db.scalar(alvo, "SELECT COUNT(*) FROM formularios WHERE status='oficializado'") == total
        assert db.scalar(alvo, "SELECT COUNT(*) FROM formularios WHERE status='enviado'") == 1
        destino = db.query_one(alvo, """SELECT COUNT(DISTINCT kobo_uuid) AS chaves,
                                COUNT(DISTINCT numero) AS numeros
                                FROM bri_registros WHERE data='2026-06-03'""")
        assert destino["chaves"] == destino["numeros"] == total
        print(dict(lote=quantidade, consulta=round(consulta,3), previa=round(previa-inicio-consulta,2),
                   aceite=round(fim-previa,2), registrados=total), flush=True)


def equipe(teste):
    from contextlib import closing
    from app_core import db
    with closing(db.connect(str(teste.f.path))) as conn, conn:
        for i in range(10, 25):
            conn.execute("""INSERT INTO agentes(id_agente,nome,nome_completo,ativo)
                            VALUES (?,?,?,1)""", (i, f"Teste {i}", f"Teste {i}"))
            conn.execute("""INSERT INTO usuarios(id_usuario,usuario,nome,senha_hash,nivel,criado_em,id_agente)
                            SELECT ?,?,?,senha_hash,'usuario',criado_em,? FROM usuarios WHERE id_usuario=1""",
                         (i, f"teste{i}", f"Teste {i}", i))
    return [teste.f.client("endemias", i) for i in range(10, 25)]


def simultaneo(clientes, tarefa):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    partida = Barrier(len(clientes))

    def executar(cliente):
        partida.wait(timeout=30)
        return tarefa(cliente)

    with ThreadPoolExecutor(max_workers=len(clientes)) as executor:
        inicio = perf_counter()
        resultados = list(executor.map(executar, clientes))
        print(dict(etapa=tarefa.__name__, segundos=round(perf_counter()-inicio, 2),
                   bytes=sum(resultados), clientes=len(clientes)), flush=True)


def mapa(teste, arquivo):
    from scripts.piloto_web import preparar_central
    from flask import session
    app = teste.f.apps["endemias"]
    tmp = teste.f.directory
    app.config["ANEXOS_DIR"] = str(tmp/"anexos")
    with app.test_request_context():
        session["uid"] = 1
        preparar_central(tmp, teste.f.path, arquivo)
    clientes = equipe(teste)
    rota = "/api/formularios/campo/mapa-ovitrampas/ortofoto"

    def baixar(cliente):
        versao = cliente.get(rota).json["versao"]
        url = f"{rota}/{versao}/pacote"
        apos = ""
        tamanho = 0
        vistos = set()
        for pos in range(235):
            resposta = cliente.get(url, query_string={"apos":apos})
            assert resposta.status_code == 200, resposta.status_code
            tamanho += len(resposta.data)
            pacote = resposta.json
            if pos == 10:
                # Simular perda da resposta e retomar do último lote confirmado.
                repetido = cliente.get(url, query_string={"apos":apos})
                assert repetido.data == resposta.data
                tamanho += len(repetido.data)
                pacote = repetido.json
            assert pacote["total"] == 60020
            for z, x, y, imagem in pacote["mosaicos"]:
                assert imagem.startswith("/9j/") and (z,x,y) not in vistos
                vistos.add((z,x,y))
            apos = pacote["proximo"]
            if not apos:
                break
        assert not apos and len(vistos) == 60020
        return tamanho

    simultaneo(clientes, baixar)


def registro(teste):
    from contextlib import closing
    from uuid import uuid4
    from unittest.mock import patch
    from psycopg2 import sql
    from app_core import db, postgresql, postgresql_migrations, rg_consulta_campo
    alvo = db.DatabaseTarget("postgresql", "endemias_teste")
    nome = "escala_rg_" + uuid4().hex
    esquema = sql.Identifier(nome)
    clientes = equipe(teste)
    url = "/api/formularios/campo/rg/pacote-offline"
    original = rg_consulta_campo.pacote

    def ler_rg(_target, *args, **kwargs):
        return original(alvo, *args, **kwargs)

    with closing(postgresql.connect(database=alvo.location)) as conn, conn.cursor() as cur:
        cur.execute("SELECT current_database()")
        if cur.fetchone()[0] != "endemias_teste":
            raise RuntimeError("Banco de ensaio inválido.")
        cur.execute(sql.SQL("CREATE SCHEMA {}").format(esquema))
        cur.execute(sql.SQL("SET search_path TO {},pg_catalog").format(esquema))
        for migration in postgresql_migrations.discover(ROOT / "migrations/postgresql"):
            cur.execute(migration.sql)
        cur.execute("INSERT INTO localidades(id_localidade,nome) VALUES (1,'Teste')")
        cur.execute("""INSERT INTO registro_geografico_quarteiroes
            (id_quarteirao,id_localidade,localidade,quarteirao,criado_em,atualizado_em)
            SELECT i,1,'Teste',lpad(i::text,4,'0'),'2026-01-01','2026-01-01'
            FROM generate_series(1,1412) i""")
        cur.execute("""INSERT INTO registro_geografico_imoveis
            (id_quarteirao,id_localidade,localidade,quarteirao,logradouro,numero,tipo,criado_em,atualizado_em)
            SELECT q.id_quarteirao,1,'Teste',q.quarteirao,'Rua fictícia',i::text,'R','2026-01-01','2026-01-01'
            FROM generate_series(1,47828) i JOIN registro_geografico_quarteiroes q
                ON q.id_quarteirao=1+(i-1)%1412""")
        conn.commit()
        bases = {}

        def atualizar(cliente):
            resposta = cliente.post(url, json=bases[cliente])
            assert resposta.status_code == 200 and resposta.json.get("inalterado"), resposta.status_code
            return len(resposta.data)

        def alterado(cliente):
            resposta = cliente.post(url, json=bases[cliente])
            assert resposta.status_code == 200
            pacote = resposta.json
            assert list(pacote["linhas"]) == ["1"]
            assert pacote["linhas"]["1"][0]["observacao"] == "Revisado"
            return len(resposta.data)

        try:
            with patch.dict(os.environ, {"PGOPTIONS": "-c search_path="+nome+",pg_catalog"}), \
                    patch.object(rg_consulta_campo, "pacote", ler_rg):
                from blueprints.formularios_kobo import versao_componente
                inicio = perf_counter()
                inicial = clientes[0].get(url)
                pacote = inicial.json
                assert sum(map(len, pacote["linhas"].values())) == 47828
                print(dict(inicial=round(perf_counter()-inicio,2), bytes=len(inicial.data)), flush=True)
                with teste.f.apps["endemias"].app_context():
                    for uid, cliente in enumerate(clientes,10):
                        versao = versao_componente([uid, pacote["blocos"], pacote["assinaturas"]])
                        bases[cliente] = dict(versao=versao, assinaturas=pacote["assinaturas"])
                simultaneo(clientes, atualizar)
                cur.execute("UPDATE registro_geografico_imoveis SET observacao='Revisado' WHERE id_imovel=1")
                conn.commit()
                simultaneo(clientes, alterado)
                cliente = clientes[0]
                delta = cliente.post(url, json=bases[cliente]).json
                completo = cliente.get(url).json
                assert delta["assinaturas"] == completo["assinaturas"]
                assert delta["versao"] == completo["versao"]
                assert {**pacote["linhas"], **delta["linhas"]} == completo["linhas"]
                base = {k: delta[k] for k in ("versao", "assinaturas")}
                cur.execute("DELETE FROM registro_geografico_imoveis WHERE id_quarteirao=2")
                cur.execute("UPDATE localidades SET nome='Centro' WHERE id_localidade=1")
                conn.commit()
                vazio = cliente.post(url, json=base).json
                assert vazio["linhas"] == {"2": []}
                assert vazio["blocos"][0]["localidade"] == "Centro"
                base = {k: vazio[k] for k in ("versao", "assinaturas")}
                del base["assinaturas"]["3"]
                assert list(cliente.post(url, json=base).json["linhas"]) == ["3"]
                print("OK - cópia integral, quarteirão vazio, localidade e reparo seletivo.")
        finally:
            conn.rollback()
            cur.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(esquema))
            conn.commit()


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Execute sem -O para verificar resultados.")
    (ROOT / ".venv").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / ".venv", ignore_cleanup_errors=True) as pasta:
        teste = preparar_teste(Path(pasta))
        try:
            if len(sys.argv) == 1:
                revisar(teste)
            elif sys.argv[1] == "consulta":
                revisar(teste, (1000,), consulta_apenas=True)
            elif sys.argv[1] == "rapido":
                revisar(teste, (100,))
            elif sys.argv[1] == "mapa":
                mapa(teste, Path(sys.argv[2]))
            elif sys.argv[1] == "rg":
                registro(teste)
            else:
                raise ValueError("Use rapido, consulta, mapa <MBTiles> ou rg")
        finally:
            teste.doCleanups()
            type(teste).tearDownClass()
