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
  let copiandoBase = false;
  let rota = null;
  let processadorRota = null;
  const versao = encodeURIComponent(document.documentElement.dataset.versao);
  const satelite = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {
    maxZoom: 22, maxNativeZoom: 19, attribution: 'Imagens © Esri e colaboradores',
  });

  async function selecionarBase() {
    const pedido = ++sequenciaBase;
    const escolha = $('base').value;
    $('download-status').textContent = '';
    try {
      let nova = null;
      if (escolha === 'esri') {
        if (!navigator.onLine) throw Error('Conecte-se para usar a imagem de satélite.');
        nova = satelite;
      } else if (escolha === 'openfreemap' || escolha === 'openfreemap-offline') {
        const {criarBaseVetorial, criarBaseVetorialOffline} = await import('/static/js/geovsatt_vetorial.mjs?v=' + versao);
        const pacote = await window.CampoOffline.pacote(owner);
        if (pedido !== sequenciaBase || bloqueado) return;
        const usarCopia = escolha === 'openfreemap-offline' || !navigator.onLine;
        if (usarCopia && !pacote?.base_openfreemap) {
          throw Error('Conecte-se e baixe a área do OpenFreeMap para usar sem internet.');
        }
        nova = usarCopia ? criarBaseVetorialOffline(mapa, pacote.base_openfreemap) : criarBaseVetorial(mapa);
        // Mantém o centro do canvas vetorial alinhado à malha quando o mapa gira.
        nova._update = function () {
          if (!this._map || !this._glMap || this._zooming) return;
          this._offset = this._map.containerPointToLayerPoint([0, 0]);
          const centro = this._map.containerPointToLayerPoint(this._map.getSize().divideBy(2));
          L.DomUtil.setPosition(this._container, this._roundPoint(centro.subtract(this.getSize().divideBy(2))));
          this._transformGL(this._glMap);
        };
        if (usarCopia) $('download-status').textContent = 'Exibindo a área baixada do OpenFreeMap.';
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
  }

  $('base').addEventListener('change', selecionarBase);
  mapa.on('rotate', () => { if (baseAtiva?._glMap) baseAtiva._update(); });
  window.addEventListener('offline', () => {
    if ($('base').value !== 'municipal') selecionarBase();
  });
  $('baixar').addEventListener('click', async () => {
    if (copiandoBase) return;
    copiandoBase = true;
    $('baixar').disabled = true;
    try {
      if (!navigator.onLine) throw Error('Conecte-se para baixar a área.');
      if (!await window.CampoOffline.pacote(owner)) {
        throw Error('Prepare a Central para uso offline antes de baixar a área.');
      }
      const limites = mapa.getBounds();
      const recorte = [limites.getWest(), limites.getSouth(), limites.getEast(), limites.getNorth()];
      const resposta = await fetch('/api/formularios/campo/mapa-ovitrampas/openfreemap', {
        method: 'POST', cache: 'no-store', credentials: 'same-origin',
        headers: {'Content-Type': 'application/json', 'X-CSRFToken': document.querySelector('[name="csrf-token"]').content},
        body: JSON.stringify({recorte}),
      });
      if (!resposta.ok || !resposta.body) {
        const erro = await resposta.json().catch(() => null);
        throw Error(erro?.erro || 'Não foi possível baixar a área.');
      }
      const {lerBaseVetorial} = await import('/static/js/geovsatt_dados_offline.mjs?v=' + versao);
      const copia = await lerBaseVetorial(resposta.body, 50000000, (atual, total) => {
        $('download-status').textContent = 'Baixando OpenFreeMap · ' + atual + ' de ' + total;
      });
      if (bloqueado) throw Error('Entre novamente na sua conta.');
      const sessao = await fetch('/api/formularios/kobo/versao-offline', {cache: 'no-store', redirect: 'manual'});
      if (!sessao.ok || (await sessao.json()).usuario !== owner) throw Error('A conta mudou durante o download.');
      await window.CampoOffline.guardarBase(owner, copia);
      $('download-status').textContent = 'Área do OpenFreeMap salva para uso offline.';
    } catch (error) {
      $('download-status').textContent = error.message || 'Não foi possível baixar a área.';
    } finally {
      copiandoBase = false;
      $('baixar').disabled = false;
    }
  });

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
    return caixa;
  }

  function atualizarPontos(ajustar = false) {
    if (!dados) return;
    const diario = $('diario').value;
    limparRota();
    $('rota').disabled = !diario;
    const pontos = dados.ovitrampas.features.filter(({properties: p}) =>
      !diario || p.diarios.some(d => String(d.id) === diario));
    marcas?.remove();
    marcas = L.geoJSON(pontos, {
      pointToLayer: (feature, posicao) => {
        const inativa = feature.properties.situacao === 'Inativa';
        return L.marker(posicao, {
          pane: 'armadilhas', autoPanOnFocus: false, title: 'Ovitrampa ' + feature.properties.ovitrampa_id,
          icon: L.divIcon({className: 'campo-mapa-armadilha' + (inativa ? ' inativa' : ''),
            iconSize: [28, 28], iconAnchor: [14, 14]}),
        });
      },
      onEachFeature: (feature, marker) => {
        marker.on('click', () => {
          if (!modoColeta) L.popup().setLatLng(marker.getLatLng()).setContent(detalhes(feature)).openOn(mapa);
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

  function limparRota() {
    processadorRota?.terminate();
    processadorRota = null;
    rota?.remove();
    rota = null;
    $('rota').setAttribute('aria-pressed', 'false');
    $('rota').textContent = 'Mostrar rota do diário';
    $('rota-status').textContent = '';
  }

  $('rota').addEventListener('click', () => {
    if ($('rota').getAttribute('aria-pressed') === 'true') { limparRota(); return; }
    const diario = $('diario').value;
    const paradas = dados.ovitrampas.features.flatMap(feature => {
      const vinculo = feature.properties.diarios.find(d => String(d.id) === diario);
      return vinculo ? [{ordem: vinculo.ordem, coordenadas: feature.geometry.coordinates}] : [];
    }).sort((a,b) => a.ordem - b.ordem);
    if (paradas.length < 2) { $('rota-status').textContent = 'São necessárias duas ovitrampas com coordenadas.'; return; }
    if (paradas.some((p,i) => !p.ordem || i && p.ordem === paradas[i-1].ordem)) {
      $('rota-status').textContent = 'Confira a sequência cadastrada das ovitrampas neste diário.';
      return;
    }
    $('rota').setAttribute('aria-pressed', 'true');
    $('rota').textContent = 'Ocultar rota';
    $('rota-status').textContent = 'Calculando a rota pela malha de ruas…';
    processadorRota = new Worker('/static/js/campo_rota_ovitrampas.js?v=' + versao);
    processadorRota.onmessage = ({data}) => {
      processadorRota?.terminate();
      processadorRota = null;
      if (data.erro) { limparRota(); $('rota-status').textContent = data.erro; return; }
      const linhas = tipo => data.partes.filter(p => p.aproximado === tipo)
        .map(p => [p.a.slice().reverse(), p.b.slice().reverse()]);
      rota = L.layerGroup([
        L.polyline(linhas(false), {color: '#6c38b5', weight: 4, opacity: .9, interactive: false}),
        L.polyline(linhas(true), {color: '#6c38b5', weight: 4, opacity: .9, dashArray: '6 7', interactive: false}),
      ]).addTo(mapa);
      const faltam = dados.diarios.find(d => String(d.id) === diario)?.sem_coordenadas || 0;
      $('rota-status').textContent = 'Rota aproximada · trechos pontilhados indicam ligações estimadas.'
        + (faltam ? ' ' + faltam + ' armadilha(s) sem coordenadas ficaram fora da rota.' : '');
    };
    processadorRota.onerror = () => { limparRota(); $('rota-status').textContent = 'Não foi possível calcular a rota.'; };
    processadorRota.postMessage({ruas: dados.ruas, pontos: paradas.map(p => p.coordenadas)});
  });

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
    const rotulos = window.GeoVSATTRotulos.create(mapa);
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
    $('ponto').scrollIntoView({block: 'nearest', behavior: 'smooth'});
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
  window.addEventListener('pagehide', () => { pararGPS(); limparRota(); });
  window.addEventListener('campo-bloqueado', () => {
    bloqueado = true;
    limparRota();
    pararGPS();
    mapa.remove();
    $('ponto').hidden = true;
    $('diario').replaceChildren(new Option('Todos', ''));
    for (const id of ['diario', 'gps', 'base', 'baixar', 'rota']) $(id).disabled = true;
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
    const quadras = rotular(dados.quarteiroes, p => p.id_quart && ('Quarteirão ' + p.id_quart
      + (p.Localidade_nome ? ' · ' + p.Localidade_nome : '')), '#47766b', 'quarteiroes');
    const ruas = rotular(dados.ruas, p => p.nome || p.Nome || p.NOME || p.logradouro || p.name, '#8a98a3', 'ruas');
    for (const {id, nome} of dados.diarios.sort((a, b) => a.nome.localeCompare(b.nome, 'pt-BR', {numeric: true}))) {
      $('diario').add(new Option(nome, id));
    }
    if (quadras.getBounds().isValid()) mapa.fitBounds(quadras.getBounds(), {animate: false});
    atualizarPontos();
    etiquetas(ruas, quadras);
  }

  abrir().catch(error => {
    if (!bloqueado) $('status').textContent = error.message || 'Não foi possível abrir o mapa.';
  });
})();
