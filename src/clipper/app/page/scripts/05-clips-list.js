/* ---------- order and filters ---------- */
function isNew(c){return c.status==='candidate'&&!c.held&&c.made_at&&Date.now()/1000-c.made_at<3600}
function madeText(t){if(!t)return '';const d=new Date(t*1000), age=(Date.now()-d)/60000, hm=String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0');
  if(age<1)return 'made just now';if(age<60)return 'made '+Math.round(age)+' min ago';
  const day=x=>new Date(x.getFullYear(),x.getMonth(),x.getDate()).getTime(), diff=Math.round((day(new Date())-day(d))/864e5);
  if(diff===0)return 'made today '+hm;if(diff===1)return 'made yesterday '+hm;
  return 'made '+d.getDate()+' '+['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][d.getMonth()]+' '+hm}
let onlyVid='';   /* set by a click on one of "Your videos": only that video's clips, until Clear filters */
function arrangeNow(){return {sort:val('s-sort'),who:val('s-who'),how:val('s-how'),when:val('s-when'),find:val('s-find').trim().toLowerCase(),vid:onlyVid}}
function setArrange(){try{const a=arrangeNow();delete a.vid;localStorage.setItem('arrange',JSON.stringify(a))}catch(e){} loadClips()}
function clearArrange(){onlyVid='';$('s-who').value='';$('s-how').value='';$('s-when').value='';$('s-find').value='';setArrange()}
function fits(c,a){
  if(a.vid&&String(c.key).split('/')[0]!==a.vid)return false;
  if(a.who&&(c.channel||c.stream_title||'Your video')!==a.who)return false;
  if(a.how&&!(String(c.trigger||'chat').split('+').includes(a.how)||(a.how==='ai'&&c.ai_pick)||(a.how==='said'&&c.said>=5)))return false;
  if(a.when&&!(c.made_at&&Date.now()/1000-c.made_at<a.when*3600))return false;
  if(a.find&&![c.transcript,c.hook,c.hook_b,c.title,c.channel,c.stream_title,c.notes].some(t=>String(t||'').toLowerCase().includes(a.find)))return false;
  return true}
/* Clips in the order chosen. Parts of one video you cut yourself stay together and in their own order. */
function arrange(clips,a){
  const out=clips.slice();
  if(a.sort==='score')out.sort((x,y)=>y.points-x.points||y.made_at-x.made_at);
  else{const dir=a.sort==='old'?1:-1;out.sort((x,y)=>{
    if(x.parts&&y.parts&&x.key.split('/')[0]===y.key.split('/')[0]&&Math.abs(x.made_at-y.made_at)<600)return x.part-y.part;
    return dir*(x.made_at-y.made_at)||y.points-x.points})}
  return out}
async function loadClips(){
  /* Answers can arrive out of order: a refresh that started before you approved a clip may come back after
     the newer one. Only the answer to the most recent request is used; older ones are dropped. */
  const turn=++loadTurn;
  let clips;try{const r=await fetch('/api/clips');
    if(!r.ok){const why=await r.text();if(why!==clipsWhy){clipsWhy=why;toast('The clip list could not be loaded: '+why,true)}return}
    clips=await r.json();clipsWhy='';if(!HAS_PANEL)setErr('')}
  catch(e){if(!HAS_PANEL)setErr('THE PROGRAM IS NOT ANSWERING. It has stopped or crashed: look at the terminal window (the text window that opened with the program); the reason is printed there.');return}  /* with the panel, the status check reports it */
  if(turn!==loadTurn)return;
  const a=arrangeNow();
  clips=arrange(clips,a);
  known=clips;
  /* the streamers there are, for the filter */
  const names=[...new Set(clips.map(c=>c.channel||c.stream_title||'Your video'))].sort(), who=$('s-who');
  if(who.dataset.sig!==names.join('|')){who.dataset.sig=names.join('|');const keep=who.value;
    who.innerHTML='<option value="">All</option>'+names.map(n=>'<option value="'+esc(n)+'">'+esc(n)+'</option>').join('');who.value=names.includes(keep)?keep:''}
  const box=$('clips'), want=new Set(clips.map(c=>domId(c.key)));
  for(const el of [...box.children])if(!want.has(el.id)){if(el.classList.contains('open')){closeClip(true);toast('The clip you had open is no longer there.',true)}el.remove()}
  let prev=null;
  for(const c of clips){
    let el=$(domId(c.key));
    if(!el){el=document.createElement('div');el.className='card clip';el.id=domId(c.key);el.dataset.status=place(c);el.dataset.m=sig(c);el._c=c;el.innerHTML=cardHtml(c);
      el.addEventListener('input',e=>{if(String(e.target.name||'').startsWith('t_'))return;
        if(e.target.closest&&e.target.closest('.words'))el.dataset.wdirty='1';el.dataset.dirty='1';const s=el.querySelector('.acts .saved');s.textContent='Unsaved changes';s.className='saved warn'});
      if(prev)prev.after(el);else box.prepend(el)}
    else if(sig(c)!==el.dataset.m&&!busy(el)){el.dataset.status=place(c);el.dataset.m=sig(c);el._c=c;el.innerHTML=cardHtml(c)}
    /* the clock on the card moves on without redrawing the card (a redraw would close fold-outs and rewind the video) */
    const w2=el.querySelector('.when2'), nt=el.querySelector('.newtag');if(w2)w2.textContent=madeText(c.made_at);if(nt)nt.hidden=!isNew(c);
    el.hidden=!fits(c,a)&&!busy(el);   /* a card you are typing in or watching is never hidden under you */
    prev=el;
  }
  /* Put the cards in the chosen order. A card that is playing or being typed in is not moved under you: next time. */
  const order=clips.map(c=>domId(c.key)), have=[...box.children].map(e=>e.id);
  if(order.join()!==have.join()&&![...box.children].some(busy))for(const id of order)box.appendChild($(id));
  if(a.vid&&!clips.some(c=>String(c.key).split('/')[0]===a.vid)){onlyVid='';a.vid=''}   /* that video's clips are all gone */
  const shownNow=clips.filter(c=>fits(c,a)), filtering=!!(a.who||a.how||a.when||a.find||a.vid);
  const one=a.vid&&clips.find(c=>String(c.key).split('/')[0]===a.vid);
  $('s-clear').hidden=!filtering;if(a.who||a.how||a.when||a.vid)$('sortrow').hidden=false;
  $('s-count').textContent=filtering?(one?'Only one video ('+String(one.stream_title||one.channel||'your video').slice(0,40)+'): ':'')+shownNow.length+' of '+clips.length+' clips'+(one?'. Clear filters shows all.':' match'):'';
  drawFilters(clips,shownNow);
}
async function save(key,extra){
  const el=$(domId(key)), g=n=>el.querySelector('[name='+n+']');
  if(!el){toast('That clip is not on the page any more.',true);return false}
  const all={hook:g('hook').value,hook_b:g('hook_b').value,intro:g('intro').value,intro_b:g('intro_b').value,explainer:g('explainer').checked,simple:g('simple').checked,ab:g('ab').checked,cover_avoid:g('t_cover_avoid').value.trim(),
    title:g('title').value,title_b:g('title_b').value,description:g('description').value,tags:g('tags').value,
    layout:g('layout').value,disclosure:g('disclosure').checked,cut_start_s:parseFloat(g('cut_start_s').value),cut_end_s:parseFloat(g('cut_end_s').value)};
  /* What the card showed when it was drawn. A field you did not touch is not sent: the card may be older than the clip
     (text written by AI since), and sending it all would put the old text back as if you had typed it. */
  const c=el._c||{}, was={hook:c.hook||'',hook_b:c.hook_b||'',intro:c.intro||'',intro_b:c.intro_b||'',explainer:!!c.explainer,simple:c.simple!==false,ab:c.ab!==false,cover_avoid:c.cover_avoid||'',title:c.title||'',title_b:c.title_b||'',
    description:c.description||'',tags:(c.tags||[]).join(' '),layout:c.layout||'',disclosure:!!c.disclosure,cut_start_s:Number(c.cut_start_s??c.start_s),cut_end_s:Number(c.cut_end_s??c.end_s)};
  const body={};for(const k in all)if(all[k]!==was[k])body[k]=all[k];
  if(('cut_start_s' in body)!==('cut_end_s' in body)){body.cut_start_s=all.cut_start_s;body.cut_end_s=all.cut_end_s}
  Object.assign(body,extra||{});
  if(el.dataset.wdirty==='1'&&!(await sendWords(key)))return false;  /* caption words you edited are saved with the rest */
  loadTurn++;
  let r;try{r=await fetch('/api/clip/'+key,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})}catch(e){toast('The program is not answering: '+e,true);return false}
  if(!r.ok){toast('Not saved: '+await r.text(),true);return false}
  const s=await r.json();
  el.dataset.dirty='';el.dataset.wdirty='';el.dataset.m='';  /* redraw from the saved state on the next load */
  if(document.activeElement)document.activeElement.blur();
  const v=el.querySelector('video');if(v)v.pause();
  if(extra&&extra.status&&el.classList.contains('open'))closeClip(true);   /* decided: back to the list */
  toast(extra&&extra.held?'Moved to Pending':(extra&&extra.status?({approved:'Approved',rejected:'Rejected',candidate:'Moved back to review'}[s.status]):'Saved'));
  loadClips();
  return true;
}
async function rewrite(key,btn){
  const el=$(domId(key));
  if(el.dataset.dirty==='1'&&!confirm('You have unsaved changes on this clip. Text you typed and saved is kept; unsaved typing is lost. Continue?'))return;
  btn.disabled=true;btn.textContent='Writing…';
  let r;try{r=await fetch('/api/clip/'+key+'/rewrite',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'})}catch(e){toast('The program is not answering: '+e,true);btn.disabled=false;btn.textContent='Write text with AI';return}
  if(!r.ok){toast(await r.text(),true);btn.disabled=false;btn.textContent='Write text with AI';return}
  el.dataset.dirty='';el.dataset.m='';if(document.activeElement)document.activeElement.blur();const v=el.querySelector('video');if(v)v.pause();
  toast('Text written by AI');loadClips();
}
async function post(url){
  try{const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
    if(!r.ok){toast(await r.text(),true);return null} return await r.json()}
  catch(e){toast('The program is not answering: '+e,true);return null}
}
async function delClip(key,forever){
  const c=known.find(x=>x.key===key)||{}, gone=!!(forever||c.broken||c.binned);
  /* a clip goes to the bin first, where it waits a few days and can be brought back; only from there (or when its record is damaged) is it deleted for good */
  if(gone&&!confirm('Delete this clip'+(c.channel?' of '+c.channel:'')+' forever?'+NL+NL+'Its draft and downloaded video are removed and cannot be brought back. Finished videos you already made stay in the ready folder.'))return;
  const r=await send('/api/clip/'+key+'/delete',{forever:gone}); if(r.error){toast(r.error,true);return}
  const el=$(domId(key)); if(el){if(openKey===key)closeClip(true);if(r.binned)el.dataset.m='';else el.remove()}
  toast(r.binned?'Moved to the bin. You can bring it back for '+r.days+' days: My clips, Bin.':'Clip deleted for good'+(r.mb?' ('+r.mb+' MB freed)':'')); loadClips();
}
/* ---- try again: a clip whose download failed is fetched and drafted once more ---- */
async function redo(keys){
  if(!keys.length)return;
  if(document.activeElement)document.activeElement.blur();
  const r=await send('/api/redo',{keys:keys}); if(r.error){toast(r.error,true);return}
  show(r);for(const k of keys){const el=$(domId(k));if(el)el.dataset.m=''}
  /* another job is working: the clips wait for their turn and are started by the program when that job ends */
  if(r.queued!==undefined){
    toast(r.queued?(r.queued===1?'This clip waits for its turn':r.queued+' clips wait for their turn')+': another job is working right now, and the program tries '+(r.queued===1?'it':'them')+' again by itself as soon as that job ends. You do not need to press anything.'+(r.redo_waiting>r.queued?' ('+r.redo_waiting+' clips are waiting in all.)':'')
      :(keys.length===1?'This clip is already being tried again, or waits for its turn.':'These clips are already being tried again, or wait for their turn.')+' Nothing more to press.');
    clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('toast').style.display='none',9000);  /* long enough to read */
    loadClips();return}
  toast(keys.length===1?'Trying this clip again. It takes a minute or two; its video appears here when it is ready.':'Trying '+keys.length+' clips again, one after another. Each takes a minute or two; their videos appear here as they get ready.');
  loadClips();
}
function redoAll(){redo(known.filter(c=>c.error&&!c.video&&!c.binned&&c.status!=='rejected'&&(filter==='all'||place(c)===filter)).map(c=>c.key))}
async function restoreClip(key){
  const r=await send('/api/clip/'+key+'/restore',{}); if(r.error){toast(r.error,true);return}
  /* The button just pressed has the keyboard's attention, and a tile that has it is left alone by the redraw: the tile
     stayed in the Bin list, with its buttons, after the clip had gone back. Hidden at once; the next look draws it where it is. */
  if(document.activeElement)document.activeElement.blur();
  const el=$(domId(key)); if(el){el.dataset.m='';el.dataset.status='';el.style.display='none'}
  toast('Brought back from the bin.'); loadClips();
}
async function delRejected(n){
  if(!confirm('Move all '+n+' rejected clip'+(n>1?'s':'')+' to the bin?'+NL+NL+'They wait there for a few days and can be brought back (My clips, Bin). After that they are removed for good.'))return;
  const r=await post('/api/clips/delete-rejected'); if(!r)return;
  toast(r.deleted+' clip'+(r.deleted===1?'':'s')+' deleted ('+r.mb+' MB freed)'+(r.busy?'. '+r.busy+' could not be deleted because a job is still using them; try again when it has ended.':''),r.busy>0); loadClips();
}
/* The list of things the person never wants in a ChatGPT thumbnail: saved with its own button, never lost to a redraw while typing. */
let avoidDirty=false;
document.addEventListener('input',e=>{if(e.target&&e.target.id==='o-avoid')avoidDirty=true});
async function saveAvoid(){
  if(await act('/api/options',{thumbnail_avoid:$('o-avoid').value})){avoidDirty=false;toast($('o-avoid').value.trim()?'Saved. ChatGPT thumbnails made from now on leave these out.':'Saved. The list is empty now.')}
}
/* A thumbnail for one clip: from the clip (free), by ChatGPT on its own, from your description, or taken off again. */
const coverAvoid=new Map();   /* what is typed in a clip's not-wanted box, kept while the card is redrawn */
async function makeCover(key,how,btn){
  const el=$(domId(key)); if(!el)return;
  const text=el.querySelector('[name=t_cover]').value.trim();
  if(how==='prompt'&&!text){toast('Describe the picture first, or press "Let ChatGPT make it".',true);return}
  if(how==='none'&&!confirm('Remove this clip\'s thumbnail? A copy already beside a finished video stays there.'))return;
  const box=btn.closest('details'), was=btn.textContent;
  for(const b of box.querySelectorAll('button'))b.disabled=true;
  btn.textContent=how==='frame'?'Making…':(how==='none'?'Removing…':'ChatGPT is drawing… one to three minutes');
  let r;try{r=await fetch('/api/clip/'+key+'/cover',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({how:how,prompt:text,avoid:el.querySelector('[name=t_cover_avoid]').value})})}
  catch(e){toast('The program is not answering: '+e,true);for(const b of box.querySelectorAll('button'))b.disabled=false;btn.textContent=was;return}
  const bad=r.ok?'':await r.text();
  coverOpen.add(key); if(document.activeElement)document.activeElement.blur(); el.dataset.m='';
  for(const b of box.querySelectorAll('button'))b.disabled=false; btn.textContent=was;   /* the card may not be redrawn at once (unsaved typing, a playing video) */
  if(bad)toast('The thumbnail was not made: '+bad,true);
  else{toast(how==='none'?'Thumbnail removed':'Thumbnail made');if(how!=='prompt')coverText.delete(key)}
  loadClips();
}
async function holdApproved(n){
  if(!confirm('Move all '+n+' approved clip'+(n>1?'s':'')+' to Pending?'+NL+NL+'They are not made into videos until you approve them again. Nothing is deleted, and they are kept apart from To review.'))return;
  const r=await post('/api/clips/hold-approved'); if(!r)return;
  for(const el of $('clips').children)el.dataset.m='';
  const stuck=r.stuck||[];
  toast(r.moved+' clip'+(r.moved===1?'':'s')+' moved to Pending'+(stuck.length?'. '+stuck.length+' could not be moved: '+stuck[0]:''),stuck.length>0); loadClips();
}
/* The videos of one approved clip, without the others. */
async function makeOne(key,again){
  const el=$(domId(key));
  if(again&&!confirm('Make this finished clip\'s videos again?'+NL+NL+'Its files in the videos folder are replaced. If you changed the caption look or the opening effects since, it is made again with the new ones.'))return;
  if(el&&el.dataset.dirty==='1'){toast('This clip has unsaved changes. Press Save changes first, then make its videos.',true);return}
  if(document.activeElement)document.activeElement.blur();   /* a focused button would keep the card from being redrawn when it is done */
  const inEditor=openKey===key;
  if(await act('/api/finish',{only:key})&&inEditor&&openKey===key){closeClip();toast('Making this clip\'s videos. The progress is at the top of My clips.')}
}
/* Stop making videos: the person chooses between not stopping, after this video, and now. */
function stopText(s){const fp=s.finish_progress||{};
  $('stop-what').textContent=(fp.total?'Video '+Math.min(fp.total,fp.done+1)+' of '+fp.total+' is being made'+(fp.now?': '+fp.now:'')+'. '+Math.max(0,fp.total-fp.done-1)+' more wait after it.':'The first video is being started.')
    +(s.finish_stopping==='after'?' It is already set to stop after this video.':'');
  $('stop-after').disabled=s.finish_stopping==='after'}
function stopAsk(open){if(open){if(!last.finishing){toast('No videos are being made right now.',true);return}stopText(last)}$('stopbox').hidden=!open;if(open)$('stop-cancel').focus()}
async function finishStop(how){$('stopbox').hidden=true;
  if(await act('/api/finish/stop',{how:how}))toast(how==='now'?'Stopping now. Videos already made are kept.':'It stops after the video being made.')}
async function openReady(){const r=await send('/api/ready/open');if(r.error)toast(r.error,true)}
/* What Esc closes is decided before any handler runs, so one press never closes two things. */
let escTop='';
window.addEventListener('keydown',e=>{if(e.key==='Escape')escTop=!$('stopbox').hidden?'stop':!$('boxes').hidden?'boxes':!$('spot').hidden?'spot':!$('helpbox').hidden?'help':!$('drawer').hidden?'drawer':openKey?'clip':''},true);
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&escTop==='stop')stopAsk(false)});
async function clearErr(key){if(await post('/api/clip/'+key+'/clear-error')){const el=$(domId(key));if(document.activeElement)document.activeElement.blur();if(el)el.dataset.m='';loadClips()}}
function showCover(key,btn){const el=$(domId(key)),v=el.querySelector('.vid video'),c=known.find(x=>x.key===key)||{};
  v.pause();v.removeAttribute('src');v.poster='/media/'+key+'/cover.jpg?v='+((c.cover||{}).mtime||0);v.load();
  for(const b of btn.parentElement.children)b.classList.toggle('on',b===btn)}
