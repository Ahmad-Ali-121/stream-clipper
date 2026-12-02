/* ---------- cutting board: mark cuts on a downloaded part ---------- */
let CB=null, cbJob='', cbRunning=false, cbWasRunning=false, cbStopAt=null;
/* Stopped by you: the job's end must not be announced as "downloaded" or "ready". */
function stopRun(){cbJob='';act('/api/run/stop',{})}
async function getRange(){
  const body={source:val('m-src').trim(),start:hms('m-s'),end:hms('m-e'),to_end:$('m-toend').checked};
  if(!body.source){toast('Paste a video link, or choose a file, first.',true);return}
  if(ownProblem()){ownHint();toast(ownProblem(),true);return}
  const r=await send('/api/range',body); if(r.error){toast(r.error,true);return}
  cbJob='range';cbWasRunning=true;show(r);
}
async function loadBoard(pick){
  let rs;try{const r=await fetch('/api/ranges');if(!r.ok){toast('The cutting board could not load: '+await r.text(),true);return}rs=await r.json()}catch(e){toast('The program is not answering: '+e,true);return}
  $('cb-empty').hidden=rs.length>0;$('cb-body').hidden=!rs.length;
  if(!rs.length){CB=null;$('cb-list').innerHTML='';return}
  const key=pick||(CB&&rs.some(r=>r.key===CB.key)?CB.key:rs[0].key);
  $('cb-list').innerHTML=rs.length>1?rs.map(r=>'<button class="chipbtn'+(r.key===key?' on':'')+'" data-k="'+esc(r.key)+'">'+esc(String(r.title||r.channel||'Video').slice(0,28))+' · '+clock(r.start_s)+' to '+clock(r.end_s)+'</button>').join(''):'';
  const r=rs.find(x=>x.key===key);
  if(!CB||CB.key!==key||CB.r.mtime!==r.mtime)await openBoard(r);else{CB.r=r;cbRows()}
}
async function openBoard(r){
  CB={key:r.key,r:r,total:Number(r.duration_s),cuts:[],skip:[false],sel:-1,wave:null};
  try{const s=JSON.parse(localStorage.getItem('cb:'+r.key)||'null');
    if(s&&s.mtime===r.mtime&&Array.isArray(s.cuts)&&s.skip.length===s.cuts.length+1){CB.cuts=s.cuts;CB.skip=s.skip}}catch(e){}
  $('cb-title').textContent=(r.title||r.channel||'Your video')+' · from '+clock(r.start_s)+' to '+clock(r.end_s)+' of the video · '+r.mb+' MB on this PC'+(r.clips?' · '+r.clips+' clip'+(r.clips>1?'s':'')+' already made from it':'');
  $('cb-video').src='/media/'+r.key+'/range.mp4?v='+r.mtime;
  $('cb-ruler').innerHTML=[0,.25,.5,.75,1].map(f=>'<span>'+clock(r.start_s+f*CB.total)+'</span>').join('');
  cbDraw();
  try{const w=await fetch('/api/range/'+r.key+'/wave');if(w.ok){const d=await w.json();if(CB&&CB.key===r.key){CB.wave=d;cbDraw()}}
    else toast('The sound wave could not be drawn: '+await w.text()+' You can still cut by watching.',true)}catch(e){}
}
function cbSegs(){const e=[0].concat(CB.cuts,[CB.total]);return e.slice(0,-1).map((a,i)=>({a:a,b:e[i+1],i:i,on:!CB.skip[i]}))}
function cbKeep(){try{localStorage.setItem('cb:'+CB.key,JSON.stringify({mtime:CB.r.mtime,cuts:CB.cuts,skip:CB.skip}))}catch(e){}}
function cbDraw(){
  if(!CB)return;const tl=$('cb-tl'),cv=tl.querySelector('canvas'),W=tl.clientWidth,H=tl.clientHeight,dpr=window.devicePixelRatio||1,segs=cbSegs(),T=CB.total;
  if(W){cv.width=W*dpr;cv.height=H*dpr;const g=cv.getContext('2d');g.scale(dpr,dpr);g.clearRect(0,0,W,H);
    const css=getComputedStyle(document.documentElement),on=css.getPropertyValue('--accent').trim(),off=css.getPropertyValue('--muted').trim();
    for(const s of segs){g.globalAlpha=s.on?(s.i%2?.10:.18):0;g.fillStyle=on;g.fillRect(s.a/T*W,0,(s.b-s.a)/T*W,H)}
    const pk=CB.wave?CB.wave.peaks:null,n=pk?pk.length:0,bw=n?W/n:0;let k=0;
    for(let i=0;i<n;i++){const t=(i+.5)/n*T;while(k<segs.length-1&&t>=segs[k].b)k++;const h=Math.max(1,pk[i]*(H-22));
      g.fillStyle=segs[k].on?on:off;g.globalAlpha=segs[k].on?1:.4;g.fillRect(i*bw,(H-14-h)/2,Math.max(1,bw-.4),h)}
    g.globalAlpha=1}
  let num=0;
  $('cb-marks').innerHTML=CB.cuts.map((t,i)=>'<div class="cutm'+(i===CB.sel?' picked':'')+'" data-i="'+i+'" style="left:'+(t/T*100)+'%" title="Drag to move this cut"></div>').join('')
    +segs.map(s=>'<span class="segn'+(s.on?'':' off')+'" style="left:'+((s.a+s.b)/2/T*100)+'%">'+(s.on?++num:'skip')+'</span>').join('');
  cbRows();cbKeep();
}
function cbProblem(s){const len=s.b-s.a;return len<7.95?'too short (under 8 s)':(len>300.05?'too long (over 5 minutes)':'')}
function cbRows(){
  if(!CB)return;const segs=cbSegs(),on=segs.filter(s=>s.on),bad=on.filter(cbProblem);let num=0;
  $('cb-rows').innerHTML=segs.map(s=>{const len=s.b-s.a,p=s.on?cbProblem(s):'';
    return '<div class="cbrow'+(s.on?'':' off')+'"><b>'+(s.on?'Clip '+(++num):'Skipped')+'</b><span>'+clock(CB.r.start_s+s.a)+' to '+clock(CB.r.start_s+s.b)+' of the video</span>'
      +'<span class="'+(p?'badt':(s.on&&len>90?'warnt':''))+'">'+len.toFixed(1)+' s'+(p?' · '+p:(s.on&&len>90?' · long for a short video':''))+'</span>'
      +'<label><input type="checkbox" data-seg="'+s.i+'"'+(s.on?' checked':'')+'> make this one</label><button class="btn" data-play="'+s.i+'">Play</button></div>'}).join('');
  const sum=on.reduce((x,s)=>x+s.b-s.a,0);
  $('cb-count').textContent=on.length?(on.length+' clip'+(on.length>1?'s':'')+' will be made · '+Math.round(sum)+' seconds in all'+(bad.length?' · fix the piece'+(bad.length>1?'s':'')+' marked in red first':'')):'No piece is ticked, so nothing will be made';
  $('cb-make').textContent=on.length>1?'Make these '+on.length+' clips':'Make this clip';
  $('cb-make').disabled=cbRunning||!on.length||bad.length>0;$('cb-drop').disabled=cbRunning;$('cb-del').disabled=CB.sel<0;$('cb-clear').disabled=!CB.cuts.length;
  $('cb-label').parentElement.hidden=on.length<2;
}
function cbCut(t){
  if(!CB)return;t=Math.round(t*10)/10;
  if(t<1||t>CB.total-1||CB.cuts.some(c=>Math.abs(c-t)<1)){toast('A cut needs at least a second between it and the next cut or the edge.',true);return}
  let p=CB.cuts.findIndex(c=>c>t);if(p<0)p=CB.cuts.length;
  CB.cuts.splice(p,0,t);CB.skip.splice(p+1,0,CB.skip[p]);CB.sel=p;cbDraw();
}
function cbRemove(i){if(!CB||i<0||i>=CB.cuts.length)return;CB.cuts.splice(i,1);CB.skip.splice(i,2,CB.skip[i]&&CB.skip[i+1]);CB.sel=-1;cbDraw()}
function cbSet(cuts){CB.cuts=cuts.map(t=>Math.round(t*10)/10);CB.skip=new Array(cuts.length+1).fill(false);CB.sel=-1;cbDraw()}
function cbEqual(){const n=Math.round(+val('cb-n'));if(!(n>=2&&n<=60)){toast('Give a number of parts from 2 to 60.',true);return}
  if(CB.total/n<8){toast('That would make parts shorter than 8 seconds. Use fewer parts.',true);return}
  cbSet(Array.from({length:n-1},(_,i)=>(i+1)*CB.total/n))}
