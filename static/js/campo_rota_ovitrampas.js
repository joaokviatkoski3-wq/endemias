/* Traçado aproximado pela malha local, preservando a ordem do diário. */
'use strict';
const celula = 0.0002;
const distancia = (a, b) => Math.hypot((a[0] - b[0]) * 100500, (a[1] - b[1]) * 111320);

function criarRede(ruas) {
  const pontos = [], vizinhos = [], segmentos = [], porCoordenada = new Map(), grade = new Map();
  const chave = p => Math.round(p[0] * 1e6) + ',' + Math.round(p[1] * 1e6);
  const cel = p => [Math.floor(p[0] / celula), Math.floor(p[1] / celula)];
  function inserir(p) {
    const k = chave(p);
    if (porCoordenada.has(k)) return porCoordenada.get(k);
    const id = pontos.length;
    pontos.push(p); vizinhos.push([]); porCoordenada.set(k, id);
    const [x, y] = cel(p), pos = x + ',' + y;
    if (!grade.has(pos)) grade.set(pos, []);
    grade.get(pos).push(id);
    return id;
  }
  function ligar(a, b, aproximado = false) {
    if (a === b) return;
    const peso = distancia(pontos[a], pontos[b]);
    vizinhos[a].push({id:b, peso, aproximado}); vizinhos[b].push({id:a, peso, aproximado});
  }
  for (const f of ruas.features) {
    const geom = f.geometry;
    const linhas = geom.type === 'LineString' ? [geom.coordinates] : geom.type === 'MultiLineString' ? geom.coordinates : [];
    for (const linha of linhas) {
      let anterior = null;
      for (const coordenada of linha) {
        const id = inserir(coordenada);
        if (anterior !== null && anterior !== id) {
          ligar(anterior, id);
          segmentos.push({a: anterior, b: id, ancoras: []});
        }
        anterior = id;
      }
    }
  }
  // Pequenas quebras entre eixos tornam-se conexões visivelmente aproximadas.
  for (let id=0; id<pontos.length; id++) {
    const [x,y] = cel(pontos[id]);
    for (let dx=-1; dx<=1; dx++) for (let dy=-1; dy<=1; dy++) {
      for (const outro of grade.get((x+dx)+','+(y+dy)) || []) {
        if (outro > id && distancia(pontos[id], pontos[outro]) <= 18 && !vizinhos[id].some(v => v.id === outro)) {
          ligar(id, outro, true);
        }
      }
    }
  }
  return {pontos, vizinhos, segmentos};
}

function maisProximo(p, rede) {
  let menor = Infinity, melhor = null, posicao = null, proporcao = 0;
  for (const segmento of rede.segmentos) {
    const a = rede.pontos[segmento.a], b = rede.pontos[segmento.b];
    const dx = (b[0] - a[0]) * 100500, dy = (b[1] - a[1]) * 111320;
    const x = (p[0] - a[0]) * 100500, y = (p[1] - a[1]) * 111320;
    const t = Math.max(0, Math.min(1, (x * dx + y * dy) / (dx * dx + dy * dy)));
    const ponto = [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
    const d = distancia(p, ponto);
    if (d < menor) { menor = d; melhor = segmento; posicao = ponto; proporcao = t; }
  }
  if (!melhor) return {id: -1, distancia: Infinity};
  if (proporcao < 1e-9) return {id: melhor.a, distancia: menor};
  if (proporcao > 1 - 1e-9) return {id: melhor.b, distancia: menor};
  const id = rede.pontos.length;
  rede.pontos.push(posicao);
  rede.vizinhos.push([]);
  for (const outro of [melhor.a, melhor.b, ...melhor.ancoras]) {
    const peso = distancia(posicao, rede.pontos[outro]);
    rede.vizinhos[id].push({id: outro, peso, aproximado: false});
    rede.vizinhos[outro].push({id, peso, aproximado: false});
  }
  melhor.ancoras.push(id);
  return {id, distancia: menor};
}

function caminho(inicio, fim, rede) {
  const custos = new Float64Array(rede.pontos.length).fill(Infinity);
  const anterior = new Int32Array(rede.pontos.length).fill(-1);
  const aproximado = new Uint8Array(rede.pontos.length);
  const heap = [];
  function inserir(id, custo) {
    let i=heap.length; heap.push({id,custo});
    while (i>0) { const p=Math.floor((i-1)/2); if (heap[p].custo<=custo) break; heap[i]=heap[p]; i=p; }
    heap[i]={id,custo};
  }
  function retirar() {
    const raiz=heap[0], ultimo=heap.pop();
    if (heap.length) {
      let i=0;
      while (2*i+1<heap.length) {
        let f=2*i+1; if (f+1<heap.length && heap[f+1].custo<heap[f].custo) f++;
        if (heap[f].custo>=ultimo.custo) break;
        heap[i]=heap[f]; i=f;
      }
      heap[i]=ultimo;
    }
    return raiz;
  }
  custos[inicio]=0; inserir(inicio,0);
  while (heap.length) {
    const atual=retirar();
    if (atual.custo!==custos[atual.id]) continue;
    if (atual.id===fim) break;
    for (const v of rede.vizinhos[atual.id]) {
      const custo=atual.custo+v.peso;
      if (custo>=custos[v.id]) continue;
      custos[v.id]=custo; anterior[v.id]=atual.id; aproximado[v.id]=v.aproximado; inserir(v.id,custo);
    }
  }
  if (!Number.isFinite(custos[fim])) return null;
  const trechos=[];
  for (let id=fim; id!==inicio; id=anterior[id]) {
    trechos.push({a:rede.pontos[anterior[id]], b:rede.pontos[id], aproximado:Boolean(aproximado[id])});
  }
  return trechos.reverse();
}

self.onmessage = ({data}) => {
  try {
    const rede=criarRede(data.ruas);
    const partes=[], pontos=data.pontos;
    if (!rede.segmentos.length) throw Error('Malha de ruas indisponível.');
    const referencias=pontos.map(p=>maisProximo(p,rede));
    for (let i=1; i<pontos.length; i++) {
      const anterior=referencias[i-1], proximo=referencias[i];
      const trilha=caminho(anterior.id,proximo.id,rede);
      if (!trilha || anterior.distancia>250 || proximo.distancia>250) {
        partes.push({a:pontos[i-1],b:pontos[i],aproximado:true});
        continue;
      }
      if (anterior.distancia>1) partes.push({a:pontos[i-1],b:rede.pontos[anterior.id],aproximado:true});
      partes.push(...trilha);
      if (proximo.distancia>1) partes.push({a:rede.pontos[proximo.id],b:pontos[i],aproximado:true});
    }
    self.postMessage({partes});
  } catch (error) { self.postMessage({erro:error.message || 'Não foi possível calcular a rota.'}); }
};
