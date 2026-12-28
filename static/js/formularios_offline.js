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
      const gravar=()=>{
        const intervalo=IDBKeyRange.bound([usuario,0],[usuario,Number.MAX_SAFE_INTEGER]);
        if(rg){
          if(rg.copia){
            const ids=new Set(rg.blocos.map(bloco=>bloco.id));
            for(const bloco of rg.copia.blocos){
              if(!ids.has(bloco.id))consulta.delete([usuario,bloco.id]);
            }
          }else consulta.delete(intervalo);
          consulta.put({usuario,id:0,validade,baixado_em:new Date().toISOString(),blocos:rg.blocos,
            etag:rg.etag,versao:rg.versao,assinaturas:rg.assinaturas});
          for(const bloco of rg.blocos){
            if(!Object.hasOwn(rg.linhas,bloco.id))continue;
            consulta.put({usuario,id:bloco.id,validade,linhas:rg.linhas[bloco.id]});
          }
        }
        if(data.rg_consulta&&(!rg||rg.copia)){
          const cursor=consulta.openCursor(intervalo);
          cursor.onsuccess=()=>{
            const item=cursor.result;
            if(item){item.update({...item.value,validade});item.continue();}
          };
        }else if(!data.rg_consulta)consulta.delete(intervalo);
        const pacotes=tx.objectStore('pacotes');
        if(data.ortofoto){
          const referencias=tx.objectStore('ortofoto_referencias');
          const pedido=referencias.get(usuario);
          pedido.onsuccess=()=>{
            const pendente=pedido.result?.pendente;
            referencias.put({usuario,ortofoto:data.ortofoto,
              pendente:pendente?.copia===data.ortofoto.copia?null:pendente});
          };
        }
        pacotes.put({...data,validade});
      };
      if(rg?.copia){
        const atual=consulta.get([usuario,0]);
        atual.onsuccess=()=>{
          if(atual.result?.versao!==rg.copia.versao){
            tx.abort();
            reject(Error('O RG foi atualizado em outra aba. Confira novamente a preparação.'));
          }else gravar();
        };
      }else gravar();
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
    let pendente=referencia?.pendente;
    if(pendente&&(String(pendente.versao)!==String(orto.versao)||
        await operation('ortofoto','readonly',store=>store.count(intervaloOrtofoto(usuario,pendente.copia)))!==pendente.total)){
      await limparOrtofoto(usuario,pendente.copia);
      pendente=null;
      await operation('ortofoto_referencias','readwrite',store=>store.put({usuario,ortofoto:referencia?.ortofoto}));
    }
    const copia=pendente?.copia||crypto.randomUUID();
    let apos=pendente?.apos||'', total=pendente?.total||0, tipo=pendente?.tipo||'';
    if(pendente && !apos)return {orto:{...orto,copia,tipo,total},nova:true};
    if(total)progresso('Retomando ortofoto a partir de '+total+' mosaicos…');
    try{
      do{
        if(blocked)throw Error('Reabra a Central de campo com a sua conta.');
        const params=new URLSearchParams();
        if(apos)params.set('apos',apos);
        const lote=await json('/api/formularios/campo/mapa-ovitrampas/ortofoto/'+orto.versao+'/pacote?'+params,null,null,90000);
        if(blocked)throw Error('A conta mudou. Reabra a Central de campo.');
        const recebido=total+(lote.mosaicos?.length||0);
        if(!Array.isArray(lote.mosaicos) || !Number.isInteger(lote.total) || !lote.mosaicos.length ||
            recebido>lote.total || (lote.proximo ? lote.proximo===apos || recebido===lote.total : recebido!==lote.total))
          throw Error('A cópia da ortofoto veio incompleta.');
        const db=await database();
        await new Promise((resolve,reject)=>{
          const tx=db.transaction(['ortofoto','ortofoto_referencias'],'readwrite'),store=tx.objectStore('ortofoto');
          tx.oncomplete=resolve;
          tx.onabort=tx.onerror=()=>reject(tx.error||Error('Não foi possível guardar a ortofoto.'));
          try{
            for(const [z,x,y,imagem] of lote.mosaicos){
              const binario=atob(imagem), bytes=new Uint8Array(binario.length);
              for(let i=0;i<binario.length;i++)bytes[i]=binario.charCodeAt(i);
              store.put({usuario,copia,z,x,y,imagem:new Blob([bytes],{type:lote.tipo})});
            }
            const referencias=tx.objectStore('ortofoto_referencias');
            referencias.put({usuario,ortofoto:referencia?.ortofoto,pendente:{
              versao:orto.versao,copia,apos:lote.proximo,total:recebido,tipo:lote.tipo
            }});
          }catch(error){tx.abort();reject(error);}
        });
        total+=lote.mosaicos.length; tipo=lote.tipo; apos=lote.proximo;
        progresso('Baixando ortofoto offline · '+total+' de '+lote.total+' mosaicos');
      }while(apos);
      if(!await copiaOrtofotoCompleta(usuario,{copia,total}))
        throw Error('A cópia da ortofoto veio incompleta. Tente reparar a ortofoto.');
      return {orto:{...orto,copia,tipo,total},nova:true};
    }catch(error){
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
  async function atualizarComponente(url,usuario,copia,validar,timeout=90000){
    const response=await fetch(url,{
      cache:'no-store', redirect:'error', signal:AbortSignal.timeout(timeout),
      headers:copia?.etag?{'If-None-Match':copia.etag}:{}
    });
    if(response.status===304 && copia?.etag)return copia;
    if(!response.ok)throw Error('Não foi possível atualizar a cópia offline.');
    const dados=await response.json();
    if(dados?.usuario!==usuario || !validar(dados))throw Error('Cópia offline incompleta.');
    return {...dados,etag:response.headers.get('ETag'),baixado_em:new Date().toISOString()};
  }
  async function atualizarPartes(url,usuario,copia,nomes,timeout=25000){
    const params=new URLSearchParams({partes:'1'});
    for(const nome of nomes){
      if(copia?.versoes?.[nome] && copia[nome]!=null)params.set(nome,copia.versoes[nome]);
    }
    const atual=await json(url+'?'+params,null,null,timeout);
    if(atual.usuario!==usuario)throw Error('Confira a conta e a versão do servidor.');
    for(const nome of nomes){
      if(atual[nome]==null && params.get(nome) && atual.versoes?.[nome]===params.get(nome))atual[nome]=copia[nome];
    }
    return atual;
  }
  async function prepare(usuario, progresso, componente='todos'){
    if(!window.isSecureContext || !navigator.serviceWorker)throw Error('Abra o sistema pelo endereço HTTPS.');
    if(blocked)throw Error('Reabra a Central de campo com a sua conta.');
    const anterior=await pacoteSalvo(usuario);
    const data=await atualizarPartes('/api/formularios/kobo/pacote-offline',usuario,anterior,
      ['esquemas','referencias','minhas_visitas']);
    if(!data.esquemas)throw Error('Confira a conta e a versão do servidor.');
    if(!anterior||anterior.release?.versao!==data.release.versao)componente='todos';
    const inclui=nome=>componente==='todos'||componente===nome;
    let rg=null, ortofotoPreparada=null;
    if(data.rg_consulta){
      const indice=await operation('rg_consulta','readonly',store=>store.get([usuario,0]));
      const registros=indice?.blocos?.length ?? -1;
      const quantidade=await operation('rg_consulta','readonly',store=>store.count(
        IDBKeyRange.bound([usuario,0],[usuario,Number.MAX_SAFE_INTEGER])));
      const copia=quantidade===registros+1&&indice?indice:null;
      data.rg_baixado=Boolean(copia);
      if(inclui('rg')){
        try{
          const url='/api/formularios/campo/rg/pacote-offline';
          const base=copia?.assinaturas&&copia?.versao?copia:null;
          if(base){
            const atual=await json(url,{assinaturas:base.assinaturas,versao:base.versao},
              document.querySelector('[name="csrf-token"]').content,90000);
            if(atual.usuario!==usuario)throw Error('Confira a conta do RG.');
            if(!atual.inalterado){
              if(!Array.isArray(atual.blocos)||!atual.assinaturas||!atual.linhas||atual.blocos.some(bloco=>
                !atual.assinaturas[bloco.id] || !(Array.isArray(atual.linhas[bloco.id])||
                  atual.assinaturas[bloco.id]===base.assinaturas[bloco.id])))
                throw Error('Cópia do RG incompleta.');
              rg={...atual,copia:base};
            }
          }else{
            rg=await atualizarComponente(url,usuario,null,dados=>Array.isArray(dados.blocos)&&
              dados.blocos.every(bloco=>Array.isArray(dados.linhas?.[bloco.id])));
          }
          data.rg_baixado=true;
        }catch{
          data.aviso_rg=copia?'RG mantido na versão anterior.':'RG ainda indisponível offline.';
        }
      }else data.aviso_rg=anterior.aviso_rg;
    }
    if(data.mapa_ovitrampas_disponivel){
      data.agenda=anterior?.agenda;
      const ano=new Date().getFullYear();
      const anos=[ano-1,ano,ano+1];
      if(inclui('agenda')){
        let falhas=0;
        data.agenda=(await Promise.all(anos.map(async item=>{
          const copia=anterior?.agenda?.find(a=>a.ano===item);
          try{
            return await atualizarComponente('/api/formularios/campo/agenda?ano='+item,usuario,copia,
              dados=>dados.ano===item&&Array.isArray(dados.eventos),25000);
          }catch{falhas++;return copia;}
        }))).filter(Boolean);
        if(falhas)data.aviso_agenda='Parte da agenda não pôde ser atualizada.';
      }else data.aviso_agenda=anterior.aviso_agenda;

      data.mapa_ovitrampas=anterior?.mapa_ovitrampas;
      data.base_openfreemap=anterior?.base_openfreemap;
      if(inclui('mapa')){
        try{
          const camadas=['ruas','quarteiroes','ovitrampas'];
          const dados=await atualizarPartes('/api/formularios/campo/mapa-ovitrampas',usuario,data.mapa_ovitrampas,camadas,90000);
          if(!camadas.every(key=>Array.isArray(dados[key]?.features)))throw Error('Mapa incompleto.');
          data.mapa_ovitrampas=dados;
        }catch{data.aviso_mapa='Camadas municipais não atualizadas.';}
      }else data.aviso_mapa=anterior.aviso_mapa;
    }
    const mapa=data.mapa_ovitrampas;
    if(mapa && inclui('mapa')){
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
          progresso('Conferindo a versão do OpenFreeMap…');
          const anteriorBase=data.base_openfreemap;
          const valida=anteriorBase?.versao&&anteriorBase.total>0&&
            Object.keys(anteriorBase.recursos||{}).length===anteriorBase.total;
          const copia=valida?anteriorBase:null;
          const resposta=await fetch('/api/formularios/campo/mapa-ovitrampas/openfreemap',{
            method:'POST', cache:'no-store', redirect:'manual',
            headers:{'Content-Type':'application/json','X-CSRFToken':document.querySelector('[name="csrf-token"]').content},
            body:JSON.stringify({recorte:area, automatico:true, versao_local:copia?.versao}),
            signal:AbortSignal.timeout(180000)
          });
          if(!resposta.ok || !resposta.body) throw Error('OpenFreeMap indisponível.');
          const versao=encodeURIComponent(document.documentElement.dataset.versao);
          const {lerBaseVetorial}=await import('/static/js/geovsatt_dados_offline.mjs?v='+versao);
          data.base_openfreemap=await lerBaseVetorial(resposta.body,50000000,(atual,total)=>{
            progresso('Baixando mapa offline · '+atual+' de '+total+' arquivos');
          },copia);
        }catch{
          data.aviso_openfreemap='O OpenFreeMap não foi renovado. Tente preparar novamente com internet.';
        }
      }

    }
    if(data.mapa_ovitrampas_disponivel){
      const guardada=anterior?.ortofoto;
      data.ortofoto=guardada;
      if(inclui('ortofoto')){
        progresso('Conferindo a ortofoto offline…');
        try {
          ortofotoPreparada=await baixarOrtofoto(usuario,progresso);
          data.ortofoto=ortofotoPreparada.orto;
          if(!data.ortofoto)data.aviso_ortofoto='Ortofoto indisponível para esta conta.';
        } catch(error) {
          data.ortofoto=await copiaOrtofotoCompleta(usuario,guardada)?guardada:null;
          data.aviso_ortofoto=error.message;
        }
      }else data.aviso_ortofoto=anterior.aviso_ortofoto;
      if(!inclui('mapa'))data.aviso_openfreemap=anterior.aviso_openfreemap;
    }
    {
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
        const contexto=data.versoes?.esquemas&&data.versoes?.referencias
          ? data.versoes.esquemas+':'+data.versoes.referencias : null;
        active.postMessage({type:'PREPARAR_CAMPO',user:usuario,contexto},[channel.port2]);
      });
      if ((await json('/api/formularios/kobo/versao-offline')).usuario !== usuario) {
        throw Error('A conta mudou. Reabra a Central de campo.');
      }
      if(blocked)throw Error('A conta mudou. Reabra a Central de campo.');
      await guardarPreparacao(data,validade,rg);
      if(navigator.locks && ortofotoPreparada?.nova && anterior?.ortofoto?.copia!==data.ortofoto.copia)
        await limparOrtofoto(usuario,anterior?.ortofoto?.copia).catch(()=>{});
      return {...data,validade};
    }
  }
  function lerPreferencia(chave,fallback=null){
    try{return JSON.parse(localStorage.getItem(chave))??fallback;}catch{return fallback;}
  }
  function guardarPreferencia(chave,valor){
    try{localStorage.setItem(chave,JSON.stringify(valor));}catch{}
  }
  function registrarEnvio(usuario){
    guardarPreferencia('campo-ultimo-envio:'+usuario,Date.now());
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
      if(sent&&!blocked)registrarEnvio(usuario);
      return {sent,errors};
    })();
    try{return await syncPromise;}finally{syncPromise=null;}
  }
  window.CampoOffline={pacote,renovarValidade,listar,obter,salvar,sync,registrarEnvio,apagarRascunho,rgConsulta,mosaicoOrtofoto};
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
  const el=id=>document.getElementById(id);
  const chaveFavorito='campo-diario-fixado:'+usuario;
  const painelHoje=el('campo-hoje-visitas');
  const fixar=[...root.querySelectorAll('[data-fixar]')];
  const nomeDiario=tipo=>root.querySelector('[data-form="'+CSS.escape(tipo)+'"] .campo-nome-diario')?.textContent.trim();
  let ultimoPedidoHoje=0, dadosLocais=null, ultimoComunicado=null;
  let preferido=lerPreferencia(chaveFavorito);
  function exibirFavorito(){
    const atalho=el('campo-favorito');
    if(!atalho)return;
    const link=preferido&&root.querySelector('[data-form="'+CSS.escape(preferido)+'"]');
    atalho.hidden=!link||blocked;
    if(link){
      atalho.href=link.href;
      atalho.textContent=nomeDiario(preferido);
    }
    for(const botao of fixar){
      const ativo=preferido===botao.dataset.fixar;
      botao.hidden=blocked;
      botao.textContent=ativo?'★':'☆';
      botao.setAttribute('aria-pressed',String(ativo));
      botao.setAttribute('aria-label',(ativo?'Desafixar ':'Fixar ')+nomeDiario(botao.dataset.fixar));
      botao.title=ativo?'Remover atalho':'Fixar na Central';
    }
  }
  for(const botao of fixar)botao.onclick=()=>{
    preferido=preferido===botao.dataset.fixar?null:botao.dataset.fixar;
    guardarPreferencia(chaveFavorito,preferido);
    exibirFavorito();
  };
  exibirFavorito();

  async function atualizarHoje(){
    if(!painelHoje)return;
    const pedido=++ultimoPedidoHoje;
    const conexao=el('campo-conexao'), fonte=el('campo-hoje-fonte');
    const dia=new Intl.DateTimeFormat('sv-SE',{timeZone:'America/Sao_Paulo'}).format(new Date());
    const chave='campo-visitas-dia:'+usuario;
    let hoje=lerPreferencia(chave), confirmado=false;
    const online=navigator.onLine;
    if(online&&!blocked){
      try{
        const dados=await json('/api/formularios/campo/minhas-visitas?'+new URLSearchParams({inicio:dia,fim:dia}),null,null,5000);
        if(dados.usuario!==usuario||!Number.isInteger(dados.totais?.visitas)||!Number.isInteger(dados.totais?.revisao))throw Error('Consulta indisponível.');
        if(pedido!==ultimoPedidoHoje||blocked)return;
        // A consulta já reúne diário e visita oficial pelo identificador da captura.
        const {visitas,revisao}=dados.totais;
        hoje={dia,total:visitas+revisao,registradas:visitas,revisao,consultado:Date.now()};
        guardarPreferencia(chave,hoje);
        confirmado=true;
      }catch{ /* Uma leitura salva para a data ajuda em conexões instáveis. */ }
    }
    if(pedido!==ultimoPedidoHoje||blocked)return;
    const leituraValida=hoje?.dia===dia;
    painelHoje.textContent=leituraValida?String(hoje.total):'—';
    conexao.textContent=confirmado?'Conectado ao sistema':online?'Sistema indisponível':'Sem internet';
    conexao.dataset.conexao=confirmado?'online':'offline';
    fonte.textContent=confirmado?'':leituraValida
      ?'Visitas consultadas às '+new Date(hoje.consultado).toLocaleTimeString('pt-BR',{hour:'2-digit',minute:'2-digit'})
      :'Conecte-se ao sistema para consultar as visitas de hoje.';
    if(leituraValida){
      fonte.textContent+=(fonte.textContent?' · ':'')+'Em revisão: '+hoje.revisao+' · Registradas: '+hoje.registradas;
    }
    const ultimo=lerPreferencia('campo-ultimo-envio:'+usuario);
    const legenda=el('campo-ultimo-envio');
    legenda.hidden=!ultimo;
    if(ultimo)legenda.textContent='Último envio confirmado neste aparelho · '+new Date(ultimo).toLocaleString('pt-BR',{dateStyle:'short',timeStyle:'short'});
  }
  function linkLocal(row){
    if(row.rg)return '/formularios/rg-campo'+(row.status==='fila'&&!row.erro?'?aba=envios':'?local='+encodeURIComponent(row.uuid));
    return '/formularios/kobo/'+encodeURIComponent(row.tipo)+'?local='+encodeURIComponent(row.uuid);
  }
  function atualizarPendencias(items){
    if(!painelHoje)return;
    const pendentes=items.filter(row=>['fila','corrigir'].includes(row.status));
    const rascunhos=items.filter(row=>row.status==='rascunho');
    const datas=pendentes.map(row=>row.atualizado).filter(Number.isFinite);
    dadosLocais={pendentes:pendentes.length,rascunhos:rascunhos.length,
      pendente_desde:datas.length?Math.min(...datas):null,
      falhas:pendentes.filter(row=>row.erro||row.status==='corrigir').length};
    el('campo-hoje-fila').textContent=String(pendentes.length);
    el('campo-hoje-rascunhos').textContent=String(rascunhos.length);
    const continuar=el('campo-continuar');
    const ultimo=items.find(row=>row.status==='rascunho'||row.status==='corrigir'||row.rg&&row.erro);
    continuar.hidden=!ultimo;
    if(ultimo){
      continuar.href=linkLocal(ultimo);
      continuar.textContent=ultimo.status==='corrigir'||ultimo.erro?'Conferir preenchimento':'Continuar rascunho';
      continuar.title=ultimo.rg?ultimo.tipo:nomeDiario(ultimo.tipo)||ultimo.tipo;
    }
  }

  async function refresh(){
    if(blocked){homeList.replaceChildren();atualizarContagem(0);return;}
    if(!navigator.onLine && !await pacote(usuario)){
      homeList.replaceChildren();
      atualizarContagem(0);
      atualizarPendencias([]);
      dadosLocais=null;
      if(el('campo-hoje-fila'))el('campo-hoje-fila').textContent='—';
      if(el('campo-hoje-rascunhos'))el('campo-hoje-rascunhos').textContent='—';
      return;
    }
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
    atualizarPendencias(items);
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
      link.textContent=nomeDiario(row.tipo)||row.tipo;
      if(row.rg)link.href=linkLocal(row);
      else if(row.status==='recebido'){
        link.href='/formularios/kobo/'+encodeURIComponent(row.tipo)+'?envio='+row.id;
        if(!navigator.onLine)link.removeAttribute('href');
      }else link.href=linkLocal(row);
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
  function atualizarLembretes(current){
    const proxima=el('campo-proxima-atividade');
    const vencimento=el('campo-validade-aviso');
    if(proxima){
      const hoje=new Intl.DateTimeFormat('sv-SE',{timeZone:'America/Sao_Paulo'}).format(new Date());
      const eventos=(current.agenda||[]).flatMap(ano=>ano.eventos||[]);
      const item=eventos.filter(e=>e.movimento!=='feriado'&&e.data>=hoje)
        .sort((a,b)=>a.data.localeCompare(b.data))[0];
      proxima.hidden=!item;
      if(item){
        proxima.textContent='Próxima atividade na agenda baixada · '+item.data.slice(5).split('-').reverse().join('/')+
          ' · '+(item.grupo_nome||'Ovitrampas');
        proxima.href='/formularios/campo-offline/agenda?data='+encodeURIComponent(item.data);
      }
    }
    if(vencimento){
      const restante=current.validade-Date.now();
      vencimento.hidden=restante<=0||restante>3*86400000;
      if(!vencimento.hidden)vencimento.textContent='Acesso offline válido até '+new Date(current.validade).toLocaleDateString('pt-BR')+'.';
    }
  }
  function ready(current){
    atualizarLembretes(current);
    const versao=current.release?.versao;
    const componentes=[
      ['Diários',Boolean(current.esquemas)],
      ['Minhas visitas',Boolean(current.minhas_visitas)]
    ];
    if(current.rg_consulta)componentes.push(['Registro Geográfico',current.rg_baixado,current.aviso_rg]);
    if(current.mapa_ovitrampas_disponivel){
      componentes.push(
        ['Agenda',current.agenda?.length===3,current.aviso_agenda],
        ['Camadas municipais e ovitrampas',Boolean(current.mapa_ovitrampas),current.aviso_mapa],
        ['OpenFreeMap',Boolean(current.base_openfreemap),current.aviso_openfreemap],
        ['Ortofoto 2023',Boolean(current.ortofoto),current.aviso_ortofoto]
      );
    }
    const parcial=componentes.some(([,disponivel,aviso])=>!disponivel||aviso);
    notice.textContent=(parcial?'Preparação offline parcial. Acesso válido até ':'Pronto para uso offline até ')
      +new Date(current.validade).toLocaleString('pt-BR')+(versao?' · versão '+versao:'')+'.';
    const lista=document.getElementById('campo-offline-componentes');
    if(lista){
      lista.replaceChildren(...componentes.map(([nome,disponivel,aviso])=>{
        const item=document.createElement('li');
        item.textContent=nome+' · '+(aviso|| (disponivel?'Disponível':'Verifique a preparação'));
        return item;
      }));
      lista.hidden=false;
    }
    const reparo=document.getElementById('campo-offline-reparo');
    if(reparo)reparo.hidden=false;
  }
  async function checkUpdate(){
    if(blocked||running||!navigator.onLine)return;
    try{
      const current=await pacoteSalvo(usuario);
      if(!current)return;
      const renovado=await renovarValidade(usuario).catch(()=>null);
      if(renovado&&!running)ready(renovado);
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
  async function atualizarEspaco(){
    const alvo=document.getElementById('campo-offline-espaco');
    if(!alvo||!navigator.storage?.estimate)return;
    try{
      const {quota,usage}=await navigator.storage.estimate();
      if(!Number.isFinite(quota)||!Number.isFinite(usage))return;
      const disponivel=Math.floor(Math.max(0,quota-usage)/1_000_000);
      alvo.textContent='Espaço disponível estimado pelo navegador · '+disponivel.toLocaleString('pt-BR')+' MB';
      if(root.dataset.rgConsulta==='1'&&disponivel<350)
        alvo.textContent+=' · Uma cópia nova da ortofoto pode precisar de cerca de 300 MB.';
    }catch{alvo.textContent='';}
  }
  atualizarEspaco();
  const download=(evento)=>run(async()=>{
    if(updateDialog?.open)updateDialog.close();
    notice.textContent=root.dataset.rgConsulta==='1'
      ? 'Preparando a Central, os diários e o Registro Geográfico…'
      : 'Preparando a Central de campo e os diários…';
    const componente=evento?.currentTarget?.dataset.reparo||'todos';
    const executar=()=>prepare(usuario, mensagem=>{notice.textContent=mensagem;},componente);
    const current=navigator.locks ? await navigator.locks.request('endemias-preparar-'+usuario,executar) : await executar();
    updateButton.hidden=true;
    updateIndicator.hidden=true;
    ready(current);
    atualizarEspaco();
    if(document.documentElement.dataset.versao!==current.release.versao)location.reload();
  });
  document.getElementById('campo-offline-preparar').onclick=download;
  if(updateDialog) document.getElementById('campo-offline-atualizar').onclick=download;
  for(const button of root.querySelectorAll('[data-reparo]'))button.onclick=download;
  const openUpdate=()=>updateDialog ? updateDialog.showModal() : download();
  updateButton.onclick=openUpdate;
  const syncStatus=document.getElementById('campo-sync-status')||notice;
  const diaHoje=()=>new Intl.DateTimeFormat('sv-SE',{timeZone:'America/Sao_Paulo'}).format(new Date());
  const dialogoDias=el('campo-dialogo-dias'), dialogoAparelho=el('campo-dialogo-aparelho');
  const endpointAcompanhamento='/api/formularios/campo/acompanhamento';
  const chaveRecebidos='campo-recebimentos:'+usuario;

  // A transação também serializa a primeira identificação entre abas.
  async function identificarAparelho(){
    const chave='aparelho:'+usuario;
    const db=await database();
    return new Promise((resolve,reject)=>{
      const tx=db.transaction('pacotes','readwrite');
      const store=tx.objectStore('pacotes');
      const busca=store.get(chave);
      let codigo;
      busca.onsuccess=()=>{
        codigo=busca.result?.codigo;
        if(!codigo){
          codigo=crypto.randomUUID().replaceAll('-','');
          store.put({usuario:chave,codigo});
        }
      };
      tx.oncomplete=()=>resolve(codigo);
      tx.onabort=()=>reject(tx.error);
    });
  }
  async function comunicar(){
    if(blocked||!navigator.onLine||!dadosLocais)return;
    const versao=document.documentElement.dataset.versao;
    const informe={usuario,versao,...dadosLocais,
      ultimo_envio:Number(lerPreferencia('campo-ultimo-envio:'+usuario))||null};
    const assinatura=JSON.stringify(informe);
    if(ultimoComunicado?.assinatura===assinatura&&Date.now()-ultimoComunicado.quando<300000)return;
    const csrf=document.querySelector('[name="csrf-token"]')?.content;
    if(!csrf)return;
    try{
      informe.aparelho=await identificarAparelho();
      if(blocked)return;
      const dados=await json(endpointAcompanhamento,informe,csrf,5000);
      if(blocked||dados.usuario!==usuario)return;
      ultimoComunicado={assinatura,quando:Date.now()};
      guardarPreferencia(chaveRecebidos,{...dados,consultado:Date.now()});
    }catch{ /* A conferência administrativa não condiciona o envio de visitas. */ }
  }
  function montarLista(lista,linhas){
    lista.replaceChildren(...linhas.map(([nome,valor])=>{
      const item=document.createElement('li');
      const rotulo=document.createElement('strong');
      rotulo.textContent=nome;
      item.append(rotulo,document.createTextNode(' · '+valor));
      return item;
    }));
  }
  async function conferirProducao(){
    if(!dialogoDias?.open||blocked)return;
    const dia=diaHoje();
    const status=el('campo-producao-status');
    status.textContent='Conferindo a produção do dia…';
    el('campo-producao-visitas').href='/formularios/campo-offline/minhas-visitas?'+new URLSearchParams({inicio:dia,fim:dia});
    let resumo=lerPreferencia(chaveRecebidos);
    let aoVivo=false;
    if(navigator.onLine){
      try{
        const dados=await json(endpointAcompanhamento,null,null,5000);
        if(dados.usuario===usuario&&dados.data===dia&&!blocked){
          resumo={...dados,consultado:Date.now()};
          guardarPreferencia(chaveRecebidos,resumo);
          aoVivo=true;
        }
      }catch{}
    }
    if(!dialogoDias.open||blocked)return;
    const leitura=lerPreferencia('campo-visitas-dia:'+usuario);
    const horario=resumo?.data===dia&&resumo.consultado
      ?new Date(resumo.consultado).toLocaleTimeString('pt-BR',{hour:'2-digit',minute:'2-digit'}):null;
    status.textContent=aoVivo?'Recebimentos consultados no sistema.':horario?
      'Última consulta dos recebimentos às '+horario+'.':'Conecte-se para consultar os recebimentos do dia.';
    montarLista(el('campo-producao-lista'),[
      ['Formulários recebidos hoje',resumo?.data===dia?resumo.recebidos:'Indisponível'],
      ['Visitas de hoje',leitura?.dia===dia?
        leitura.total+' (consulta às '+new Date(leitura.consultado).toLocaleTimeString('pt-BR',{hour:'2-digit',minute:'2-digit'})+')':
        'Indisponível'],
      ['Visitas de hoje em revisão',leitura?.dia===dia?leitura.revisao:'Indisponível'],
      ['Visitas de hoje registradas',leitura?.dia===dia?leitura.registradas:'Indisponível'],
      ['Envios pendentes no aparelho',dadosLocais?.pendentes??'Indisponível'],
      ['Envios com falha no aparelho',dadosLocais?.falhas??'Indisponível'],
      ['Rascunhos no aparelho',dadosLocais?.rascunhos??'Indisponível']
    ]);
  }
  el('campo-conferir-dia')?.addEventListener('click',()=>{
    el('campo-producao-sync-status').textContent='';
    dialogoDias.showModal();
    atualizarHoje().then(conferirProducao);
  });

  async function conferirPaginas(){
    const worker=navigator.serviceWorker?.controller;
    if(!worker)return null;
    const canal=new MessageChannel();
    return new Promise(resolve=>{
      const terminar=resultado=>{clearTimeout(timer);canal.port1.close();resolve(resultado);};
      const timer=setTimeout(()=>terminar(null),2000);
      canal.port1.onmessage=event=>terminar(event.data);
      worker.postMessage({type:'CONFERIR_CAMPO',user:usuario},[canal.port2]);
    });
  }
  async function conferirAparelho(){
    const info=el('campo-aparelho-status');
    info.textContent='Verificando…';
    montarLista(el('campo-aparelho-lista'),[]);
    const atual=await pacoteSalvo(usuario).catch(()=>null);
    const paginas=await conferirPaginas().catch(()=>null);
    const livre=await navigator.storage?.estimate?.().catch(()=>null);
    const gps=await navigator.permissions?.query({name:'geolocation'}).catch(()=>null);
    const orto=await copiaOrtofotoCompleta(usuario,atual?.ortofoto).catch(()=>false);
    const rg=atual?.rg_consulta?await operation('rg_consulta','readonly',s=>s.get([usuario,0])).catch(()=>null):null;
    const totalRG=rg?await operation('rg_consulta','readonly',store=>store.count(
      IDBKeyRange.bound([usuario,0],[usuario,Number.MAX_SAFE_INTEGER]))).catch(()=>0):0;
    let sessao;
    if(navigator.onLine)sessao=await json('/api/formularios/campo-sessao',null,null,5000).catch(()=>null);
    if(!dialogoAparelho.open||blocked)return;
    const validade=Math.min(atual?.validade||0,paginas?.validade||0);
    const verificaPaginas=Boolean(paginas?.listaConhecida&&paginas.disponiveis===paginas.total);
    const necessitaMapa=Boolean(atual?.mapa_ovitrampas_disponivel);
    const mapas=!necessitaMapa||(orto&&atual.base_openfreemap&&atual.mapa_ovitrampas);
    const ano=Number(diaHoje().slice(0,4));
    const agenda=!necessitaMapa||[ano-1,ano,ano+1].every(a=>
      atual.agenda?.some(copia=>copia.ano===a));
    const rgIntegro=Boolean(rg?.blocos&&totalRG===rg.blocos.length+1);
    const pronto=validade>Date.now()&&verificaPaginas&&atual.esquemas&&mapas&&agenda&&(!atual.rg_consulta||rgIntegro);
    info.textContent=pronto?'Preparação offline conferida.':'Confira os itens de preparação abaixo.';
    const linhas=[
      ['Código do aparelho',(await identificarAparelho()).slice(0,8).toUpperCase()],
      ['Conta',sessao?.usuario_id===usuario?'Confirmada pelo sistema':navigator.onLine?'Sem confirmação do sistema':'Confira com internet'],
      ['Acesso offline',validade>Date.now()?'Válido até '+new Date(validade).toLocaleString('pt-BR'):
        atual?.validade<Date.now()?'Vencido':'Precisa de preparação'],
      ['Páginas',paginas?paginas.disponiveis+' de '+paginas.total+(paginas.listaConhecida?' conferida(s)':' verificável(is) nesta versão'):'Sem conferência'],
      ['Diários',atual?.esquemas?Object.keys(atual.esquemas).length+' definição(ões) guardada(s)':'Sem cópia'],
      ['Envios pendentes',dadosLocais?.pendentes??'Indisponível'],
      ['Último envio confirmado',lerPreferencia('campo-ultimo-envio:'+usuario)?
        new Date(lerPreferencia('campo-ultimo-envio:'+usuario)).toLocaleString('pt-BR'):'Nenhum neste aparelho']
    ];
    if(atual?.rg_consulta)linhas.push(['Registro Geográfico',rgIntegro?rg.blocos.length+' quarteirão(ões) guardado(s)':'Cópia ausente ou incompleta']);
    if(atual?.mapa_ovitrampas_disponivel)linhas.push(
      ['Agenda',(atual.agenda?.length||0)+' de 3 anos guardados'],
      ['Mapa municipal',atual.mapa_ovitrampas?'Disponível':'Sem cópia'],
      ['OpenFreeMap',atual.base_openfreemap?'Disponível':'Sem cópia'],
      ['Ortofoto 2023',orto?atual.ortofoto.total+' mosaicos conferidos · v'+atual.ortofoto.versao:'Cópia ausente ou incompleta']);
    if(Number.isFinite(livre?.quota)&&Number.isFinite(livre?.usage))
      linhas.push(['Espaço estimado pelo navegador',Math.floor(Math.max(0,livre.quota-livre.usage)/1000000)+' MB disponíveis']);
    linhas.push(['Localização',!navigator.geolocation?'Indisponível':gps?.state==='denied'?'Bloqueada':
      gps?.state==='granted'?'Permissão concedida. Teste o sinal se necessário.':'Pode solicitar permissão no teste.']);
    montarLista(el('campo-aparelho-lista'),linhas);
  }
  el('campo-conferir-aparelho')?.addEventListener('click',()=>{
    dialogoAparelho.showModal();
    conferirAparelho().catch(()=>{el('campo-aparelho-status').textContent='A conferência falhou. Abra novamente para tentar.';});
  });
  el('campo-testar-gps')?.addEventListener('click',event=>{
    const botao=event.currentTarget;
    const aviso=el('campo-aparelho-gps');
    if(!navigator.geolocation){aviso.textContent='Localização indisponível.';return;}
    botao.disabled=true;
    aviso.textContent='Buscando localização…';
    const terminar=mensagem=>{botao.disabled=false;if(dialogoAparelho.open&&!blocked)aviso.textContent=mensagem;};
    navigator.geolocation.getCurrentPosition(
      ({coords})=>terminar('Localização disponível · precisão aproximada de '+Math.round(coords.accuracy)+' m.'),
      erro=>terminar(erro.code===1?'Permissão de localização bloqueada.':'Sem sinal de localização. Tente em local aberto.'),
      {enableHighAccuracy:true,timeout:12000,maximumAge:3000});
  });
  const transmitirTudo=(manual=false)=>{
    const feedback=dialogoDias?.open?el('campo-producao-sync-status'):syncStatus;
    return run(async()=>{
      if(blocked)return;
      if(!navigator.onLine){
        if(manual)feedback.textContent='Sem internet. Os registros continuam neste aparelho.';
        atualizarHoje();
        conferirProducao();
        return;
      }
      if(manual)feedback.textContent='Sincronizando envios…';
      const {sent,errors}=await sync(usuario);
      if(!blocked&&(manual||sent||errors.length)){
        feedback.textContent=(sent?sent+' recebido(s) para revisão.':errors.length?'Envio pendente.':'Nenhum novo envio para revisão.')
          +(errors.length?' '+errors[0]:'');
      }
      await refresh();
      if(dadosLocais&&errors.length){
        dadosLocais.falhas=Math.min(dadosLocais.pendentes,Math.max(dadosLocais.falhas,errors.length));
      }
      await Promise.all([atualizarHoje(),comunicar()]);
      conferirProducao();
    },feedback);
  };
  document.getElementById('campo-offline-sincronizar').onclick=()=>transmitirTudo(true);
  if(el('campo-producao-sync'))el('campo-producao-sync').onclick=()=>transmitirTudo(true);
  window.addEventListener('campo-bloqueado',()=>{
    syncStatus.textContent='';
    atualizarPendencias([]);
    dadosLocais=null;
    for(const dialog of [dialogoDias,dialogoAparelho])if(dialog?.open)dialog.close();
    for(const id of ['campo-hoje-visitas','campo-hoje-fila','campo-hoje-rascunhos']){
      if(el(id))el(id).textContent='—';
    }
    if(el('campo-ultimo-envio'))el('campo-ultimo-envio').hidden=true;
    if(el('campo-hoje-fonte'))el('campo-hoje-fonte').textContent='';
    if(el('campo-conexao')){el('campo-conexao').textContent='Entre novamente';el('campo-conexao').dataset.conexao='offline';}
    exibirFavorito();
    for(const id of ['campo-proxima-atividade','campo-validade-aviso'])if(el(id))el(id).hidden=true;
    const lista=document.getElementById('campo-offline-componentes');
    if(lista){lista.hidden=true;lista.replaceChildren();}
    const reparo=document.getElementById('campo-offline-reparo');
    if(reparo)reparo.hidden=true;
    if(updateDialog?.open)updateDialog.close();
    updateButton.hidden=true;updateIndicator.hidden=true;homeList.replaceChildren();atualizarContagem(0);notice.textContent='Entre novamente na sua conta da Central de campo.';
  });
  window.addEventListener('online',()=>{checkUpdate();transmitirTudo();});
  window.addEventListener('offline',()=>{atualizarHoje();refresh().catch(e=>{notice.textContent=e.message;});});
  window.addEventListener('pageshow',event=>{if(event.persisted)transmitirTudo();});
  document.addEventListener('visibilitychange',()=>{if(!document.hidden){checkUpdate();transmitirTudo();}});
  setInterval(()=>{if(!document.hidden){checkUpdate();transmitirTudo();}},300000);
  pacote(usuario).then(current=>{
    if(current)ready(current);
    else notice.textContent='Com internet, prepare este aparelho para abrir a Central e os diários offline.';
    checkUpdate();
    return transmitirTudo();
  }).catch(e=>{notice.textContent=e.message;});
})();
