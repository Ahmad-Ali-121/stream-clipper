/* ---------- one clip opened as an editor: the same card, shown over the page with its sections as tabs ---------- */
let openKey='';const edTab=new Map();
function edGo(key,name){
  const el=$(domId(key));if(!el)return;const panes=[...el.querySelectorAll('details.pane')];
  if(!panes.some(d=>d.dataset.tab===name))name='text';edTab.set(key,name);
  for(const d of panes){if(d.dataset.tab!==name)for(const o of d.querySelectorAll('video'))o.pause();d.open=d.dataset.tab===name}
  for(const b of el.querySelectorAll('.edtabs button'))b.classList.toggle('on',b.dataset.tab===name);
  if(name==='trim')initTrim(key);if(name==='captions')initWords(key);
  if(name==='trim')redrawSoon()}
/* A sound wave drawn while its box was hidden has no width. Drawing again once it shows puts it there. */
function redrawSoon(){requestAnimationFrame(()=>window.dispatchEvent(new Event('resize')))}
function openClip(key,tabName){
  const el=$(domId(key));if(!el||(el._c&&el._c.broken))return;
  if(el._c&&el._c.binned){toast('This clip is in the bin. Press Bring back to use it again.');return}
  if(curPage!=='clips')go('clips');if(openKey&&openKey!==key)closeClip();
  openKey=key;el.classList.add('open');document.body.classList.add('editing');el.scrollTop=0;
  const v=el.querySelector('.vid video');if(v){v.setAttribute('controls','');if(!v.dataset.begun){v.dataset.begun='1';v.currentTime=0}}
  for(const o of document.querySelectorAll('#clips video'))if(o!==v)o.pause();
  edGo(key,tabName||edTab.get(key)||'text')}
function closeClip(decided){
  const key=openKey, el=key&&$(domId(key));openKey='';document.body.classList.remove('editing');if(!el)return;
  el.classList.remove('open');
  for(const o of el.querySelectorAll('video'))o.pause();
  const v=el.querySelector('.vid video');if(v)v.removeAttribute('controls');
  for(const d of el.querySelectorAll('details.pane'))d.open=false;
  if(!decided&&el.dataset.dirty==='1')save(key);   /* what was typed is not lost by going back */
  if(cur)cur.classList.remove('cur');cur=el;el.classList.add('cur')}
$('clips').addEventListener('click',e=>{
  const v=e.target.closest&&e.target.closest('.vid video');if(!v)return;const el=v.closest('.clip');if(!el||el.classList.contains('open'))return;
  playTile(v);
  if(cur)cur.classList.remove('cur');cur=el;el.classList.add('cur')});
/* A tile shows a frame from 1.5 s in so it is not black; the first play still starts at the beginning. One clip plays at a time. */
function playTile(v){
  for(const o of document.querySelectorAll('#clips video'))if(o!==v)o.pause();
  if(v.paused){if(!v.dataset.begun){v.dataset.begun='1';v.currentTime=0}v.play().catch(()=>{})}else v.pause()}
$('clips').addEventListener('dblclick',e=>{const el=e.target.closest&&e.target.closest('.clip');if(el&&el._c&&!el.classList.contains('open')&&e.target.closest('.vid'))openClip(el._c.key)});
setInterval(()=>{const t=$('lang-sum').textContent;for(const m of document.querySelectorAll('.lang-mirror'))if(m.textContent!==t)m.textContent=t},1500);
$('scope').textContent=__TITLE__;
if(HAS_PANEL){for(const id of ['m-sh','m-sm','m-ss','m-eh','m-em','m-es'])$(id).addEventListener('input',ownHint);ownHint()}
if(HAS_PANEL)poll();else document.body.classList.add('nopanel');
try{$('z-pick').value=localStorage.getItem('zones')||''}catch(e){}
try{const a=JSON.parse(localStorage.getItem('arrange')||'{}');if(['new','score','old'].includes(a.sort))$('s-sort').value=a.sort;if(a.how)$('s-how').value=a.how;if(a.when)$('s-when').value=a.when}catch(e){}
setZones();
