(() => {
  'use strict';
  const root = document.getElementById('campo-agenda');
  const owner = Number(root.dataset.usuario);
  const $ = id => document.getElementById('agenda-' + id);
  const agente=Number(root.dataset.agente);
  const parametro=new URLSearchParams(location.search).get('data')||'';
  let dataSelecionada=/^20[0-9]{2}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])$/.test(parametro)?parametro:'';
  const diaHoje=()=>new Intl.DateTimeFormat('sv-SE',{timeZone:'America/Sao_Paulo'}).format(new Date());
  function mesDe(data){
    const [ano,m]=data.split('-').map(Number);
    return new Date(ano,m-1,1);
  }
  let mes=mesDe(dataSelecionada||diaHoje());
  let focarDia=false;
  let sequencia = 0;
  let bloqueado = false;

  function elemento(tag, texto, classe) {
    const item = document.createElement(tag);
    if (texto != null) item.textContent = texto;
    if (classe) item.className = classe;
    return item;
  }

  async function carregar() {
    const pedido = ++sequencia;
    const ano = mes.getFullYear();
    $('mes').textContent = mes.toLocaleDateString('pt-BR', {month: 'long', year: 'numeric'});
    $('status').textContent = 'Carregando agenda…';
    $('seguinte').hidden=true;
    $('grade').replaceChildren();
    $('legenda').replaceChildren();
    $('eventos').replaceChildren();
    $('detalhes').hidden = true;
    let dados, offline = false;
    if (navigator.onLine) {
      const resposta = await fetch('/api/formularios/campo/agenda?ano=' + ano,
        {cache: 'no-store', redirect: 'manual'}).catch(() => null);
      if (resposta && (resposta.type === 'opaqueredirect' || [401, 403].includes(resposta.status))) {
        if (pedido === sequencia) $('status').textContent = 'Entre novamente na sua conta para consultar a agenda.';
        return;
      }
      if (resposta?.ok) dados = await resposta.json().catch(()=>null);
    }
    if (!dados) {
      const pacote = await window.CampoOffline.pacote(owner).catch(() => null);
      dados = pacote?.agenda?.find(item => item.ano === ano);
      offline = true;
    }
    if (pedido !== sequencia || bloqueado) return;
    if (!dados || dados.usuario !== owner || !Array.isArray(dados.eventos)) {
      $('status').textContent = offline ? 'Ano indisponível offline. Conecte-se e prepare a Central novamente.' : 'Agenda indisponível.';
      return;
    }
    $('status').textContent = offline ? 'Cópia offline · '+(dados.baixado_em
      ?new Date(dados.baixado_em).toLocaleDateString('pt-BR'):'atualizada na preparação da Central.') : 'Calendário de ovitrampas e feriados.';
    const prefixo = ano + '-' + String(mes.getMonth() + 1).padStart(2, '0') + '-';
    const hoje=diaHoje();
    const somenteMeus=$('meus');
    const temEquipe=dados.eventos.every(item=>Array.isArray(item.agentes_ids));
    if(somenteMeus){
      somenteMeus.disabled=!temEquipe;
      somenteMeus.title=temEquipe?'':'Atualize a cópia offline para filtrar pela equipe.';
    }
    const visiveis=dados.eventos.filter(item=>!somenteMeus?.checked||!temEquipe||
      item.movimento==='feriado'||item.agentes_ids.includes(agente));
    const eventos = visiveis.filter(item => String(item.data).startsWith(prefixo));
    const proximo=visiveis.filter(item=>item.movimento!=='feriado'&&item.data>=hoje)
      .sort((a,b)=>a.data.localeCompare(b.data))[0];
    if(proximo){
      $('seguinte').hidden=false;
      $('seguinte').textContent='Próxima atividade · '+proximo.data.slice(5).split('-').reverse().join('/');
      $('seguinte').onclick=()=>{
        dataSelecionada=proximo.data;
        mes=mesDe(dataSelecionada);
        focarDia=true;
        carregar();
      };
    }
    const porDia = new Map();
    for (const item of eventos) {
      const dia = Number(String(item.data).slice(8, 10));
      if (!porDia.has(dia)) porDia.set(dia, []);
      porDia.get(dia).push(item);
    }
    for (const nome of ['Dom', 'Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb'])
      $('grade').append(elemento('span', nome, 'campo-agenda-semana'));
    for (let i = 0; i < mes.getDay(); i++) $('grade').append(elemento('span', '', 'campo-agenda-vazio'));
    const ultimo = new Date(ano, mes.getMonth() + 1, 0).getDate();
    function corDo(item) {
      return /^#[0-9a-f]{6}$/i.test(item.grupo_cor || '') ? item.grupo_cor :
        (item.movimento === 'feriado' ? '#64748b' : '#0f766e');
    }
    function mostrarDia(dia, itens) {
      dataSelecionada=prefixo+String(dia).padStart(2,'0');
      for(const botao of $('grade').querySelectorAll('button[data-data]'))
        botao.setAttribute('aria-pressed',String(botao.dataset.data===dataSelecionada));
      $('eventos').replaceChildren();
      $('eventos-titulo').textContent = String(dia).padStart(2, '0') + ' de ' +
        mes.toLocaleDateString('pt-BR', {month: 'long'});
      for (const item of itens) {
        const card = elemento('article', null, 'campo-agenda-evento');
        card.style.borderLeftColor = corDo(item);
        card.append(elemento('strong', item.movimento === 'feriado' ? item.grupo_nome || 'Feriado' :
          item.movimento_label + ' · ' + (item.grupo_nome || 'Ovitrampas')));
        for (const [label, valor] of [['Localidades', item.grupo_localidades], ['Agentes', item.agentes_nomes],
          ['Ciclo', item.ciclo], ['Observações', item.observacoes]]) {
          if (valor) card.append(elemento('p', label + ': ' + valor));
        }
        $('eventos').append(card);
      }
      $('detalhes').hidden = false;
    }
    for (let dia = 1; dia <= ultimo; dia++) {
      const itens = porDia.get(dia) || [];
      const celula = elemento(itens.length ? 'button' : 'span', String(dia), 'campo-agenda-dia');
      const data = new Date(ano, mes.getMonth(), dia);
      if ([0, 6].includes(data.getDay())) celula.classList.add('fim-semana');
      const iso=prefixo+String(dia).padStart(2,'0');
      if(iso===hoje){
        celula.classList.add('hoje');
        celula.setAttribute('aria-current','date');
      }
      if (itens.length) {
        celula.type = 'button';
        celula.dataset.data=iso;
        celula.setAttribute('aria-pressed','false');
        celula.classList.add('tem-evento');
        const cores=[...new Set(itens.map(corDo))];
        const marca=elemento('span',null,'campo-agenda-marcas');
        marca.setAttribute('aria-hidden','true');
        for(const cor of cores.slice(0,3)){
          const ponto=elemento('span');
          ponto.style.backgroundColor=cor;
          marca.append(ponto);
        }
        if(itens.length>1)marca.append(elemento('small',String(itens.length)));
        celula.append(marca);
        celula.setAttribute('aria-label', dia + ' · ' + itens.map(item => item.grupo_nome || item.movimento_label).join(', '));
        celula.onclick = () => mostrarDia(dia, itens);
      }
      $('grade').append(celula);
    }
    if(dataSelecionada.startsWith(prefixo)){
      const dia=Number(dataSelecionada.slice(8));
      if(porDia.has(dia)){
        mostrarDia(dia,porDia.get(dia));
        if(focarDia){
          $('eventos-titulo').focus({preventScroll:true});
          $('detalhes').scrollIntoView({block:'nearest'});
        }
      }
      focarDia=false;
    }
    const legenda = new Map();
    for (const item of eventos) {
      const nome = item.grupo_nome || (item.movimento === 'feriado' ? 'Feriado' : 'Grupo');
      legenda.set(item.movimento === 'feriado' ? 'feriado:' + nome : 'grupo:' + nome, {nome, cor: corDo(item)});
    }
    for (const item of legenda.values()) {
      const linha = elemento('div', null, 'campo-agenda-legenda-item');
      const amostra = elemento('span', null, 'campo-agenda-cor');
      amostra.style.backgroundColor = item.cor;
      linha.append(amostra, elemento('span', item.nome));
      $('legenda').append(linha);
    }
    if (!legenda.size) $('legenda').append(elemento('p', 'Sem movimentos no mês.'));

  }
  function mudar(delta) { mes = new Date(mes.getFullYear(), mes.getMonth() + delta, 1); carregar(); }
  $('meus')?.addEventListener('change',carregar);
  $('anterior').onclick = () => mudar(-1);
  $('proximo').onclick = () => mudar(1);
  $('hoje').onclick = () => { dataSelecionada=diaHoje(); mes=mesDe(dataSelecionada); carregar(); };
  addEventListener('online', carregar);
  addEventListener('offline', carregar);
  addEventListener('campo-bloqueado', () => {
    bloqueado = true; sequencia++; $('seguinte').hidden=true; $('grade').replaceChildren(); $('legenda').replaceChildren();
    $('eventos').replaceChildren(); $('detalhes').hidden = true;
    $('status').textContent = 'Entre novamente na sua conta para consultar a agenda.';
  });
  carregar();
})();
