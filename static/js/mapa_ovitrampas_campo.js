(() => {
  'use strict';
  const root = document.getElementById('campo-mapa-ovitrampas');
  const owner = Number(root.dataset.usuario);
  const $ = id => document.getElementById('campo-mapa-' + id);
  const mapa = L.map($('area'), {preferCanvas: true, maxZoom: 22, minZoom: 10, zoomAnimation: false, keyboard: false}).setView([-25.32, -49.31], 12);
  for (const [pane, z] of [['quarteiroes', 410], ['ruas', 420], ['armadilhas', 430], ['gps', 440]]) {
    mapa.createPane(pane).style.zIndex = z;
  }
  L.control.scale({imperial: false}).addTo(mapa);
  mapa.attributionControl.setPrefix(false);
  mapa.attributionControl.addAttribution('VSATT · IBGE');
  let dados, marcas, gps, ponto;
  let modoColeta = false;
  let vigia = null;
  let acompanhando = false;
  let bloqueado = false;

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
          if (modoColeta) marcarPonto(marker.getLatLng());
          else L.popup().setLatLng(marker.getLatLng()).setContent(detalhes(feature)).openOn(mapa);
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
      style: {color: cor, weight: tipo === 'ruas' ? 2 : 1, fillColor: '#b5cbbf', fillOpacity: .1},
      onEachFeature: (feature, layer) => layer.on('click', ({latlng}) => {
        if (modoColeta) return;
        const rotulo = label(feature.properties);
        if (rotulo) L.popup().setLatLng(latlng).setContent(texto('span', rotulo)).openOn(mapa);
      }),
    }).addTo(mapa);
  }

  function etiquetas(ruas, quadras) {
    const nomeRua = p => p.nome || p.Nome || p.NOME || p.logradouro || p.name;
    const rotulos = L.layerGroup().addTo(mapa);
    const regioes = new Set();
    const candidatos = [
      [ruas, nomeRua, 'via'],
      [quadras, p => p.id_quart, 'quadra'],
    ];
    mapa.on('moveend zoomend', atualizar);
    function atualizar() {
      rotulos.clearLayers();
      if (mapa.getZoom() < 16) return;
      regioes.clear();
      const area = mapa.getSize();
      const vistos = new Set();
      for (const [camada, obter, classe] of candidatos) {
        camada.eachLayer(layer => {
          if (!mapa.getBounds().intersects(layer.getBounds())) return;
          const valor = obter(layer.feature.properties);
          if (!valor || vistos.has(String(valor)) || vistos.size >= 36) return;
          const posicao = layer.getCenter();
          const px = mapa.latLngToContainerPoint(posicao);
          const largura = Math.min(140, String(valor).length * 6 + 12);
          if (px.x < largura / 2 || px.x > area.x - largura / 2 || px.y < 36 || px.y > area.y - 24) return;
          const coluna = Math.floor(px.x / 45);
          const linha = Math.floor(px.y / 25);
          const alcance = Math.ceil(largura / 90);
          const celulas = Array.from({length: 2 * alcance + 1}, (_, i) => coluna + i - alcance + '/' + linha);
          if (celulas.some(k => regioes.has(k))) return;
          vistos.add(String(valor));
          celulas.forEach(k => regioes.add(k));
          const tag = texto('span', valor);
          tag.className = 'campo-mapa-etiqueta ' + classe;
          L.marker(posicao, {interactive: false, keyboard: false, icon: L.divIcon({
            html: tag, className: 'campo-mapa-etiqueta-eixo', iconSize: [0, 0],
          })}).addTo(rotulos);
        });
      }
    }
    atualizar();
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

  function terminarColeta() {
    modoColeta = false;
    $('coordenadas').setAttribute('aria-pressed', 'false');
    $('coordenadas').textContent = 'Coletar coordenadas';
    $('area').classList.remove('selecionando');
  }

  $('coordenadas').addEventListener('click', () => {
    if (modoColeta) { terminarColeta(); aviso(''); return; }
    modoColeta = true;
    mapa.closePopup();
    $('coordenadas').setAttribute('aria-pressed', 'true');
    $('coordenadas').textContent = 'Cancelar seleção';
    $('area').classList.add('selecionando');
    aviso('Toque no mapa para marcar um ponto.');
  });
  function marcarPonto(latlng) {
    terminarColeta();
    ponto?.remove();
    ponto = L.circleMarker(latlng, {pane: 'gps', radius: 7, color: '#b3530a', fillOpacity: .8, interactive: false}).addTo(mapa);
    $('valor').value = latlng.lat.toFixed(6) + ', ' + latlng.lng.toFixed(6);
    $('ponto').hidden = false;
    aviso('Ponto marcado.');
  }
  mapa.on('click', ({latlng}) => { if (modoColeta) marcarPonto(latlng); });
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
    pararGPS();
    mapa.remove();
    $('ponto').hidden = true;
    $('diario').replaceChildren(new Option('Todos', ''));
    for (const id of ['diario', 'gps', 'coordenadas']) $(id).disabled = true;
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
