const fs = require('node:fs'), vm=require('node:vm'), assert = require('node:assert/strict');
const page=fs.readFileSync(__dirname+'/../pulselite/internal/status/dashboard.html','utf8');
const source=new vm.Script(page.match(/<script>([\s\S]*?)<\/script>/)[1]);
assert(page.includes('<title>PulseChain Lite RPC</title>'));
class El {
  constructor(){this.textContent='';this.children=[]; this.style={setProperty(){}};}
  setAttribute(n,v){this[n]=v}
  append(el){this.children.push(el)}
  replaceChildren(){this.children=[]}
  get parentElement(){return this.p ??= new El();}
}
const status={chainId:369,ready:true,state:'ready',cache:{bytes:512,cap:268435456},disk:{total:25600,limit:123456789},profile:'eco',broadcastEnabled:false,goMemoryBytes:200*1024*1024,head:{number:400,ageSec:3},source:'p2p',consensus:{headSlot:235,peers:6},p2p:{eth:3,snap:2},rpc:{requests:3,avgLatencyMs:42},verified:{proofs:4,proofsFailed:0,cacheHitRatio:.3},networkHead:401,stateProbe:{latencyMs:1.55,block:399},checks:['consensus','head','peers','state'].map(id=>({id,ok:true})),recentBlocks:[{number:399,ageSec:3,txs:-1,gasUsed:1,gasLimit:2}]};
const tick=()=>new Promise(resolve=>setImmediate(resolve));
const languages=['en','el','fr','de'];
const ready={en:'RPC ready',el:'Το RPC είναι έτοιμο',fr:'RPC prêt',de:'RPC bereit'};
const eco={en:'Eco',el:'Οικονομία',fr:'Éco',de:'Sparmodus'};
const home={en:'Home',el:'Σπίτι',fr:'Maison',de:'Heimbetrieb'};
const offline={en:'Disconnected',el:'Χωρίς σύνδεση',fr:'Hors ligne',de:'Keine Verbindung'};
const dict = JSON.parse('{'+page.match(/const labels = \{([\s\S]*?)\n  \};/)[1].replace(/\s+(\w+): /g,'"$1":').trim().slice(0,-1)+'}');
for(const [key,labels] of Object.entries(dict)) {
  assert.equal(labels.length,4,key);
  assert(labels.every(t=>typeof t==='string' && t.trim()), key);
}
async function check(url,locale,saved='') {
 const lang = languages.includes(saved) ? saved : (languages.includes(locale.slice(0,2)) ? locale.slice(0,2) : 'en');
 const next = languages[(languages.indexOf(lang)+1)%languages.length];
 const ids=Object.fromEntries([...page.matchAll(/ id="(\w+)"/g)].map(([,id])=>[id,new El()]));
 const texts=[...page.matchAll(/data-i="(\w+)"/g)].map(([,i])=>({dataset:{i}}));
 const events={};let data={...status,peerDiagnostics:{accountAttempts:8,accountReplies:3}}, count=0, cmd='';
 const doc={hidden:false,addEventListener:(name,fn)=>events[name]=fn,getElementById:id=>ids[id],createElement:()=>new El(),createElementNS:()=>new El(),querySelectorAll:()=>texts,documentElement:new El()};
 const navigator={language:locale,languages:[locale],clipboard:{writeText:async text=>{cmd=text;}}};
 const localStorage={getItem:()=>saved,setItem:(key,v)=>{assert.equal(key,'pulse.lang');saved=v;}};
 const fetch=async path=>{count++;assert.equal(path,'/api/status');return {ok:!!data,json:async()=>data}};
 source.runInNewContext({window:doc,document:doc,navigator,localStorage,location:new URL(url),AbortController,setTimeout(){},clearTimeout(){},fetch});
 await tick();
 assert.equal(ids.accountReplies.textContent,dict.replyRatio[['el','en','fr','de'].indexOf(lang)]+' 3 / 8');
 assert.equal(ids.state.textContent,ready[lang]);
 assert.equal(ids.lang.value,lang);
 assert(texts.every(t=>!!t.textContent));
 assert.equal(ids.head.textContent,'400');
 assert.equal(ids.profile.textContent,eco[lang]);
 assert.equal(ids.goMemory.textContent,lang==='fr'?'200 Mio':'200 MiB');
 assert.equal(ids.checks.children.length,4);
 assert.equal(ids.blocks.children.length,1);
 if (url.includes('remote')) {
   assert(ids.url.parentElement.hidden);assert(ids.copy.disabled);
 }else{
   assert(!ids.copy.disabled); await ids.copy.onclick();assert.equal(cmd,new URL(url).origin);
 }
 ids.lang.value=next;
 ids.lang.onchange();
 assert.equal(ids.state.textContent,ready[next]);
 assert.equal(saved,next);
 data={...status,profile:'home',broadcastEnabled:true,state:'starting',ready:false,head:null,checks:[{id:'state',ok:false,state:'pending', detail:'<script>untrusted</'+'script>'}]};
 await ids.refresh.onclick();assert(ids.copy.disabled);assert.equal(ids.profile.textContent,home[next]);
 assert(!JSON.stringify(ids.checks.children).includes('untrusted'));
 for (const phase of ['syncing','degraded']) {
   data={...status,ready:false,state:phase,checks:status.checks.map(c=>({...c,ok:false,state:phase==='degraded'?'fail':'pending',detail:'untranslated error'}))};
   await ids.refresh.onclick();
   assert(ids.copy.disabled);
   assert.equal(ids.state.textContent,dict[phase][['el','en','fr','de'].indexOf(next)]);
   assert(!JSON.stringify(ids.checks.children).includes('untranslated'));
 }
 data={...status,chainId:1};
 await ids.refresh.onclick();assert.equal(ids.head.textContent,'—');assert(ids.copy.disabled);
 data=null;
 await ids.refresh.onclick();assert.equal(ids.state.textContent,offline[next]);
 doc.hidden=true;events.visibilitychange();
 data={...status};
 const before=count;
 await ids.refresh.onclick(); assert.equal(count,before);
 doc.hidden=false;events.visibilitychange();await tick();
 assert.equal(count,before+1);
 assert.equal(ids.head.textContent,'400');
 events.pagehide();
 console.log('PASS',url,lang);
}
(async()=>{ for(const host of ['127.0.0.1:8545','127.0.0.2:8545','localhost:8547','remote:8545']) for (const lang of ['en-GB','el-GR','fr-CA','de-AT','it-IT'])await check('http://'+host+'/dashboard',lang); await check('http://localhost:8545/dashboard','en-US','de'); })();

