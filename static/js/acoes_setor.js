(function(){
  const $ = id => document.getElementById(id);
  const camposTexto = [
    'caso', 'localidade', 'local', 'endereco', 'tema', 'contexto', 'responsavel_nome', 'responsavel_cargo',
    'resultados', 'parceiros', 'coordenadas', 'observacoes'
  ];
  const fmtNumero = new Intl.NumberFormat('pt-BR');
  const fmtMes = new Intl.DateTimeFormat('pt-BR', {month:'short', timeZone:'UTC'});
  let registros = [];
  let registroAberto = null;
  let galeriaAnexosCarregada = false;
  let relatorioCarregado = false;
  let registrosRelatorio = [];
  const anexosPorAcao = {};
  const dialog = $('acao-dialog');

  function esc(valor){
    return String(valor ?? '').replace(/[&<>"']/g, ch => ({
      '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
    }[ch]));
  }

  function normalizar(valor){
    return String(valor || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  }

  function dataPartes(valor){
    const partes = String(valor || '').slice(0,10).split('-');
    if(partes.length !== 3) return {dia:'--', mes:'---', ano:''};
    const data = new Date(Date.UTC(Number(partes[0]), Number(partes[1])-1, Number(partes[2])));
    return {
      dia:String(Number(partes[2])).padStart(2,'0'),
      mes:fmtMes.format(data).replace('.',''),
      ano:partes[0],
    };
  }

  function dataBR(valor){
    const p=dataPartes(valor);
    return p.ano ? `${p.dia}/${String(new Date(`${valor}T00:00:00Z`).getUTCMonth()+1).padStart(2,'0')}/${p.ano}` : '-';
  }

  function dataHoraBR(valor){
    if(!valor)return '';
    const [data,hora=''] = String(valor).split('T');
    return `${dataBR(data)}${hora ? ` às ${hora.slice(0,5)}` : ''}`;
  }

  function tamanhoBR(bytes){
    const n=Number(bytes||0);
    if(n>=1024*1024)return `${(n/1024/1024).toFixed(1).replace('.',',')} MB`;
    if(n>=1024)return `${Math.round(n/1024)} KB`;
    return `${n} B`;
  }

  function horaRange(r){
    if(r.hora_inicio&&r.hora_fim)return `${r.hora_inicio} - ${r.hora_fim}`;
    return r.hora_inicio||r.hora_fim||'';
  }

  function checkedValues(name){
    return Array.from(document.querySelectorAll(`input[name="${name}"]:checked`)).map(opt=>opt.value);
  }

  function setCheckedValues(name,values){
    const selecionados=new Set((values||[]).map(String));
    document.querySelectorAll(`input[name="${name}"]`).forEach(opt=>{
      opt.checked=selecionados.has(opt.value);
    });
  }

  function labelsLista(values){
    return (values||[]).filter(Boolean).join(', ');
  }

  function setParametro(params,id,nome){
    const valor=$(id)?.value?.trim();
    if(valor)params.set(nome,valor);
  }

  function params(){
    const p=new URLSearchParams();
    setParametro(p,'acoes-busca','busca');
    setParametro(p,'acoes-filtro-tipo','tipo');
    setParametro(p,'acoes-filtro-situacao','situacao');
    setParametro(p,'acoes-filtro-periodo','periodo');
    setParametro(p,'acoes-filtro-localidade','localidade');
    setParametro(p,'acoes-filtro-caso','caso');
    setParametro(p,'acoes-filtro-agente','id_agente');
    setParametro(p,'acoes-data-inicio','data_inicio');
    setParametro(p,'acoes-data-fim','data_fim');
    return p.toString();
  }

  function paramsAnexos(){
    const p=new URLSearchParams();
    setParametro(p,'acoes-anexos-busca','busca');
    setParametro(p,'acoes-anexos-tipo-acao','tipo_acao');
    setParametro(p,'acoes-anexos-tipo-arquivo','tipo_arquivo');
    setParametro(p,'acoes-anexos-localidade','localidade');
    setParametro(p,'acoes-anexos-caso','caso');
    setParametro(p,'acoes-anexos-agente','id_agente');
    setParametro(p,'acoes-anexos-data-inicio','data_inicio');
    setParametro(p,'acoes-anexos-data-fim','data_fim');
    return p.toString();
  }

  function paramsRelatorio(){
    const p=new URLSearchParams();
    setParametro(p,'acoes-relatorio-busca','busca');
    setParametro(p,'acoes-relatorio-tipo','tipo');
    setParametro(p,'acoes-relatorio-situacao','situacao');
    setParametro(p,'acoes-relatorio-periodo','periodo');
    setParametro(p,'acoes-relatorio-localidade','localidade');
    setParametro(p,'acoes-relatorio-caso','caso');
    setParametro(p,'acoes-relatorio-agente','id_agente');
    setParametro(p,'acoes-relatorio-data-inicio','data_inicio');
    setParametro(p,'acoes-relatorio-data-fim','data_fim');
    setParametro(p,'acoes-relatorio-ordem','ordem');
    p.set('imagens',$('acoes-relatorio-imagens').checked?'1':'0');
    return p.toString();
  }

  async function api(url,opts={}){
    const resp=await fetch(url,opts);
    const data=await resp.json().catch(()=>({}));
    if(!resp.ok)throw new Error(data.erro||`Erro HTTP ${resp.status}`);
    return data;
  }

  function payload(){
    const educativa=$('acao-tipo').value==='educativa';
    const data={
      tipo:$('acao-tipo').value,
      equipamento_uid:equipamentoUID,
      acs:[...acsPresentes],
      situacao:$('acao-situacao').value,
      data:$('acao-data').value,
      data_fim:$('acao-data-fim').value,
      periodo:document.querySelector('input[name="acao-periodo"]:checked')?.value||'',
      hora_inicio:$('acao-hora-inicio').value,
      hora_fim:$('acao-hora-fim').value,
      publico_aproximado:$('acao-publico').value,
      tipo_atividade_realizada:educativa?checkedValues('acao-tipo-atividade-realizada'):[],
      publico_alvo:educativa?checkedValues('acao-publico-alvo'):[],
      recurso_utilizado:educativa?checkedValues('acao-recurso-utilizado'):[],
      agentes:checkedValues('acao-agente'),
    };
    camposTexto.forEach(campo=>{data[campo]=$(`acao-${campo}`).value.trim();});
    return data;
  }

  function limparCamposEducativos(){
    setCheckedValues('acao-tipo-atividade-realizada',[]);
    setCheckedValues('acao-publico-alvo',[]);
    setCheckedValues('acao-recurso-utilizado',[]);
  }

  function atualizarCamposEducativos(){
    const educativa=$('acao-tipo').value==='educativa';
    document.querySelectorAll('.acoes-educativa-only').forEach(el=>{
      el.hidden=!educativa;
      el.classList.toggle('acoes-educativa-hidden',!educativa);
    });
    if(!educativa)limparCamposEducativos();
  }

  let equipamentos = [];
  let catalogoACS = [];
  let equipamentoUID = '';
  let acsPresentes = new Set();
  let carregouCatalogo = false;

  function chaveCatalogo(valor){
    return String(valor||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().trim();
  }

  function renderCatalogo(){
    const localidade=chaveCatalogo($('acao-localidade').value);
    const busca=chaveCatalogo($('acao-equipamento-busca').value);
    const geral=$('acao-equipamentos-todos').checked || !localidade;
    const seletor=$('acao-equipamento');
    const atual=equipamentos.find(item=>item.uid===equipamentoUID);
    seletor.replaceChildren(new Option('Sem equipamento vinculado',''));
    if(equipamentoUID){
      seletor.add(new Option(atual?.nome||$('acao-local').value||'Equipamento vinculado',equipamentoUID));
    }
    for(const item of equipamentos){
      if(item.uid===equipamentoUID || (!geral && chaveCatalogo(item.localidade)!==localidade)) continue;
      if(busca && !chaveCatalogo(item.nome).includes(busca)) continue;
      seletor.add(new Option(item.nome+(item.localidade?' · '+item.localidade:''),item.uid));
    }
    seletor.value=equipamentoUID;
    $('acao-equipamento-status').textContent=carregouCatalogo && seletor.options.length===1
      ? 'Nenhum equipamento disponível para a busca.' : '';
    const naLocalidade = item => (item.localidades||[]).some(nome=>chaveCatalogo(nome)===localidade);
    const buscaACS=chaveCatalogo($('acao-acs-busca').value);
    const porOrdem = [...catalogoACS].sort((a,b)=>Number(naLocalidade(b))-Number(naLocalidade(a))
      || a.nome.localeCompare(b.nome,'pt-BR'));
    const opcoes = porOrdem.filter(item=>acsPresentes.has(item.acs_codigo)||chaveCatalogo(item.nome).includes(buscaACS));
    $('acao-acs-lista').replaceChildren(...opcoes.map(item=>{
      const label=document.createElement('label');
      const campo=document.createElement('input');
      campo.type='checkbox';
      campo.checked=acsPresentes.has(item.acs_codigo);
      campo.addEventListener('change',()=>{
        if(campo.checked)acsPresentes.add(item.acs_codigo);
        else acsPresentes.delete(item.acs_codigo);
      });
      label.append(campo,document.createTextNode(item.nome));
      return label;
    }));
  }

  async function carregarCatalogo(){
    if(carregouCatalogo)return;
    const dados=await api('/api/acoes-setor/equipamentos');
    equipamentos=dados.equipamentos.sort((a,b)=>a.nome.localeCompare(b.nome,'pt-BR'));
    catalogoACS=dados.acs;
    carregouCatalogo=true;
    renderCatalogo();
  }

  function escolherEquipamento(){
    equipamentoUID=$('acao-equipamento').value;
    const item=equipamentos.find(e=>e.uid===equipamentoUID);
    if(item){
      $('acao-local').value=item.nome;
      $('acao-endereco').value=item.endereco||'';
      $('acao-coordenadas').value=`${item.latitude}, ${item.longitude}`;
      if(item.localidade)$('acao-localidade').value=item.localidade;
    }
    renderCatalogo();
  }

  let pendentesAnexos=[];
  let enviandoAnexos=false;
  let salvando=false;

  function selecionarAnexos(arquivos){
    if(enviandoAnexos || salvando)return;
    pendentesAnexos.push(...arquivos);
    atualizarEstadoAnexos();
  }

  function listarPendentes(){
    $('acao-anexos-pendentes').replaceChildren(...pendentesAnexos.map((arquivo,i)=>{
      const li=document.createElement('li');
      const botao=document.createElement('button');
      botao.type='button';
      botao.className='btn btn-outline btn-sm';
      botao.textContent='Remover';
      botao.disabled=enviandoAnexos || salvando;
      botao.setAttribute('aria-label',`Remover ${arquivo.name}`);
      botao.addEventListener('click',()=>{
        pendentesAnexos.splice(i,1);
        atualizarEstadoAnexos();
      });
      li.append(document.createTextNode(arquivo.name+' '),botao);
      return li;
    }));
  }

  function limparForm(){
    equipamentoUID='';
    acsPresentes=new Set();
    pendentesAnexos=[];
    $('acao-equipamento-busca').value='';
    $('acao-acs-busca').value='';
    $('acao-equipamentos-todos').checked=false;
    renderCatalogo();
    $('acao-id').value='';
    $('acao-form-title').textContent='Novo registro';
    $('acao-form-contexto').textContent='Cadastro da atividade';
    $('acao-salvar').innerHTML='<img src="/static/icons/salvar.svg" alt="" class="icon-svg"> Salvar';
    $('acao-tipo').value='educativa';
    $('acao-situacao').value='realizada';
    $('acao-data').value=new Date().toISOString().slice(0,10);
    $('acao-data-fim').value='';
    setCheckedValues('acao-periodo',[]);
    $('acao-hora-inicio').value='';
    $('acao-hora-fim').value='';
    $('acao-publico').value='';
    if($('acao-anexos-restritos'))$('acao-anexos-restritos').checked=false;
    limparCamposEducativos();
    camposTexto.forEach(campo=>{$(`acao-${campo}`).value='';});
    renderCatalogo();
    $('acao-agentes-busca').value='';
    setCheckedValues('acao-agente',[]);
    filtrarAgentes();
    renderAnexos([]);
    atualizarEstadoAnexos();
    atualizarCamposEducativos();
  }

  function abrirFormularioNovo(){
    limparForm();
    carregarCatalogo().catch(e=>toast(e.message,'error'));
    if(!dialog.open)dialog.showModal();
    setTimeout(()=>$('acao-tipo').focus(),0);
  }

  function fecharFormulario(){
    if(!dialog.open || salvando || enviandoAnexos)return;
    if(pendentesAnexos.length && !window.confirm('Fechar o formulário e descartar os arquivos pendentes?'))return;
    dialog.close();
  }

  function preencherForm(r,abrir=true){
    if(abrir)pendentesAnexos=[];
    equipamentoUID=r.equipamento_uid||'';
    acsPresentes=new Set((r.acs||[]).map(item=>item.acs_codigo));
    $('acao-equipamento-busca').value='';
    $('acao-acs-busca').value='';
    $('acao-equipamentos-todos').checked=false;
    $('acao-id').value=r.id_acao;
    $('acao-form-title').textContent='Editar registro';
    $('acao-form-contexto').textContent=`Registro ${String(r.id_acao).padStart(6,'0')} · ${dataBR(r.data)}`;
    $('acao-salvar').innerHTML='<img src="/static/icons/salvar.svg" alt="" class="icon-svg"> Salvar';
    $('acao-tipo').value=r.tipo||'educativa';
    $('acao-situacao').value=r.situacao||'realizada';
    $('acao-data').value=r.data||'';
    $('acao-data-fim').value=r.data_fim||'';
    setCheckedValues('acao-periodo',r.periodo?[r.periodo]:[]);
    $('acao-hora-inicio').value=r.hora_inicio||'';
    $('acao-hora-fim').value=r.hora_fim||'';
    $('acao-publico').value=r.publico_aproximado??'';
    setCheckedValues('acao-tipo-atividade-realizada',r.tipo_atividade_realizada||[]);
    setCheckedValues('acao-publico-alvo',r.publico_alvo||[]);
    setCheckedValues('acao-recurso-utilizado',r.recurso_utilizado||[]);
    camposTexto.forEach(campo=>{$(`acao-${campo}`).value=r[campo]||'';});
    renderCatalogo();
    carregarCatalogo().catch(e=>toast(e.message,'error'));
    const ids=new Set((r.agentes||[]).map(a=>String(a.id_agente)));
    document.querySelectorAll('input[name="acao-agente"]').forEach(opt=>{opt.checked=ids.has(opt.value);});
    atualizarCamposEducativos();
    atualizarEstadoAnexos();
    carregarAnexos(r.id_acao).catch(e=>toast(`Erro ao carregar anexos: ${e.message}`,'error'));
    if(abrir&&!dialog.open)dialog.showModal();
    if(abrir)setTimeout(()=>$('acao-tipo').focus(),0);
  }

  function filtrarAgentes(){
    const termo=normalizar($('acao-agentes-busca').value);
    let visiveis=0;
    document.querySelectorAll('.acoes-agent-option').forEach(label=>{
      const mostrar=!termo||normalizar(label.textContent).includes(termo);
      label.classList.toggle('hidden',!mostrar);
      if(mostrar)visiveis+=1;
    });
    $('acao-agentes-vazio').classList.toggle('show',visiveis===0);
  }

  function anexoExtensao(anexo){
    const partes=String(anexo?.nome_original||'').split('.');
    return partes.length>1?partes.pop().slice(0,8).toLowerCase():'arquivo';
  }

  function anexoEhImagem(anexo){
    return String(anexo?.mime_type||'').startsWith('image/');
  }

  function anexoEhVideo(anexo){
    const mime=String(anexo?.mime_type||'');
    return mime.startsWith('video/')||['mp4','mov','avi','mkv','webm','m4v','3gp'].includes(anexoExtensao(anexo));
  }

  function anexoTipoLabel(a){
    if(anexoEhImagem(a))return 'Imagem';
    if(anexoEhVideo(a))return 'Vídeo';
    if(String(a?.mime_type||'')==='application/pdf')return 'PDF';
    return 'Documento';
  }

  function anexoContexto(a){
    return [
      a.acao_tipo_label,
      a.acao_data?dataBR(a.acao_data):'',
      a.acao_titulo,
      a.acao_localidade,
    ].filter(Boolean).join(' · ');
  }

  function anexoCardHtml(a){
    const imagem=anexoEhImagem(a);
    const video=anexoEhVideo(a);
    const contexto=anexoContexto(a);
    return `<article class="acoes-anexo">
      <a class="acoes-anexo-preview" href="${a.url_visualizar||a.url_download}" target="_blank" rel="noopener" title="Abrir anexo">
        <span class="acoes-anexo-kind">${esc(anexoTipoLabel(a))}</span>
        ${a.restrito?'<span class="acoes-anexo-restrito">Restrito</span>':''}
        ${imagem
          ?`<img src="${a.url_visualizar}" alt="${esc(a.nome_original)}" loading="lazy">`
          :video
            ?`<video src="${a.url_visualizar}" preload="metadata" muted playsinline></video>`
            :`<span class="acoes-anexo-file">${esc(anexoExtensao(a))}</span>`}
      </a>
      <div class="acoes-anexo-main">
        <div class="acoes-anexo-name" title="${esc(a.nome_original)}">${esc(a.nome_original)}</div>
        <div class="acoes-anexo-meta">${esc(tamanhoBR(a.tamanho))}${a.criado_por?` · ${esc(a.criado_por)}`:''}</div>
        ${contexto?`<div class="acoes-anexo-context">${esc(contexto)}</div>`:''}
        ${a.criado_em?`<div class="acoes-anexo-meta">Adicionado em ${esc(dataHoraBR(a.criado_em))}</div>`:''}
      </div>
      <div class="acoes-anexo-actions">
        ${a.pode_gerenciar_restritos?`<button class="btn btn-icon" type="button" data-alternar-restrito="${a.id_anexo}" data-restrito="${a.restrito?'1':'0'}" title="${a.restrito?'Tornar anexo comum':'Restringir à administração'}"><img src="/static/icons/cadeado.svg" alt="" class="icon-svg"></button>`:''}
        ${a.eh_previa?`<a class="btn btn-icon" href="${a.url_visualizar}" target="_blank" rel="noopener" title="Visualizar"><img src="/static/icons/busca.svg" alt="" class="icon-svg"></a>`:''}
        <a class="btn btn-icon" href="${a.url_download}" title="Baixar"><img src="/static/icons/importar.svg" alt="" class="icon-svg"></a>
        <button class="btn btn-icon" type="button" data-excluir-anexo="${a.id_anexo}" data-id-acao="${a.id_acao}" title="Excluir anexo"><img src="/static/icons/lixeira.svg" alt="" class="icon-svg"></button>
      </div>
    </article>`;
  }

  function anexosHtml(anexos){
    if(anexos===null)return '<div class="acoes-attachments-disabled">Carregando anexos...</div>';
    return (anexos||[]).map(anexoCardHtml).join('')||'<div class="acoes-attachments-disabled">Nenhum anexo cadastrado.</div>';
  }

  function detalhe(label,valor){
    if(!String(valor??'').trim())return '';
    return `<div class="acao-detail"><span>${esc(label)}</span><strong>${esc(valor)}</strong></div>`;
  }

  function detalhesRegistroHtml(r){
    const detalhes=[
      detalhe('Situação',r.situacao_label),
      detalhe('Caso / acompanhamento',r.caso),
      detalhe('Data final',r.data_fim?dataBR(r.data_fim):''),
      detalhe('Tipo de atividade',labelsLista(r.tipo_atividade_realizada_labels)),
      detalhe('Público alvo',labelsLista(r.publico_alvo_labels)),
      detalhe('Recurso utilizado',labelsLista(r.recurso_utilizado_labels)),
      detalhe('Endereço',r.endereco),
      detalhe('Coordenadas',r.coordenadas),
      detalhe('Órgãos e parceiros',r.parceiros),
      detalhe('Responsável pela instituição',[r.responsavel_nome,r.responsavel_cargo].filter(Boolean).join(' · ')),
      detalhe('ACS presentes',(r.acs||[]).map(item=>item.nome).join(', ')),
      detalhe('Registrado por',r.criado_por),
      detalhe('Criado em',dataHoraBR(r.criado_em)),
      detalhe('Atualizado em',dataHoraBR(r.atualizado_em)),
    ].join('');
    return `<div class="acao-details-wrap">
      <div class="acao-detail-grid">${detalhes||'<span class="acoes-toolbar-meta">Sem informações complementares.</span>'}</div>
      ${(r.contexto||r.resultados||r.observacoes)?`<div class="acao-notes">${r.contexto?`<div class="acao-note"><strong>Contexto</strong>${esc(r.contexto)}</div>`:''}${r.resultados?`<div class="acao-note"><strong>Resultados e providências</strong>${esc(r.resultados)}</div>`:''}${r.observacoes?`<div class="acao-note"><strong>Observações</strong>${esc(r.observacoes)}</div>`:''}</div>`:''}
      <div class="acao-attachments-head">
        <strong>Anexos (${Number(r.total_anexos)||0})</strong>
        ${Number(r.total_anexos)>0?`<a class="btn btn-outline btn-sm" href="/api/acoes-setor/${r.id_acao}/anexos/baixar-todos"><img src="/static/icons/importar.svg" alt="" class="icon-svg"> Baixar todos</a>`:''}
      </div>
      <div class="acoes-anexo-list">${anexosHtml(anexosPorAcao[r.id_acao])}</div>
    </div>`;
  }

  function tituloRegistro(r){
    const bases={
      educativa:'Ação educativa',
      limpeza:'Limpeza / mutirão',
      vistoria:'Vistoria / atendimento técnico',
      reuniao:'Reunião / planejamento',
      outro:'Outro registro',
    };
    const base=bases[r.tipo]||r.tipo_label||'Registro';
    const complemento=r.tema||r.local||r.caso;
    return complemento?`${base} · ${complemento}`:base;
  }

  function registrosOrdenados(){
    const ordem=$('acoes-ordem').value;
    const lista=[...registros];
    if(ordem==='antigas')return lista.sort((a,b)=>String(a.data).localeCompare(String(b.data))||a.id_acao-b.id_acao);
    if(ordem==='publico')return lista.sort((a,b)=>(Number(b.publico_aproximado)||0)-(Number(a.publico_aproximado)||0));
    if(ordem==='localidade')return lista.sort((a,b)=>String(a.localidade||'').localeCompare(String(b.localidade||''),'pt-BR'));
    return lista.sort((a,b)=>String(b.data).localeCompare(String(a.data))||b.id_acao-a.id_acao);
  }

  function atualizarResumo(){
    const totalPublico=registros.reduce((s,r)=>s+(Number(r.publico_aproximado)||0),0);
    $('acoes-stat-total').textContent=fmtNumero.format(registros.length);
    $('acoes-stat-publico').textContent=fmtNumero.format(totalPublico);
    $('acoes-stat-educativas').textContent=fmtNumero.format(registros.filter(r=>r.tipo==='educativa').length);
    $('acoes-stat-limpezas').textContent=fmtNumero.format(registros.filter(r=>r.tipo==='limpeza').length);
    $('acoes-stat-outros').textContent=fmtNumero.format(registros.filter(r=>!['educativa','limpeza'].includes(r.tipo)).length);
  }

  function render(){
    const lista=registrosOrdenados();
    atualizarResumo();
    $('acoes-total').textContent=`${fmtNumero.format(lista.length)} registro(s)`;
    $('acoes-lista').innerHTML=lista.map(r=>{
      const data=dataPartes(r.data);
      const aberto=Number(registroAberto)===Number(r.id_acao);
      const classe=r.tipo||'';
      const local=[r.localidade,r.local].filter(Boolean).join(' · ')||'Local não informado';
      const momento=[r.periodo_label,horaRange(r)].filter(Boolean).join(' · ')||'Período não informado';
      return `<article class="acao-item ${aberto?'open':''}" data-acao-item="${r.id_acao}">
        <div class="acao-row">
          <div class="acao-date"><strong>${esc(data.dia)}</strong><span>${esc(data.mes)} ${esc(data.ano)}</span></div>
          <div class="acao-main">
            <div class="acao-main-top"><span class="acao-tag ${classe}">${esc(r.tipo_label)}</span><span class="acao-subtitle">${esc(r.situacao_label||'')} · Registro ${String(r.id_acao).padStart(6,'0')}</span></div>
            <div class="acao-title">${esc(tituloRegistro(r))}</div>
            <div class="acao-subtitle">${esc([r.caso,local].filter(Boolean).join(' · '))}</div>
          </div>
          <div class="acao-info"><span>Equipe</span><strong>${esc(r.agentes_nomes||'Não informada')}</strong><span>Horário</span><strong>${esc(momento)}</strong></div>
          <div class="acao-numbers">
            <div class="acao-number"><strong>${fmtNumero.format(Number(r.publico_aproximado)||0)}</strong><span>Público</span></div>
            <div class="acao-number"><strong>${fmtNumero.format(Number(r.total_anexos)||0)}</strong><span>Anexos</span></div>
          </div>
          <div class="acao-controls">
            <button class="btn btn-ghost btn-sm" type="button" data-alternar="${r.id_acao}">${aberto?'Recolher':'Detalhes'}</button>
            <button class="btn btn-icon" type="button" data-editar="${r.id_acao}" title="Editar"><img src="/static/icons/editar.svg" alt="" class="icon-svg"></button>
            <button class="btn btn-icon" type="button" data-excluir="${r.id_acao}" title="Excluir"><img src="/static/icons/lixeira.svg" alt="" class="icon-svg"></button>
          </div>
        </div>
        ${aberto?detalhesRegistroHtml(r):''}
      </article>`;
    }).join('')||'<div class="acao-empty">Nenhum registro encontrado com os filtros informados.</div>';
  }

  function atualizarEstadoAnexos(){
    const temAcao=Boolean($('acao-id').value);
    const anexos=anexosPorAcao[$('acao-id').value];
    $('acao-anexo-selecionar').disabled=enviandoAnexos || salvando;
    $('acao-anexos-enviar').disabled=!temAcao || !pendentesAnexos.length || enviandoAnexos || salvando;
    listarPendentes();
    $('acao-anexos-baixar-todos').disabled=!temAcao||!Array.isArray(anexos)||anexos.length===0;
    $('acao-anexos-aviso').textContent = !temAcao && pendentesAnexos.length ? 'Os arquivos serão enviados ao salvar o registro.' : '';
  }

  function renderAnexos(anexos){
    $('acao-anexos-lista').innerHTML=$('acao-id').value?anexosHtml(anexos||[]):'';
  }

  async function carregarAnexos(idAcao){
    if(!idAcao){renderAnexos([]);return;}
    const data=await api(`/api/acoes-setor/${idAcao}/anexos`);
    anexosPorAcao[idAcao]=data.anexos||[];
    if(String($('acao-id').value)===String(idAcao))renderAnexos(data.anexos||[]);
    atualizarEstadoAnexos();
    if(galeriaAnexosCarregada)carregarGaleriaAnexos().catch(()=>{});
  }

  function atualizarResumoAnexos(anexos){
    const imagens=anexos.filter(anexoEhImagem).length;
    const videos=anexos.filter(anexoEhVideo).length;
    $('acoes-anexos-stat-total').textContent=fmtNumero.format(anexos.length);
    $('acoes-anexos-stat-imagens').textContent=fmtNumero.format(imagens);
    $('acoes-anexos-stat-videos').textContent=fmtNumero.format(videos);
    $('acoes-anexos-stat-outros').textContent=fmtNumero.format(anexos.length-imagens-videos);
  }

  async function carregarGaleriaAnexos(){
    $('acoes-anexos-galeria').innerHTML='<div class="acoes-attachments-disabled"><div class="spinner"></div></div>';
    const data=await api(`/api/acoes-setor/anexos?${paramsAnexos()}`);
    const anexos=data.anexos||[];
    $('acoes-anexos-total').textContent=`${fmtNumero.format(anexos.length)} anexo(s)`;
    $('acoes-anexos-galeria').innerHTML=anexosHtml(anexos);
    atualizarResumoAnexos(anexos);
    galeriaAnexosCarregada=true;
  }

  function renderPreviaRelatorio(){
    const totalPublico=registrosRelatorio.reduce((total,item)=>total+(Number(item.publico_aproximado)||0),0);
    const localidades=new Set(registrosRelatorio.map(item=>item.localidade).filter(Boolean));
    const totalAnexos=registrosRelatorio.reduce((total,item)=>total+(Number(item.total_anexos)||0),0);
    $('acoes-relatorio-stat-total').textContent=fmtNumero.format(registrosRelatorio.length);
    $('acoes-relatorio-stat-publico').textContent=fmtNumero.format(totalPublico);
    $('acoes-relatorio-stat-localidades').textContent=fmtNumero.format(localidades.size);
    $('acoes-relatorio-stat-anexos').textContent=fmtNumero.format(totalAnexos);
    $('acoes-relatorio-total').textContent=`${fmtNumero.format(registrosRelatorio.length)} registro(s)`;
    if(!registrosRelatorio.length){
      $('acoes-relatorio-previa').innerHTML='<div class="acao-empty">Nenhum registro corresponde aos filtros do relatório.</div>';
      return;
    }
    const linhas=registrosRelatorio.slice(0,12).map(item=>`
      <div class="acoes-report-preview-row">
        <span>${esc(dataBR(item.data))}</span>
        <strong>${esc(tituloRegistro(item))}</strong>
        <span>${esc(item.localidade||'Localidade não informada')}</span>
        <span>${esc(item.tipo_label||item.tipo||'')}</span>
      </div>
    `).join('');
    const restantes=registrosRelatorio.length-12;
    $('acoes-relatorio-previa').innerHTML=`
      <div class="acoes-report-preview-head"><span>Data</span><span>Registro</span><span>Localidade</span><span>Tipo</span></div>
      ${linhas}
      ${restantes>0?`<div class="acao-empty">Mais ${fmtNumero.format(restantes)} registro(s) serão incluídos no relatório.</div>`:''}
    `;
  }

  async function carregarPreviaRelatorio(){
    $('acoes-relatorio-previa').innerHTML='<div class="acao-empty"><div class="spinner"></div></div>';
    const data=await api(`/api/acoes-setor?${paramsRelatorio()}`);
    registrosRelatorio=data.registros||[];
    relatorioCarregado=true;
    renderPreviaRelatorio();
  }

  function limparFiltrosRelatorio(){
    [
      'acoes-relatorio-busca','acoes-relatorio-tipo','acoes-relatorio-situacao',
      'acoes-relatorio-periodo','acoes-relatorio-localidade','acoes-relatorio-caso',
      'acoes-relatorio-agente','acoes-relatorio-data-inicio','acoes-relatorio-data-fim'
    ].forEach(id=>{$(id).value='';});
    $('acoes-relatorio-ordem').value='recentes';
    $('acoes-relatorio-imagens').checked=true;
  }

  function gerarRelatorio(){
    window.open(`/acoes-setor/relatorio/pdf?${paramsRelatorio()}`,'_blank','noopener');
  }

  async function alternarRegistro(idAcao){
    if(Number(registroAberto)===Number(idAcao)){
      registroAberto=null;
      render();
      return;
    }
    registroAberto=idAcao;
    if(!(idAcao in anexosPorAcao)){
      anexosPorAcao[idAcao]=null;
      render();
      const data=await api(`/api/acoes-setor/${idAcao}/anexos`);
      anexosPorAcao[idAcao]=data.anexos||[];
    }
    render();
  }

  async function carregar(){
    $('acoes-lista').innerHTML='<div class="acao-empty"><div class="spinner"></div></div>';
    const data=await api(`/api/acoes-setor?${params()}`);
    registros=data.registros||[];
    if(registroAberto&&!registros.some(r=>Number(r.id_acao)===Number(registroAberto)))registroAberto=null;
    render();
  }

  function limparFiltrosRegistros(){
    ['acoes-busca','acoes-filtro-tipo','acoes-filtro-situacao','acoes-filtro-periodo','acoes-filtro-localidade','acoes-filtro-caso','acoes-filtro-agente','acoes-data-inicio','acoes-data-fim'].forEach(id=>{$(id).value='';});
    $('acoes-ordem').value='recentes';
  }

  function limparFiltrosAnexos(){
    ['acoes-anexos-busca','acoes-anexos-tipo-acao','acoes-anexos-tipo-arquivo','acoes-anexos-localidade','acoes-anexos-caso','acoes-anexos-agente','acoes-anexos-data-inicio','acoes-anexos-data-fim'].forEach(id=>{$(id).value='';});
  }

  async function salvar(){
    const dados=payload();
    if(!dados.data){toast('Informe a data inicial.','error');return;}
    if(dados.data_fim&&dados.data_fim<dados.data){toast('A data final não pode ser anterior à data inicial.','error');return;}
    if(!dados.periodo){toast('Informe o período do registro.','error');return;}
    const id=$('acao-id').value;
    const resp=await api(id?`/api/acoes-setor/${id}`:'/api/acoes-setor',{
      method:id?'PUT':'POST',
      headers:{'Content-Type':'application/json','X-CSRFToken':getCsrf()},
      body:JSON.stringify(dados),
    });
    const salvoId=resp.id_acao||id;
    $('acao-id').value=salvoId;
    const atualizada=await api(`/api/acoes-setor/${salvoId}`);
    preencherForm(atualizada,false);
    registroAberto=Number(salvoId);
    limparFiltrosRegistros();
    await carregar();
    toast(id?'Registro atualizado com sucesso.':'Registro criado.','success');
    if(pendentesAnexos.length){
      try{await enviarAnexos();}
      catch(e){toast(`O registro foi salvo. Os anexos ainda estão pendentes. ${e.message}`,'error');}
    }
  }

  async function enviarAnexos(){
    const id=$('acao-id').value;
    const arquivos=pendentesAnexos.slice();
    if(!id||!arquivos.length||enviandoAnexos)return;
    enviandoAnexos=true;
    atualizarEstadoAnexos();
    try{
    const form=new FormData();
    arquivos.forEach(arq=>form.append('arquivos',arq));
    if($('acao-anexos-restritos')?.checked)form.append('restrito','1');
    const resp=await fetch(`/api/acoes-setor/${id}/anexos`,{
      method:'POST',
      headers:{'X-CSRFToken':getCsrf()},
      body:form,
    });
    const data=await resp.json().catch(()=>({}));
    if(!resp.ok)throw new Error(data.erro||`Erro HTTP ${resp.status}`);
    pendentesAnexos=[];
    anexosPorAcao[id]=data.anexos||[];
    renderAnexos(data.anexos||[]);
    atualizarEstadoAnexos();
    await carregar();
    toast(`${arquivos.length} arquivo(s) adicionado(s).`,'success');
    }finally{
      enviandoAnexos=false;
      atualizarEstadoAnexos();
    }
  }

  async function alternarRestricaoAnexo(idAnexo,restritoAtual){
    const tornarRestrito=!restritoAtual;
    const mensagem=tornarRestrito
      ?'Restringir este anexo à administração?'
      :'Tornar este anexo visível aos operadores?';
    if(!confirm(mensagem))return;
    await api(`/api/acoes-setor/anexos/${idAnexo}`,{
      method:'PUT',
      headers:{'Content-Type':'application/json','X-CSRFToken':getCsrf()},
      body:JSON.stringify({restrito:tornarRestrito}),
    });
    const idAcaoAtual=$('acao-id').value;
    if(idAcaoAtual)await carregarAnexos(idAcaoAtual);
    if(registroAberto){
      const data=await api(`/api/acoes-setor/${registroAberto}/anexos`);
      anexosPorAcao[registroAberto]=data.anexos||[];
    }
    await carregar();
    if(galeriaAnexosCarregada)await carregarGaleriaAnexos();
    toast(tornarRestrito?'Anexo restrito à administração.':'Anexo tornado comum.','success');
  }

  async function excluirAnexo(idAnexo){
    if(!confirm('Excluir este anexo?'))return;
    await api(`/api/acoes-setor/anexos/${idAnexo}`,{
      method:'DELETE',
      headers:{'X-CSRFToken':getCsrf()},
    });
    const idAcaoAtual=$('acao-id').value;
    if(idAcaoAtual)await carregarAnexos(idAcaoAtual);
    if(registroAberto){
      const data=await api(`/api/acoes-setor/${registroAberto}/anexos`);
      anexosPorAcao[registroAberto]=data.anexos||[];
    }
    await carregar();
    if(galeriaAnexosCarregada)await carregarGaleriaAnexos();
    toast('Anexo excluído.','success');
  }

  async function excluir(id){
    if(!confirm('Excluir este registro e todos os seus anexos?'))return;
    if(!confirm('Tem certeza? Esta exclusão não pode ser desfeita.'))return;
    await api(`/api/acoes-setor/${id}`,{
      method:'DELETE',
      headers:{'X-CSRFToken':getCsrf()},
    });
    if(Number(registroAberto)===Number(id))registroAberto=null;
    await carregar();
    toast('Registro excluído.','success');
  }

  function abrirAba(tab){
    document.querySelectorAll('.acoes-tab').forEach(item=>item.classList.toggle('active',item.dataset.acoesTab===tab));
    document.querySelectorAll('.acoes-tab-panel').forEach(panel=>{panel.hidden=panel.id!==`acoes-panel-${tab}`;});
    if(tab==='anexos')carregarGaleriaAnexos().catch(e=>toast(e.message,'error'));
    if(tab==='relatorio'&&!relatorioCarregado)carregarPreviaRelatorio().catch(e=>toast(e.message,'error'));
  }

  document.addEventListener('DOMContentLoaded',()=>{
    limparForm();
    dialog.addEventListener('cancel', evento=>{evento.preventDefault();fecharFormulario();});
    document.querySelectorAll('.acoes-tab').forEach(btn=>btn.addEventListener('click',()=>abrirAba(btn.dataset.acoesTab)));
    $('acao-nova').addEventListener('click',abrirFormularioNovo);
    $('acao-fechar').addEventListener('click',fecharFormulario);
    $('acao-cancelar').addEventListener('click',fecharFormulario);
    $('acao-salvar').addEventListener('click',async()=>{
      if(salvando || enviandoAnexos)return;
      salvando=true;
      atualizarEstadoAnexos();
      try{await salvar();}
      catch(e){toast(e.message,'error');}
      finally{salvando=false;atualizarEstadoAnexos();}
    });
    $('acao-tipo').addEventListener('change',atualizarCamposEducativos);
    $('acao-agentes-busca').addEventListener('input',filtrarAgentes);
    $('acao-anexos-baixar-todos').addEventListener('click',()=>{
      const id=$('acao-id').value;
      if(id)window.location.href=`/api/acoes-setor/${id}/anexos/baixar-todos`;
    });
    $('acao-anexo-selecionar').addEventListener('click',()=>$('acao-anexos-arquivos').click());
    $('acao-anexos-arquivos').addEventListener('change',evento=>{
      selecionarAnexos(evento.target.files);
      evento.target.value='';
    });
    $('acao-anexos-enviar').addEventListener('click',()=>enviarAnexos().catch(e=>toast(e.message,'error')));
    const drop=$('acao-anexos-drop');
    drop.addEventListener('dragover',evento=>{evento.preventDefault();drop.classList.add('sobre');});
    drop.addEventListener('dragleave',()=>drop.classList.remove('sobre'));
    drop.addEventListener('drop',evento=>{
      evento.preventDefault();
      drop.classList.remove('sobre');
      selecionarAnexos(evento.dataTransfer.files);
    });
    ['acao-localidade','acao-equipamento-busca','acao-acs-busca'].forEach(id=>$(id).addEventListener('input',renderCatalogo));
    $('acao-equipamentos-todos').addEventListener('change',renderCatalogo);
    $('acao-equipamento').addEventListener('change',escolherEquipamento);
    const registro=new URLSearchParams(location.search).get('registro');
    if(/^\d+$/.test(registro||''))api(`/api/acoes-setor/${registro}`).then(r=>preencherForm(r)).catch(e=>toast(e.message,'error'));
    $('acoes-buscar').addEventListener('click',()=>carregar().catch(e=>toast(e.message,'error')));
    $('acoes-limpar-filtros').addEventListener('click',()=>{
      limparFiltrosRegistros();
      carregar().catch(e=>toast(e.message,'error'));
    });
    $('acoes-ordem').addEventListener('change',render);
    $('acoes-anexos-buscar').addEventListener('click',()=>carregarGaleriaAnexos().catch(e=>toast(e.message,'error')));
    $('acoes-anexos-limpar').addEventListener('click',()=>{
      limparFiltrosAnexos();
      carregarGaleriaAnexos().catch(e=>toast(e.message,'error'));
    });
    $('acoes-relatorio-atualizar').addEventListener('click',()=>carregarPreviaRelatorio().catch(e=>toast(e.message,'error')));
    $('acoes-relatorio-limpar').addEventListener('click',()=>{
      limparFiltrosRelatorio();
      carregarPreviaRelatorio().catch(e=>toast(e.message,'error'));
    });
    $('acoes-relatorio-gerar').addEventListener('click',gerarRelatorio);
    $('acoes-busca').addEventListener('keydown',e=>{
      if(e.key==='Enter')carregar().catch(err=>toast(err.message,'error'));
    });
    $('acoes-anexos-busca').addEventListener('keydown',e=>{
      if(e.key==='Enter')carregarGaleriaAnexos().catch(err=>toast(err.message,'error'));
    });
    $('acoes-relatorio-busca').addEventListener('keydown',e=>{
      if(e.key==='Enter')carregarPreviaRelatorio().catch(err=>toast(err.message,'error'));
    });
    $('acoes-lista').addEventListener('click',async e=>{
      const alternar=e.target.closest('[data-alternar]');
      const editar=e.target.closest('[data-editar]');
      const excluirBtn=e.target.closest('[data-excluir]');
      const anexoBtn=e.target.closest('[data-excluir-anexo]');
      const restritoBtn=e.target.closest('[data-alternar-restrito]');
      if(restritoBtn){alternarRestricaoAnexo(restritoBtn.dataset.alternarRestrito,restritoBtn.dataset.restrito==='1').catch(err=>toast(err.message,'error'));return;}
      if(anexoBtn){excluirAnexo(anexoBtn.dataset.excluirAnexo).catch(err=>toast(err.message,'error'));return;}
      if(alternar){alternarRegistro(alternar.dataset.alternar).catch(err=>toast(err.message,'error'));return;}
      if(editar){
        try{preencherForm(await api(`/api/acoes-setor/${editar.dataset.editar}`));}
        catch(err){toast(err.message,'error');}
        return;
      }
      if(excluirBtn){excluir(excluirBtn.dataset.excluir).catch(err=>toast(err.message,'error'));}
    });
    ['acao-anexos-lista','acoes-anexos-galeria'].forEach(id=>{
      $(id).addEventListener('click',e=>{
        const restritoBtn=e.target.closest('[data-alternar-restrito]');
        if(restritoBtn){
          alternarRestricaoAnexo(restritoBtn.dataset.alternarRestrito,restritoBtn.dataset.restrito==='1').catch(err=>toast(err.message,'error'));
          return;
        }
        const btn=e.target.closest('[data-excluir-anexo]');
        if(btn)excluirAnexo(btn.dataset.excluirAnexo).catch(err=>toast(err.message,'error'));
      });
    });
    dialog.addEventListener('click',e=>{if(e.target===dialog)fecharFormulario();});
    carregar().catch(e=>toast(`Erro ao carregar ações: ${e.message}`,'error'));
  });
})();
