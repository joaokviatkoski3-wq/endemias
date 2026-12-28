/* Captura de campo e revisão online, com fila local na conta piloto. */
(() => {
  'use strict';
  const root=document.getElementById('fk-app');if(!root)return;
  const $=id=>document.getElementById(id),tipo=root.dataset.tipo,owner=Number(root.dataset.usuario),review=root.dataset.revisao==='1';
  const base='/api/formularios/kobo/'+encodeURIComponent(tipo);
  const embedded=review&&new URLSearchParams(location.search).get('embutido')==='1';
  const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  let schema,current,busy=false,dirty=false,seq=0,listRequest=0,geoRequest=0,geoTimer;
  let esquemaAtual=null;
  let localPack=null,referenceCatalog=null,deviceLocked=false;
  const fieldStore=window.CampoOffline;
  function urlEnvio(id) {
    const params = new URLSearchParams({envio:id});
    if (embedded) params.set('embutido', '1');
    return location.pathname + '?' + params;
  }
  const useLocal=()=>Boolean(fieldStore && localPack && !deviceLocked && (localPack.validade>Date.now() || navigator.onLine));
  const geoCache=new Map();
  let ultimoEnvio=null;
  const emSequencia=()=>Boolean(!review&&schema?.sequencia?.length);

  function contextoDaVisita(enviadoEm=timestamp()){
    return {enviado_em:enviadoEm,valores:Object.fromEntries((schema.sequencia||[])
      .filter(path=>Object.hasOwn(current.payload.values,path))
      .map(path=>[path,current.payload.values[path]]))};
  }
  function usarContexto(contexto){
    if(contexto?.enviado_em&&(!ultimoEnvio||Date.parse(contexto.enviado_em)>=Date.parse(ultimoEnvio.enviado_em)))ultimoEnvio=contexto;
  }
  async function carregarContexto(){
    if(!emSequencia())return;
    if(useLocal()){
      try{
        for(const row of await fieldStore.listar(owner)){
          if(row.tipo===tipo&&['fila','recebido'].includes(row.status))usarContexto(row.contexto);
        }
      }catch{ /* Ainda é possível preencher com o pacote disponível. */ }
    }
    if(navigator.onLine){
      try{usarContexto(await api(base+'/contexto-recente'));}
      catch{ /* Preencher manualmente continua possível. */ }
    }
  }
  function voltarAoInicio(){
    const editor=$('fk-editor'),inicio=$('fk-status');
    const reduzir=matchMedia('(prefers-reduced-motion: reduce)').matches;
    if(!reduzir&&editor.animate)editor.animate(
      [{opacity:.7,transform:'translateY(6px)'},{opacity:1,transform:'translateY(0)'}],
      {duration:180,easing:'ease-out'});
    inicio.focus({preventScroll:true});
    $('fk-app').scrollIntoView({behavior:reduzir?'instant':'smooth',block:'start'});
  }

  function fixed(n){return (current?.payload?.responsavel||(!review&&current?.status==='novo'?schema?.responsavel:null))?.campos?.[n.path];}
  function defaultTeam(){
    for(const [path,code] of Object.entries(schema.responsavel?.campos||{}))current.payload.values[path]=code;
  }
  let autoTimer,autoFlight=null,pendingSave=null,pendingSerial=0,editSerial=0,saveBlocked=false;
  const saveMessage=text=>$('fk-save-status').textContent=text;
  function editable(){return current&&!review&&!deviceLocked&&['novo','rascunho'].includes(current.status);}
  function scheduleSave(delay=useLocal()?450:1800){clearTimeout(autoTimer);if(editable()&&dirty&&!busy&&!saveBlocked)autoTimer=setTimeout(()=>autoSave(),delay);}
  async function saveDevice(statusName){
    if(!useLocal() || current.id)throw Error('Prepare o aparelho com internet ou sincronize pela Central de campo.');
    const queued=statusName==='fila',revision=(current.captura.revisao||0)+1;
    const payload=structuredClone(current.payload);
    payload.fim=timestamp();
    const request=queued?{usuario:owner,uuid:current.uuid,status:'enviado',payload,
      captura:{versao:1,revisao:revision,dispositivo:current.captura.dispositivo}}:null;
    const row=await fieldStore.salvar({usuario:owner,tipo,uuid:current.uuid,status:statusName,payload,request,
      rotulos:Object.fromEntries(all(schema.nodes).filter(n=>n.path).map(n=>[n.path,n.label])),
      captura:current.captura,atualizado:Date.now(),
      contexto:queued&&emSequencia()?contextoDaVisita(payload.fim):null},current.localVersion||0);
    current.localVersion=row.localVersion;
    current.status=queued?'fila':'rascunho';
    history.replaceState(null,'',location.pathname+'?local='+current.uuid);
    return row.contexto;
  }
  async function autoSave(){
    if(saveBlocked)return false;
    if(autoFlight)return autoFlight;
    if(!editable()||!dirty||busy)return true;
    if(useLocal()&&!current.id){
      const serial=editSerial;
      saveMessage('Salvando neste aparelho…');
      autoFlight=saveDevice('rascunho').then(()=>{
        dirty=serial!==editSerial;
        saveMessage(dirty?'Há novas alterações aguardando gravação.':'Rascunho salvo neste aparelho.');
        return true;
      }).catch(e=>{saveMessage(e.message);return false;}).finally(()=>{
        autoFlight=null;visibility();if(dirty)scheduleSave(3000);
      });
      return autoFlight;
    }
    if(!navigator.onLine){saveMessage('Conecte-se para salvar este rascunho do servidor.');return false;}
    const active=current;
    if(!pendingSave){pendingSerial=editSerial;current.payload.fim=timestamp();pendingSave={usuario:owner,uuid:current.uuid,payload:structuredClone(current.payload),status:'rascunho',captura:{versao:1,revisao:(current.captura.revisao||0)+1,dispositivo:current.captura.dispositivo}};}
    const request=pendingSave,serial=pendingSerial;saveMessage('Salvando rascunho…');
    autoFlight=(async()=>{try{
      const receipt=await api(base,'POST',request);
      if(receipt.revisao!==request.captura.revisao)throw Error('Revisão não confirmada. Confira seus envios.');
      if(current!==active)return true;
      if(current.status==='novo')current.apagavel=true;
      current.id=receipt.id;current.captura.revisao=receipt.revisao;
      history.replaceState(null,'',urlEnvio(receipt.id));
      pendingSave=null;dirty=serial!==editSerial;
      saveMessage(dirty?'Há novas alterações aguardando gravação.':'Rascunho salvo no servidor às '+new Date().toLocaleTimeString('pt-BR'));
      return true;
    }catch(e){if(e.http&&e.http<500)pendingSave=null;if(e.http===409)saveBlocked=true;saveMessage('Não foi possível confirmar o salvamento. '+e.message);return false;}finally{autoFlight=null;if(current===active){visibility();if(dirty)scheduleSave(30000);}}})();
    return autoFlight;
  }
  const states={rascunho:'Rascunho',fila:'Na fila deste aparelho',enviado:'Enviado para revisão',em_revisao:'Em revisão',devolvido:'Em revisão',aprovado:'Aprovado',oficializado:'Aplicado aos registros oficiais'};
  function rascunhoAbertoApagavel(){
    return current?.status==='rascunho'&&!review&&!deviceLocked&&(current.id
      ? current.apagavel&&navigator.onLine : current.localVersion&&useLocal());
  }
  function uuid(){if(crypto.randomUUID)return crypto.randomUUID();const b=crypto.getRandomValues(new Uint8Array(16));b[6]=(b[6]&15)|64;b[8]=(b[8]&63)|128;const h=[...b].map(v=>v.toString(16).padStart(2,'0')).join('');return h.slice(0,8)+'-'+h.slice(8,12)+'-'+h.slice(12,16)+'-'+h.slice(16,20)+'-'+h.slice(20);}
  function timestamp(){const now=new Date(),offset=-now.getTimezoneOffset(),local=new Date(now.getTime()+offset*60000).toISOString().slice(0,-1);return local+(offset>=0?'+':'-')+String(Math.floor(Math.abs(offset)/60)).padStart(2,'0')+':'+String(Math.abs(offset)%60).padStart(2,'0');}
  function status(text,error=false){
    $('fk-status').textContent=text;$('fk-status').className=error?'rgc-error':'rgc-notice';
    $('fk-acao-status').textContent=text;$('fk-acao-status').className=error?'rgc-error':'sub';
  }
  async function api(path,method='GET',body){
    const abort=new AbortController(),timer=setTimeout(()=>abort.abort(),45000);
    try{
      let csrf=getCsrf();
      if(method!=='GET'){
        const session=await api(base+'/sessao');
        if(session.usuario!==owner)throw Error('A conta mudou. Preserve o trabalho e reabra esta área na conta correta.');
        $('fk-login').hidden=true;
        csrf=session.csrf;
      }
      const r=await fetch(path,{method,credentials:'same-origin',cache:'no-store',redirect:'manual',signal:abort.signal,
        headers:{'Content-Type':'application/json','X-CSRFToken':csrf},body:body===undefined?undefined:JSON.stringify(body)});
      if(r.type==='opaqueredirect'||r.status===401){$('fk-login').hidden=false;throw Error('Entre novamente na mesma conta usando outra aba e volte a esta tela para salvar. O conteúdo ainda não salvo permanece somente aqui.');}
      const data=await r.json().catch(()=>({}));if(!r.ok){const error=Error(data.erro||'O sistema não confirmou a operação. Confira seus envios antes de repetir.');error.http=r.status;throw error;}return data;
    }catch(e){if(e.name==='AbortError'||e instanceof TypeError)throw Error('Conexão indisponível. Mantenha a tela aberta; confira os envios quando a conexão voltar.');throw e;}
    finally{clearTimeout(timer);}
  }
  function evaluate(t,values,value='',choice={}){
    const op=t[0];if(op==='literal')return t[1];if(op==='ref')return t[1]==='.'?value:(choice[t[1]]??values[t[1]]??'');
    if(op==='and')return Boolean(evaluate(t[1],values,value,choice))&&Boolean(evaluate(t[2],values,value,choice));
    if(op==='or')return Boolean(evaluate(t[1],values,value,choice))||Boolean(evaluate(t[2],values,value,choice));
    if(op==='call'){
      const a=t[2].map(n=>evaluate(n,values,value,choice));
      switch(t[1]){case'true':return true;case'false':return false;case'not':return !a[0];case'selected':return String(a[0]).split(/\s+/).includes(String(a[1]));case'count-selected':return String(a[0]).trim()?String(a[0]).trim().split(/\s+/).length:0;case'string-length':return String(a[0]).length;case'normalize-space':return String(a[0]).trim().replace(/\s+/g,' ');case'date':case'string':return String(a[0]);case'number':return Number(a[0]);case'if':return a[0]?a[1]:a[2];}
    }
    if(op==='compare'){
      let a=evaluate(t[2],values,value,choice),b=evaluate(t[3],values,value,choice);
      if(t[1]==='=')return String(a)===String(b);if(t[1]==='!=')return String(a)!==String(b);
      if(typeof a==='number'||typeof b==='number'){if(a===''||b==='')return false;a=Number(a);b=Number(b);}
      switch(t[1]){case'>':return a>b;case'<':return a<b;case'>=':return a>=b;case'<=':return a<=b;}
    }throw Error('Regra do formulário não reconhecida. Avise o responsável.');
  }
  function all(nodes){return nodes.flatMap(n=>[n,...all(n.children||[])]);}
  function ctx(row){return Object.fromEntries(Object.entries({...current.payload.values,...row}).map(([p,v])=>[p.split('/').at(-1),v]));}
  function container(node,group='',index=-1){return `data-path="${esc(node.path)}" data-group="${esc(group)}" data-index="${index}"`;}
  function data(group,index){return group?current.payload.repeats[group][index]:current.payload.values;}
  function geoPair(n){
    const parent=n.path.split('/').slice(0,-1).join('/'),peers=all(schema.nodes).filter(x=>x.path.split('/').slice(0,-1).join('/')===parent);
    const q=peers.find(x=>x.geo==='quarteirao'&&x.kind==='select_one'&&JSON.stringify(x.filter).toLowerCase().includes('logradouro'));
    return q?{q,street:peers.find(x=>x.geo==='logradouro'),loc:peers.find(x=>x.geo==='localidade')}:null;
  }
  function available(n,option,context){
    const pair=geoPair(n);
    if(pair&&n===pair.q&&pair.street){const streets=pair.street.options.filter(o=>evaluate(pair.street.filter,context,'',o.attrs)).map(o=>o.value);return streets.includes(option.attrs.logradouro);}
    if(pair&&n===pair.street){const code=context[pair.q.name],chosen=pair.q.options.find(o=>o.value===String(code));if(chosen&&option.value!==chosen.attrs.logradouro)return false;}
    return evaluate(n.filter,context,'',option.attrs);
  }
  const key=value=>String(value||'').normalize('NFD').toLowerCase().replace(/[^a-z0-9]/g,'');
  const groupPath=node=>node.path.split('/').slice(0,-1).join('/');
  function catalogOptions(node,raw){
    const type=node.catalogo,refs=referenceCatalog||{},siblings=all(schema.nodes)
      .filter(other=>groupPath(other)===groupPath(node));
    const loc=siblings.find(other=>other.geo==='localidade'||other.catalogo==='localidade');
    const localityCode=loc?raw[loc.path]:'';
    const locality=loc?.options?.find(o=>o.value===String(localityCode))?.label||localityCode;
    const blocks=refs.areas?.[key(locality)]||{};
    if(type==='localidade')return (refs.localidades||[]).map(name=>({id:name,nome:name}));
    if(type==='quarteirao')return Object.keys(blocks).sort((a,b)=>a.localeCompare(b,'pt-BR',{numeric:true})).map(id=>({id,nome:id}));
    if(type==='logradouro'){
      const block=siblings.find(other=>other.catalogo==='quarteirao');
      const value=raw[block?.path]||'';
      return (blocks[value]||blocks[Object.keys(blocks).find(b=>key(b).replace(/^0+/,'')===key(value).replace(/^0+/,''))]||[]).map(id=>({id,nome:id}));
    }
    if(type==='equipamento'){
      const category=current.payload.values.Onde_vai_ser_realizado_o_trata;
      return (refs.equipamento||[]).filter(r=>r.categoria===category)
        .map(r=>({...r,nome:r.nome+(r.bairro?' — '+r.bairro:'')}));
    }
    if(type==='ovitrampas')return (refs.ovitrampa||[]).map(r=>({...r,nome:'#'+r.id+(r.localidade?' — '+r.localidade:'')}));
    return (refs[type]||[]).filter(r=>key(r.localidade)===key(locality) && locality)
      .map(r=>({...r,nome:type==='pe'?r.codigo_pe+' — '+r.nome:'#'+r.id+(r.logradouro?' — '+r.logradouro:'')}));
  }
  function catalogControl(n,id,binding,value){
    if(n.catalogo==='ovitrampas'){
      return `<input type="search" id="${id}-search" data-trap-search="${id}" aria-label="Buscar ovitrampa por número ou localidade" placeholder="Buscar por número ou localidade"><div id="${id}" role="group" aria-labelledby="${id}-label" class="fk-multiple fk-team fk-traps" ${binding}></div><small id="${id}-count"></small>`;
    }
    if(['quarteirao','logradouro'].includes(n.catalogo)){
      return `<select id="${id}" data-catalog-address="${id}-text"></select><input id="${id}-text" type="text" ${binding} value="${esc(value)}" aria-label="${esc(n.label)} manual" maxlength="${n.catalogo==='quarteirao'?20:200}" ${n.catalogo==='quarteirao'?'inputmode="numeric"':''} hidden>`;
    }
    return `<select id="${id}" ${binding}></select><small id="${id}-preview" class="fk-catalog-detail"></small>`;
  }
  function refreshCatalog(control,node,raw){
    const options=catalogOptions(node,raw),value=String(raw[node.path]??'');
    if(node.catalogo==='ovitrampas'){
      const selected=new Set(value.split(/\s+/).filter(Boolean)),filter=key($(control.id+'-search').value);
      const optionsById=new Map(options.map(row=>[String(row.id),row.nome]));
      for(const id of selected)if(!optionsById.has(id))optionsById.set(id,'#'+id);
      const html=[...optionsById].filter(([id,label])=>selected.has(id)||key(label).includes(filter))
        .map(([id,label])=>`<label><input type="checkbox" value="${esc(id)}" ${selected.has(id)?'checked':''}><span>${esc(label)}</span></label>`).join('');
      if(control.dataset.options!==html){control.innerHTML=html;control.dataset.options=html;}
      $(control.id+'-count').textContent=selected.size?selected.size+' selecionada(s)':'Selecione as armadilhas relacionadas a esta visita.';
      return;
    }
    const address=control.tagName==='INPUT',select=address?$(control.id.replace(/-text$/,'')):control;
    const multiple=select.multiple,other='__vsatt_outros__';
    const present=options.some(row=>row.id===value);
    const manual=address&&(select.dataset.manual==='1'||Boolean(value)&&!present);
    const legacy=current.payload.referencia_campo;
    const extra=!address && !multiple && value && !present?
      `<option value="${esc(value)}">${esc(legacy?.id===value?legacy.nome||'#'+value:value)}</option>`:'';
    const html=(multiple?'':'<option value="">Selecione…</option>')+options.map(row=>
      `<option value="${esc(row.id)}">${esc(row.nome)}</option>`).join('')+extra+
      (address?`<option value="${other}">Outros — digitar</option>`:'');
    if(select.dataset.options!==html){select.innerHTML=html;select.dataset.options=html;}
    if(multiple){
      const selected=new Set(value.split(/\s+/));
      for(const option of select.options)option.selected=selected.has(option.value);
    }else select.value=manual?other:value;
    if(address)control.hidden=!manual;
    const preview=$(control.id+'-preview');
    const match=options.find(row=>row.id===value)||(legacy?.id===value?legacy:null);
    if(preview)preview.textContent=match?[match.logradouro,match.numero,match.quarteirao?'Quarteirão '+match.quarteirao:'']
      .filter(Boolean).join(' · '):'';
  }
  function draw(nodes,group='',index=-1){
    const ordered=[...nodes];
    const street=ordered.findIndex(n=>n.geo==='logradouro'),block=ordered.findIndex(n=>n.geo==='quarteirao'&&!n.name.toLowerCase().includes('outro'));
    if(street>=0&&block>street){const [n]=ordered.splice(block,1);ordered.splice(street,0,n);}
    return '<div class="fk-fields">'+ordered.map(n=>{
      const attrs=container(n,group,index),raw=data(group,index),value=raw[n.path]??'';
      if(n.kind==='begin_group')return `<fieldset class="fk-section fk-node" ${attrs}><legend>${esc(n.label)}</legend>${draw(n.children,group,index)}</fieldset>`;
      if(n.kind==='begin_repeat'){
        const rows=current.payload.repeats[n.path]||[];
        return `<fieldset class="fk-section fk-node" ${attrs}><legend>${esc(n.label)}</legend>${rows.map((row,i)=>`<div class="fk-row"><strong>Registro ${i+1}</strong><button type="button" class="btn btn-ghost" data-remove="${esc(n.path)}" data-row="${i}">Remover registro ${i+1}</button>${draw(n.children,n.path,i)}</div>`).join('')}<button type="button" class="btn btn-outline" data-add="${esc(n.path)}">Adicionar registro</button></fieldset>`;
      }
      const id='fk-field-'+(++seq),binding=attrs+' data-field="1"';let control;
      if(n.catalogo)control=catalogControl(n,id,binding,value);
      else if(n.kind==='select_multiple')control=`<div id="${id}" role="group" aria-labelledby="${id}-label" class="fk-multiple ${n.equipe?'fk-team':''}" ${binding}>${n.options.map(o=>`<label data-option="${esc(o.value)}"><input type="checkbox" value="${esc(o.value)}" ${String(value).split(/\s+/).includes(o.value)?'checked':''}><span>${esc(o.label)}${fixed(n)===o.value?' · sua conta':''}</span></label>`).join('')}</div>`;
      else if(n.kind==='select_one')control=`<select id="${id}" ${binding}><option value="">Selecione…</option>${n.options.map(o=>`<option value="${esc(o.value)}" ${String(value)===o.value?'selected':''}>${esc(o.label)}</option>`).join('')}</select>`;
      else if(n.kind==='text'&&/observ|descri|coment/i.test(n.name))control=`<textarea id="${id}" ${binding} maxlength="4000" rows="3">${esc(value)}</textarea>`;
      else{
        const suggested=n.geo&&['quarteirao','logradouro'].includes(n.geo)&&!n.kind.startsWith('select_');
        const type=suggested?'text':n.kind==='date'?'date':n.kind==='time'?'time':n.kind==='integer'||n.kind==='decimal'?'number':'text';
        control=(suggested?`<select class="fk-pick" data-suggestion="${id}" aria-label="Sugestões de ${esc(n.label)}" hidden><option value="">Selecione uma sugestão ou digite abaixo</option></select>`:'')+`<input id="${id}" ${binding} type="${type}" ${type==='number'?`min="0" step="${n.kind==='integer'?'1':'any'}"`:''} value="${esc(value)}" ${suggested?`data-geo="${n.geo}" inputmode="${n.geo==='quarteirao'?'numeric':'text'}"`:''} ${n.somente_digitos?'inputmode="numeric" pattern="[0-9]+" maxlength="40"':'maxlength="4000"'} autocomplete="off">${suggested?'<small>Escolha uma sugestão ou digite. Se não houver opções, a digitação continua disponível.</small>':''}`;
      }
      return `<div class="fk-field fk-node" ${attrs}><label id="${id}-label" for="${id}">${esc(n.label)} <span class="fk-required" aria-label="obrigatório" hidden>*</span></label>${control}${n.hint?`<small>${esc(n.hint)}</small>`:''}</div>`;
    }).join('')+'</div>';
  }
  function atualizarAtalhos(){
    const menu=$('fk-secoes');
    if(!menu)return;
    const secoes=[...$('fk-campos').querySelectorAll(':scope > .fk-fields > .fk-section')];
    const opcoes=[new Option('Início dos campos','')];
    for(const [i,section] of secoes.entries()){
      const legenda=section.querySelector(':scope > legend');
      if(section.hidden||!legenda)continue;
      section.id='fk-secao-'+i;
      section.tabIndex=-1;
      opcoes.push(new Option(legenda.textContent,section.id));
    }
    if(opcoes.length===menu.options.length&&opcoes.every((option,i)=>
      option.text===menu.options[i].text&&option.value===menu.options[i].value))return;
    const selecionada=menu.value;
    menu.replaceChildren(...opcoes);
    if(opcoes.some(option=>option.value===selecionada))menu.value=selecionada;
  }
  function irPara(target){
    if(!target)return;
    target.scrollIntoView({block:'start'});
    target.focus({preventScroll:true});
  }
  $('fk-secoes')?.addEventListener('change',event=>{
    const destino=event.target.value?$(event.target.value):$('fk-campos');
    if(destino){destino.tabIndex=-1;irPara(destino);}
  });
  $('fk-ir-acoes')?.addEventListener('click',()=>irPara($('fk-acoes')));
  function atualizarRede(){
    if($('fk-rede'))$('fk-rede').textContent=navigator.onLine?'Com conexão':'Sem internet';
  }
  atualizarRede();
  function visibility(){
    const map=new Map(all(schema.nodes).map(n=>[n.path,n]));
    $('fk-campos').querySelectorAll('.fk-node').forEach(el=>{
      const n=map.get(el.dataset.path),row=data(el.dataset.group,Number(el.dataset.index)),context=ctx(row);
      el.hidden=n.kind==='hidden'||!evaluate(n.relevant,context);
      const required=el.querySelector(':scope > label .fk-required');if(required)required.hidden=!evaluate(n.required,context,row[n.path]??'');
      if(n.catalogo){
        refreshCatalog(el.querySelector('[data-field]'),n,row);
      }else if(n.kind.startsWith('select_')){
        const control=el.querySelector('[data-field]');const options=new Map(n.options.map(o=>[o.value,o]));
        control.querySelectorAll(n.kind==='select_one'?'option[value]':'[data-option]').forEach(opt=>{
          const code=opt.value??opt.dataset.option;if(!code)return;const option=options.get(code);
          const visible=option&&available(n,option,context);
          opt.hidden=!visible;if(n.kind==='select_one')opt.disabled=!visible;
        });
      }
    });
    const locked=deviceLocked || (!navigator.onLine && fieldStore && !useLocal()) ||
      (review?!['enviado','em_revisao','aprovado'].includes(current.status):['fila','enviado','em_revisao','devolvido','aprovado','oficializado'].includes(current.status));
    $('fk-novo').hidden=review||(emSequencia()&&current.status==='novo');
    $('fk-novo').disabled=busy||deviceLocked;$('fk-listar').disabled=busy||deviceLocked||(!navigator.onLine&&(review||!useLocal()));
    if($('fk-apagar')){
      $('fk-apagar').hidden=!rascunhoAbertoApagavel();
      $('fk-apagar').disabled=busy;
    }
    $('fk-campos').querySelectorAll('input,select,textarea,button').forEach(el=>el.disabled=locked||busy);
    $('fk-acoes').querySelectorAll('button').forEach(el=>{
      const a=el.dataset.action;
      el.disabled=busy||locked||review&&(a==='aplicar'?current.status!=='aprovado':!['enviado','em_revisao','aprovado'].includes(current.status));
      if(review&&a==='aprovar')el.textContent=(embedded||schema.campo_v2)&&tipo!=='PE_CADASTRO'?'Salvar e aceitar':'Aprovar revisão';
      if(review&&a==='aplicar')el.hidden=embedded||tipo==='PE_CADASTRO'||schema.campo_v2&&current.status!=='aprovado';
    });
    const sender=current.autor||current.payload.responsavel||schema.responsavel;
    $('fk-responsavel').textContent='Responsável pelo envio: '+(sender?.nome||'Conta autenticada')+(current.autor?.enviado_em?' · Enviado em '+current.autor.enviado_em:'');
    const flow=current.payload.acompanhamento||{},confirmed=flow.retorno_evento;
    $('fk-retorno').hidden=!flow.retorno;
    for(const id of ['fk-retorno-data','fk-retorno-hora','fk-retorno-nota'])$(id).disabled=locked||busy||Boolean(confirmed);
    $('fk-retorno-situacao').textContent=confirmed?'Retorno confirmado na agenda — evento #'+confirmed:'';
    if($('fk-confirmar-retorno'))$('fk-confirmar-retorno').disabled=busy||!['aprovado','oficializado'].includes(current.status)||!flow.retorno||Boolean(confirmed);
    $('fk-desvincular').hidden=!flow.agenda||locked||busy;
    $('fk-agenda-vinculo').textContent=flow.agenda?'Atividade vinculada à agenda: #'+flow.agenda+' · '+flow.ocorrencia:'';
    atualizarAtalhos();
    $('fk-situacao').textContent=(states[current.status]||'Novo preenchimento')+(current.motivo?' · '+current.motivo:'');
  }
  function render(){const notes=review?[...(current.motivo?[{campo:'Devolução anterior',mensagem:current.motivo}]:[]),...(current.payload.correcoes||[])]:[];$('fk-correcao-resumo').hidden=!notes.length;$('fk-correcao-resumo').innerHTML='<strong>Histórico da revisão</strong>'+notes.map(c=>`<p>${esc(all(schema.nodes).find(n=>n.path===c.campo)?.label||c.campo)}: ${esc(c.mensagem)}</p>`).join('');const proposal=current.payload.acompanhamento?.retorno||{};$('fk-retorno-data').value=proposal.data||'';$('fk-retorno-hora').value=proposal.hora||'';$('fk-retorno-nota').value=proposal.observacao||'';seq=0;$('fk-campos').innerHTML=draw(schema.nodes);$('fk-editor').hidden=false;visibility();scheduleGeo();}
  function initial(nodes,flat){for(const n of nodes){if(n.kind==='begin_repeat')continue;if(n.children)initial(n.children,flat);else if(n.default!==''&&n.default!==undefined&&!String(n.default).includes('${'))flat[n.path]=String(n.default);}}
  async function fresh(recarregarEsquema=false){
    if(!schema||busy||autoFlight||deviceLocked)return;
    if(dirty&&!await confirmacaoDupla('Descartar as alterações que ainda não foram salvas?'))return;
    clearTimeout(autoTimer);pendingSave=null;saveBlocked=false;saveMessage('');
    if(navigator.onLine&&(recarregarEsquema||!schema.campo_v2&&current?.id)){
      schema=await api(base+'/esquema');
      if(schema.campo_v2)referenceCatalog=await api(base+'/catalogos');
    }
    const planned=new URL(location.href).searchParams;
    novoPreenchimento(planned.has('agenda')?{agenda:Number(planned.get('agenda')),ocorrencia:planned.get('ocorrencia')||''}:null);
    status('Preencha e salve o rascunho ou envie para revisão.');
  }
  function novoPreenchimento(agenda=null){
    if(schema.tratamento_legado&&esquemaAtual)schema=esquemaAtual;
    current={uuid:uuid(),status:'novo',captura:{versao:1,revisao:0,dispositivo:uuid()},payload:{versao:schema.versao,values:{},repeats:{},responsavel:schema.responsavel,inicio:timestamp()}};
    if(agenda)current.payload.acompanhamento=agenda;
    initial(schema.nodes,current.payload.values);
    defaultTeam();
    if(emSequencia()){
      for(const node of all(schema.nodes)){
        if(node.kind==='time')delete current.payload.values[node.path];
      }
      if(!agenda){
        for(const path of schema.sequencia){
          const value=ultimoEnvio?.valores?.[path];
          if(value!==undefined)current.payload.values[path]=value;
        }
      }
    }
    dirty=false;pendingSave=null;saveBlocked=false;
    history.replaceState(null,'',location.pathname);
    render();
  }
  async function list(show=true){
    const request=++listRequest;
    const locais=!review&&useLocal()?(await fieldStore.listar(owner))
      .filter(row=>row.tipo===tipo&&row.status!=='recebido')
      .sort((a,b)=>b.atualizado-a.atualizado):[];
    let servidor=[], falha=false;
    if(navigator.onLine){
      try {
        const dados=await api(base+(review?'?status='+encodeURIComponent($('fk-filtro').value):'?proprios=1'));
        servidor=dados.itens;
      }catch(error){
        if(review||!locais.length)throw error;
        falha=true;
      }
    }
    if(request!==listRequest||deviceLocked)return;
    const desteAparelho=locais.map(row=>{
      const fila=row.status==='fila';
      const rotulo=row.status==='corrigir'?'Precisa de correção':(states[row.status]||row.status);
      return `<article class="fk-list-item"><strong>${esc(rotulo)}</strong><p>${esc(new Date(row.atualizado).toLocaleString('pt-BR'))}</p>
        ${fila?'':`<a class="btn btn-outline" href="?local=${encodeURIComponent(row.uuid)}">Continuar</a>`}</article>`;
    }).join('');
    const recebidos=servidor.map(i=>`<article class="fk-list-item"><strong>#${i.id} · ${esc(states[i.status]||i.status)}</strong><p>${esc(i.autor||'')} · ${esc(i.criado_em)}</p><div class="rgc-actions"><button class="btn btn-outline" type="button" data-open="${i.id}">Abrir</button>${!review&&i.etag_rascunho?`<button class="btn btn-ghost fk-apagar" type="button" data-apagar="${i.id}" data-etag="${esc(i.etag_rascunho)}">Apagar rascunho</button>`:''}</div></article>`).join('');
    const aviso=(!navigator.onLine||falha)?'<p>Conecte-se ao sistema para consultar os envios recebidos.</p>':'';
    $('fk-lista').innerHTML=aviso+(desteAparelho||recebidos?desteAparelho+recebidos:'<p>Nenhum rascunho ou envio encontrado.</p>');
    $('fk-lista').hidden=!show;
  }
  async function open(id){
    if(dirty&&!await confirmacaoDupla('Abrir outro envio e descartar as alterações ainda não salvas?'))return;
    if(autoFlight)await autoFlight;clearTimeout(autoTimer);pendingSave=null;
    saveBlocked=false;current=await api(base+'/'+id);
    if(schema.versao!==current.payload.versao){
      schema=await api(base+'/esquema?envio='+encodeURIComponent(id));
    }
    if(!review&&current.status==='rascunho'&&!current.payload.responsavel)current.payload.responsavel=schema.responsavel;dirty=false;render();history.replaceState(null,'',urlEnvio(id));
    status('Envio carregado do servidor.');
  }
  async function apagarRascunho(id=null,versao=null){
    if(busy||review||deviceLocked||(!id&&!rascunhoAbertoApagavel()))return;
    busy=true;
    clearTimeout(autoTimer);
    let reset=false,servidor;
    try{
      if(current)visibility();
      if(autoFlight)await autoFlight;
      if(!id&&!rascunhoAbertoApagavel())throw Error('Confira a situação do rascunho antes de apagar.');
      const draft=current;
      servidor=id||draft.id;
      if(servidor&&!versao){
        const latest=await api(base+'/'+servidor);
        const same=draft.captura.revisao
          ? draft.captura.revisao===latest.captura.revisao&&draft.captura.dispositivo===latest.captura.dispositivo
          : draft.etag===latest.etag;
        if(!same||!latest.apagavel)throw Error('O lançamento mudou. Reabra em Meus envios antes de tentar apagar.');
        versao=latest.etag;
      }
      if(!await confirmacaoDupla(servidor?'Apagar este rascunho do sistema?':'Apagar este rascunho deste aparelho?'))return;
      if(servidor)await api(base+'/'+servidor,'DELETE',{usuario:owner,etag:versao});
      else await fieldStore.apagarRascunho(owner,tipo,draft.uuid,draft.localVersion);
      reset=Boolean(draft&&(!id||draft.id===id));
      if(reset){
        current=null;dirty=false;pendingSave=null;saveBlocked=false;
        $('fk-editor').hidden=true;
        history.replaceState(null,'',location.pathname);
      }
      if(servidor&&!$('fk-lista').hidden)await list().catch(()=>$('fk-lista').replaceChildren());
    }finally{
      busy=false;
      if(current)visibility();
      if(dirty)scheduleSave();
    }
    if(reset){
      try{await fresh(Boolean(servidor));}
      catch{status('Rascunho apagado. Reabra o formulário para iniciar outro preenchimento.');return;}
    }
    status('Rascunho apagado.');
  }
  function conferirObrigatorios(){
    const nodes=new Map(all(schema.nodes).map(node=>[node.path,node]));
    const missing=[];
    for(const field of $('fk-campos').querySelectorAll('.fk-node')){
      field.classList.remove('fk-missing');
      if(field.closest('[hidden]'))continue;
      const marker=field.querySelector(':scope > label .fk-required:not([hidden])');
      const control=field.querySelector(':scope > [data-field]');
      if(!control)continue;
      const node=nodes.get(field.dataset.path);
      const raw=data(field.dataset.group,Number(field.dataset.index));
      const value=String(raw[field.dataset.path]??'').trim();
      const invalid=(marker&&!value)||(node.somente_digitos&&value&&!/^[0-9]{1,40}$/.test(value));
      if(!invalid)continue;
      field.classList.add('fk-missing');
      missing.push({field, label:node.label+(node.somente_digitos&&value?' (somente números)':'')});
    }
    if(!missing.length)return true;
    status('Confira antes de enviar: '+[...new Set(missing.map(item=>item.label))].join(', ')+'.',true);
    missing[0].field.scrollIntoView({block:'center'});
    missing[0].field.querySelector('input:not([hidden]):not([disabled]),select:not([disabled]),textarea:not([disabled])')?.focus({preventScroll:true});
    return false;
  }
  async function action(name){
    if(busy||!current)return;
    if(['enviado','aprovar','editar'].includes(name)&&!conferirObrigatorios())return;
    if(saveBlocked){status('Reabra o envio recebido em Meus envios para conferir a situação antes de continuar.',true);return;}
    clearTimeout(autoTimer);
    if((autoFlight&&!await autoFlight)||(pendingSave&&!await autoSave())){
      status('Envio pendente. '+$('fk-save-status').textContent,true);return;
    }
    busy=true;visibility();
    try{
      if(name==='rascunho'||name==='enviado'){
        const envio=name==='enviado';
        const sequencia=emSequencia();
        if(envio&&!sequencia&&!await confirmacaoDupla('Enviar este preenchimento para revisão?'))return;
        let mensagem;
        if(useLocal()&&!current.id){
          const contexto=await saveDevice(envio?'fila':'rascunho');
          dirty=false;
          mensagem=envio?'Visita na fila deste aparelho.':'Rascunho salvo neste aparelho.';
          if(envio&&navigator.onLine){
            try{
              const result=await fieldStore.sync(owner,current.uuid);
              const saved=await fieldStore.obter(owner,current.uuid);
              if(saved?.status==='corrigir'){
                current.localVersion=saved.localVersion;current.status='rascunho';
                status(saved.erro||'Confira os dados antes de enviar.',true);
                return;
              }
              if(saved?.status==='recebido'){
                mensagem='Visita enviada para revisão.';
                if(!sequencia)await open(saved.id);
              }else if(result.errors.length){
                mensagem+=' '+result.errors[0];
              }
            }catch(e){mensagem+=' A sincronização será necessária.';}
          }
          if(envio)usarContexto(contexto);
        }else{
          const revision=(current.captura.revisao||0)+1;
          current.payload.fim=timestamp();
          const receipt=await api(base,'POST',{usuario:owner,uuid:current.uuid,payload:current.payload,status:name,
            captura:{versao:1,revisao:revision,dispositivo:current.captura.dispositivo}});
          if(receipt.revisao!==revision||!receipt.id)throw Error('Revisão não confirmada. Preserve a tela e confira os envios.');
          dirty=false;current.captura.revisao=revision;
          if(envio)fieldStore?.registrarEnvio?.(owner);
          if(envio&&sequencia)usarContexto(contextoDaVisita(current.payload.fim));
          mensagem=envio?'Visita enviada para revisão.':'Rascunho salvo em Meus envios.';
          if(!sequencia)await open(receipt.id);
        }
        if(sequencia){
          novoPreenchimento();
          voltarAoInicio();
        }
        saveMessage('');
        status(mensagem);
        if(!$('fk-lista').hidden&&$('fk-lista').childElementCount)await list().catch(()=>{});
        return;
      }else{
        if(!current.id)throw Error('Abra um envio recebido antes de revisar.');
        const official=name==='aplicar'||name==='aprovar'&&(embedded||schema.campo_v2)&&tipo!=='PE_CADASTRO';
        if(name!=='editar'&&!await confirmacaoDupla(official?'Registrar este lançamento definitivamente após a revisão?':'Confirmar esta decisão de revisão?'))return;
        if(name==='retorno')await api(base+'/'+current.id+'/confirmar-retorno','POST',{});
        else if(name==='aplicar')await api(base+'/'+current.id+'/oficializar','POST',{});
        else{
          await api(base+'/'+current.id+'/revisar','POST',{
            payload:current.payload, etag:current.etag,
            decisao:name==='aprovar'?'aprovado':'em_revisao', registrar:embedded
          });
        }
        dirty=false;
        if(embedded)window.parent.postMessage({type:'revisao-alterada'},location.origin);
        await open(current.id);status(official?'Aplicado com confirmação do sistema.':'Revisão registrada.');
      }
      if(!embedded)await list();
    }catch(e){if(['rascunho','enviado'].includes(name)&&(!e.http||e.http>=500||e.http===409))saveBlocked=true;status(e.message,true);}finally{busy=false;visibility();if(dirty)scheduleSave();}
  }
  function scheduleGeo(){clearTimeout(geoTimer);geoRequest++;for(const el of $('fk-campos').querySelectorAll('[data-suggestion]'))el.hidden=true;geoTimer=setTimeout(()=>loadGeo().catch(()=>{}),200);}
  async function loadGeo(){
    if(!current)return;const token=geoRequest;
    for(const input of $('fk-campos').querySelectorAll('input[data-geo]')){
      if(input.closest('[hidden]')||!input.parentElement.querySelector('[data-suggestion]'))continue;
      const n=all(schema.nodes).find(n=>n.path===input.dataset.path),parent=n.path.split('/').slice(0,-1).join('/');
      const peers=all(schema.nodes).filter(x=>x.path.split('/').slice(0,-1).join('/')===parent);
      const loc=peers.find(x=>x.geo==='localidade');if(!loc)continue;
      const raw=data(input.dataset.group,Number(input.dataset.index)),code=raw[loc.path]||'';
      const locality=loc.options?.find(o=>o.value===String(code))?.label||code;
      const q=peers.find(x=>x.geo==='quarteirao'&& !x.name.toLowerCase().includes('outro'));
      const other=peers.find(x=>x.geo==='quarteirao'&&x.name.toLowerCase().includes('outro'));
      const block=q&&String(raw[q.path])==='outros'&&other?raw[other.path]||'':q?raw[q.path]||'':'';
      const key=JSON.stringify([locality,block]);
      let refs=geoCache.get(key);if(!refs){refs=await api(base+'/referencias?localidade='+encodeURIComponent(locality)+'&quarteirao='+encodeURIComponent(block));geoCache.set(key,refs);}
      if(token!==geoRequest)return;
      const pick=input.parentElement.querySelector('[data-suggestion]'),options=refs[input.dataset.geo==='quarteirao'?'quarteiroes':'logradouros']||[];
      pick.innerHTML='<option value="">Selecione uma sugestão ou digite abaixo</option>'+options.map(v=>`<option value="${esc(v)}">${esc(v)}</option>`).join('');pick.hidden=!options.length;
    }
  }
  root.addEventListener('change',event=>{
    const field=event.target.closest('[data-catalog-address]');
    if(field&&!busy){
      const input=$(field.dataset.catalogAddress);
      field.dataset.manual=field.value==='__vsatt_outros__'?'1':'0';
      input.value=field.dataset.manual==='1'?'':field.value;
      input.dispatchEvent(new Event('input',{bubbles:true}));
      if(field.dataset.manual==='1')input.focus();
      return;
    }
    const pick=event.target.closest('[data-suggestion]');
    if(!pick||!pick.value||busy)return;
    const input=$(pick.dataset.suggestion);input.value=pick.value;
    input.dispatchEvent(new Event('input',{bubbles:true}));pick.value='';
  });
  root.addEventListener('input',event=>{
    if(event.target.hasAttribute('data-trap-search')){visibility();return;}
    if(['fk-retorno-data','fk-retorno-hora','fk-retorno-nota'].includes(event.target.id)&&current){
      current.payload.acompanhamento??={};const day=$('fk-retorno-data').value;
      current.payload.acompanhamento.retorno=day?{data:day,hora:$('fk-retorno-hora').value,observacao:$('fk-retorno-nota').value}:null;
      dirty=true;editSerial++;saveMessage('Alterações ainda não salvas.');scheduleSave();return;
    }
    const control=event.target.closest('[data-field]');if(!control||!current)return;
    const raw=data(control.dataset.group,Number(control.dataset.index));
    const changed=all(schema.nodes).find(n=>n.path===control.dataset.path);
    const previous=raw[control.dataset.path];
    raw[control.dataset.path]=control.classList.contains('fk-multiple')?[...control.querySelectorAll('input:checked')].map(el=>el.value).join(' '):
      control.multiple?[...control.selectedOptions].map(el=>el.value).join(' '):control.value;
    if(changed?.catalogo==='localidade'&&previous!==control.value){
      for(const n of all(schema.nodes)){
        if(groupPath(n)===groupPath(changed)&&['pe','ovitrampa','quarteirao','logradouro'].includes(n.catalogo))raw[n.path]='';
      }
      delete current.payload.referencia_campo;
    }
    if(changed?.name==='Onde_vai_ser_realizado_o_trata'&&previous!==control.value){
      for(const n of all(schema.nodes))if(n.catalogo==='equipamento')raw[n.path]='';
      delete current.payload.referencia_campo;
    }
    if(changed?.name==='vsatt_e_ouve'&&control.value!=='sim'){
      const protocol=all(schema.nodes).find(n=>n.name==='vsatt_protocolo');
      if(protocol){delete raw[protocol.path];const field=$('fk-campos').querySelector('[data-field][data-path="'+CSS.escape(protocol.path)+'"]');if(field)field.value='';}
    }
    if(changed?.geo&&previous!==raw[changed.path]){
      const parent=changed.path.split('/').slice(0,-1).join('/');
      for(const n of all(schema.nodes)){
        if(n.path===changed.path||n.path.split('/').slice(0,-1).join('/')!==parent)continue;
        const reset=changed.geo==='localidade'&&['quarteirao','logradouro'].includes(n.geo)||changed.geo==='quarteirao'&&n.geo==='logradouro'&&
          !(n.catalogo==='logradouro'&&raw[n.path]&&catalogOptions(n,raw).some(o=>key(o.id)===key(raw[n.path])))||changed.geo==='logradouro'&&n.geo==='quarteirao'&&JSON.stringify(n.filter).toLowerCase().includes('logradouro');
        if(reset){raw[n.path]='';for(const el of $('fk-campos').querySelectorAll('[data-field]'))if(el.dataset.path===n.path&&el.dataset.group===control.dataset.group){el.value='';const pick=$(el.id.replace(/-text$/,''));if(pick)delete pick.dataset.manual;}}
      }
    }
    if(changed?.geo==='quarteirao'){const pair=geoPair(changed),chosen=pair?.q.options.find(o=>o.value===String(raw[changed.path]));if(chosen&&pair.street){raw[pair.street.path]=chosen.attrs.logradouro;for(const el of $('fk-campos').querySelectorAll('[data-field]'))if(el.dataset.path===pair.street.path&&el.dataset.group===control.dataset.group)el.value=chosen.attrs.logradouro;}}
    dirty=true;editSerial++;saveMessage('Alterações ainda não salvas.');control.closest('.fk-node')?.classList.remove('fk-missing');visibility();scheduleGeo();scheduleSave();
  });
  root.addEventListener('click',event=>{
    const b=event.target.closest('button');if(!b||busy)return;
    Promise.resolve().then(async()=>{
      if(b.dataset.action)return action(b.dataset.action);
      if(b.id==='fk-apagar')return apagarRascunho();
      if(b.dataset.apagar)return apagarRascunho(Number(b.dataset.apagar),b.dataset.etag);
      if(b.dataset.open)return open(Number(b.dataset.open));
      if(b.dataset.add){const rows=current.payload.repeats[b.dataset.add]||=[];if(rows.length>=100)throw Error('Limite de 100 registros neste grupo.');rows.push({});dirty=true;editSerial++;render();scheduleSave();}
      if(b.dataset.remove){if(await confirmacaoDupla('Remover este registro do preenchimento?')){current.payload.repeats[b.dataset.remove].splice(Number(b.dataset.row),1);dirty=true;editSerial++;render();scheduleSave();}}
    }).catch(e=>status(e.message,true));
  });
  $('fk-novo').hidden=review;$('fk-novo').addEventListener('click',()=>fresh().then(()=>$('fk-app').scrollIntoView()).catch(e=>status(e.message,true)));$('fk-listar').addEventListener('click',()=>{
    if(!review&&!$('fk-lista').hidden){
      listRequest++;
      $('fk-lista').hidden=true;
      $('fk-listar').setAttribute('aria-expanded','false');
      return;
    }
    list().then(()=>$('fk-listar').setAttribute('aria-expanded','true')).catch(e=>status(e.message,true));
  });
  $('fk-filtro')?.addEventListener('change',()=>list().catch(e=>status(e.message,true)));
  $('fk-desvincular').addEventListener('click',()=>{delete current.payload.acompanhamento.agenda;delete current.payload.acompanhamento.ocorrencia;dirty=true;editSerial++;visibility();scheduleSave();});
  window.addEventListener('online',()=>{atualizarRede();if(current)visibility();scheduleSave(500);});
  function salvarAoSair(){
    if(dirty&&!busy&&editable()&&useLocal()&&!current.id){
      clearTimeout(autoTimer);
      autoSave();
    }
  }
  document.addEventListener('visibilitychange',()=>{if(document.hidden)salvarAoSair();});
  $('fk-voltar-campo')?.addEventListener('click',async event=>{
    if(review||event.ctrlKey||event.metaKey||!(dirty||autoFlight))return;
    event.preventDefault();
    if(busy)return;
    if(autoFlight)await autoFlight;
    if(!dirty||await autoSave())location.assign(event.currentTarget?.href||$('fk-voltar-campo').href);
    else status('O rascunho ainda não foi salvo. Confira a mensagem antes de sair.',true);
  });
  window.addEventListener('pagehide',salvarAoSair);
  window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue='';}});
  window.addEventListener('offline',()=>{
    atualizarRede();
    status(useLocal()?'Sem internet. Os lançamentos ficam neste aparelho.':'Prepare este aparelho com internet para usar os formulários offline.',!useLocal());
    if(current)visibility();
  });
  window.addEventListener('campo-bloqueado',()=>{
    deviceLocked=true;referenceCatalog=null;localPack=null;
    $('fk-editor').hidden=true;$('fk-campos').replaceChildren();$('fk-lista').replaceChildren();
    status('Entre novamente na Central de campo para continuar.',true);
  });
  (async()=>{
    const params=new URL(location.href).searchParams,id=Number(params.get('envio')),local=params.get('local');
    localPack=fieldStore?await fieldStore.pacote(owner):null;
    if(local&&!review&&!localPack){
      if(navigator.onLine&&fieldStore){
        await fieldStore.renovarValidade(owner).catch(()=>null);
        localPack=await fieldStore.pacote(owner);
      }
      if(!localPack)throw Error('O acesso offline venceu ou está indisponível. Prepare a Central com a mesma conta e reabra o rascunho. Não limpe os dados do aparelho.');
    }
    if(!review&&!id&&localPack?.esquemas[tipo]){
      schema=localPack.esquemas[tipo];referenceCatalog=localPack.referencias;
    }else{
      schema=await api(base+'/esquema'+(id?'?envio='+id:''));
      if(schema.campo_v2)referenceCatalog=await api(base+'/catalogos');
    }
    if(!review){
      esquemaAtual=schema.tratamento_legado?await api(base+'/esquema'):schema;
    }
    await carregarContexto();
    $('fk-novo').disabled=review;
    if(navigator.onLine){$('fk-listar').disabled=false;if(review&&!embedded)await list(true);}
    else $('fk-listar').disabled=review||!useLocal();
    if(local&&!review&&fieldStore&&localPack){
      const row=await fieldStore.obter(owner,local);
      if(!row||row.tipo!==tipo||!row.payload)throw Error('Rascunho indisponível neste aparelho.');
      const anterior=schema.tratamento_anterior;
      if(anterior&&row.payload.versao===anterior.versao){
        const grupos=new Map(anterior.grupos.map(grupo=>[grupo.path,grupo]));
        schema={...schema,versao:anterior.versao,tratamento_legado:true,tratamento_bti:false,
          nodes:schema.nodes.map(n=>grupos.get(n.path)||n)};
      }
      if(row.payload.versao!==schema.versao){
        // O esquema novo pode ter outros códigos e condições. Nunca converter em silêncio.
        const resumo=document.createElement('details');
        const titulo=document.createElement('summary');
        titulo.textContent='Conferir respostas preservadas';
        resumo.append(titulo);
        function mostrar(valores,grupo=''){
          for(const [campo,valor] of Object.entries(valores||{})){
            if(valor==null||valor==='')continue;
            const linha=document.createElement('p');
            linha.textContent=grupo+(row.rotulos?.[campo]||campo)+' — '+String(valor);
            resumo.append(linha);
          }
        }
        mostrar(row.payload.values);
        for(const [grupo,linhas] of Object.entries(row.payload.repeats||{})){
          linhas.forEach((valores,i)=>mostrar(valores,(row.rotulos?.[grupo]||grupo)+' '+(i+1)+' · '));
        }
        $('fk-lista').replaceChildren(resumo);
        status('O formulário mudou. Confira as respostas com a administração antes de iniciar outro registro. O original continua neste aparelho.',true);
        return;
      }
      current={...row,status:row.status==='corrigir'?'rascunho':row.status};
      render();
      status(row.erro||'Lançamento recuperado deste aparelho.',Boolean(row.erro));
    }else if(id)await open(id);else if(!review)await fresh();else status('Abra um envio para revisar.');
  })().catch(e=>status(e.message,true));
})();
