/* ---------- select several clips and do one thing to all of them ---------- */
const SEL=new Set(), BULK={busy:false,stop:false};let SELECTING=false;
function selDraw(){const have=new Set(known.map(c=>c.key));for(const k of [...SEL])if(!have.has(k))SEL.delete(k);
  $('bulk-n').textContent=SEL.size+' selected';$('bulkbar').hidden=!SELECTING;$('clips').classList.toggle('selecting',SELECTING);
  $('b-select').classList.toggle('on',SELECTING);$('b-select').textContent=SELECTING?'Selecting…':'Select several'}
function selMode(on){if(BULK.busy)return;SELECTING=on===undefined?!SELECTING:!!on;if(!SELECTING)selNone();
  if(SELECTING)$('bulk-note').textContent='Press a clip to tick it. Then choose what to do with the ticked clips.';selDraw()}
function selSet(key,on){if(on)SEL.add(key);else SEL.delete(key);selDraw()}
function selBoxes(){for(const el of document.querySelectorAll('#clips .clip')){const b=el.querySelector('.pk input');if(b&&el._c)b.checked=SEL.has(el._c.key)}}
function selAll(){for(const el of document.querySelectorAll('#clips .clip'))if(el.offsetParent!==null&&el._c&&!el._c.broken)SEL.add(el._c.key);selBoxes();selDraw()}
function selNone(){SEL.clear();selBoxes();selDraw()}
/* in selecting mode a press anywhere on a tile's picture ticks it, instead of playing the video */
$('clips').addEventListener('click',e=>{
  if(!SELECTING)return;const card=e.target.closest('.clip');
  if(!card||card.classList.contains('open')||!card._c||card._c.broken||e.target.closest('.pk,.tile'))return;
  e.preventDefault();e.stopPropagation();selSet(card._c.key,!SEL.has(card._c.key));selBoxes()},true);
function bulkMore(){const v=val('bulk-more');if(!v){toast('Choose what to do in the list beside this button first.',true);return}bulk(v).then(()=>{$('bulk-more').value=''})}
async function bulk(what){
  if(BULK.busy)return;
  const keys=[...SEL].filter(k=>known.some(c=>c.key===k&&!c.broken));
  if(!keys.length){toast('Tick the clips first: press a clip to tick it.',true);return}
  const A={approve:{say:'approved',body:{status:'approved'},leaves:1},reject:{say:'rejected',body:{status:'rejected'},leaves:1},
    review:{say:'put back under To review',body:{status:'candidate',held:false},leaves:1},pending:{say:'moved to Pending',body:{status:'candidate',held:true},leaves:1},
    b_on:{say:'set to get a version B',body:{ab:true}},b_off:{say:'set to get no version B',body:{ab:false}},
    x_on:{say:'set to get an explainer version',body:{explainer:true}},x_off:{say:'set to get no explainer version',body:{explainer:false}},
    whole:{say:'changed to show the whole picture',url:'/framing',body:{layout:'blur',game:[0,0,1,1]},slow:1},
    auto:{say:'set back to the automatic picture',url:'/framing',body:{auto:true,keep:true},slow:1},
    del:{say:'moved to the bin',url:'/delete',body:{},leaves:1}}[what];
  if(!A)return;const n=keys.length, cl=n===1?'clip':'clips';
  if(what==='del'&&!confirm('Move '+(n===1?'this clip':'these '+n+' clips')+' to the bin?'+NL+NL+'They wait there for a few days and can be brought back (My clips, Bin). After that they are removed for good.'))return;
  if(A.slow&&!confirm('Change the picture of '+n+' '+cl+'?'+NL+NL+'Each draft is made again. That takes up to a minute for every clip.'))return;
  BULK.busy=true;BULK.stop=false;$('bulk-stop').hidden=n<2;$('bulk-stop').disabled=false;let ok=0;const bad=[];
  for(const b of $('bulkbar').querySelectorAll('button:not(#bulk-stop),select'))b.disabled=true;
  for(let i=0;i<n;i++){
    if(BULK.stop)break;
    $('bulk-note').textContent='Working on clip '+(i+1)+' of '+n+'…'+(A.slow?' (each one takes up to a minute)':'');
    const r=await send('/api/clip/'+keys[i]+(A.url||''),A.body);
    if(r.error)bad.push(r.error);else{ok++;if(A.leaves)SEL.delete(keys[i])}
  }
  const left=n-ok-bad.length;
  BULK.busy=false;$('bulk-stop').hidden=true;for(const b of $('bulkbar').querySelectorAll('button,select'))b.disabled=false;
  for(const el of document.querySelectorAll('#clips .clip'))el.dataset.m='';
  await loadClips();selBoxes();selDraw();
  const msg=ok+' '+(ok===1?'clip':'clips')+' '+A.say+'.'+(left?' Stopped: '+left+' not done.':'')+(bad.length?' '+bad.length+' could not be done. The first reason: '+bad[0]:'');
  $('bulk-note').textContent=msg;toast(msg,bad.length>0)}
/* The program opens where you were last, but never on Set up: that page is only opened by you. */
{let first='clips';try{first=localStorage.getItem('page')||'new'}catch(e){}if(first==='setup')first='new';go(HAS_PANEL?first:'clips');sub('vod')}
clipLoop();
