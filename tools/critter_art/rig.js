// Flatten critters.js: node extract.js critters.js out.json
const { chromium } = require('playwright'); const fs=require('fs');
(async()=>{
 const b=await chromium.launch(); const p=await b.newPage({viewport:{width:200,height:200}});
 await p.setContent('<html><head><style>*{animation-play-state:paused !important;animation-delay:0s !important} .cc-art svg{width:200px;height:200px;display:block} body{margin:0}</style></head><body><div id=h class=cc-art></div></body></html>');
 await p.addScriptTag({path:process.argv[2]});
 await p.evaluate(()=>{const s=document.createElement('style');s.textContent=window.THSV_CRITTERS.css;document.head.prepend(s)});
 const out=await p.evaluate(()=>{
  const r=(n)=>+(+n).toFixed(2);
  const geo=(e)=>{const g=(a)=>+(e.getAttribute(a)||0);
   if(e.tagName==='path')return e.getAttribute('d');
   if(e.tagName==='circle'||e.tagName==='ellipse'){const cx=g('cx'),cy=g('cy'),rx=e.tagName==='circle'?g('r'):g('rx'),ry=e.tagName==='circle'?g('r'):g('ry');return `E${r(cx)} ${r(cy)} ${r(rx)} ${r(ry)}`}
   if(e.tagName==='rect'){return `R${g('x')} ${g('y')} ${g('width')} ${g('height')} ${g('rx')||0}`}
   return ''};
  const all={};
  for(const k of Object.keys(window.THSV_CRITTERS.svgs)){
   const h=document.getElementById('h');h.className='cc-art';h.innerHTML=window.THSV_CRITTERS.svgs[k];
   const svg=h.querySelector('svg');
   const mat=(e)=>{const root=svg.getScreenCTM().inverse();const m=root.multiply(e.getScreenCTM());return [m.a,m.b,m.c,m.d,m.e,m.f].map(v=>+v.toFixed(4))};
   const els=[...svg.querySelectorAll('path,circle,ellipse,rect,text')].filter(e=>!e.closest('defs')&&!e.closest('clipPath'));
   const style=(e)=>{const c=getComputedStyle(e);let o=1;for(let n=e;n!==svg;n=n.parentNode)o*=+getComputedStyle(n).opacity;
     let glow=null;for(let n=e;n!==svg&&!glow;n=n.parentNode){const f=getComputedStyle(n).filter;if(f&&f!=='none')glow=f}
     return {f:c.fill,fo:+c.fillOpacity,s:c.stroke,so:+c.strokeOpacity,w:parseFloat(c.strokeWidth),c:c.strokeLinecap,j:c.strokeLinejoin,d:c.strokeDasharray,o:+o.toFixed(3),g:glow}};
   const inv=()=>svg.getScreenCTM().inverse();
   const nat=(e)=>{const o=[];for(let n=e;n!==svg;n=n.parentNode){const c=getComputedStyle(n);if(c.animationName==='none')continue;
     const [x,y]=c.transformOrigin.split(' ').map(parseFloat);const box=c.transformBox;let q={x,y};
     if(box==='fill-box'){const b=n.getBBox();q={x:b.x+x,y:b.y+y}}
     o.push([c.animationName.replace('cc-',''),+q.x.toFixed(1),+q.y.toFixed(1)])}return o};
   const seen=els.map(e=>{let o=1;for(let n=e;n!==svg;n=n.parentNode)o*=+getComputedStyle(n).opacity;return o});  // a spark that only flashes now and then is off
   window._nat=els.map(nat);const st=document.createElement('style');st.textContent='*{animation:none !important}';document.head.append(st);
   const items=els.map((e,i)=>{const clips=[];const cls=[];
     for(let n=e;n!==svg;n=n.parentNode){const cp=n.getAttribute('clip-path');if(cp){const cpe=svg.querySelector(cp.match(/#([^)"]+)/)[0]);
        clips.push([...cpe.children].map(q=>{const t=q.getAttribute('transform');return {d:geo(q),t:t||null}}).concat([{m:mat(n)}]))}
       if(n!==e&&n.getAttribute('class'))cls.push(n.getAttribute('class'))}
     const bb=e.getBBox();const m=e.getScreenCTM();const pts=[[bb.x,bb.y],[bb.x+bb.width,bb.y],[bb.x,bb.y+bb.height],[bb.x+bb.width,bb.y+bb.height]].map(([x,y])=>[m.a*x+m.c*y+m.e,m.b*x+m.d*y+m.f]);
     const xs=pts.map(q=>q[0]),ys=pts.map(q=>q[1]);
     return {i,t:e.tagName,k:e.getAttribute('class')||'',up:cls,d:geo(e),txt:e.tagName==='text'?e.textContent:undefined,m:mat(e),n:window._nat[i],b:[Math.min(...xs),Math.min(...ys),Math.max(...xs),Math.max(...ys)].map(r),clips,p:style(e)}});
   const shades=()=>Object.fromEntries([...svg.querySelectorAll('radialGradient,linearGradient')].map(g=>[g.id,{t:g.tagName,a:Object.fromEntries([...g.attributes].map(a=>[a.name,a.value])),s:[...g.children].map(s=>{const c=getComputedStyle(s);return [s.getAttribute('offset'),c.stopColor,c.stopOpacity]})}]));
   const grads=shades();
   h.className='cc-art shiny';els.forEach((e,i)=>{items[i].q=style(e)});
   st.remove();all[k]={items:items.filter((q,i)=>seen[i]>0.05),grads,glimmer:shades()}
  }return all});
 fs.writeFileSync(process.argv[3],JSON.stringify(out));await b.close();
 console.log(Object.keys(out).length, Object.values(out).reduce((a,c)=>a+c.items.length,0));
})();
