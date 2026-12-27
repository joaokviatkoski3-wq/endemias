(() => {
  'use strict';
  const root = document.getElementById('campo-mapa-ovitrampas');
  const owner = Number(root.dataset.usuario);
  const $ = id => document.getElementById('campo-mapa-' + id);
  const mapa = L.map($('area'), {preferCanvas: true, maxZoom: 22, minZoom: 10, zoomAnimation: false,
    keyboard: false, rotate: true, touchRotate: true,
    rotateControl: {position: 'topright', behavior: 'reset', closeOnZeroBearing: false}}).setView([-25.32, -49.31], 12);
  const norte = $('area').querySelector('.leaflet-control-rotate-toggle');
  if (norte) {
    norte.title = 'Norte · toque para orientar o mapa';
    norte.setAttribute('aria-label', norte.title);
  }
  for (const [pane, z] of [['quarteiroes', 410], ['ruas', 420], ['armadilhas', 430], ['gps', 440]]) {
    mapa.createPane(pane, pane === 'armadilhas' ? mapa._norotatePane : mapa._rotatePane).style.zIndex = z;
  }
  mapa.createPane('base-vetorial-campo', $('area'));
  L.control.scale({imperial: false}).addTo(mapa);
  mapa.attributionControl.setPrefix(false);
  mapa.attributionControl.addAttribution('VSATT · IBGE');
  let dados, marcas, gps, ponto;
  let modoColeta = false;
  let vigia = null;
  let acompanhando = false;
  let bloqueado = false;
  let baseAtiva = null;
  let sequenciaBase = 0;
  let ruas, quadras, rotulos;
  let paradas=[], indiceParada=-1, posicaoGPS=null, precisaoGPS=null;
  const chaveVista='campo-mapa-vista:'+owner;
  let vista;
  try { vista=JSON.parse(sessionStorage.getItem(chaveVista)||'null'); } catch {}

  const versao = encodeURIComponent(document.documentElement.dataset.versao);
  const satelite = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {
    maxZoom: 22, maxNativeZoom: 19, attribution: 'Imagens © Esri e colaboradores',
  });
  const ruasEsri = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}', {
    maxZoom: 22, maxNativeZoom: 19, attribution: 'Mapa © Esri e colaboradores',
  });

  function camadaOrtofotoOnline(orto, opcoes) {
    const camada = L.gridLayer({...opcoes, keepBuffer: 4, updateWhenZooming: false});
    const cache = new Map();
    const fila = new Map();
    let agendado = false;
    let ativos = 0;

    function processar() {
      agendado = false;
      while (fila.size && ativos < 3) {
        const lote = [...fila.entries()].slice(0, 48);
        for (const [chave] of lote) fila.delete(chave);
        ativos += 1;
        const parametros = new URLSearchParams({tiles: lote.map(([chave]) => chave).join(';')});
        fetch(`/api/formularios/campo/mapa-ovitrampas/ortofoto/${orto.versao}/mosaicos?${parametros}`, {cache: 'no-store'}).then(resposta => { if (!resposta.ok) throw Error('Ortofoto indisponível.'); return resposta.json(); })
          .then(dados => {
            for (const [chave, pedido] of lote) {
              const imagem = dados.mosaicos[chave];
              pedido.resolve(imagem ? `data:${dados.tipo};base64,${imagem}` : null);
            }
          })
          .catch(erro => {
            for (const [chave, pedido] of lote) {
              cache.delete(chave);
              pedido.reject(erro);
            }
          })
          .finally(() => {
            ativos -= 1;
            if (fila.size) processar();
          });
      }
    }

    camada.createTile = (coordenada, pronto) => {
      const tile = document.createElement('img');
      tile.alt = '';
      const chave = `${coordenada.z}/${coordenada.x}/${coordenada.y}`;
      if (!cache.has(chave)) {
        const promessa = new Promise((resolve, reject) => fila.set(chave, {resolve, reject}));
        cache.set(chave, promessa);
        if (cache.size > 768) cache.delete(cache.keys().next().value);
        if (!agendado) {
          agendado = true;
          setTimeout(processar, 16);
        }
      }
      cache.get(chave).then(src => {
        if (!src) {
          tile.style.visibility = 'hidden';
          pronto(null, tile);
          return;
        }
        tile.onload = () => pronto(null, tile);
        tile.onerror = () => {
          tile.style.visibility = 'hidden';
          pronto(Error('Mosaico indisponível.'), tile);
        };
        tile.src = src;
      }).catch(erro => {
        tile.style.visibility = 'hidden';
        pronto(erro, tile);
      });
      return tile;
    };
    return camada;
  }

  async function selecionarBase() {
    const pedido = ++sequenciaBase;
    const escolha = $('base').value;
    $('download-status').textContent = '';
    try {
      let nova = null;
      if (escolha === 'ortofoto-offline') {
        const pacote = await window.CampoOffline.pacote(owner);
        if (pedido !== sequenciaBase || bloqueado) return;
        const orto = pacote?.ortofoto;
        if (!orto) throw Error('Prepare a Central com internet para baixar a ortofoto.');
        const [oeste, sul, leste, norte] = orto.limites;
        nova = L.gridLayer({maxZoom: 22, minNativeZoom: orto.zoom_min, maxNativeZoom: orto.zoom_max,
          bounds: L.latLngBounds([sul, oeste], [norte, leste]), attribution: orto.fonte});
        nova.createTile = (coords, pronto) => {
          const tile = document.createElement('img');
          tile.alt = '';
          window.CampoOffline.mosaicoOrtofoto(owner, orto, pacote.validade, coords.z, coords.x, coords.y).then(imagem => {
            if (!imagem) { tile.style.visibility = 'hidden'; pronto(null, tile); return; }
            const url = URL.createObjectURL(imagem);
            tile.onload = () => { URL.revokeObjectURL(url); pronto(null, tile); };
            tile.onerror = () => { URL.revokeObjectURL(url); pronto(Error('Mosaico indisponível.'), tile); };
            tile.src = url;
          }).catch(error => pronto(error, tile));
          return tile;
        };
        $('download-status').textContent = 'Exibindo a ortofoto baixada neste aparelho.';
      } else if (escolha === 'ortofoto') {
        if (!navigator.onLine) throw Error('Conecte-se para usar a ortofoto.');
        const resposta = await fetch('/api/formularios/campo/mapa-ovitrampas/ortofoto', {cache: 'no-store'});
        if (!resposta.ok) throw Error('Não foi possível consultar a ortofoto.');
        const orto = await resposta.json();
        if (!orto) throw Error('Ortofoto indisponível para esta conta.');
        if (pedido !== sequenciaBase || bloqueado) return;
        const [oeste, sul, leste, norte] = orto.limites;
        nova = camadaOrtofotoOnline(orto, {maxZoom: 22, minNativeZoom: orto.zoom_min,
          maxNativeZoom: orto.zoom_max, bounds: L.latLngBounds([sul, oeste], [norte, leste]),
          attribution: orto.fonte});
        nova.on('tileerror', () => { $('download-status').textContent = 'A ortofoto não carregou. Confira a conexão e tente novamente.'; });
      } else if (escolha === 'esri') {
        if (!navigator.onLine) throw Error('Conecte-se para usar a imagem de satélite.');
        nova = satelite;
      } else if (escolha === 'esri-ruas') {
        if (!navigator.onLine) throw Error('Conecte-se para usar o mapa de ruas Esri.');
        nova = ruasEsri;
      } else if (escolha === 'openfreemap' || escolha === 'openfreemap-offline' || escolha === 'protomaps') {
        const {criarBaseVetorial, criarBaseVetorialOffline, criarProtomaps} = await import('/static/js/geovsatt_vetorial.mjs?v=' + versao);
        const pacote = await window.CampoOffline.pacote(owner);
        if (pedido !== sequenciaBase || bloqueado) return;
        const usarCopia = escolha === 'openfreemap-offline' || !navigator.onLine;
        if (escolha !== 'protomaps' && usarCopia && !pacote?.base_openfreemap) {
          throw Error('Prepare a Central com internet para baixar o OpenFreeMap.');
        }
        nova = escolha === 'protomaps' ? await criarProtomaps(mapa) :
          usarCopia ? criarBaseVetorialOffline(mapa, pacote.base_openfreemap) : criarBaseVetorial(mapa);
        if (pedido !== sequenciaBase || bloqueado) return;
        nova.options.pane = 'base-vetorial-campo';
        nova.options.padding = 0;
        // A camada usa a mesma câmera que as feições do Leaflet em cada movimento.
        const sincronizar = () => {
          const gl = nova.getMaplibreMap();
          if (!gl) return;
          const centro = mapa.containerPointToLatLng(mapa.getSize().divideBy(2));
          gl.jumpTo({center: [centro.lng, centro.lat], zoom: mapa.getZoom() - 1,
            bearing: -mapa.getBearing()});
        };
        let quadro = null;
        const agendarSincronizacao = () => {
          if (quadro !== null) return;
          quadro = requestAnimationFrame(() => {
            quadro = null;
            sincronizar();
          });
        };
        nova._transformGL = sincronizar;
        nova.getEvents = () => ({
          move: agendarSincronizacao, zoom: agendarSincronizacao, rotate: agendarSincronizacao,
          resize: () => {
            nova._resizeContainer();
            nova.getMaplibreMap()?.resize();
            sincronizar();
          },
        });
        const integrar = nova.onAdd;
        nova.onAdd = function (map) {
          integrar.call(this, map);
          L.DomUtil.setPosition(this.getContainer(), L.point(0, 0));
        };
        if (escolha === 'protomaps') $('download-status').textContent = 'Exibindo a área baixada do Protomaps.';
        else if (usarCopia) $('download-status').textContent = 'Exibindo a área baixada do OpenFreeMap.';
      }
      if (baseAtiva) mapa.removeLayer(baseAtiva);
      baseAtiva = nova;
      if (baseAtiva) baseAtiva.addTo(mapa);
    } catch (error) {
      if (pedido !== sequenciaBase || bloqueado) return;
      if (baseAtiva) mapa.removeLayer(baseAtiva);
      baseAtiva = null;
      $('base').value = 'municipal';
      $('download-status').textContent = error.message || 'Não foi possível abrir esta base.';
    }
    atualizarCamadas();
  }

  function atualizarCamadas() {
    if (!rotulos || bloqueado) return;
    const base = $('base').value;
    const mostrarRuas = !base.startsWith('openfreemap') && base !== 'esri-ruas' && base !== 'protomaps';
    if (mostrarRuas) ruas.addTo(mapa);
    else ruas.remove();
    rotulos.mostrarGrupo('ruas', mostrarRuas);
    const mostrarQuadras = $('quarteiroes').checked;
    if (mostrarQuadras) quadras.addTo(mapa);
    else quadras.remove();
    $('etiquetas').disabled = !mostrarQuadras;
    rotulos.mostrarGrupo('quadras', mostrarQuadras && $('etiquetas').checked);
    const sateliteAtivo = base === 'esri' || base.startsWith('ortofoto');
    quadras.setStyle(sateliteAtivo
      ? {color: '#fff078', weight: 3, opacity: 1, fillColor: '#fff0a1', fillOpacity: .17}
      : {color: '#47766b', weight: 1, opacity: 1, fillColor: '#b5cbbf', fillOpacity: .1});
  }

  mapa.on('popupopen', () => { $('menu').open = false; });
  $('quarteiroes').addEventListener('change', atualizarCamadas);
  $('etiquetas').addEventListener('change', atualizarCamadas);
  $('base').addEventListener('change', () => {
    $('base').dataset.escolhida = '1';
    selecionarBase();
  });
  async function conferirBases(online=navigator.onLine){
    const copia=await window.CampoOffline.pacote(owner).catch(()=>null);
    const protomaps=await window.caches?.match('/static/vendor/protomaps/almirante.pmtiles?v='+versao).catch(()=>null);
    if(bloqueado)return;
    const disponiveis={municipal:true,openfreemap:online,ortofoto:online,esri:online,'esri-ruas':online,
      'openfreemap-offline':Boolean(copia?.base_openfreemap),
      'ortofoto-offline':Boolean(copia?.ortofoto),protomaps:Boolean(online||protomaps)};
    for(const opcao of $('base').options){
      opcao.disabled=!disponiveis[opcao.value];
      opcao.dataset.rotulo??=opcao.textContent;
      opcao.textContent=opcao.dataset.rotulo+(opcao.disabled?' · indisponível':'');
    }
    return disponiveis;
  }
  async function redeMudou(){
    const bases=await conferirBases();
    if(!bases)return;
    const atual=$('base').value;
    if(!bases[atual]){
      $('base').value=bases['ortofoto-offline']?'ortofoto-offline':
        bases['openfreemap-offline']?'openfreemap-offline':'municipal';
      await selecionarBase();
    }
  }
  window.addEventListener('offline',redeMudou);
  window.addEventListener('online',redeMudou);

  function aviso(texto) {
    $('retorno').textContent = texto;
    $('retorno').hidden = !texto;
  }

  function texto(tag, valor) {
    const e = document.createElement(tag);
    e.textContent = valor;
    return e;
  }

  function detalhes(feicao) {
    const p = feicao.properties;
    const caixa = texto('div', '');
    caixa.append(texto('strong', 'Ovitrampa ' + p.ovitrampa_id));
    const ficha = texto('dl', '');
    ficha.className = 'campo-mapa-ficha';
    const campos = [
      ['Diário', p.diarios.map(d => d.nome + (d.ordem > 0 ? ' · parada ' + d.ordem : '')).join(' / ')],
      ['Endereço', [p.rua, p.numero, p.complemento].filter(Boolean).join(', ')],
      ['Localidade', p.localidade], ['Bairro', p.bairro], ['Quarteirão', p.quarteirao],
      ['Instalação', p.localizacao], ['Situação', p.situacao],
      ['Última leitura', p.ovos == null ? p.resultado : p.ovos + ' ovos · ' + p.resultado],
      ['Semana da leitura', p.semana ? p.semana + '/' + p.ano : null],
      ['Coleta da leitura', p.data_coleta ? String(p.data_coleta).slice(0,10).split('-').reverse().join('/') : null],
      ['Latitude, longitude', feicao.geometry.coordinates.slice(0, 2).reverse().map(v => v.toFixed(6)).join(', ')],
    ];
    for (const [label, valor] of campos) {
      if (valor == null || valor === '') continue;
      ficha.append(texto('dt', label), texto('dd', valor));
    }
    caixa.append(ficha);
    const i=paradas.findIndex(item=>item===feicao);
    if(i>=0){
      const nav=texto('div','');
      nav.className='campo-painel-acoes';
      const anterior=texto('button','Anterior'), proxima=texto('button','Próxima parada');
      anterior.type=proxima.type='button';
      anterior.className=proxima.className='btn btn-outline';
      anterior.disabled=i===0;
      proxima.disabled=i===paradas.length-1;
      anterior.onclick=()=>mostrarParada(i-1);
      proxima.onclick=()=>mostrarParada(i+1);
      nav.append(anterior,proxima);
      caixa.append(nav);
    }
    return caixa;
  }

  function atualizarParada(){
    const item=paradas[indiceParada];
    let mensagem=item?`Parada ${indiceParada+1} de ${paradas.length} · Ovitrampa ${item.properties.ovitrampa_id}`:
      `${paradas.length} parada(s) com coordenadas`;
    if(item&&posicaoGPS){
      const [lon,lat]=item.geometry.coordinates;
      const metros=mapa.distance(posicaoGPS,[lat,lon]);
      mensagem+=' · cerca de '+(metros>=1000?(metros/1000).toLocaleString('pt-BR',{maximumFractionDigits:1})+' km':Math.round(metros)+' m');
      if(precisaoGPS>50)mensagem+=' · GPS com baixa precisão';
    }
    $('parada').textContent=mensagem;
    $('parada-anterior').disabled=indiceParada<=0;
    $('parada-proxima').disabled=indiceParada>=paradas.length-1;
  }
  function mostrarParada(indice){
    const item=paradas[indice];
    if(!item||bloqueado)return;
    indiceParada=indice;
    acompanhando=false;
    const [lon,lat]=item.geometry.coordinates;
    const onde=[lat,lon];
    mapa.setView(onde,Math.max(17,mapa.getZoom()),{animate:false});
    L.popup().setLatLng(onde).setContent(detalhes(item)).openOn(mapa);
    atualizarParada();
  }
  $('parada-anterior').onclick=()=>mostrarParada(indiceParada-1);
  $('parada-proxima').onclick=()=>mostrarParada(indiceParada+1);
  $('enquadrar').onclick=()=>{
    acompanhando=false;
    const limites=$('diario').value?marcas?.getBounds():quadras?.getBounds();
    if(limites?.isValid())mapa.fitBounds(limites,{maxZoom:17,padding:[25,25],animate:false});
  };

  function atualizarPontos(ajustar = false) {
    if (!dados) return;
    const diario = $('diario').value;
    const pontos = dados.ovitrampas.features.filter(({properties: p}) =>
      !diario || p.diarios.some(d => String(d.id) === diario));
    mapa.closePopup();
    const ordem=feature=>Number(feature.properties.diarios.find(item=>String(item.id)===diario)?.ordem)||Infinity;
    paradas=diario?pontos.filter(item=>item.properties.situacao!=='Inativa').sort((a,b)=>
      ordem(a)-ordem(b)||String(a.properties.ovitrampa_id).localeCompare(String(b.properties.ovitrampa_id),'pt-BR',{numeric:true})):[];
    indiceParada=-1;
    $('rota').hidden=!diario;
    atualizarParada();
    marcas?.remove();
    marcas = L.geoJSON(pontos, {
      pointToLayer: (feature, posicao) => {
        const inativa = feature.properties.situacao === 'Inativa';
        return L.marker(posicao, {
          pane: 'armadilhas', autoPanOnFocus: false, title: 'Ovitrampa ' + feature.properties.ovitrampa_id,
          icon: L.divIcon({html: texto('span', feature.properties.ovitrampa_id), className: 'campo-mapa-armadilha' + (inativa ? ' inativa' : ''),
            iconSize: [28, 28], iconAnchor: [14, 14]}),
        });
      },
      onEachFeature: (feature, marker) => {
        marker.on('click', () => {
          if(modoColeta)return;
          const indice=paradas.indexOf(feature);
          if(indice>=0){indiceParada=indice;atualizarParada();}
          L.popup().setLatLng(marker.getLatLng()).setContent(detalhes(feature)).openOn(mapa);
        });
      },
    }).addTo(mapa);
    if (ajustar && pontos.length === 1) mapa.setView(marcas.getLayers()[0].getLatLng(), 16, {animate: false});
    else if (ajustar && pontos.length) mapa.fitBounds(marcas.getBounds(), {maxZoom: 16, padding: [22, 22], animate: false});
    const semCoordenadas = diario ? dados.diarios.find(d => String(d.id) === diario)?.sem_coordenadas
      : dados.sem_coordenadas;
    $('status').textContent = (pontos.length === 1 ? '1 ovitrampa no mapa' : pontos.length + ' ovitrampas no mapa')
      + (semCoordenadas ? ' · ' + semCoordenadas + ' ativas sem coordenadas' : '')
      + (dados.offline ? ' · Cópia offline' : '');
  }

  function rotular(camada, label, cor, tipo) {
    return L.geoJSON(camada, {
      pane: tipo,
      style: {color: cor, weight: tipo === 'ruas' ? 0 : 1, fillColor: '#b5cbbf', fillOpacity: .1},
      onEachFeature: (feature, layer) => layer.on('click', ({latlng}) => {
        if (modoColeta) return;
        const rotulo = label(feature.properties);
        if (rotulo) L.popup().setLatLng(latlng).setContent(texto('span', rotulo)).openOn(mapa);
      }),
    }).addTo(mapa);
  }

  function etiquetas(ruas, quadras) {
    rotulos = window.GeoVSATTRotulos.create(mapa);
    ruas.eachLayer(layer => {
      const p = layer.feature.properties;
      const nome = p.nome || p.Nome || p.NOME || p.logradouro || p.name;
      if (nome) rotulos.add(layer, nome, {group: 'ruas', along: true, zoom: 16, zoomMax: 22, size: 11, offset: 3});
    });
    quadras.eachLayer(layer => {
      const numero = layer.feature.properties.id_quart;
      if (numero) rotulos.add(layer, numero, {group: 'quadras', zoom: 16, zoomMax: 22, size: 12});
    });
    rotulos.schedule();
  }

  function pararGPS() {
    if (vigia !== null) navigator.geolocation.clearWatch(vigia);
    vigia = null;
    acompanhando = false;
    gps?.remove();
    gps = null;
    posicaoGPS=null;precisaoGPS=null;atualizarParada();
    $('gps').setAttribute('aria-pressed', 'false');
    $('gps').textContent = 'Minha localização';
  }

  $('gps').addEventListener('click', () => {
    if (vigia !== null) { pararGPS(); aviso('Acompanhamento de localização encerrado.'); return; }
    if (!navigator.geolocation) { aviso('Localização indisponível neste aparelho.'); return; }
    acompanhando = true;
    let primeira = true;
    aviso('Buscando sua localização…');
    $('gps').setAttribute('aria-pressed', 'true');
    $('gps').textContent = 'Parar localização';
    vigia = navigator.geolocation.watchPosition(({coords}) => {
      const centro = [coords.latitude, coords.longitude];
      posicaoGPS=centro;precisaoGPS=coords.accuracy;atualizarParada();
      if (!gps) gps = L.layerGroup([
        L.circle(centro, {pane: 'gps', radius: coords.accuracy, color: '#176ed0', weight: 1, interactive: false}),
        L.circleMarker(centro, {pane: 'gps', radius: 8, color: '#fff', weight: 2, fillColor: '#176ed0',
          fillOpacity: 1, interactive: false}),
      ]).addTo(mapa);
      const [precisao, marcador] = gps.getLayers();
      precisao.setLatLng(centro).setRadius(coords.accuracy);
      marcador.setLatLng(centro);
      if (primeira) mapa.setView(centro, Math.max(17, mapa.getZoom()));
      else if (acompanhando) mapa.panTo(centro);
      primeira = false;
      if (!modoColeta) aviso('Precisão do GPS: cerca de ' + Math.round(coords.accuracy) + ' m.');
    }, ({code}) => {
      if (code === 1) {
        pararGPS();
        aviso('Permita o uso da localização nas configurações deste aparelho.');
      } else aviso('Aguardando sinal de localização. Tente em um local aberto.');
    }, {enableHighAccuracy: true, maximumAge: 3000, timeout: 15000});
  });
  mapa.on('dragstart', () => { acompanhando = false; });

  function marcarPonto(latlng) {
    ponto?.remove();
    ponto = L.circleMarker(latlng, {pane: 'gps', radius: 7, color: '#b3530a', fillOpacity: .8, interactive: false}).addTo(mapa);
    $('valor').value = latlng.lat.toFixed(6) + ', ' + latlng.lng.toFixed(6);
    $('ponto').hidden = false;
    aviso('Ponto marcado.');
  }
  let timer, inicio;
  const area = $('area');
  area.addEventListener('pointerdown', event => {
    if (!event.isPrimary) { clearTimeout(timer); return; }
    if (event.button !== 0 || event.target.closest('.leaflet-control')) return;
    inicio = {x: event.clientX, y: event.clientY};
    modoColeta = false;
    timer = setTimeout(() => { modoColeta = true; marcarPonto(mapa.mouseEventToLatLng(event)); }, 600);
  });
  area.addEventListener('pointermove', event => {
    if (inicio && Math.hypot(event.clientX - inicio.x, event.clientY - inicio.y) > 10) clearTimeout(timer);
  });
  for (const tipo of ['pointerup', 'pointercancel', 'pointerleave']) area.addEventListener(tipo, () => {
    clearTimeout(timer); inicio = null;
    if (modoColeta) setTimeout(() => { modoColeta = false; }, 400);
  });
  mapa.on('contextmenu', event => marcarPonto(event.latlng));
  $('limpar').addEventListener('click', () => {
    ponto?.remove();
    ponto = null;
    $('ponto').hidden = true;
    aviso('');
  });
  $('copiar').addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText($('valor').value);
      aviso('Coordenadas copiadas.');
    } catch {
      $('valor').select();
      aviso('Selecione e copie as coordenadas.');
    }
  });
  $('diario').addEventListener('change', () => atualizarPontos(true));
  window.addEventListener('pagehide', pararGPS);
  window.addEventListener('campo-bloqueado', () => {
    bloqueado = true;
    try {sessionStorage.removeItem(chaveVista);} catch {}
    pararGPS();
    mapa.remove();
    $('ponto').hidden = true;
    $('rota').hidden=true;
    $('enquadrar').disabled=true;
    $('diario').replaceChildren(new Option('Todos', ''));
    for (const id of ['diario', 'gps', 'base', 'quarteiroes', 'etiquetas']) $(id).disabled = true;
    $('status').textContent = 'Entre novamente na sua conta para abrir o mapa.';
  });

  async function abrir() {
    let resposta;
    if (navigator.onLine) {
      resposta = await fetch('/api/formularios/campo/mapa-ovitrampas', {
        cache: 'no-store', redirect: 'manual',
      }).catch(() => null);
      if (resposta && (resposta.type === 'opaqueredirect' || [401, 403].includes(resposta.status))) {
        throw Error('Entre novamente na sua conta para abrir o mapa.');
      }
    }
    if (resposta?.ok) dados = await resposta.json();
    else {
      const pacote = await window.CampoOffline.pacote(owner).catch(() => null);
      if (pacote?.mapa_ovitrampas) dados = {...pacote.mapa_ovitrampas, offline: true};
    }
    if (bloqueado) return;
    if (dados?.usuario !== owner) {
      throw Error('Conecte-se e prepare a Central para baixar o mapa neste aparelho.');
    }
    quadras = rotular(dados.quarteiroes, p => p.id_quart && ('Quarteirão ' + p.id_quart
      + (p.Localidade_nome ? ' · ' + p.Localidade_nome : '')), '#47766b', 'quarteiroes');
    ruas = rotular(dados.ruas, p => p.nome || p.Nome || p.NOME || p.logradouro || p.name, '#8a98a3', 'ruas');
    for (const {id, nome} of dados.diarios.sort((a, b) => a.nome.localeCompare(b.nome, 'pt-BR', {numeric: true}))) {
      $('diario').add(new Option(nome, id));
    }
    if (quadras.getBounds().isValid()) mapa.fitBounds(quadras.getBounds(), {animate: false});
    if(vista && [...$('diario').options].some(opcao=>opcao.value===vista.diario))$('diario').value=vista.diario;
    atualizarPontos();
    if(Array.isArray(vista?.centro)&&vista.centro.length===2&&vista.centro.every(Number.isFinite)&&
        Number.isFinite(vista.zoom)&&vista.zoom>=10&&vista.zoom<=22){
      mapa.setView(vista.centro,vista.zoom,{animate:false});
    }
    const guardarVista=()=>{
      if(bloqueado)return;
      const centro=mapa.getCenter();
      try {sessionStorage.setItem(chaveVista,JSON.stringify({
        diario:$('diario').value,centro:[centro.lat,centro.lng],zoom:mapa.getZoom()
      }));} catch {}
    };
    mapa.on('moveend',guardarVista);
    $('diario').addEventListener('change',guardarVista);
    etiquetas(ruas, quadras);
    if (!$('base').dataset.escolhida) {
      const bases=await conferirBases(!dados.offline&&navigator.onLine);
      if(!bases)return;
      $('base').value=bases.openfreemap?'openfreemap':bases['ortofoto-offline']?'ortofoto-offline':
        bases['openfreemap-offline']?'openfreemap-offline':'municipal';
      await selecionarBase();
    }
    atualizarCamadas();
  }

  abrir().catch(error => {
    if (!bloqueado) $('status').textContent = error.message || 'Não foi possível abrir o mapa.';
  });
})();
