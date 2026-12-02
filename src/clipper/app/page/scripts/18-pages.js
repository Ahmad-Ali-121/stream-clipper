/* ---------- pages: one at a time, chosen in the menu on the left ---------- */
const ICON={};for(const n of ['check','x','edit','back'])ICON[n]='<svg class="i" aria-hidden="true"><use href="#i-'+n+'"/></svg>';
const PAGES={new:'page-new',live:'page-live',clips:'view-clips',look:'page-look',track:'view-track',setup:'page-setup',settings:'page-settings'};
const PAGE_NAME={new:'New clips',live:'Live channels',clips:'My clips',look:'Look and branding',track:'Posted and earnings',setup:'Set up',settings:'Settings'};
const SUBS={vod:'tab-vod',own:'tab-own',board:'view-board',words:'view-words'};
const SUB_NAME={vod:'Find the best moments',own:'Pick the part myself',board:'Cutting board',words:'Search what was said'};
let curPage='clips', curSub='vod';
function go(p){
  if(Date.now()-toastAt>600)$('toast').style.display='none';   /* a message belongs to the page it was shown on */
  if(!PAGES[p]||(!HAS_PANEL&&p!=='clips'))p=HAS_PANEL?'new':'clips';
  if(openKey)closeClip();
  for(const o of document.querySelectorAll('#clips video'))o.pause();
  curPage=p;for(const k in PAGES){$(PAGES[k]).hidden=k!==p;const b=$('n-'+k);if(b)b.classList.toggle('on',k===p)}
  if(p!=='new')$('cb-video').pause();if(p==='track')loadTracker();if(p==='look')lookSoon();if(p==='settings')diskDraw();if(p==='new'&&curSub==='board'){loadBoard();redrawSoon()}if(p==='setup'&&last)suDraw(last);
  try{localStorage.setItem('page',p)}catch(e){}
  window.scrollTo(0,0)}
function sub(n){
  if(!SUBS[n])n='vod';curSub=n;if(n==='vod'||n==='own')curTab=n;
  for(const k in SUBS){$(SUBS[k]).hidden=k!==n;$((k==='board'||k==='words'?'v-':'t-')+k).className=k===n?'on':''}
  $('videos-wrap').style.display=(n==='vod'||n==='own')?'':'none';
  if(n!=='board')$('cb-video').pause();if(n==='board'){loadBoard();redrawSoon()}}
function actToggle(open){const d=$('drawer'), was=d.hidden;d.hidden=open===undefined?!d.hidden:!open;
  if(was&&!d.hidden)for(const p of d.querySelectorAll('pre.log'))p.scrollTop=p.scrollHeight}
/* The videos there are clips of, newest first, on the first page: one click shows that video's clips. */
function drawVideos(clips){
  const by=new Map();
  for(const c of clips){const id=String(c.key).split('/')[0], g=by.get(id)||{who:c.channel||c.stream_title||'Your video',title:c.channel?(c.stream_title||''):'',n:{},t:0};
    const p=place(c);g.n[p]=(g.n[p]||0)+1;g.id=id;g.t=Math.max(g.t,Number(c.made_at)||0);by.set(id,g)}
  const list=[...by.values()].sort((x,y)=>y.t-x.t).slice(0,12);
  const html=list.map(g=>'<button data-vid="'+esc(g.id)+'" onclick="pickVideo(this.dataset.vid)"><b>'+esc(g.who)+'</b><span>'+esc(g.title||'\u00a0')+'</span>'
    +(g.n.candidate?'<i class="tag new">'+g.n.candidate+' to review</i>':'')+(g.n.approved?'<i class="tag">'+g.n.approved+' approved</i>':'')+(g.n.done?'<i class="tag ok">'+g.n.done+' done</i>':'')+'</button>').join('');
  const box=$('videos');if(box._h!==html){box._h=html;box.innerHTML=html}
  $('videos-wrap').hidden=!list.length}
function pickVideo(id){
  const mine=known.filter(c=>String(c.key).split('/')[0]===id), has=p=>mine.some(c=>place(c)===p);
  go('clips');onlyVid=id;$('s-who').value='';$('s-how').value='';$('s-when').value='';$('s-find').value='';
  setFilter(has('candidate')?'candidate':has('approved')?'approved':'all')}
