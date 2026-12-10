(() => {
  const area = document.getElementById('cond-mapa-localizacao');
  if (!area) return;
  const latitude = document.querySelector('[name="latitude"]');
  const longitude = document.querySelector('[name="longitude"]');
  const details = area.closest('details');
  let mapa, marcador;
  const position = () => {
    const lat = Number(latitude.value), lng = Number(longitude.value);
    return latitude.value && longitude.value && Number.isFinite(lat) && Number.isFinite(lng)
      && lat >= -90 && lat <= 90 && lng >= -180 && lng <= 180 ? [lat, lng] : null;
  };
  function mostrarMarcador(latlng) {
    if (marcador) marcador.setLatLng(latlng);
    else {
      marcador = L.marker(latlng, {draggable: true}).addTo(mapa);
      marcador.on('dragend', () => colocar(marcador.getLatLng()));
    }
  }
  function colocar(latlng) {
    latitude.value = Number(latlng.lat).toFixed(6);
    longitude.value = Number(latlng.lng).toFixed(6);
    mostrarMarcador(latlng);
  }
  function atualizarDigitacao() {
    if (!mapa) return;
    const atual = position();
    if (!atual) {
      if (marcador) marcador.remove();
      marcador = null;
      return;
    }
    mostrarMarcador({lat: atual[0], lng: atual[1]});
    mapa.panTo(atual);
  }
  latitude.addEventListener('change', atualizarDigitacao);
  longitude.addEventListener('change', atualizarDigitacao);
  details.addEventListener('toggle', () => {
    if (!details.open) return;
    if (!mapa) {
      mapa = L.map(area).setView(position() || [-25.32, -49.31], position() ? 17 : 12);
      L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {
        maxZoom: 20, maxNativeZoom: 19, attribution: 'Imagens © Esri e colaboradores',
      }).addTo(mapa);
      const inicial = position();
      if (inicial) mostrarMarcador({lat: inicial[0], lng: inicial[1]});
      mapa.on('click', event => colocar(event.latlng));
    }
    requestAnimationFrame(() => mapa.invalidateSize());
  });
})();
