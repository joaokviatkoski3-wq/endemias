/* Rascunhos e fila de campo privados por conta neste navegador. */
(() => {
  'use strict';
  const root=document.getElementById('campo-offline');
  let dbPromise,blocked=false;
  let syncPromise=null;
  navigator.serviceWorker?.addEventListener('message',event=>{
    if(event.data?.type==='BLOQUEAR_CAMPO'){
      blocked=true;
      window.dispatchEvent(new Event('campo-bloqueado'));
    }
  });
  function database(){
    if(!dbPromise)dbPromise=new Promise((resolve,reject)=>{
      const request=indexedDB.open('endemias-campo',4);
      let encerrado=false;
      request.onupgradeneeded=({oldVersion})=>{
        if(oldVersion<1){
          request.result.createObjectStore('pacotes',{keyPath:'usuario'});
          request.result.createObjectStore('formularios',{keyPath:['usuario','uuid']})
            .createIndex('usuario','usuario');
        }
        if(oldVersion<2)request.result.createObjectStore('rg_consulta',{keyPath:['usuario','id']});
        if(oldVersion<3)request.result.createObjectStore('ortofoto',{keyPath:['usuario','copia','z','x','y']});
        if(oldVersion<4){
          const referencias=request.result.createObjectStore('ortofoto_referencias',{keyPath:'usuario'});
          const cursor=request.transaction.objectStore('pacotes').openCursor();
          cursor.onsuccess=()=>{
            const item=cursor.result;
            if(!item)return;
            if(item.value.ortofoto)referencias.put({usuario:item.value.usuario,ortofoto:item.value.ortofoto});
            item.continue();
          };
        }
      };
      request.onblocked=()=>{
        encerrado=true;
        reject(Error('Feche as outras abas da Central de campo para atualizar este aparelho.'));
      };
      request.onsuccess=()=>{
        const base=request.result;
        if(encerrado){base.close();return;}
        base.onversionchange=()=>{base.close();dbPromise=null;};
        resolve(base);
      };
      request.onerror=()=>reject(request.error);
    }).catch(e=>{dbPromise=null;throw e;});
    return dbPromise;
  }
  async function operation(table,mode,fn){
    const db=await database();
    return new Promise((resolve,reject)=>{
      const tx=db.transaction(table,mode);
      const request=fn(tx.objectStore(table));
      tx.oncomplete=()=>resolve(request.result);
      tx.onabort=tx.onerror=()=>reject(tx.error||Error('Não foi possível gravar neste aparelho.'));
    });
  }
  async function pacote(usuario){
    if(blocked)return null;
    const stored=await pacoteSalvo(usuario);
    return stored?.validade>Date.now()?stored:null;
  }
  const pacoteSalvo=usuario=>operation('pacotes','readonly',s=>s.get(usuario));
  async function renovarValidade(usuario){
    if(blocked || !navigator.onLine)return null;
    const atual=await pacoteSalvo(usuario);
    if(!atual || atual.validade>Date.now()+29*24*60*60*1000)return null;
    const worker=navigator.serviceWorker?.controller;
    if(!worker)return null;
    const channel=new MessageChannel();
    const validade=await new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>reject(Error('Renovação indisponível.')),15000);
      channel.port1.onmessage=({data})=>{
        clearTimeout(timer);channel.port1.close();
        if(data.erro)reject(Error(data.erro));else resolve(data.validade);
      };
      worker.postMessage({type:'RENOVAR_CAMPO',user:usuario},[channel.port2]);
    });
    if(blocked)return null;
    const base=await database();
    await new Promise((resolve,reject)=>{
      const tx=base.transaction(['pacotes','rg_consulta'],'readwrite');
      const pacotes=tx.objectStore('pacotes'), consulta=tx.objectStore('rg_consulta');
      const pedido=pacotes.get(usuario);
      pedido.onsuccess=()=>{
        if(pedido.result)pacotes.put({...pedido.result,validade});
      };
      const cursor=consulta.openCursor(IDBKeyRange.bound([usuario,0],[usuario,Number.MAX_SAFE_INTEGER]));
      cursor.onsuccess=()=>{
        const item=cursor.result;
        if(item){item.update({...item.value,validade});item.continue();}
      };
      tx.oncomplete=resolve;
      tx.onerror=tx.onabort=()=>reject(tx.error||Error('Falha ao renovar acesso offline.'));
    });
    return pacoteSalvo(usuario);
  }
  async function rgConsulta(usuario,id=0){
    if(blocked)return null;
    const registro=await operation('rg_consulta','readonly',store=>store.get([usuario,id]));
    return !blocked && registro?.validade>Date.now()?registro:null;
  }
  async function guardarPreparacao(data,validade,rg){
    const base=await database();
    return new Promise((resolve,reject)=>{
      const tx=base.transaction(['pacotes','rg_consulta','ortofoto_referencias'],'readwrite');
      const usuario=data.usuario;
      const consulta=tx.objectStore('rg_consulta');
      tx.oncomplete=()=>resolve();
      tx.onabort=tx.onerror=()=>reject(tx.error||Error('Não foi possível guardar o pacote neste aparelho.'));
      try{
        consulta.delete(IDBKeyRange.bound([usuario,0],[usuario,Number.MAX_SAFE_INTEGER]));
        if(rg){
          consulta.put({usuario,id:0,validade,baixado_em:new Date().toISOString(),blocos:rg.blocos});
          for(const bloco of rg.blocos){
            consulta.put({usuario,id:bloco.id,validade,linhas:rg.linhas[bloco.id]});
          }
        }
        const pacotes=tx.objectStore('pacotes');
        if(data.ortofoto)tx.objectStore('ortofoto_referencias').put({usuario,ortofoto:data.ortofoto});
        const anterior=pacotes.get(usuario);
        anterior.onsuccess=()=>pacotes.put({...data,validade,base_openfreemap:data.base_openfreemap ?? anterior.result?.base_openfreemap,agenda:data.agenda ?? anterior.result?.agenda});
      }catch(e){
        tx.abort();
        reject(e);
      }
    });
  }
  function intervaloOrtofoto(usuario,copia){
    return IDBKeyRange.bound([usuario,copia,0,0,0],[usuario,copia,99,Number.MAX_SAFE_INTEGER,Number.MAX_SAFE_INTEGER]);
  }
  async function copiaOrtofotoCompleta(usuario,orto){
    if(!orto?.copia || !Number.isInteger(orto.total) || orto.total<1)return false;
    const quantidade=await operation('ortofoto','readonly',store=>store.count(intervaloOrtofoto(usuario,orto.copia)));
    return quantidade===orto.total;
  }
  async function limparOrtofoto(usuario,copia){
    if(!copia)return;
    const db=await database();
    await new Promise((resolve,reject)=>{
      const tx=db.transaction('ortofoto','readwrite');
      tx.objectStore('ortofoto').delete(intervaloOrtofoto(usuario,copia));
      tx.oncomplete=resolve;
      tx.onabort=tx.onerror=()=>reject(tx.error);
    });
  }
  async function baixarOrtofoto(usuario,progresso){
    const resposta=await fetch('/api/formularios/campo/mapa-ovitrampas/ortofoto',{cache:'no-store',redirect:'error'});
    if(!resposta.ok)throw Error('Não foi possível consultar a ortofoto.');
    const orto=await resposta.json();
    if(!orto)return {orto:null,nova:false};
    const anterior=await pacoteSalvo(usuario);
    const referencia=await operation('ortofoto_referencias','readonly',store=>store.get(usuario));
    const candidatas=[anterior?.ortofoto,referencia?.ortofoto].filter(Boolean);
    for(const copia of candidatas){
      if(String(copia.versao)===String(orto.versao) && await copiaOrtofotoCompleta(usuario,copia)){
        progresso('Ortofoto já baixada neste aparelho.');
        return {orto:{...copia,...orto},nova:false};
      }
    }
    const copia=crypto.randomUUID();
    let apos='',total=0,tipo='';
    try{
      do{
        const params=new URLSearchParams();
        if(apos)params.set('apos',apos);
        const lote=await json('/api/formularios/campo/mapa-ovitrampas/ortofoto/'+orto.versao+'/pacote?'+params,null,null,90000);
        if(!Array.isArray(lote.mosaicos) || !Number.isInteger(lote.total) || lote.total<1 || !lote.mosaicos.length)
          throw Error('A cópia da ortofoto veio incompleta.');
        const db=await database();
        await new Promise((resolve,reject)=>{
          const tx=db.transaction('ortofoto','readwrite'),store=tx.objectStore('ortofoto');
          for(const [z,x,y,imagem] of lote.mosaicos){
            const binario=atob(imagem), bytes=new Uint8Array(binario.length);
            for(let i=0;i<binario.length;i++)bytes[i]=binario.charCodeAt(i);
            store.put({usuario,copia,z,x,y,imagem:new Blob([bytes],{type:lote.tipo})});
          }
          tx.oncomplete=resolve;
          tx.onabort=tx.onerror=()=>reject(tx.error||Error('Não foi possível guardar a ortofoto.'));
        });
        total+=lote.mosaicos.length; tipo=lote.tipo; apos=lote.proximo;
        progresso('Baixando ortofoto offline · '+total+' de '+lote.total+' mosaicos');
        if(total>lote.total || (!apos && total!==lote.total))throw Error('A cópia da ortofoto veio incompleta.');
      }while(apos);
      return {orto:{...orto,copia,tipo,total},nova:true};
    }catch(error){
      await limparOrtofoto(usuario,copia).catch(()=>{});
      if(error?.name==='QuotaExceededError')throw Error('Espaço insuficiente para baixar a ortofoto neste aparelho.');
      throw error;
    }
  }
  async function mosaicoOrtofoto(usuario,orto,validade,z,x,y){
    if(blocked || validade<=Date.now())return null;
    const item=await operation('ortofoto','readonly',store=>store.get([usuario,orto.copia,z,x,y]));
    return blocked || validade<=Date.now()?null:item?.imagem;
  }
  const listar=usuario=>operation('formularios','readonly',s=>s.index('usuario').getAll(usuario));
  const obter=(usuario,id)=>operation('formularios','readonly',s=>s.get([usuario,id]));
  const rascunhoApagavel=row=>['rascunho','corrigir'].includes(row?.status);
  async function apagarRascunho(usuario,tipo,uuid,versao){
    if(blocked)throw Error('Entre novamente na sua conta da Central de campo.');
    const db=await database();
    return new Promise((resolve,reject)=>{
      const tx=db.transaction('formularios','readwrite'),store=tx.objectStore('formularios');
      const lookup=store.get([usuario,uuid]);
      let error;
      lookup.onsuccess=()=>{
        const row=lookup.result;
        if(blocked||row?.tipo!==tipo||!rascunhoApagavel(row)||row.localVersion!==versao){
          error=Error('O lançamento mudou ou já está na fila. Reabra a lista antes de tentar apagar.');
          tx.abort();
          return;
        }
        store.delete([usuario,uuid]);
      };
      tx.oncomplete=()=>resolve();
      tx.onabort=()=>reject(error||tx.error||Error('Não foi possível apagar o rascunho.'));
    });
  }
  async function salvar(record,expected=0){
    if(blocked)throw Error('Entre novamente na sua conta da Central de campo.');
    const db=await database();
    return new Promise((resolve,reject)=>{
      const tx=db.transaction('formularios','readwrite'),store=tx.objectStore('formularios');
      const lookup=store.get([record.usuario,record.uuid]);
      let conflict=false;
      const next={...record,localVersion:expected+1};
      lookup.onsuccess=()=>{
        if((lookup.result?.localVersion||0)!==expected){conflict=true;tx.abort();}
        else store.put(next);
      };
      tx.oncomplete=()=>resolve(next);
      tx.onabort=()=>reject(Error(conflict?'Este formulário mudou em outra aba. Reabra o rascunho antes de editar.':
        'Não foi possível gravar neste aparelho. As alterações continuam na tela.'));
    });
  }
  async function json(url,body,csrf,timeout=25000){
    const response=await fetch(url,{
      method:body?'POST':'GET',credentials:'same-origin',cache:'no-store',redirect:'manual',
      signal:AbortSignal.timeout(timeout),
      ...(body?{body:JSON.stringify(body),headers:{'Content-Type':'application/json','X-CSRFToken':csrf}}:{})
    });
    const data=await response.json().catch(()=>null);
    if(!response.ok || !data){
      const e=Error(data?.erro||'Entre novamente na Central de campo e tente sincronizar.');
      e.http=response.status;throw e;
    }
    return data;
  }
  const endpoint=tipo=>'/api/formularios/kobo/'+encodeURIComponent(tipo);
  async function session(usuario,tipo){
    const result=await json(endpoint(tipo)+'/sessao');
    if(result.usuario!==usuario || !result.offline)throw Error('Entre novamente na mesma conta para sincronizar.');
    return result;
  }
  async function prepare(usuario, progresso){
    if(!window.isSecureContext || !navigator.serviceWorker)throw Error('Abra o sistema pelo endereço HTTPS.');
    const data=await json('/api/formularios/kobo/pacote-offline');
    if(data.usuario!==usuario || !data.esquemas)throw Error('Confira a conta e a versão do servidor.');
    let rg=null;
    let ortofotoPreparada=null;
    if(data.rg_consulta){
      rg=await json('/api/formularios/campo/rg/pacote-offline',null,null,90000);
      if(rg.usuario!==usuario || !Array.isArray(rg.blocos)
          || rg.blocos.some(bloco=>!Array.isArray(rg.linhas?.[bloco.id]))){
        throw Error('A cópia do Registro Geográfico veio incompleta. Tente preparar novamente.');
      }
    }
    if(data.mapa_ovitrampas_disponivel){
      try{
        const ano=new Date().getFullYear();
        const anos=[ano-1,ano,ano+1];
        const agendas=await Promise.all(anos.map(item=>json('/api/formularios/campo/agenda?ano='+item)));
        if(agendas.some((item,i)=>item.usuario!==usuario || item.ano!==anos[i] || !Array.isArray(item.eventos)))
          throw Error('Agenda incompleta.');
        data.agenda=agendas;
      }catch{
        data.aviso_agenda='A agenda offline não foi atualizada. Prepare novamente com internet.';
      }
    }
    if(data.mapa_ovitrampas_disponivel){
      const mapa=await json('/api/formularios/campo/mapa-ovitrampas',null,null,90000);
      if(mapa.usuario!==usuario || !['ruas','quarteiroes','ovitrampas'].every(key=>Array.isArray(mapa[key]?.features))){
        throw Error('O mapa de ovitrampas veio incompleto. Tente preparar novamente.');
      }
      data.mapa_ovitrampas=mapa;
      const recorte=[Infinity, Infinity, -Infinity, -Infinity];
      function incluir(coordenadas){
        if(typeof coordenadas[0]!=='number') { coordenadas.forEach(incluir); return; }
        const [x,y]=coordenadas;
        recorte[0]=Math.min(recorte[0],x); recorte[1]=Math.min(recorte[1],y);
        recorte[2]=Math.max(recorte[2],x); recorte[3]=Math.max(recorte[3],y);
      }
      for(const camada of [mapa.quarteiroes,mapa.ovitrampas]){
        for(const item of camada.features) incluir(item.geometry.coordinates);
      }
      if(recorte.every(Number.isFinite)){
        const margem=.005;
        const area=recorte.map((v,i)=>v + (i<2 ? -margem : margem));
        try{
          progresso('Baixando o mapa OpenFreeMap do município…');
          const resposta=await fetch('/api/formularios/campo/mapa-ovitrampas/openfreemap',{
            method:'POST', cache:'no-store', redirect:'manual',
            headers:{'Content-Type':'application/json','X-CSRFToken':document.querySelector('[name="csrf-token"]').content},
            body:JSON.stringify({recorte:area, automatico:true}),
            signal:AbortSignal.timeout(180000)
          });
          if(!resposta.ok || !resposta.body) throw Error('OpenFreeMap indisponível.');
          const versao=encodeURIComponent(document.documentElement.dataset.versao);
          const {lerBaseVetorial}=await import('/static/js/geovsatt_dados_offline.mjs?v='+versao);
          data.base_openfreemap=await lerBaseVetorial(resposta.body,50000000,(atual,total)=>{
            progresso('Baixando mapa offline · '+atual+' de '+total+' arquivos');
          });
        }catch{
          data.aviso_openfreemap='O OpenFreeMap não foi renovado. Tente preparar novamente com internet.';
        }
      }

    }
    if(data.mapa_ovitrampas_disponivel){
      progresso('Preparando a ortofoto offline…');
      ortofotoPreparada=await baixarOrtofoto(usuario,progresso);
      data.ortofoto=ortofotoPreparada.orto;
      if(!data.ortofoto)data.aviso_ortofoto='Ortofoto indisponível para esta conta.';
    }
    try {
      const script='/sw.js?v='+encodeURIComponent(data.release.versao);
      const registration=await navigator.serviceWorker.register(script,{updateViaCache:'none'});
      await registration.update();
      const installing=registration.installing;
      if(installing)await new Promise((resolve,reject)=>{
        const check=()=>{
          if(['installed','activating','activated'].includes(installing.state)){
            clearTimeout(timer);resolve();
          }else if(installing.state==='redundant'){
            clearTimeout(timer);reject(Error('Não foi possível instalar a atualização. Tente novamente.'));
          }
        };
        const timer=setTimeout(()=>reject(Error('A instalação demorou. Confira a conexão e tente novamente.')),15000);
        installing.addEventListener('statechange',check);
        check();
      });
      if(registration.waiting){
        await new Promise((resolve,reject)=>{
          const changed=()=>{clearTimeout(timer);resolve();};
          const timer=setTimeout(()=>{
            navigator.serviceWorker.removeEventListener('controllerchange',changed);
            reject(Error('Reabra o aplicativo para concluir a atualização.'));
          },12000);
          navigator.serviceWorker.addEventListener('controllerchange',changed,{once:true});
          registration.waiting.postMessage({type:'ATIVAR_ATUALIZACAO'});
        });
      }
      const active=(await navigator.serviceWorker.ready).active;
      const channel=new MessageChannel();
      const validade=await new Promise((resolve,reject)=>{
        const timer=setTimeout(()=>reject(Error('A preparação demorou. Confira a conexão e tente novamente.')),45000);
        channel.port1.onmessage=({data:receipt})=>{
          clearTimeout(timer);channel.port1.close();
          if(receipt.erro)reject(Error(receipt.erro));else resolve(receipt.validade);
        };
        active.postMessage({type:'PREPARAR_CAMPO',user:usuario},[channel.port2]);
      });
      if ((await json('/api/formularios/kobo/versao-offline')).usuario !== usuario) {
        throw Error('A conta mudou. Reabra a Central de campo.');
      }
      blocked=false;
      const anterior=await pacoteSalvo(usuario);
      await guardarPreparacao(data,validade,rg);
      if(navigator.locks && ortofotoPreparada?.nova && anterior?.ortofoto?.copia!==data.ortofoto.copia)
        await limparOrtofoto(usuario,anterior?.ortofoto?.copia).catch(()=>{});
      return {...data,validade};
    } catch(error) {
      if(ortofotoPreparada?.nova)await limparOrtofoto(usuario,ortofotoPreparada.orto.copia).catch(()=>{});
      throw error;
    }
  }
  async function sync(usuario,uuid=null){
    if(syncPromise)return syncPromise;
    syncPromise=(async()=>{
      if(blocked)throw Error('Reabra a Central de campo com a sua conta.');
      const rows=(await listar(usuario)).filter(row=>row.status==='fila'&&(!uuid||row.uuid===uuid));
      const errors=[];
      let sent=0;
      for(const row of rows){
        try{
          const auth=await session(usuario,row.tipo);
          const receipt=await json(endpoint(row.tipo),row.request,auth.csrf);
          if(receipt.revisao!==row.request.captura.revisao || !receipt.id)throw Error('O servidor não confirmou o recebimento.');
          await salvar({...row,status:'recebido',request:null,payload:null,id:receipt.id},row.localVersion);
          sent++;
        }catch(e){
          if(e.http===400){
            await salvar({...row,status:'corrigir',erro:e.message},row.localVersion);
          }else if(e.http!==409){
            errors.push(e.message);break;
          }
          errors.push(e.message);
        }
      }
      if(!uuid&&root&&window.RGCampoOffline&&!blocked){
        let auth;
        const enviar=async body=>{
          auth??=await json('/api/formularios/campo-sessao');
          if(blocked||auth.usuario_id!==usuario)throw Error('Entre novamente na conta do RG.');
          return json('/api/formularios',body,auth.csrf);
        };
        const executar=()=>window.RGCampoOffline.transmitir(usuario,enviar);
        const rg=navigator.locks?await navigator.locks.request('endemias-campo-sync-'+usuario,executar):await executar();
        sent+=rg.sent;
        errors.push(...rg.errors);
      }
      return {sent,errors};
    })();
    try{return await syncPromise;}finally{syncPromise=null;}
  }
  function retornoVisitas(){
    const params = new URLSearchParams(location.search);
    const retorno = params.get('retorno');
    const envio = Number(params.get('envio'));
    if (!retorno?.startsWith('/') || !Number.isSafeInteger(envio) || envio < 1) return null;
    try {
      const destino = new URL(retorno, location.origin);
      if (destino.origin !== location.origin || destino.pathname !== '/formularios/campo-offline/minhas-visitas') return null;
      destino.hash = '';
      destino.searchParams.delete('reenviado');
      const voltar = destino.pathname + destino.search;
      destino.searchParams.set('reenviado', '1');
      return {envio, voltar, confirmado: destino.pathname + destino.search};
    } catch {
      return null;
    }
  }
  window.CampoOffline={pacote,renovarValidade,listar,obter,salvar,sync,apagarRascunho,retornoVisitas,rgConsulta,mosaicoOrtofoto};
  if(!root)return;
  const usuario=Number(root.dataset.usuario),notice=document.getElementById('campo-offline-status');
  const actions=[...root.querySelectorAll('button')];
  let running=false;
  const homeList=document.getElementById('campo-offline-fila');
  const count=document.getElementById('campo-offline-contagem');
  function atualizarContagem(n){
    if(!count)return;
    count.hidden=!n;
    count.textContent=n?'('+n+')':'';
  }
  const installButton=document.getElementById('campo-offline-instalar');
  const updateButton=document.getElementById('campo-offline-ver-atualizacao');
  const updateIndicator=document.getElementById('campo-atualizacao-indicador');
  const updateDialog=document.getElementById('campo-offline-atualizacao');
  const abrirInstalacao=()=>{
    if(location.hash==='#campo-dispositivo')document.getElementById('campo-dispositivo').open=true;
  };
  abrirInstalacao();
  window.addEventListener('hashchange',abrirInstalacao);
  let versionShown=null;
  let installPrompt;
  installButton.hidden=window.matchMedia('(display-mode: standalone)').matches || navigator.standalone===true;
  window.addEventListener('beforeinstallprompt',event=>{
    event.preventDefault();
    installPrompt=event;
  });
  window.addEventListener('appinstalled',()=>{installButton.hidden=true;});
  installButton.onclick=async()=>{
    if(!installPrompt){
      document.getElementById('campo-instalar-instrucoes').showModal();
      return;
    }
    const prompt=installPrompt;
    installPrompt=null;
    try {
      await prompt.prompt();
      if((await prompt.userChoice).outcome==='accepted')installButton.hidden=true;
    } catch {
      document.getElementById('campo-instalar-instrucoes').showModal();
    }
  };
  if(window.isSecureContext && navigator.serviceWorker && navigator.onLine){
    navigator.serviceWorker.getRegistration().then(registration=>registration ||
      navigator.serviceWorker.register('/sw.js?v='+encodeURIComponent(document.documentElement.dataset.versao),
        {updateViaCache:'none'})).catch(()=>{ /* A preparação exibe a falha se o registro continuar indisponível. */ });
  }
  async function refresh(){
    if(blocked){homeList.replaceChildren();atualizarContagem(0);return;}
    if(!navigator.onLine && !await pacote(usuario)){homeList.replaceChildren();atualizarContagem(0);return;}
    const items=await listar(usuario);
    if(window.RGCampoOffline){
      for(const rg of await window.RGCampoOffline.listarFormularios()){
        if(!rg.pendente_envio&&rg.servidor_status!=='rascunho')continue;
        items.push({rg:true,uuid:rg.uuid,tipo:'RG · '+rg.payload.localidade+' · Q. '+rg.payload.quarteirao,
          atualizado:Date.parse(rg.atualizado_em),erro:rg.erro,
          status:rg.status==='enviado'?'fila':'rascunho'});
      }
    }
    if(blocked)return;
    items.sort((a,b)=>b.atualizado-a.atualizado);
    atualizarContagem(items.filter(row=>row.status!=='recebido').length);
    if(!items.length){
      const empty=document.createElement('li');
      empty.textContent='Nenhum rascunho ou envio neste aparelho.';
      homeList.replaceChildren(empty);
      return;
    }
    const label={rascunho:'Rascunho neste aparelho',fila:'Na fila para enviar',
      corrigir:'Precisa de correção',recebido:'Recebido para revisão'};
    homeList.replaceChildren(...items.map(row=>{
      const li=document.createElement('li'),link=document.createElement('a');
      link.textContent=(root.querySelector('[data-form="'+CSS.escape(row.tipo)+'"]')?.textContent||row.tipo).trim();
      if(row.rg)link.href='/formularios/rg-campo'+(row.status==='fila'&&!row.erro?'?aba=envios':'?local='+encodeURIComponent(row.uuid));
      else if(row.status==='recebido'){
        link.href='/formularios/kobo/'+encodeURIComponent(row.tipo)+'?envio='+row.id;
        if(!navigator.onLine)link.removeAttribute('href');
      }else link.href='/formularios/kobo/'+encodeURIComponent(row.tipo)+'?local='+encodeURIComponent(row.uuid);
      const meta=document.createElement('small');
      meta.textContent=label[row.status]+' · '+new Date(row.atualizado).toLocaleString('pt-BR');
      li.append(link,meta);
      if(row.erro){const detail=document.createElement('p');detail.textContent=row.erro;li.append(detail);}
      if(!row.rg&&rascunhoApagavel(row)){
        const button=document.createElement('button');
        button.type='button';button.className='btn btn-ghost fk-apagar';button.textContent='Apagar rascunho';
        button.onclick=()=>run(async()=>{
          if(!await confirmacaoDupla('Apagar este rascunho deste aparelho?'))return;
          await apagarRascunho(usuario,row.tipo,row.uuid,row.localVersion);
          notice.textContent='Rascunho apagado deste aparelho.';
        });
        li.append(button);
      }
      return li;
    }));
  }
  async function run(operation,output=notice){
    if(running)return;
    running=true;actions.forEach(button=>button.disabled=true);
    try{await operation();}
    catch(e){if(!blocked)output.textContent=e.message;}
    finally{
      running=false;
      actions.forEach(button=>button.disabled=false);
      await refresh().catch(()=>{syncStatus.textContent='Não foi possível conferir as pendências. Reabra a Central sem limpar os dados.';});
    }
  }
  function ready(current){
    const versao=current.release?.versao;
    notice.textContent='Pronto para uso offline até '+new Date(current.validade).toLocaleString('pt-BR')
      +(versao?' · versão '+versao:'')+'.'
      +(current.aviso_openfreemap?' '+current.aviso_openfreemap:'')
      +(current.aviso_agenda?' '+current.aviso_agenda:'')
      +(current.aviso_ortofoto?' '+current.aviso_ortofoto:'')
      +(current.mapa_ovitrampas_disponivel && !current.ortofoto && !current.aviso_ortofoto
        ?' Prepare novamente para baixar a ortofoto offline.':'');
  }
  async function checkUpdate(){
    if(blocked||running||!navigator.onLine)return;
    try{
      const current=await pacoteSalvo(usuario);
      if(!current)return;
      const renovado=await renovarValidade(usuario).catch(()=>null);
      if(renovado)ready(renovado);
      const desde=current.release?.versao||'';
      const latest=await json('/api/formularios/kobo/versao-offline?controle_popup=1&desde='+encodeURIComponent(desde));
      if(latest.usuario!==usuario||blocked||running)return;
      const available=latest.versao!==current.release?.versao;
      updateButton.hidden=!available;
      updateIndicator.hidden=!available;
      if(!latest.popup_ativo){
        if(updateDialog?.open)updateDialog.close();
        updateButton.onclick=download;
        return;
      }
      updateButton.onclick=openUpdate;
      if(!available||!updateDialog)return;
      document.getElementById('campo-offline-atualizacao-versao').textContent='Versão '+latest.versao;
      const changes=latest.atualizacoes??[{versao:latest.versao,mudancas:latest.mudancas}];
      const bullet=change=>{
        const li=document.createElement('li');li.textContent=change;return li;
      };
      const items=changes.length>1?changes.map(release=>{
        const section=document.createElement('li'), title=document.createElement('strong');
        const notes=document.createElement('ul');
        title.textContent='Versão '+release.versao;
        notes.append(...release.mudancas.map(bullet));
        section.append(title,notes);
        return section;
      }):(changes[0]?.mudancas||[]).map(bullet);
      document.getElementById('campo-offline-atualizacao-resumo').replaceChildren(...items);
      if(updateDialog?.open)versionShown=latest.versao;
      if(versionShown!==latest.versao&&!document.querySelector('dialog[open]')){
        versionShown=latest.versao;
        updateDialog.showModal();
      }
    }catch{ /* A preparação vigente continua disponível durante falhas de consulta. */ }
  }
  const download=()=>run(async()=>{
    if(updateDialog?.open)updateDialog.close();
    notice.textContent=root.dataset.rgConsulta==='1'
      ? 'Preparando a Central, os diários e o Registro Geográfico…'
      : 'Preparando a Central de campo e os diários…';
    const executar=()=>prepare(usuario, mensagem=>{notice.textContent=mensagem;});
    const current=navigator.locks ? await navigator.locks.request('endemias-preparar-'+usuario,executar) : await executar();
    updateButton.hidden=true;
    updateIndicator.hidden=true;
    ready(current);
    if(document.documentElement.dataset.versao!==current.release.versao)location.reload();
  });
  document.getElementById('campo-offline-preparar').onclick=download;
  if(updateDialog) document.getElementById('campo-offline-atualizar').onclick=download;
  const openUpdate=()=>updateDialog ? updateDialog.showModal() : download();
  updateButton.onclick=openUpdate;
  const syncStatus=document.getElementById('campo-sync-status')||notice;
  const transmitirTudo=(manual=false)=>run(async()=>{
    if(blocked)return;
    if(!navigator.onLine){
      if(manual)syncStatus.textContent='Sem internet. Os registros continuam neste aparelho.';
      return;
    }
    if(manual)syncStatus.textContent='Sincronizando envios…';
    const {sent,errors}=await sync(usuario);
    if(!blocked&&(manual||sent||errors.length)){
      syncStatus.textContent=(sent?sent+' recebido(s) para revisão.':errors.length?'Envio pendente.':'Nenhum novo envio para revisão.')
        +(errors.length?' '+errors[0]:'');
    }
  },syncStatus);
  document.getElementById('campo-offline-sincronizar').onclick=()=>transmitirTudo(true);
  window.addEventListener('campo-bloqueado',()=>{
    syncStatus.textContent='';
    if(updateDialog?.open)updateDialog.close();
    updateButton.hidden=true;updateIndicator.hidden=true;homeList.replaceChildren();atualizarContagem(0);notice.textContent='Entre novamente na sua conta da Central de campo.';
  });
  window.addEventListener('online',()=>{checkUpdate();transmitirTudo();});
  window.addEventListener('offline',()=>refresh().catch(e=>{notice.textContent=e.message;}));
  document.addEventListener('visibilitychange',()=>{if(!document.hidden){checkUpdate();transmitirTudo();}});
  setInterval(()=>{if(!document.hidden){checkUpdate();transmitirTudo();}},300000);
  pacote(usuario).then(current=>{
    if(current)ready(current);
    else notice.textContent='Com internet, prepare este aparelho para abrir a Central e os diários offline.';
    checkUpdate();
    return transmitirTudo();
  }).catch(e=>{notice.textContent=e.message;});
})();