function cbEvery(){const s=+val('cb-s');if(!(s>=8&&s<=300)){toast('Give a length from 8 to 300 seconds.',true);return}
  const n=Math.max(1,Math.floor(CB.total/s)),rest=CB.total-n*s,cuts=[];for(let i=1;i<n;i++)cuts.push(i*s);if(rest>=8&&n*s<CB.total)cuts.push(n*s);cbSet(cuts)}
async function cbMake(){
  const pieces=cbSegs().filter(s=>s.on).map(s=>[s.a,s.b]);
  const r=await send('/api/range/cut',{key:CB.key,pieces:pieces,part_label:$('cb-label').checked});
  if(r.error){toast(r.error,true);return}
  cbJob='pieces';cbWasRunning=true;show(r);toast('Making '+pieces.length+' clip'+(pieces.length>1?'s':'')+'. They appear under My clips as each one is ready.');
}
async function cbDrop(){
  if(!CB||!confirm('Delete this downloaded part ('+CB.r.mb+' MB)?'+NL+NL+'Clips already made from it are kept. To cut it again you would have to download it again.'))return;
  const key=CB.key, v=$('cb-video'), src=v.getAttribute('src');
  v.pause();v.removeAttribute('src');v.load();  /* let go of the file first, or Windows will not delete it */
  const r=await send('/api/range/'+key+'/delete'); if(r.error){if(src){v.src=src}toast(r.error,true);return}
  try{localStorage.removeItem('cb:'+key)}catch(e){}
  CB=null;toast('Deleted ('+r.mb+' MB freed)');loadBoard();
}
function cbInit(){
  const v=$('cb-video'),tl=$('cb-tl');
  v.addEventListener('timeupdate',()=>{if(!CB)return;const ph=$('cb-ph');ph.style.display='block';ph.style.left=(v.currentTime/CB.total*100)+'%';
    if(cbStopAt!=null&&v.currentTime>=cbStopAt){v.pause();cbStopAt=null}});
  v.addEventListener('pause',()=>{cbStopAt=null});
  tl.addEventListener('pointerdown',e=>{
    if(!CB)return;const m=e.target.closest('.cutm'),rect=()=>tl.getBoundingClientRect(),at=ev=>Math.max(0,Math.min(CB.total,(ev.clientX-rect().left)/rect().width*CB.total));
    if(!m){v.currentTime=at(e);cbStopAt=null;return}
    e.preventDefault();const i=+m.dataset.i;CB.sel=i;cbDraw();
    const move=ev=>{const lo=(i?CB.cuts[i-1]:0)+1,hi=(i<CB.cuts.length-1?CB.cuts[i+1]:CB.total)-1;
      CB.cuts[i]=Math.round(Math.max(lo,Math.min(hi,at(ev)))*10)/10;v.currentTime=CB.cuts[i];cbDraw()};
    const up=()=>{window.removeEventListener('pointermove',move);window.removeEventListener('pointerup',up)};
    window.addEventListener('pointermove',move);window.addEventListener('pointerup',up)});
  $('cb-cut').addEventListener('click',()=>cbCut(v.currentTime));$('cb-del').addEventListener('click',()=>cbRemove(CB?CB.sel:-1));
  $('cb-clear').addEventListener('click',()=>{if(CB)cbSet([])});$('cb-eq').addEventListener('click',cbEqual);$('cb-ev').addEventListener('click',cbEvery);
  $('cb-make').addEventListener('click',cbMake);$('cb-drop').addEventListener('click',cbDrop);
  $('cb-list').addEventListener('click',e=>{const b=e.target.closest('[data-k]');if(b)loadBoard(b.dataset.k)});
  $('cb-rows').addEventListener('change',e=>{const i=e.target.dataset.seg;if(i!=null){CB.skip[+i]=!e.target.checked;cbDraw()}});
  $('cb-rows').addEventListener('click',e=>{const b=e.target.closest('[data-play]');if(!b)return;const s=cbSegs()[+b.dataset.play];v.currentTime=s.a;cbStopAt=s.b;v.play().catch(()=>{})});
  window.addEventListener('resize',cbDraw);
  document.addEventListener('keydown',e=>{
    if(curPage!=='new'||curSub!=='board'||openKey||!$('drawer').hidden||!$('stopbox').hidden||!CB||!$('helpbox').hidden||!$('spot').hidden||HELP.doing||e.ctrlKey||e.metaKey||e.altKey||(e.target.closest&&e.target.closest('input,textarea,select,button,summary')))return;
    const k=e.key.toLowerCase(),step=d=>{v.currentTime=Math.max(0,Math.min(CB.total,v.currentTime+d))};
    if(k===' '){v.paused?v.play().catch(()=>{}):v.pause()}else if(k==='arrowleft')step(e.shiftKey?-5:-1);else if(k==='arrowright')step(e.shiftKey?5:1)
    else if(k===',')step(-.1);else if(k==='.')step(.1);else if(k==='c')cbCut(v.currentTime);else if(k==='delete'||k==='backspace')cbRemove(CB.sel);else return;
    e.preventDefault()});
}
cbInit();

