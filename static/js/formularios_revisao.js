(() => {
  const fila=document.getElementById('fila-revisao');
  const dialog=document.getElementById('fila-dialog');
  const frame=document.getElementById('fila-editor');
  const status=document.getElementById('fila-status');
  let changed=false, opener;
  const posicao='revisao:'+location.search;
  function atualizarFila(){
    const area=fila.closest('.page');
    try{sessionStorage.setItem(posicao,JSON.stringify([window.scrollY,area?.scrollTop||0]));}catch{}
    location.reload();
  }
  try{
    const salvo=JSON.parse(sessionStorage.getItem(posicao));
    sessionStorage.removeItem(posicao);
    if(salvo)requestAnimationFrame(()=>{
      window.scrollTo(0,salvo[0]);
      const area=fila.closest('.page');
      if(area)area.scrollTop=salvo[1];
    });
  }catch{}
  fila.addEventListener('click',async event=>{
    const detail=event.target.closest('.fila-detalhe');
    if(detail && !event.ctrlKey && !event.metaKey){
      event.preventDefault();
      const url=new URL(detail.href,location.origin);
      url.searchParams.set('embutido','1');
      const id=detail.closest('.fila-card').dataset.envio;
      document.getElementById('fila-dialog-titulo').textContent='Detalhes do envio #'+id;
      opener=detail;frame.src=url.href;dialog.showModal();return;
    }
    const button=event.target.closest('[data-aceitar]');
    if(!button || button.disabled)return;
    const message=button.dataset.rg==='1'
      ?'Aceitar esta atualização? O registro substituirá os imóveis cadastrados neste quarteirão.'
      :'Aceitar este envio com os dados apresentados? Confira se a mesma atividade já entrou pelo Kobo.';
    if(!await confirmacaoDupla(message))return;
    button.disabled=true;
    try{
      const response=await fetch(button.dataset.aceitar,{method:'POST',
        headers:{'Content-Type':'application/json','X-CSRFToken':getCsrf()},
        body:JSON.stringify({etag:button.dataset.etag})});
      const result=await response.json().catch(()=>({}));
      if(!response.ok||!result.ok)throw Error(result.erro||'Não foi possível aceitar o envio.');
      atualizarFila();
    }catch(error){status.textContent=error.message;toast(error.message,'error');button.disabled=false;}
  });
  document.getElementById('fila-fechar').onclick=()=>dialog.close();
  window.addEventListener('message',event=>{
    if(event.origin===location.origin&&event.source===frame.contentWindow&&event.data?.type==='revisao-alterada')changed=true;
  });
  dialog.addEventListener('close',()=>{
    frame.removeAttribute('src');
    if(changed)atualizarFila();
    else opener?.focus();
  });
  const el=id=>document.getElementById('fila-'+id);
  if(!el('dados'))return;
  const todos=JSON.parse(el('dados').textContent);
  // Manter a seleção explícita só durante a navegação entre páginas da mesma consulta.
  const filtros=fila.querySelector('.fila-filtros');
  const consulta=()=>new URLSearchParams(new FormData(filtros)).toString();
  const aplicados=consulta();
  const chave='fila-selecao:'+fila.dataset.usuario+':'+aplicados;
  const selecionados=new Set();
  try{
    const marcados=JSON.parse(sessionStorage.getItem(chave)||'{}');
    sessionStorage.removeItem(chave);
    for(const r of todos)if(marcados[r.id]===r.etag)selecionados.add(r.id);
  }catch{}
  fila.querySelectorAll('.fila-paginacao a').forEach(a=>a.addEventListener('click',e=>{
    if(e.ctrlKey||e.metaKey||e.shiftKey)return;
    try{sessionStorage.setItem(chave,JSON.stringify(Object.fromEntries(
      todos.filter(r=>selecionados.has(r.id)).map(r=>[r.id,r.etag]))));}catch{}
  }));
  const caixas=[...fila.querySelectorAll('.fila-marcar')];
  const previa=el('previa'), confirmar=el('confirmar'), cancelar=el('cancelar');
  const progresso=el('progresso'), resumo=el('resumo'), erros=el('erros');
  let alvo=[], validos=[], alteracao=null, ocupado=false, gravando=false, concluir=false;
  function atualizar(){
    for(const c of caixas)c.checked=selecionados.has(Number(c.value));
    const n=caixas.filter(c=>c.checked).length;
    el('pagina').checked=n>0&&n===caixas.length;
    el('pagina').indeterminate=n>0&&n<caixas.length;
    el('pagina').disabled=!caixas.length;
    el('contagem').textContent=selecionados.size+' selecionado(s)';
    el('selecionar').textContent=selecionados.size===todos.length?'Limpar seleção':'Selecionar todos os '+todos.length+' filtrados';
    el('editar').disabled=el('aceitar-selecao').disabled=!selecionados.size;
  }
  function marcar(id,sim){if(sim)selecionados.add(id);else selecionados.delete(id);}
  for(const c of caixas)c.onchange=()=>{marcar(Number(c.value),c.checked);atualizar();};
  el('pagina').onchange=e=>{for(const c of caixas)marcar(Number(c.value),e.target.checked);atualizar();};
  el('selecionar').onclick=()=>{
    if(selecionados.size===todos.length)selecionados.clear();
    else todos.forEach(r=>selecionados.add(r.id));
    atualizar();
  };
  atualizar();
  async function enviar(acao,itens){
    const resposta=await fetch('/api/formularios/kobo/revisao/lote',{
      method:'POST',headers:{'Content-Type':'application/json','X-CSRFToken':getCsrf()},
      redirect:'error',body:JSON.stringify({acao,itens,alteracao})
    });
    const dados=await resposta.json().catch(()=>null);
    if(!resposta.ok||!Array.isArray(dados?.itens)||dados.itens.length!==itens.length)
      throw Error(dados?.erro||'Não foi possível confirmar a resposta do servidor.');
    return dados.itens;
  }
  function bloquear(valor){
    ocupado=valor;
    cancelar.disabled=el('conferir').disabled=confirmar.disabled=valor;
    el('alteracao').querySelectorAll('select,input').forEach(c=>c.disabled=valor);
  }
  function limpar(){
    confirmar.hidden=true;
    progresso.textContent='';
    resumo.replaceChildren();erros.replaceChildren();validos=[];
  }
  function linha(pai,texto){
    const item=document.createElement(pai===erros?'li':'p');
    item.textContent=texto;pai.append(item);
  }
  async function processar(gravar){
    if(ocupado)return;
    const itens=gravar?validos:alvo;
    const acao=gravar?(alteracao?'editar':'aceitar'):'conferir';
    bloquear(true);gravando=gravar;
    confirmar.hidden=true;
    if(!gravar)limpar();
    else {concluir=true;el('alteracao').hidden=true;cancelar.textContent='Atualizar fila';}
    const aceitos=[], anteriores=new Map();
    try{
      const tamanho=gravar?5:20;
      for(let i=0;i<itens.length;i+=tamanho){
        progresso.textContent=(gravar?'Processando ':'Conferindo ')+i+' de '+itens.length+'…';
        const lote=itens.slice(i,i+tamanho);
        const respostas=await enviar(acao,lote);
        respostas.forEach((r,j)=>{
          if(!r.ok){linha(erros,'#'+r.id+' · '+r.erro);return;}
          aceitos.push(lote[j]);
          if(r.antes!==undefined)anteriores.set(r.antes,(anteriores.get(r.antes)||0)+1);
        });
      }
      if(gravar){
        const propostas=aceitos.filter(r=>r.tipo==='PE_CADASTRO').length;
        resumo.replaceChildren();
        progresso.textContent=alteracao?aceitos.length+' alteração(ões) salvas em revisão.':
          (aceitos.length-propostas)+' registro(s) oficializado(s). '+propostas+' proposta(s) de PE aprovada(s).';
        linha(resumo,erros.childElementCount+' registro(s) sem alteração neste lote.');
        return;
      }
      validos=aceitos;
      progresso.textContent=itens.length+' selecionado(s) · '+validos.length+' apto(s) · '+erros.childElementCount+' sem alteração';
      if(!validos.length)return;
      if(alteracao){
        for(const [antes,n] of anteriores)linha(resumo,n+' × '+antes+' → '+valorLegivel());
        linha(resumo,'As alterações ficarão em revisão até a aprovação.');
      }else{
        const propostas=validos.filter(r=>r.tipo==='PE_CADASTRO').length;
        if(propostas)linha(resumo,propostas+' proposta(s) de PE serão aprovadas. Conclua o cadastro em Pontos Estratégicos.');
        linha(resumo,'Confira se as atividades já entraram pelo Kobo. A aceitação registra a produção definitiva.');
      }
      confirmar.textContent=(alteracao?'Salvar alterações em ':'Aceitar ')+validos.length+' envio(s)';
      confirmar.hidden=false;
    }catch(e){
      progresso.textContent=gravar?'Processamento interrompido. Atualize a fila e confira os registros antes de repetir.':e.message;
    }finally{bloquear(false);gravando=false;}
  }
  function valorLegivel(){
    const input=el('valor').firstChild;
    return input.options?[...input.selectedOptions].map(o=>o.textContent).join(', '):input.value;
  }
  async function abrir(editar,tudo=false){
    if(consulta()!==aplicados){toast('Aplique os filtros antes de continuar.','error');return;}
    alvo=tudo?todos:todos.filter(r=>selecionados.has(r.id));
    if(!alvo.length||ocupado)return;
    if(editar&&alvo.some(r=>r.tipo!==alvo[0].tipo)){toast('Selecione um único tipo de diário para editar.','error');return;}
    limpar();concluir=false;alteracao=null;
    cancelar.textContent='Cancelar';
    el('titulo').textContent=editar?'Editar '+alvo.length+' envio(s)':'Conferir aprovação';
    el('alteracao').hidden=true;
    previa.showModal();
    if(!editar)return processar(false);
    bloquear(true);
    try{
      const [r]=await enviar('campos',[alvo[0]]);
      if(!r.ok||!r.campos.length)throw Error(r.erro||'Sem campos comuns editáveis. Confira individualmente.');
      const campo=el('campo');
      campo.replaceChildren(...r.campos.map(n=>new Option(n.label,n.path)));
      campo.onchange=()=>{
        limpar();
        const n=r.campos[campo.selectedIndex];
        const input=document.createElement(n.kind.startsWith('select_')?'select':'input');
        if(input.tagName==='SELECT'){
          input.multiple=n.kind==='select_multiple';
          if(!input.multiple)input.add(new Option('Escolha…',''));
          n.options.forEach(o=>input.add(new Option(o.label,o.value)));
        }else input.type=n.kind==='date'?'date':'text';
        input.oninput=limpar;
        el('valor').replaceChildren(input);
        el('conferir').onclick=()=>{
          const valor=input.multiple?[...input.selectedOptions].map(o=>o.value).join(' '):input.value.trim();
          if(!valor){progresso.textContent='Informe o novo valor.';return;}
          alteracao={tipo:alvo[0].tipo,versao:r.versao,campo:campo.value,valor};
          processar(false);
        };
      };
      campo.onchange();el('alteracao').hidden=false;
    }catch(e){progresso.textContent=e.message;}finally{bloquear(false);}
  }
  el('editar').onclick=()=>abrir(true);
  el('aceitar-todos').onclick=()=>abrir(false,true);
  el('aceitar-selecao').onclick=()=>abrir(false);
  confirmar.onclick=()=>{if(validos.length&&!concluir&&!confirmar.hidden)processar(true);};
  cancelar.onclick=()=>previa.close();
  previa.oncancel=e=>{if(ocupado)e.preventDefault();};
  previa.onclose=()=>{if(concluir)atualizarFila();};
  window.addEventListener('beforeunload',e=>{if(gravando){e.preventDefault();e.returnValue='';}});
})();
