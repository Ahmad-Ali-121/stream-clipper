/* ---------- Look and branding: the preview phone ---------- */
const LK={n:0,busy:false,again:false,which:'open',timer:0,v:''};
function lookSoon(){clearTimeout(LK.timer);LK.timer=setTimeout(lookDraw,900)}
function lookShow(w){LK.which=w;for(const b of $('lk-tabs').children)b.classList.toggle('on',b.dataset.w===w);
  if(LK.v&&!LK.busy){$('lk-img').src='/api/look/preview/'+w+'.jpg?v='+LK.v;$('lk-img').hidden=false;$('lk-empty').textContent=''}}
function lookOther(){LK.n++;lookDraw()}
async function lookDraw(){
  if(curPage!=='look')return;
  if(LK.busy){LK.again=true;return}
  LK.busy=true;$('lk-phone').classList.add('wait');$('lk-empty').textContent='Making the preview… a few seconds';$('lk-other').disabled=true;
  let r;try{const q=await fetch('/api/look/preview?n='+LK.n);r=q.ok?await q.json():{error:await q.text()}}catch(e){r={error:'The program is not answering: '+e}}
  LK.busy=false;$('lk-phone').classList.remove('wait');$('lk-other').disabled=false;
  if(r.error){LK.v='';$('lk-img').hidden=true;if(plainOf(r.error,true))$('lk-empty').innerHTML=plainHtml(r.error);else $('lk-empty').textContent=r.error;$('lk-note').textContent=''}
  else{LK.v=r.v;lookShow(LK.which);$('lk-other').hidden=r.of<2;
    $('lk-note').textContent='Your clip: '+r.title+'. Shown as if it were '+Math.round(r.seconds)+' seconds long, so the end comes quickly.'+(r.has_hook?'':' It has no opening text yet, so an example text is shown.')}
  if(LK.again){LK.again=false;lookDraw()}}
