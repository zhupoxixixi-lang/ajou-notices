'use strict';
(async () => {
const $=s=>document.querySelector(s),$$=s=>[...document.querySelectorAll(s)],C=window.NoticeCore,R=window.DateRuler;
let data=window.AJOU_NOTICES;
if(!data||!C){$('#updated').textContent='公告数据加载失败，请刷新页面。';return;}
// An installed browser may reuse its old bootstrap script while offline.
// Prefer the validated snapshot saved by the last successful manual refresh.
if(!navigator.onLine&&'caches' in window){
 try{
  for(const key of (await caches.keys()).filter(k=>k.startsWith('ajou-notices-')).reverse()){
   const response=await (await caches.open(key)).match(new URL('notices.json',location.href).href);
   if(!response)continue;
   const snapshot=await response.json();
   if(C.validArchive(snapshot)){data=snapshot;window.AJOU_NOTICES=snapshot;break;}
  }
 }catch{/* Keep the bundled archive if offline storage is unavailable. */}
}
const escape=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const safeUrl=u=>{try{const x=new URL(u);return ['https:','http:'].includes(x.protocol)?escape(x.href):'#';}catch{return '#';}};
const link=(u,label)=>`<a href="${safeUrl(u)}" target="_blank" rel="noopener noreferrer">${escape(label)}</a>`;
const read=(k,f)=>{try{return JSON.parse(localStorage.getItem(k))??f;}catch{return f;}};
const star='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4h10v16l-5-4-5 4z"/></svg>';
const PAGE=15,TOPICS=['','课程学务','论文科研','奖学资助','生活签证','招生学位','就业活动'];
const VIEW_STATUS={current:'current',active:'active',saved:''},TITLES={'':'全部公告',active:'进行中',upcoming:'即将开始',guide:'常用指南',unknown:'日期待确认',ended:'已结束',review:'内容待复核'};
const clean=view=>({tag:'',topic:'',source:'',status:VIEW_STATUS[view],q:'',saved:view==='saved',day:''});
const calm=()=>matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth';
let saved=read('ajouNoticeSaved',[]);if(!Array.isArray(saved))saved=[];
let filters=clean('current'),mode='priority',limit=PAGE,view='current',currentId=null,lastFocus=null;

// Keep a short bracketed part such as （硕士、博士） on one line.
const heading=s=>escape(s).replace(/（[^（）]{1,8}）/g,'<span class="keep">$&</span>');
function dayText(value){
 const [y,m,d]=value.slice(0,10).split('-').map(Number),week='日一二三四五六'[new Date(Date.UTC(y,m-1,d)).getUTCDay()];
 return `${Math.abs(C.dayGap(value.slice(0,10)))<=200?'':y+'年'}${m}月${d}日 周${week}`;
}
const moment=value=>dayText(value)+(value.includes('T')?' '+value.slice(11,16):'');
const range=(a,b)=>!a||!b||a===b?moment(a||b):`${moment(a)} 至 ${a.slice(0,10)===b.slice(0,10)&&b.includes('T')?b.slice(11,16):moment(b)}`;
// Dates in the detail table wrap between dates, never inside one.
const dates=s=>escape(s).replace(/(\d+年)?\d+月\d+日 周.( \d\d:\d\d)?/g,'<span class="keep">$&</span>');
const pointText=p=>p.verb==='当天'?moment(p.value):moment(p.value)+' '+p.verb;
// A popover sits in the top layer, so the message also shows above an open dialog.
function toast(t){const el=$('#toast');el.textContent=t;if(el.matches(':popover-open'))el.hidePopover();el.showPopover();clearTimeout(toast.timer);toast.timer=setTimeout(()=>el.hidePopover(),2300);}

/* ---- Countdown and ruler ---- */
let onDay=new Map(),shown=null;
const setCount=R.counter($('#count3'));
const ruler=R.create($('#ruler'),$('#strip'),(gap,stop,exact)=>{
 setCount(gap);
 const first=onDay.get(stop.day)[0],p=first.point;shown=first.item.id;
 $('#heroUnit').textContent=(gap?'天后 · ':'')+pointText(p);
 $('#heroUnit').classList.toggle('soon',gap<=3);
 $('#heroTitle').innerHTML=heading(first.item.title);
 $('#heroOpen').setAttribute('aria-label',`${gap?`还有 ${gap} 天`:'今天'}，${pointText(p)}，${first.item.title}`);
 const more=onDay.get(stop.day).length-1;
 $('#sameDay').hidden=!more;$('#sameDay').textContent=more?`同一天还有 ${more} 条`:'';$('#sameDay').dataset.day=stop.day;
 const [start,end]=ruler.edges(stop);$('#prevDate').disabled=start;$('#nextDate').disabled=end;
});
function drawRuler(now=Date.now()){
 onDay=new Map();
 for(const item of C.sortItems(data.items,'priority',now)){
  const point=C.nextPoint(item,now);if(!point||C.dayGap(point.day,now)>200)continue;
  onDay.set(point.day,[...(onDay.get(point.day)||[]),{item,point}]);
 }
 const stops=[...onDay].map(([day,list])=>({day,gap:C.dayGap(day,now),count:list.length,label:`${dayText(day)}，${list[0].item.title}`})).sort((a,b)=>a.gap-b.gap);
 $('#hero').classList.toggle('none',!stops.length);
 for(const s of ['#heroUnit','.ruler-box'])$(s).hidden=!stops.length;
 $('#count3').hidden=!stops.length;$('#heroOpen').disabled=!stops.length;
 if(stops.length)ruler.set(stops,C.dayOf(now));
 else{shown=null;$('#sameDay').hidden=true;$('#heroOpen').removeAttribute('aria-label');$('#heroTitle').textContent='近期没有已确认的日期';}
}
$('#prevDate').onclick=()=>ruler.step(-1);$('#nextDate').onclick=()=>ruler.step(1);
$('#heroOpen').onclick=()=>shown&&openDetail(shown);
$('#sameDay').onclick=e=>{const day=e.currentTarget.dataset.day;reset('current',false);filters.day=day;render();$('#sheet').scrollIntoView({behavior:calm()});};

/* ---- List ---- */
function persistSaved(){try{localStorage.setItem('ajouNoticeSaved',JSON.stringify(saved));}catch{toast('当前浏览器无法保存收藏，本次打开期间仍可使用。');}}
function toggleSaved(id){
 const added=!saved.includes(id);saved=added?[...saved,id]:saved.filter(x=>x!==id);persistSaved();render();
 if(currentId===id)$('#detailSave').setAttribute('aria-pressed',String(added));
 else $(`#list [data-save="${id}"]`)?.focus({preventScroll:true});
 toast(added?'已收藏':'已取消收藏');
}
function rowParts(r,now){
 const state=C.status(r,now),p=C.nextPoint(r,now),gap=p&&C.dayGap(p.day,now);
 if(p)return {when:gap?`<b>${gap}</b>天`:'今天',soon:gap<=3,time:pointText(p)};
 if(state==='guide')return {when:'常用',time:'长期参考'};
 if(state==='review')return {when:'待核',time:'原文有变动，待复核'};
 if(state==='ended')return {when:'结束',over:true,time:r.event?range(...C.eventSpan(r)):range(r.start,r.end)};
 if(C.registrationClosed(r,now))return {when:'已截',over:true,time:'报名已截止 · 活动 '+range(...C.eventSpan(r))};
 return {when:'待定',time:r.start?moment(r.start)+' 开始，截止未注明':'日期待确认'};
}
function row(r,now){
 const p=rowParts(r,now),on=saved.includes(r.id);
 return `<article class="row${p.over?' over':''}"><button class="row-main" data-detail="${r.id}"><span class="when${p.soon?' soon':''}">${p.when}</span><span><strong>${escape(r.title)}</strong><small>${escape(p.time)} · ${escape(r.source)}${r.eligibility==='uncertain'?' · 资格需确认':''}</small></span></button><button class="save" data-save="${r.id}" aria-label="收藏：${escape(r.title)}" aria-pressed="${on}">${star}</button></article>`;
}
function render(){
 const now=Date.now();
 const rows=C.sortItems(data.items.filter(r=>C.matches(r,filters,saved,now)),mode,now);
 const known=data.items.filter(r=>saved.includes(r.id)).length;
 const ended=filters.status==='current'?data.items.filter(r=>C.matches(r,{...filters,status:'ended'},saved,now)).length:0;
 $('#listTitle').textContent=filters.day?dayText(filters.day):filters.saved?'收藏':TITLES[filters.status]??'公告';
 $('#count').textContent=`${rows.length} 条`;
 $('#list').innerHTML=rows.slice(0,limit).map(r=>row(r,now)).join('')||(filters.saved&&!known
  ?'<div class="empty"><h2>还没有收藏</h2><p>点公告右侧的书签，就会出现在这里。</p><button class="pill" data-reset>查看公告</button></div>'
  :`<div class="empty"><h2>没有符合条件的公告</h2><p>${ended?`已结束的公告里有 ${ended} 条符合。`:'换个关键词，或清除条件再试。'}</p>${ended?'<button class="pill" data-ended>查看已结束的</button>':'<button class="pill" data-clear>清除条件</button>'}</div>`);
 $('#loadMore').hidden=rows.length<=limit;$('#loadMore').textContent=`再显示 ${Math.min(PAGE,rows.length-limit)} 条`;
 $('#savedLabel').textContent=`收藏${known?' '+known:''}`;
 const picked=[filters.tag,filters.source,filters.status!==VIEW_STATUS[view]&&'s',mode!=='priority'].filter(Boolean).length;
 $('#filterToggle').textContent=picked?`筛选 ${picked}`:'筛选';
 $('#reset').hidden=!(picked||filters.topic||filters.q||filters.day);
 $('#applyFilter').textContent=`查看 ${rows.length} 条结果`;
 $('#showArchive').hidden=!ended||!rows.length;$('#showArchive').textContent=`查看 ${ended} 条已结束的公告`;
 for(const [sel,key,value] of [['#audienceTabs button','tag',filters.tag],['#topicTabs button','topic',filters.topic],['[data-view]','view',view]])$$(sel).forEach(b=>b.setAttribute('aria-pressed',String(b.dataset[key]===value)));
 $('#status').value=filters.status;$('#source').value=filters.source;$('#sort').value=mode;
}
function reset(next,draw=true){view=next;filters=clean(next);mode='priority';limit=PAGE;$('#search').value='';if(draw)render();}
const change=(key,value)=>{filters[key]=value;limit=PAGE;render();};
// "进行中" is both a tab and a time filter, so keep the two in step.
const changeStatus=value=>{if(view!=='saved')view=value==='active'?'active':'current';change('status',value);};
const showEnded=()=>{changeStatus('ended');$('#sheet').scrollIntoView({behavior:calm()});};
$('#topicTabs').innerHTML=TOPICS.map(t=>`<button data-topic="${t}" aria-pressed="${!t}">${t||'全部'}</button>`).join('');
$('#topicTabs').onclick=e=>{const b=e.target.closest('[data-topic]');if(b)change('topic',b.dataset.topic);};
$('#audienceTabs').onclick=e=>{const b=e.target.closest('[data-tag]');if(b)change('tag',b.dataset.tag);};
$('#search').oninput=e=>change('q',e.target.value);
$('#status').onchange=e=>changeStatus(e.target.value);$('#source').onchange=e=>change('source',e.target.value);
$('#sort').onchange=e=>{mode=e.target.value;render();};
$('#reset').onclick=()=>reset(view);$('#showArchive').onclick=showEnded;
$('#loadMore').onclick=()=>{limit+=PAGE;render();};
$('#list').onclick=e=>{const detail=e.target.closest('[data-detail]'),save=e.target.closest('[data-save]');if(detail)openDetail(detail.dataset.detail);else if(save)toggleSaved(save.dataset.save);else if(e.target.closest('[data-ended]'))showEnded();else if(e.target.closest('[data-clear]'))reset(view);else if(e.target.closest('[data-reset]'))reset('current');};
$$('[data-view]').forEach(b=>b.onclick=()=>{
 reset(b.dataset.view);
 const top=$('#sheet').getBoundingClientRect().top;if(view!=='current'&&(top<0||top>innerHeight*.5))$('#sheet').scrollIntoView({behavior:calm()});
});

/* ---- Details ---- */
function openDetail(id,updateHash=true){
 const r=data.items.find(x=>x.id===id);
 if(!r){history.replaceState(null,'',location.pathname+location.search);toast('这条公告已不在收录范围内。');return;}
 const wasOpen=$('#detail').open;if(!wasOpen)lastFocus=document.activeElement;currentId=id;
 const now=Date.now(),p=C.nextPoint(r,now),gap=p&&C.dayGap(p.day,now);if(p)ruler.go(gap);
 const legacy=C.endIsEventEnd(r);
 const facts=[
  p&&['还有',`<b${gap<=3?' class="warn"':''}>${gap?gap+' 天':'今天'}</b>`],
  legacy?['活动',dates(range(r.event,r.end))]:(r.start||r.end)&&['办理',dates(!r.start?moment(r.end)+' 截止':r.end?range(r.start,r.end):moment(r.start)+' 开始，截止未注明')+(C.registrationClosed(r,now)?'，已截止':'')+(r.end&&!r.end.includes('T')?'<br><span class="quiet">原文没有写具体时刻</span>':'')],
  !legacy&&r.event&&['活动',dates(range(r.event,r.eventEnd))],
  !r.start&&!r.end&&!r.event&&['日期',r.kind==='guide'?'长期参考':'待确认，请查原文'],
  ['对象',escape(r.audience)+(r.eligibility==='uncertain'?'<br><span class="warn">资格需向学校确认</span>':'')],
  ['来源',escape(r.source)+(r.published?`，${escape(dayText(r.published))}发布`:'')],
 ].filter(Boolean);
 const extra=[...r.extra,...(r.otherSources||[]).map(s=>({url:s.url,label:'同时发布于'+s.name})),...r.attachments];
 $('#detailBody').innerHTML=`<div class="pad"><h2 id="detailTitle" tabindex="-1">${heading(r.title)}</h2><p class="lede">${escape(r.summary)}</p>${r.reviewNeeded?'<p class="notice-line">原文在整理后有变动，请以官方原文为准。</p>':r.fetchStatus==='stale'?'<p class="notice-line">最近一次没能读取原文，内容可能不是最新。</p>':''}<dl class="facts">${facts.map(([k,v])=>`<div><dt>${k}</dt><dd>${v}</dd></div>`).join('')}</dl><h3>要点</h3><ul>${r.details.map(t=>`<li>${escape(t)}</li>`).join('')}</ul>${r.note?`<h3>注意</h3><p>${escape(r.note)}</p>`:''}${extra.length?`<h3>附件与相关链接</h3><div class="links">${extra.map(x=>link(x.url,x.label)).join('')}</div>`:''}<details class="original"><summary>原文标题与整理方式</summary><p lang="ko">${escape(r.titleKo)}</p><p class="quiet">${r.editorial==='auto'?'由 AI 整理，未逐条人工复核':'人工核验'}（${escape((r.editorial==='auto'?r.translatedAt||'':data.reviewedAt||'').slice(0,10))}）。最近检查原文：${escape((r.lastCheckedAt||r.fetchedAt||'').slice(0,10))}。</p></details></div><div class="bar"><a class="pill ink" href="${safeUrl(r.url)}" target="_blank" rel="noopener noreferrer">打开官方原文</a>${r.calendarFile?`<a class="round" id="addCalendar" href="${escape(r.calendarFile)}" download="ajou-${id}.ics" aria-label="加入日历"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 6.5h14V20H5zM5 11h14M9 4v4M15 4v4"/></svg></a>`:''}<button class="round" id="copyLink" type="button" aria-label="复制本条链接"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M10 14a4 4 0 0 0 5.7 0l3-3A4 4 0 0 0 13 5.3l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3A4 4 0 0 0 11 18.7l1-1"/></svg></button><button class="round" id="detailSave" type="button" aria-label="收藏" aria-pressed="${saved.includes(id)}">${star}</button></div>`;
 if(!$('#detail').open)$('#detail').showModal();$('#detail').scrollTop=0;$('#detailTitle').focus({preventScroll:true});
 $('#detailSave').onclick=()=>toggleSaved(id);
 $('#copyLink').onclick=async()=>{try{await navigator.clipboard.writeText(location.href.split('#')[0]+'#notice-'+id);toast('已复制链接');}catch{toast('无法自动复制，请复制浏览器地址栏链接。');}};
 if(updateHash)history[wasOpen?'replaceState':'pushState']({notice:id},'','#notice-'+id);
}
// Opening a notice adds a history step, so the phone's back gesture closes it instead of leaving the site.
$('#detail').addEventListener('close',()=>{
 const id=currentId;currentId=null;
 if(history.state?.notice)history.back();else history.replaceState(null,'',location.pathname+location.search);
 (lastFocus?.isConnected?lastFocus:$(`#list [data-detail="${id}"]`)||$('#sheet')).focus({preventScroll:true});
});
addEventListener('popstate',()=>{if($('#detail').open&&!location.hash.startsWith('#notice-'))$('#detail').close();});
for(const [open,close,dialog] of [[null,'#closeDetail','#detail'],['#filterToggle','#closeFilter','#filterDialog'],['#toolsToggle','#closeTools','#toolsDialog']]){
 const el=$(dialog),grip=el.querySelector('.grip');if(open)$(open).onclick=()=>el.showModal();$(close).onclick=()=>el.close();
 el.addEventListener('click',e=>{if(e.target!==el)return;const b=el.getBoundingClientRect();if(e.clientX<b.left||e.clientX>b.right||e.clientY<b.top||e.clientY>b.bottom)el.close();});
 // Phones: pull the sheet down by its top edge to close it.
 let from=null,speed=0,last=0,time=0;
 grip.addEventListener('pointerdown',e=>{if(e.pointerType==='mouse'||innerWidth>=640||e.target.closest('button'))return;from=last=e.clientY;time=e.timeStamp;speed=0;grip.setPointerCapture(e.pointerId);el.classList.add('pulling');});
 grip.addEventListener('pointermove',e=>{if(from===null)return;const y=e.clientY-from;speed=(e.clientY-last)/Math.max(1,e.timeStamp-time);last=e.clientY;time=e.timeStamp;el.style.setProperty('--pull',(y>0?y:y*.15)+'px');});
 const end=e=>{if(from===null)return;const y=e.clientY-from;from=null;el.classList.remove('pulling');if(e.type==='pointerup'&&(y>140||speed>.6))el.close();el.style.removeProperty('--pull');};
 grip.addEventListener('pointerup',end);grip.addEventListener('pointercancel',end);
}
$('#applyFilter').onclick=()=>{$('#filterDialog').close();$('#sheet').scrollIntoView({behavior:calm()});};

/* ---- Settings ---- */
const systemDark=matchMedia('(prefers-color-scheme:dark)');
let theme='';try{theme=localStorage.getItem('ajouNoticeTheme')||'';}catch{}
function applyTheme(){
 const dark=theme==='dark'||(!theme&&systemDark.matches);
 document.documentElement.classList.toggle('dark',dark);$('meta[name=theme-color]').content=dark?'#08090a':'#dfe3e9';
 $$('#themeTabs button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.theme===theme)));
}
$('#themeTabs').onclick=e=>{
 const b=e.target.closest('[data-theme]');if(!b)return;theme=b.dataset.theme;
 try{if(theme)localStorage.setItem('ajouNoticeTheme',theme);else localStorage.removeItem('ajouNoticeTheme');}catch{}
 applyTheme();
};
systemDark.addEventListener('change',applyTheme);applyTheme();
$('#subscribeCalendar').href=new URL('notices.ics',location.href).href.replace(/^https?:/,'webcal:');
$('#copyCalendar').onclick=async()=>{const url=new URL('notices.ics',location.href).href;try{await navigator.clipboard.writeText(url);toast('已复制日历订阅地址');}catch{toast('订阅地址：'+url);}};
const checkedText=()=>{const v=new Date(Date.parse(data.checkedAt||data.fetchedAt)+9*3600000).toISOString();return moment(v.slice(0,16));};
function metadata(){
 $('#source').innerHTML='<option value="">全部官方来源</option>'+data.sources.map(s=>`<option value="${s.key}">${escape(s.name)}</option>`).join('');
 const health={ok:'正常',partial:'部分待处理',error:'读取失败'};
 $('#sourceHealth').innerHTML=data.sources.map(s=>`<div class="health">${link(s.url,s.name)}<span${s.status&&s.status!=='ok'?' class="bad"':''}>${health[s.status]||'等待首次检查'}</span></div>`).join('');
 $('#coverageNote').textContent=`上次检查 ${checkedText()}，扫描 ${data.scanned} 条，收录 ${data.items.length} 条，${data.pending?.length||0} 条待处理。`;
 $('#aboutBody').innerHTML=`<p>收录外国留学生、一般大学院、硕博学务和科研相关的公开公告。不含需要登录的课程平台和个人通知，也不是学校历史公告的全集。</p><p>计划更新时间：${escape(data.schedule||'每日 08:17、12:17、18:17 KST')}，实际可能延迟。新公告由 ${escape(data.translationModel||'AI')} 整理，没有逐条人工复核。读取失败时保留旧内容。</p><p>日期都是韩国时间。“进行中”不代表还有名额。</p>${data.referenceLinks?.length?`<p>${data.referenceLinks.map(s=>link(s.url,s.name)).join('、')}</p>`:''}<p>${link('https://github.com/zhupoxixixi-lang/ajou-notices','GitHub 仓库')}</p>`;
 $('#updated').textContent=`${checkedText()} 更新，共 ${data.sources.length} 个官方来源。`;
}
function checkAge(){
 const old=Date.now()-Date.parse(data.checkedAt||data.fetchedAt)>86400000,shownIds=new Set(data.items.map(r=>r.id)),pending=data.pending||[];
 const waiting=pending.filter(r=>!shownIds.has(r.id)).length,kept=pending.length-waiting,failed=data.sources.filter(s=>s.status==='error').length;
 const text=old?`只更新到 ${checkedText().split(' ').slice(0,2).join(' ')}，之后的公告还没收录。`:[failed&&`${failed} 个来源这次没能读取`,waiting&&`${waiting} 条新公告等待整理`,kept&&`${kept} 条仍显示旧内容`].filter(Boolean).join('，');
 $('#stale').hidden=!text;$('#stale').textContent=old||!text?text:text+'。';
}
function offlineState(){$('#offline').hidden=navigator.onLine;$('#offline').textContent='当前没有网络，显示的是上次保存的公告。';}
addEventListener('offline',offlineState);addEventListener('online',()=>{offlineState();toast('网络已恢复');});offlineState();
let installPrompt;addEventListener('beforeinstallprompt',e=>{e.preventDefault();installPrompt=e;$('#installApp').hidden=false;});$('#installApp').onclick=async()=>{if(installPrompt){await installPrompt.prompt();installPrompt=null;$('#installApp').hidden=true;}};
if('serviceWorker' in navigator)navigator.serviceWorker.register('sw.js',{scope:'./',updateViaCache:'none'}).catch(()=>{});

let refreshing=false,lastStates='',loadedAt=Date.now();
function draw(){metadata();checkAge();drawRuler();render();}
async function refresh(report){
 if(refreshing)return;
 const button=$('#refreshButton');
 if(!navigator.onLine){report('当前没有网络，联网后再试。');return;}
 refreshing=true;button.disabled=true;button.setAttribute('aria-busy','true');report('正在检查…');
 const previousData=data,controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),15000);
 try{
  const response=await fetch('notices.json?refresh='+Date.now(),{cache:'no-store',signal:controller.signal});
  if(!response.ok)throw Error('HTTP '+response.status);
  const next=await response.json();
  if(!C.validArchive(next))throw Error('Invalid archive');
  const changed=JSON.stringify(next)!==JSON.stringify(data);
  loadedAt=Date.now();
  if(changed){data=next;window.AJOU_NOTICES=next;draw();}
  report(changed?'已载入最新公告。':'已经是最新公告。');
  if('serviceWorker' in navigator)navigator.serviceWorker.getRegistration().then(r=>r?.update()).catch(()=>{});
 }catch{
  if(data!==previousData){data=previousData;window.AJOU_NOTICES=previousData;try{draw();}catch{}}
  report('刷新没有完成，仍显示当前公告。请稍后再试。');
 }
 finally{clearTimeout(timeout);refreshing=false;button.disabled=false;button.removeAttribute('aria-busy');}
}
$('#refreshButton').onclick=()=>refresh(text=>{$('#refreshStatus').hidden=false;$('#refreshStatus').textContent=text;});
function updateClock(){checkAge();const states=C.dayOf(Date.now())+data.items.map(r=>r.id+C.status(r)+(C.nextPoint(r)?.value||'')).join('|');if(states!==lastStates){lastStates=states;drawRuler();render();}}
metadata();updateClock();setInterval(updateClock,60000);// A home-screen app can stay open for days, so coming back to it also looks for new notices.
document.addEventListener('visibilitychange',()=>{if(document.hidden)return;updateClock();if(navigator.onLine&&Date.now()-loadedAt>30*60000)refresh(()=>{});});
const fromHash=()=>{const m=location.hash.match(/^#notice-([a-zA-Z0-9-]+)$/);if(m)openDetail(m[1],false);};
fromHash();addEventListener('hashchange',fromHash);
})();