function showVid(key,name,btn){const el=$(domId(key)),v=el.querySelector('.vid video');const c=known.find(x=>x.key===key)||{};
  v.removeAttribute('poster');v.src='/media/'+key+'/'+name+'?v='+c.mtime;for(const b of btn.parentElement.children)b.classList.toggle('on',b===btn);v.play().catch(()=>{})}
async function makeB(key,btn){btn.disabled=true;btn.textContent='Making B…';
  if(await post('/api/clip/'+key+'/render-b')){const el=$(domId(key));if(document.activeElement)document.activeElement.blur();if(el)el.dataset.m='';toast('Version B is ready');loadClips()}else{btn.disabled=false;btn.textContent='Make B preview'}}

/* Clips with a long request running (key -> what is being done). It is drawn on the card, so the note and the
   switched-off buttons survive the card being redrawn, and a second press on the same clip is refused. */
const WORK=new Map();
function workStart(key,text){
  if(WORK.has(key)){toast('Wait a moment: '+WORK.get(key),true);return false}
  WORK.set(key,text);
  const el=$(domId(key));if(el){for(const b of el.querySelectorAll('.frow button,.wrow button'))b.disabled=true;for(const n of el.querySelectorAll('.frow span,.wrow span'))n.textContent=text}
  return true}
