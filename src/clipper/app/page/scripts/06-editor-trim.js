/* ---------- trimmer: drag the start and end over the sound wave ---------- */
async function initTrim(key){
  const el=$(domId(key)), box=el.querySelector('.trim'), c=known.find(x=>x.key===key);
  if(!box||box.dataset.ready||!c||!(c.videos||[]).includes('source.mp4'))return;
  box.dataset.ready='1'; box.innerHTML='<p class="help">Loading the sound wave…</p>';
  let w;try{const r=await fetch('/api/clip/'+key+'/wave');if(!r.ok){box.innerHTML='<p class="help">The bar for start and end cannot be shown: '+esc(await r.text())+'</p>';return}w=await r.json()}
  catch(e){box.innerHTML='<p class="help">The bar for start and end could not load ('+esc(e)+').</p>';return}
  box.innerHTML='<video controls preload="metadata" src="/media/'+key+'/source.mp4?v='+c.mtime+'"></video>'
    +'<div class="tl"><canvas></canvas><div class="sel"></div><div class="ph"></div><div class="h hs" title="Drag: where the clip starts"></div><div class="h he" title="Drag: where the clip ends"></div></div>'
    +'<div class="btns" style="margin-top:8px"><button class="btn" data-a="play">Play the chosen part</button><span class="tinfo" style="font-size:12.5px;color:var(--muted)"></span></div>'
    +'<p class="help" style="margin-top:6px">Drag the two handles to set where the clip starts and ends, or click the sound wave to listen from there. This is the video as it was downloaded, without captions. Press Save changes when it is right.</p>';
  const total=w.seconds, base=Number(c.fetch_start_s)||0, tl=box.querySelector('.tl'), cv=tl.querySelector('canvas'), v=box.querySelector('video');
  const iS=el.querySelector('[name=cut_start_s]'), iE=el.querySelector('[name=cut_end_s]');
  const get=()=>[Math.max(0,parseFloat(iS.value)-base),Math.min(total,parseFloat(iE.value)-base)];
  function draw(){const [a,b]=get(), W=tl.clientWidth, H=tl.clientHeight, dpr=window.devicePixelRatio||1;
    cv.width=W*dpr;cv.height=H*dpr;const g=cv.getContext('2d');g.scale(dpr,dpr);g.clearRect(0,0,W,H);
    const css=getComputedStyle(document.documentElement), on=css.getPropertyValue('--accent').trim(), off=css.getPropertyValue('--muted').trim();
    const n=w.peaks.length, bw=W/n;for(let i=0;i<n;i++){const t=i/n*total, h=Math.max(1,w.peaks[i]*(H-8));g.fillStyle=(t>=a&&t<=b)?on:off;g.globalAlpha=(t>=a&&t<=b)?1:.45;g.fillRect(i*bw,(H-h)/2,Math.max(1,bw-.6),h)}
    const sel=tl.querySelector('.sel');sel.style.left=(a/total*100)+'%';sel.style.width=((b-a)/total*100)+'%';
    tl.querySelector('.hs').style.left=(a/total*100)+'%';tl.querySelector('.he').style.left=(b/total*100)+'%';
    box.querySelector('.tinfo').textContent='Clip length: '+(b-a).toFixed(1)+' s (downloaded: '+total.toFixed(0)+' s)'}
  function setVal(inp,t){inp.value=(Math.round((base+t)*2)/2).toFixed(1);inp.dispatchEvent(new Event('input',{bubbles:true}))}
  function drag(which){return e=>{e.preventDefault();e.stopPropagation();
    const move=ev=>{const r=tl.getBoundingClientRect(), t=Math.max(0,Math.min(total,(ev.clientX-r.left)/r.width*total)), [a,b]=get();
      if(which==='s')setVal(iS,Math.min(t,b-3));else setVal(iE,Math.max(t,a+3));draw()};
    const up=()=>{window.removeEventListener('pointermove',move);window.removeEventListener('pointerup',up)};
    window.addEventListener('pointermove',move);window.addEventListener('pointerup',up)}}
  tl.querySelector('.hs').addEventListener('pointerdown',drag('s'));tl.querySelector('.he').addEventListener('pointerdown',drag('e'));
  tl.addEventListener('click',e=>{if(e.target.classList.contains('h'))return;const r=tl.getBoundingClientRect();v.currentTime=(e.clientX-r.left)/r.width*total;v.play().catch(()=>{})});
  let stopAt=null;const ph=tl.querySelector('.ph');
  v.addEventListener('timeupdate',()=>{ph.style.display='block';ph.style.left=(v.currentTime/total*100)+'%';if(stopAt!=null&&v.currentTime>=stopAt){v.pause();stopAt=null}});
  box.querySelector('[data-a=play]').addEventListener('click',()=>{const [a,b]=get();v.currentTime=a;stopAt=b;v.play().catch(()=>{})});
  v.addEventListener('pause',()=>{stopAt=null});
  iS.addEventListener('input',draw);iE.addEventListener('input',draw);
  const onSize=()=>{if(document.body.contains(tl))draw();else window.removeEventListener('resize',onSize)};window.addEventListener('resize',onSize);draw();
}