async function localAi(){
  if(!confirm('Set up the free AI on this computer?'+NL+NL+'It installs Ollama (a free program that runs AI models, about 1 GB) and downloads one model (about 2 GB). This takes a while. Progress shows under Setup check.'))return;
  const r=await send('/api/ai/local-setup'); if(r.error){toast(r.error,true);return}
  $('healthbox').open=true; go('settings'); toast('Setting up the free AI on this computer. Watch the progress under Setup check.'); show(r);
}
async function clipNow(){
  const n=+val('w-last'), r=await send('/api/watch/clip-now',{seconds:n});
  if(r.error){toast(r.error,true);return}
  toast('Asked for the last '+n+' seconds. The draft appears at the top of the list in a minute or two.');show(r);
}
function startWatch(){act('/api/watch/start',{channels:val('o-channels'),mode:mode()})}
function pickMode(){for(const m of document.querySelectorAll('.mode'))m.classList.toggle('on',m.querySelector('input').checked);saveOpts()}
const HCOL={ok:'var(--ok)',warn:'var(--warn)',bad:'var(--bad)',todo:'var(--muted)'};
let healthOpened=false;
let HSHOW=false;   /* whether the checks that are fine are listed too */
function drawHealth(h){
  const sm=h.summary, col=sm.bad?'bad':(sm.todo?'todo':(sm.warn?'warn':'ok'));
  /* Only what needs a look is listed at first: a dozen green lines of program names and folders tell a new person nothing.
     The checks that are fine are one line, with a link that shows them. */
  const need=h.items.filter(i=>i.state!=='ok'), fine=h.items.length-need.length;
  $('h-items').innerHTML=(HSHOW?h.items:need).map(i=>'<div class="hrow"><span class="dot" style="background:'+HCOL[i.state]+'"></span><span><b>'+esc(i.name)+'</b></span>'
    +(i.detail?'<small>'+esc(i.detail)+'</small>':'')+(i.fix?'<small class="fix"><b>What to do:</b> '+esc(i.fix)+'</small>':'')+'</div>').join('')
    +(fine?'<div class="hfine"><span class="dot" style="background:'+HCOL.ok+'"></span><span>'+(need.length?fine+' other check'+(fine>1?'s are':' is')+' fine.':'<b>Everything this computer needs is there</b> ('+fine+' checks).')
      +' <a href="#" onclick="HSHOW=!HSHOW;drawHealth(last.health);return false">'+(HSHOW?'Hide them':'Show them')+'</a></span></div>':'');
  $('h-sum').textContent=h.maint.running?h.maint.name+' running…':sm.text;
  const b=$('h-badge'); b.textContent=sm.bad?'!':(sm.todo?'?':'✓'); b.style.background=sm.bad?'var(--bad)':(sm.warn||sm.todo?'var(--surface2)':'var(--ok)'); b.style.color=(sm.bad||col==='ok')?'#fff':'var(--text)';
  const p=$('p-health'); p.querySelector('.dot').style.background=HCOL[col]; p.lastElementChild.textContent=h.maint.running?h.maint.name+'…':(sm.bad?sm.text:(sm.todo?'Setup not fully checked':(sm.warn?'Setup OK, with notes':'Setup OK')));
  if(sm.bad&&!healthOpened){$('healthbox').open=true;healthOpened=true}
  for(const id of ['b-hcheck','b-hrepair','b-hupdate','b-hdoctor'])$(id).disabled=h.maint.running;
  $('b-hdoctor').hidden=!(h.items||[]).some(i=>i.id==='speech'&&i.state==='bad');
  $('b-hupdate').hidden=!h.can_update;
  if(document.activeElement!==$('h-auto'))$('h-auto').checked=!!h.auto_update;
  /* On every page, not only under Settings: a new version is ready (one press takes it), or something this version needs is missing or too old. */
  let later=false;try{later=sessionStorage.getItem('updlater')==='1'}catch(e){}
  const showUpd=h.can_update&&!h.maint.running&&!later;
  $('updbar').hidden=!showUpd;
  if(showUpd)$('updtext').textContent='A new version of Stream Clipper is ready'+(h.behind?' ('+h.behind+' change'+(h.behind>1?'s':'')+')':'')+'. ';
  const needFix=(h.items||[]).filter(i=>i.state==='bad'&&/Repair/.test(i.fix||''));
  $('fixbar').hidden=!needFix.length||h.maint.running||showUpd;   /* an update comes first: it may bring the very thing that is missing */
  if(needFix.length)$('fixtext').textContent='The program needs one more thing before it can work fully: '+needFix.map(i=>i.name.split(' (')[0]).join(', ')+'. ';
  const last=h.maint.lines.length?h.maint.lines[h.maint.lines.length-1]:'';
  $('h-note').hidden=!h.maint.lines.length; $('h-note').innerHTML=(h.maint.running?'<b>'+esc(h.maint.name)+' is running…</b> ':'')+esc(last);
  logTo('hlog',h.maint.lines);
}
async function hAct(url,ask){if(ask&&!confirm(ask))return;act(url,{})}
/* One press for an update: the new version, what it needs, the tools it needs, and a restart. While watching it asks once, stops the watch and starts it again afterwards. */
async function updateNow(){
  const w=!!(last&&last.watching);
  if(!confirm('Update Stream Clipper now?'+NL+NL+'It downloads the newest version and any newer tool that version needs (up to about 50 MB), then restarts by itself. Your clips, settings and keys stay as they are. It takes a few minutes.'
    +(w?NL+NL+'You are watching live channels. Watching is stopped for the update and started again by itself afterwards; moments in those few minutes are missed.':'')))return;
  if(document.activeElement)document.activeElement.blur();
  const r=await send('/api/health/update',{stop_watching:w}); if(r.error){toast(r.error,true);return}
  show(r);toast('Updating. This page reconnects by itself when the program is back.')}
function updLater(){try{sessionStorage.setItem('updlater','1')}catch(e){}$('updbar').hidden=true}
function fixNow(){hAct('/api/health/repair','Fetch what is missing now?'+NL+NL+'It downloads only what this version needs and does not have (up to about 300 MB, usually far less) and takes a few minutes. Stop watching first if you are watching.')}
function saveAutoUpdate(){const on=$('h-auto').checked;if(document.activeElement)document.activeElement.blur();act('/api/options',{auto_update:on})}