/* The request is over. What was typed on the card meanwhile is saved, not thrown away; otherwise the card is drawn again. */
async function workEnd(key){
  WORK.delete(key);
  const el=$(domId(key));
  if(el&&el.dataset.dirty==='1'&&await save(key))return;
  if(el){if(el.dataset.dirty!=='1'){if(el.contains(document.activeElement))document.activeElement.blur();el.dataset.m=''}
    else for(const b of el.querySelectorAll('.frow button,.wrow button'))b.disabled=false}   /* the save was refused: the card stays as typed, usable again */
  await loadClips()}
/* The picture of one clip, in one click: automatic framing, or the whole stream picture on a blurred copy of itself. */
async function quickFrame(key,mode,btn){
  if(btn.classList.contains('on')&&mode==='whole')return;
  if(WORK.has(key)){toast('Wait a moment: '+WORK.get(key),true);return}
  const card=$(domId(key));
  if(card&&card.dataset.dirty==='1'&&!(await save(key)))return;   /* what was typed is saved first */
  if(!workStart(key,'Making the draft again… up to a minute'))return;
  for(const o of document.querySelectorAll('#clips video'))o.pause();   /* its video file is about to be replaced */
  /* keep: the boxes remembered for this streamer stay; only this clip goes back to what the program chooses */
  const r=await send('/api/clip/'+key+'/framing',mode==='whole'?{layout:'blur',game:[0,0,1,1]}:{auto:true,keep:true});
  await workEnd(key);
  if(r.error)toast((/^the boxes are saved/i.test(r.error)?'':'The picture was not changed: ')+r.error,true);
  else toast(mode==='whole'?'This clip now shows the whole picture, with blur above and below. The draft is made again.':'Back to the automatic picture. The draft is made again.')}
/* More of the stream in front of or behind one clip, so its start or end can be dragged further out. */
async function widen(key,before,after,btn){
  if(WORK.has(key)){toast('Wait a moment: '+WORK.get(key),true);return}
  const card=$(domId(key));
  if(card&&card.dataset.dirty==='1'&&!(await save(key)))return;
  if(!workStart(key,'Downloading more of the stream… a minute or two'))return;
  /* Windows cannot replace a video file that a player still has open */
  {const el=$(domId(key));if(el)for(const v of el.querySelectorAll('video')){v.pause();v.removeAttribute('src');v.load()}}
  const r=await send('/api/clip/'+key+'/widen',{before:before,after:after});
  await workEnd(key);
  if(r.error)toast((/^the seconds were added/i.test(r.error)?'':'No more of the stream was added: ')+r.error,true);
  else toast('Added. The clip itself did not move: drag its start or end into the new part, then press Save changes.')}
