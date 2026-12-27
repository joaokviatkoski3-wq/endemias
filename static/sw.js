/* Páginas de captura preparadas por conta. APIs, revisão e anexos não entram no cache HTTP. */
const CACHE = 'endemias-formularios-v6';
const FIELD_CACHE = CACHE + '-campo';
const RG = '/formularios/rg-campo';
const IDENTITY = '/__endemias_offline_user';
const PUSH_OWNER = '/__endemias_push_owner';
const FIELD_IDENTITY = '/__endemias_campo_user';
const FORMS_HOME = '/formularios';
const FIELD_HOME = '/formularios/campo-offline';
const FIELD_NOTICES = FIELD_HOME + '/avisos';
const FIELD_VISITS = FIELD_HOME + '/minhas-visitas';
const FIELD_RG = FIELD_HOME + '/registro-geografico';
const FIELD_OVITRAPS = FIELD_HOME + '/mapa-ovitrampas';
const FIELD_AGENDA = FIELD_HOME + '/agenda';
const DIARY = /^\/formularios\/kobo\/[A-Z_]+$/;
const isFieldPage = path => path === FIELD_HOME || path === FIELD_VISITS || path === FIELD_RG || path === FIELD_OVITRAPS || path === FIELD_AGENDA || path === RG || DIARY.test(path);
const TTL = 30*24*60*60*1000;
let pageEpoch=0,fieldEpoch=0;
self.addEventListener('install', event => event.waitUntil(
  self.clients.matchAll({type:'window',includeUncontrolled:true}).then(clients=>{
    if(clients.some(client=>new URL(client.url).pathname===RG)){
      return navigation(new Request(RG,{credentials:'same-origin'}),RG);
    }
  })
));
// Uma atualização espera o usuário salvar e tocar em Atualizar aplicativo.
self.addEventListener('activate', event => event.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k.startsWith('endemias-formularios-') && ![CACHE,FIELD_CACHE].includes(k)).map(k => caches.delete(k)))).then(() => self.clients.claim())));
async function clearPages(cache) { pageEpoch++; await cache.delete(RG); await cache.delete(IDENTITY); }
async function clearPush(cache) {
  await cache.delete(PUSH_OWNER);
  try {
    const notices=await self.registration.getNotifications({tag:'vsatt-campo'});
    notices.forEach(notification=>notification.close());
    const subscription=await self.registration.pushManager.getSubscription();
    if(subscription)await subscription.unsubscribe();
  } catch { /* O servidor também revoga o aparelho ao sair da sessão. */ }
}
self.addEventListener('message', event => {
  if(event.data?.type === 'ATIVAR_ATUALIZACAO') event.waitUntil(self.skipWaiting());
  if(event.data?.type === 'LIMPAR_PAGINA') event.waitUntil(caches.open(CACHE).then(clearPages));
  if(event.ports[0] && event.data?.type==='PUSH_ATIVAR' && /^\d+$/.test(event.data.user)){
    const owner = String(event.data.user);
    event.waitUntil(caches.open(CACHE).then(cache=>cache.put(PUSH_OWNER,new Response(owner)))
      .then(()=>event.ports[0].postMessage(true),()=>event.ports[0].postMessage(false)));
  }
  if(event.ports[0] && event.data?.type==='PUSH_DESATIVAR'){
    event.waitUntil(caches.open(CACHE).then(clearPush)
      .then(()=>event.ports[0].postMessage(true),()=>event.ports[0].postMessage(false)));
  }
  if(event.data?.type === 'CONFERIR_CAMPO' && event.ports[0]) {
    event.waitUntil(conferirCampo(event.data.user).then(
      resultado=>event.ports[0].postMessage(resultado),
      ()=>event.ports[0].postMessage(null)));
  }
  if(event.data?.type === 'PREPARAR_CAMPO' && event.ports[0]) {
    event.waitUntil(prepareField(event.data.user,event.data.contexto).then(validade=>event.ports[0].postMessage({validade}),
      ()=>event.ports[0].postMessage({erro:'Não foi possível preparar todas as páginas. Confira a conexão e tente de novo.'})));
  }
  if(event.data?.type === 'RENOVAR_CAMPO' && event.ports[0]) {
    event.waitUntil(renovarCampo(event.data.user).then(validade=>event.ports[0].postMessage({validade}),
      ()=>event.ports[0].postMessage({erro:'Não foi possível renovar o acesso offline.'})));
  }
});
self.addEventListener('push',event=>{
  event.waitUntil(caches.open(CACHE).then(async cache=>{
    if(!await cache.match(PUSH_OWNER))return;
    await self.registration.showNotification('Endemias - VSATT',{
      body:'Há um aviso de campo. Toque para consultar no aplicativo.',
      icon:'/static/icons/endemias-app-192.png',tag:'vsatt-campo'
    });
  }));
});
self.addEventListener('notificationclick',event=>{
  if(event.notification.tag!=='vsatt-campo')return;
  event.notification.close();
  event.waitUntil(self.clients.openWindow(FIELD_NOTICES));
});
async function fieldIdentity(cache) {
  const saved=await cache.match(FIELD_IDENTITY);
  return saved ? await saved.json().catch(()=>null) : null;
}
async function conferirCampo(user) {
  const cache=await caches.open(FIELD_CACHE), identidade=await fieldIdentity(cache);
  if(!identidade||identidade.usuario!==String(user))return null;
  const paths=[FIELD_HOME,...(identidade.diaries||[])];
  const respostas=await Promise.all(paths.map(path=>cache.match(fieldKey(path,identidade.pack))));
  return {validade:identidade.validade, versao:identidade.versao, total: paths.length,
    disponiveis:respostas.filter(page=>page?.headers.get('X-Endemias-User')===String(user)).length,
    listaConhecida:Array.isArray(identidade.diaries)};
}
async function renovarCampo(user) {
  const epoch=fieldEpoch;
  const response=await fetch('/api/formularios/kobo/versao-offline', {
    credentials:'same-origin',cache:'no-store',redirect:'error'
  });
  if(!response.ok)throw Error('Conta indisponível');
  const info=await response.json();
  const cache=await caches.open(FIELD_CACHE), identity=await fieldIdentity(cache);
  if(!identity || String(info.usuario)!==String(user) || identity.usuario!==String(user) || epoch!==fieldEpoch)
    throw Error('Conta ou preparação indisponível');
  const validade=Date.now()+TTL;
  await cache.put(FIELD_IDENTITY,new Response(JSON.stringify({...identity,validade})));
  if(epoch!==fieldEpoch){await cache.delete(FIELD_IDENTITY);throw Error('Conta mudou');}
  return validade;
}
async function clearField() {
  fieldEpoch++;
  const cache=await caches.open(FIELD_CACHE);
  await cache.delete(FIELD_IDENTITY);
  await Promise.all((await cache.keys()).map(request=>cache.delete(request)));
  for(const client of await self.clients.matchAll({type:'window'}))client.postMessage({type:'BLOQUEAR_CAMPO'});
}
const fieldKey=(path,pack)=>pack ? path+'?offline='+pack : path;
let preparing;
async function prepareField(user,contexto){
  if(preparing)throw new Error('Outra preparação em andamento');
  preparing=storeField(user,contexto).finally(()=>{preparing=null;});
  return preparing;
}
async function storeField(user,contexto) {
  const epoch=fieldEpoch,cache=await caches.open(FIELD_CACHE),assets=await caches.open(CACHE);
  const previous=await fieldIdentity(cache),pack=crypto.randomUUID();
  const versao=new URL(self.location.href).searchParams.get('v');
  const fetchPage = async path => {
    const response=await fetch(path,{cache:'no-store',credentials:'same-origin',redirect:'error'});
    if(!response.ok || response.headers.get('X-Endemias-User')!==String(user) ||
       response.headers.get('X-Endemias-Campo-Offline')!=='1')throw new Error('Conta ou página indisponível');
    await cachePageAssets(assets,response);
    return response;
  };
  const home=await fetchPage(FIELD_HOME);
  const html=await home.clone().text();
  const links=Array.from(html.matchAll(/href=["'](\/formularios\/[^"']+)["']/g), match=>match[1]);
  const diaries=[...new Set(links.filter(path=>path!==FIELD_HOME&&isFieldPage(path)))];
  // Confere autorização e páginas disponíveis na Central atual antes de reusar
  // uma cópia da mesma versão. Restaura arquivos da interface que estiverem faltando.
  if(versao && previous?.usuario===String(user) && previous.versao===versao && contexto && previous.contexto===contexto &&
      JSON.stringify(previous.diaries)===JSON.stringify(diaries)){
    const anteriores=await Promise.all([FIELD_HOME,...diaries].map(path=>cache.match(fieldKey(path,previous.pack))));
    if(anteriores.every(page=>page?.headers.get('X-Endemias-User')===String(user))){
      await Promise.all(anteriores.map(page=>cachePageAssets(assets,page)));
      const validade=Date.now()+TTL;
      if(epoch!==fieldEpoch)throw new Error('Conta mudou');
      await cache.put(FIELD_IDENTITY,new Response(JSON.stringify({...previous,validade})));
      if(epoch!==fieldEpoch){await cache.delete(FIELD_IDENTITY);throw new Error('Conta mudou');}
      return validade;
    }
  }
  const responses=[home,...await Promise.all(diaries.map(fetchPage))];
  const validade=Date.now()+TTL, keys=[FIELD_HOME,...diaries].map(path=>fieldKey(path,pack));
  try{
    const writes = await Promise.allSettled(responses.map((response,i)=>cache.put(keys[i],response)));
    if(epoch!==fieldEpoch || writes.some(write=>write.status==='rejected'))throw new Error('Preparação interrompida');
    await cache.put(FIELD_IDENTITY,new Response(JSON.stringify({usuario:String(user),validade,pack,versao,diaries,contexto})));
    if(epoch!==fieldEpoch){await cache.delete(FIELD_IDENTITY);throw new Error('Conta mudou');}
  }catch(error){
    await Promise.allSettled(keys.map(key=>cache.delete(key)));
    throw error;
  }
  const oldPages=(await cache.keys()).filter(request=>{
    const url=new URL(request.url);
    return isFieldPage(url.pathname) && url.searchParams.get('offline')===(previous?.pack??null);
  });
  await Promise.allSettled(oldPages.map(request=>cache.delete(request)));
  return validade;
}
async function cachePageAssets(cache,response) {
  const html=await response.clone().text();
  const urls=[...html.matchAll(/(?:src|href)=["'](\/static\/[^"']+)["']/g)].map(m => new URL(m[1].replaceAll('&amp;','&'),self.location.origin)).filter(u => u.origin === self.location.origin && u.pathname.startsWith('/static/'));
  await Promise.all(urls.map(async u => {
    if(await cache.match(u.href)) return;
    const asset=await fetch(u.href);
    if(!asset.ok || asset.redirected) throw new Error('Arquivo indisponível');
    await cache.put(u.href,asset);
  }));
}
function unavailable(logout=false) {
  return new Response(`<!doctype html><html lang="pt-BR"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Campo RG</title><body><h1>${logout?'Saída precisa de conexão':'Abra o RG com internet'}</h1><p>${logout?'A página offline foi bloqueada, mas o servidor ainda precisa confirmar sua saída.':'Entre na conta e abra o RG online para preparar ou renovar o acesso offline por 24 horas.'}</p><p>Os rascunhos continuam guardados neste navegador. Não limpe os dados do aplicativo.</p><a href="/formularios/rg-campo">Tentar novamente</a></body></html>`,{status:503,headers:{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store','Content-Security-Policy':"default-src 'none'; base-uri 'none'; frame-ancestors 'none'"}});
}
async function fallback(cache,path) {
  const fieldPath=path===FORMS_HOME||path===FIELD_NOTICES?FIELD_HOME:path;
  if(isFieldPage(fieldPath)){
    const field=await caches.open(FIELD_CACHE),identity=await fieldIdentity(field);
    if(identity && Date.now()<identity.validade){
      const page=await field.match(fieldKey(fieldPath,identity.pack));
      if(page && page.headers.get('X-Endemias-User')===identity.usuario)return page;
    }
    if(path!==RG)return new Response(
      '<!doctype html><html lang="pt-BR"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Central de campo</title><h1>Conecte-se para usar a Central de campo</h1><p>Abra Instalação e uso offline para preparar ou renovar o acesso neste aparelho.</p><a href="/formularios/campo-offline">Abrir Central de campo</a></html>',
      {status:503,headers:{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store',
        'Content-Security-Policy':"default-src 'none'; base-uri 'none'; frame-ancestors 'none'"}});
  }
  if(path !== RG) throw new Error('Página disponível somente online');
  const stored=await cache.match(IDENTITY), identity=stored ? await stored.json().catch(()=>null) : null;
  if(identity && /^\d+$/.test(identity.usuario) && Date.now()<identity.validade) {
    const page=await cache.match(RG); if(page) return page;
  }
  await clearPages(cache); return unavailable();
}
async function navigation(request,path) {
  const cache=await caches.open(CACHE); let response,epoch=pageEpoch;
  try {response=await fetch(request);} catch(e) {return fallback(cache,path);}
  if(response.status>=500) return path===FORMS_HOME || path===FIELD_NOTICES || isFieldPage(path) ? fallback(cache,path) : response;
  if(epoch!==pageEpoch)return response;
  const user=response.headers.get('X-Endemias-User'), previous=await cache.match(IDENTITY);
  if(user){
    const pushOwner=await cache.match(PUSH_OWNER);
    if(pushOwner&&await pushOwner.text()!==user)await clearPush(cache);
  }
  const field=await fieldIdentity(await caches.open(FIELD_CACHE));
  if(field && (field.usuario!==user || isFieldPage(path) &&
      response.headers.get('X-Endemias-Campo-Offline')!=='1'))await clearField();
  const identity=previous ? await previous.json().catch(()=>null) : null;
  if(!user || (identity && identity.usuario!==user)) {await clearPages(cache);epoch=pageEpoch;}
  if(path===RG && user && response.ok && !response.redirected) {
    try {
      await cachePageAssets(cache,response);
      if(epoch!==pageEpoch)return response;
      await cache.put(RG,response.clone());
      await cache.put(IDENTITY,new Response(JSON.stringify({usuario:user,validade:Date.now()+TTL})));
    } catch(e) { /* A página online funciona; é preciso conferir a preparação offline. */ }
  }
  return response;
}
self.addEventListener('fetch',event => {
  const url=new URL(event.request.url); if(url.origin!==self.location.origin) return;
  if(url.pathname==='/logout') {
    event.respondWith(caches.open(CACHE).then(async cache => {
      await Promise.all([clearPages(cache),clearField(),clearPush(cache).catch(()=>{})]);
      try {return await fetch(event.request);} catch(e) {return unavailable(true);}
    }));return;
  }
  if(event.request.method!=='GET' || url.pathname.startsWith('/api/')) return;
  if(event.request.mode==='navigate') {event.respondWith(navigation(event.request,url.pathname));return;}
  if(!url.pathname.startsWith('/static/')) return;
  event.respondWith(caches.open(CACHE).then(async cache => (await cache.match(event.request)) || fetch(event.request)));
});
