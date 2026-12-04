"""Apoios de campo: identidade autenticada e referências territoriais sem dados de moradores."""
import re
import unicodedata

from app_core import db,escopo_agente


def chave(value):
    value=unicodedata.normalize('NFKD',str(value or '')).casefold()
    return re.sub('[^a-z0-9]','',value)


def equipe(node):
    return node.get('kind') in ('select_one','select_multiple') and any(k in chave(node['name']) for k in ('agente','laboratorista'))


FORMULARIOS_EM_SEQUENCIA = frozenset({
    'PE', 'TB', 'TBO', 'PVE', 'BRI', 'RECOLHIMENTO', 'LIRAA', 'ESPOROTRICOSE',
})
COM_ENDERECO_DE_CONTEXTO = frozenset({'TB', 'TBO', 'PVE', 'RECOLHIMENTO'})


def campos_de_contexto(tree):
    tipo = tree['tipo']
    if tipo not in FORMULARIOS_EM_SEQUENCIA:
        return []

    def folhas(nodes):
        for node in nodes:
            if node['kind'] == 'begin_repeat':
                continue
            if 'children' in node:
                yield from folhas(node['children'])
            else:
                yield node

    return [node['path'] for node in folhas(tree['nodes']) if (
        equipe(node)
        or node['kind'] == 'date' and chave(node['name']) in {'data', 'digiteadata', 'datadavisita', 'datavisita'}
        or tipo in COM_ENDERECO_DE_CONTEXTO and node.get('geo') in {'localidade', 'quarteirao', 'logradouro'}
        or tipo == 'PE' and node.get('geo') == 'localidade'
        or tipo == 'TBO' and node.get('catalogo') == 'ovitrampas'
    )]


def preparar(tree,usuario,target):
    from app_core.formularios_kobo import percorrer
    own=escopo_agente.agente_proprio(target,usuario)
    names={chave(own[k]) for k in ('nome','nome_completo')} if own else set()
    fields={}
    for node in percorrer(tree['nodes']):
        if equipe(node):
            node['equipe']=True
            matches=[o['value'] for o in node['options'] if chave(o['label']) in names]
            if len(matches)==1:fields[node['path']]=matches[0]
        name=chave(node['name'])
        node['geo']='localidade' if name.startswith('localidade') else 'quarteirao' if name.startswith(('quarteir','quarteiro')) else 'logradouro' if name.startswith('logradouro') else ''
        if node.get('catalogo') in {'localidade','quarteirao','logradouro'}:
            node['geo']=node['catalogo']
    tree['responsavel']={'usuario_id':usuario['id_usuario'],'nome':usuario.get('nome') or usuario.get('usuario'),
        'id_agente':own['id_agente'] if own else None,'agente':own['nome'] if own else None,'campos':fields}
    tree['sequencia'] = campos_de_contexto(tree)
    return tree


def conferir_responsavel(tree,payload):
    """O responsável vem do servidor; nunca de um nome enviado pelo navegador."""
    payload['responsavel']=tree['responsavel']


def referencias(target,localidade,quarteirao=''):
    """Somente nomes de ruas e números de quadra, sem imóveis ou produção nominal."""
    from app_core import registro_geografico as rg
    conn=db.connect(target)
    try:
        rows=[dict(r) for r in conn.execute('SELECT id_localidade,nome FROM localidades')]
        matches=[r for r in rows if chave(r['nome'])==chave(localidade)]
        if len(matches)!=1:return {'quarteiroes':[],'logradouros':[]}
        ident=matches[0]['id_localidade'];blocks=set();streets=set()
        for table in ('registro_geografico_quarteiroes',):
            if db.table_exists(conn,table):
                for row in conn.execute('SELECT DISTINCT quarteirao FROM '+table+' WHERE id_localidade=?',(ident,)):
                    if row[0]:blocks.add(rg._quarteirao_display(str(row[0])))
        if db.table_exists(conn,'registro_geografico_quarteiroes_geometrias'):
            for row in conn.execute('SELECT DISTINCT g.quarteirao FROM registro_geografico_quarteiroes_geometrias g JOIN registro_geografico_geojson_importacoes i ON i.id_importacao=g.id_importacao WHERE g.id_localidade=? AND i.ativo=?',(ident,True)):
                if row[0]:blocks.add(rg._quarteirao_display(str(row[0])))
        if quarteirao and db.table_exists(conn,'registro_geografico_imoveis'):
            for row in conn.execute("SELECT DISTINCT logradouro FROM registro_geografico_imoveis WHERE id_localidade=? AND quarteirao=? AND TRIM(COALESCE(logradouro,''))<>''",(ident,rg._quarteirao(quarteirao))):
                streets.add(row[0])
        return {'quarteiroes':sorted(blocks,key=lambda q:(not q.isdigit(),int(q) if q.isdigit() else 0,q)),
                'logradouros':sorted(streets,key=chave)}
    finally:conn.close()
