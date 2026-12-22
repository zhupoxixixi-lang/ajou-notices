/* A draggable date ruler. It always settles on a day that has something due. */
(function(root){
'use strict';
const DAY=12,still=()=>matchMedia('(prefers-reduced-motion: reduce)').matches;

// Rolling digits: each column is a strip of 0–9 moved into place.
function counter(el){
  const strip='<b>'+[...'0123456789'].map(n=>`<span>${n}</span>`).join('')+'</b>';
  return n=>{
    if(n===0){el.classList.add('word');el.textContent='今天';return;}
    if(el.classList.contains('word')||!el.firstChild){el.classList.remove('word');el.innerHTML=`<i>${strip}</i>`.repeat(3);}
    const digits=String(Math.min(n,999)).padStart(3,' ');
    [...el.children].forEach((col,i)=>{const on=digits[i]!==' ';col.classList.toggle('on',on);col.firstChild.style.transform=`translateY(${on?-digits[i]*10:0}%)`;});
  };
}

function create(el,strip,onChange){
  let stops=[],current=-1,frame=0,goal=null;
  const nearest=x=>stops.reduce((a,b)=>Math.abs(b.gap-x)<Math.abs(a.gap-x)?b:a,stops[0]);
  const go=(stop,smooth=true)=>{if(!stop)return;goal=stop;el.scrollTo({left:stop.gap*DAY,behavior:smooth&&!still()?'smooth':'instant'});};
  function read(){
    frame=0;if(!stops.length)return;
    const x=Math.max(0,Math.round(el.scrollLeft/DAY)),stop=nearest(x);
    if(goal?.gap===x)goal=null;
    if(x===current)return;current=x;
    onChange(x,stop,x===stop.gap);
    el.setAttribute('aria-valuenow',stop.gap);el.setAttribute('aria-valuetext',stop.label);
  }
  const settled=()=>nearest(Math.round(el.scrollLeft/DAY));
  // Quick taps count from where the ruler is heading, not from where the animation happens to be.
  const step=d=>go(stops[stops.indexOf(goal||settled())+d]);
  for(const type of ['pointerdown','touchstart','wheel'])el.addEventListener(type,()=>{goal=null;},{passive:true});
  el.addEventListener('scroll',()=>{frame||=requestAnimationFrame(read);},{passive:true});
  el.addEventListener('keydown',e=>{
    const move={ArrowLeft:-1,ArrowDown:-1,ArrowRight:1,ArrowUp:1}[e.key];
    if(move)step(move);else if(e.key==='Home')go(stops[0]);else if(e.key==='End')go(stops.at(-1));else return;
    e.preventDefault();
  });
  // Touch uses native scrolling. A mouse drags the ruler, with a throw at the end.
  let drag=null;
  el.addEventListener('pointerdown',e=>{if(e.pointerType==='mouse'&&e.button===0)drag={x:e.clientX,left:el.scrollLeft,last:e.clientX,time:e.timeStamp,speed:0,moved:false};});
  addEventListener('pointermove',e=>{
    if(!drag)return;
    if(!drag.moved&&Math.abs(e.clientX-drag.x)<4)return;
    drag.moved=true;el.classList.add('dragging');el.scrollLeft=drag.left-(e.clientX-drag.x);
    drag.speed=(e.clientX-drag.last)/Math.max(1,e.timeStamp-drag.time);drag.last=e.clientX;drag.time=e.timeStamp;
  });
  const release=e=>{
    if(!drag)return;const {moved,speed}=drag;drag=null;
    const target=moved?nearest((el.scrollLeft-speed*160)/DAY):e.type==='pointerup'&&nearest((el.scrollLeft+e.clientX-el.getBoundingClientRect().left-el.clientWidth/2)/DAY);
    if(target)go(target);
    setTimeout(()=>drag||el.classList.remove('dragging'),still()?0:450);
  };
  addEventListener('pointerup',release);addEventListener('pointercancel',release);

  return {
    step,go:gap=>go(stops.find(s=>s.gap===gap)),
    edges:stop=>[stop===stops[0],stop===stops.at(-1)],
    set(next,today){
      const keep=stops.length?(goal||settled()).day:null;stops=next;goal=null;
      const last=(stops.at(-1)?.gap||0),width=last*DAY,labels=[];
      for(let i=0;i<=last;i++){
        const d=new Date(today+'T00:00:00Z');d.setUTCDate(d.getUTCDate()+i);
        if(i===0)labels.push([0,'今天']);else if(d.getUTCDate()===1&&i>4)labels.push([i,`${d.getUTCMonth()+1}月`]);
      }
      strip.style.width=width+'px';
      strip.innerHTML=stops.map(s=>`<i style="left:${s.gap*DAY}px;height:${Math.min(12+s.count*7,33)}px"></i>`).join('')+labels.map(([i,t])=>`<span style="left:${i*DAY}px">${t}</span>`).join('');
      el.setAttribute('aria-valuemax',last);current=-1;
      go(stops.find(s=>s.day===keep)||stops[0],false);read();
    },
  };
}
root.DateRuler={create,counter};
})(window);
