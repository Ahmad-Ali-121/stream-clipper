/* ---------- the help assistant: ask, and be shown where ---------- */
let HELP={turns:[],map:new Map(),busy:false,tour:null,at:0,el:null,chat:0,said:''};
const HELP_STARTERS=['What does this program do?','How do I make my first clip?','How do I clip a live stream?','What do the scores and small labels on a clip mean?','How do I change how the captions look?','Why is it not working?','What can you do for me?'];
function helpToggle(){const b=$('helpbox');b.hidden=!b.hidden;if(!b.hidden){if(!$('helpmsgs').children.length)helpClear();$('helpq').focus()}}
function helpClear(){HELP.turns=[];HELP.chat++;HELP.busy=false;$('helpsend').disabled=false;$('helpmsgs').innerHTML='<div class="ha">Ask me anything about this program, in English or Roman Urdu. I answer in simple words and can show you where things are. You can also tell me to do something, like "start watching lacy" or "make the captions yellow": I list the steps, and one press on Do it for me does them on the page while you watch. Approving, rejecting and deleting clips are always done by you.'+(last&&last.ai&&last.ai.problem?' <b>Right now AI is not available</b> ('+esc(last.ai.problem)+'), so I answer from the guide and can show where things are, but I cannot press buttons for you.':'')+'</div>'
  +'<div class="hsug">'+HELP_STARTERS.map(q=>'<button type="button" data-q="'+esc(q)+'">'+esc(q)+'</button>').join('')+'</div>'}
/* Where a thing sits, in words: the view, the step-1 tab, the box and any fold-out it is inside. */
function helpWhere(el){
  const out=[], page=el.closest('.page'), part=el.closest('#tab-vod,#tab-own,#view-board,#view-words'), card=el.closest('.card'), clip=el.closest('.clip'), modal=el.closest('.modal');
  if(el.closest('#side'))out.push('menu on the left');
  if(page)out.push('page "'+(PAGE_NAME[Object.keys(PAGES).find(k=>PAGES[k]===page.id)]||page.id)+'"');
  if(part)out.push('tab "'+SUB_NAME[Object.keys(SUBS).find(k=>SUBS[k]===part.id)]+'"');
  if(clip)out.push('on each clip\'s card (this is the first clip\'s)'+(el.closest('.info,.edhead,.frow,.vtabs')?', in its editor (press Edit on the clip)':''));
  if(card&&!clip){let h=card.querySelector('h2');if(!h){let p=card.previousElementSibling;while(p&&!p.matches('.sect'))p=p.previousElementSibling;h=p}if(h&&h.textContent.trim())out.push(h.textContent.trim().replace(/\s+/g,' '))}
  for(let d=el.closest('details');d;d=d.parentElement&&d.parentElement.closest('details')){const s=d.querySelector('summary');if(s&&s!==el&&!s.hidden)out.push((d.classList.contains('pane')?'under the tab "':'inside the fold-out "')+s.textContent.trim().replace(/\s+/g,' ').slice(0,50)+'"')}
  if(modal)out.push(modal.id==='stopbox'?'in the "Stop making videos?" window':'in the box editor window');
  if(el.closest('#drawer'))out.push('in the Activity log panel');
  return out.join(' > ')||'on the page'}
function helpLabel(el){
  let t='';const tag=el.tagName;
  if(tag==='INPUT'||tag==='SELECT'||tag==='TEXTAREA'){
    const lab=(el.id&&document.querySelector('label[for="'+el.id+'"]'))||el.closest('label');
    /* a label that wraps its own control: only the label's words, not the choices inside the control */
    let lt='';if(lab){const c=lab.cloneNode(true);for(const x of c.querySelectorAll('select,input,textarea,button'))x.remove();lt=c.textContent}
    t=lt.trim()||el.getAttribute('aria-label')||el.placeholder||el.name||'';
    if(el.closest('.clip')&&el.previousElementSibling&&el.previousElementSibling.tagName==='LABEL')t=el.previousElementSibling.textContent}
  else t=el.innerText||el.textContent||el.title||el.getAttribute('aria-label')||'';   /* innerText keeps the gaps between a label's parts */
  return t.trim().replace(/\s+/g,' ').slice(0,90)}
/* Everything on the page that can be pressed, chosen or typed into, right now. Built fresh for every question, so new features are covered by themselves. */
function helpTargets(){
  HELP.map=new Map();HELP.meta={};const out=[];let n=0;const firstClip=(openKey&&$(domId(openKey)))||[...document.querySelectorAll('#clips .clip')].find(e=>e.offsetParent!==null)||document.querySelector('#clips .clip');
  const kinds={BUTTON:'button',SELECT:'choice',TEXTAREA:'box',SUMMARY:'fold-out',A:'link',LABEL:'option'};
  for(const el of document.querySelectorAll('button,select,input,textarea,summary,a.btn,label.mode,.pill')){
    if(el.closest('#helpbox,#spot,#toast,#helpbtn')||el.type==='hidden'||el.type==='file')continue;
    const clip=el.closest('.clip');if(clip&&clip!==firstClip)continue;   /* one clip's card stands for all */
    /* likewise one row of a long table stands for all, so long lists cannot push everything else off the list */
    const row=el.closest('#t-rows tr,#cb-rows .cbrow,#tw-picks .cbrow,#tw-parts button,#cb-list button');if(row&&row.previousElementSibling)continue;
    if(el.classList.contains('x')&&!el.title)continue;
    if(el.tagName==='INPUT'&&el.closest('label.mode'))continue;   /* the option around it is listed; listing both would only confuse */
    const label=helpLabel(el);if(!label)continue;
    const key=(el.id&&!clip)?el.id:'k'+(++n);
    if(HELP.map.has(key))continue;
    HELP.map.set(key,el);HELP.meta[key]={label:label,where:helpWhere(el)};
    /* what it holds now and, for a list, its choices: needed to do a step, not only to point at it */
    let now='',choices='';
    if(el.tagName==='SELECT'){now=(el.selectedOptions[0]||{}).textContent||'';choices=[...el.options].filter(o=>!o.disabled).map(o=>o.textContent.trim()).join('; ')}
    else if(el.tagName==='INPUT'&&(el.type==='checkbox'||el.type==='radio'))now=el.checked?'ticked':'not ticked';
    else if(el.tagName==='INPUT'&&(el.type==='range'||el.type==='number')){now=el.value;if(el.min!==''||el.max!=='')choices='a number from '+(el.min||'any')+' to '+(el.max||'any')}
    else if(el.tagName==='INPUT'&&el.type==='color'){now=el.value;choices='a colour written as #rrggbb'}
    else if((el.tagName==='INPUT'&&el.type!=='password')||el.tagName==='TEXTAREA')now=(el.value||'(empty)').slice(0,80);
    else if(el.tagName==='LABEL'&&el.querySelector('input[type=radio]'))now=el.querySelector('input').checked?'chosen':'';
    if(el.disabled)now=(now?now+', ':'')+'switched off right now';
    out.push({key:key,kind:el.tagName==='INPUT'?(el.type==='checkbox'||el.type==='radio'?'tick box':(el.type==='range'?'slider':'box')):(kinds[el.tagName]||'item'),label:label,where:helpWhere(el),now:now,choices:choices,yours:helpYours(el)});
    if(out.length>=400)break}
  return out}
function helpState(){const s=last||{},h=s.health||{};
  return {view:PAGE_NAME[curPage]+(curPage==='new'?' > '+SUB_NAME[curSub]:'')+(openKey?' > one clip open in the editor':''),tab:curTab,watching:s.watching?('yes: '+(s.channels||'')):false,running:!!s.running,finishing:!!s.finishing,
    progress:s.run_progress?(Math.floor(s.run_progress.percent)+'% '+s.run_progress.stage+' '+(s.run_progress.text||'')):'',setup:h.summary?h.summary.text:'',
    ai:s.ai?(s.ai.problem?('not available: '+s.ai.problem):'working')+((s.ai.local||{}).ready?', free local AI ready':''):'',clips:$('p-count').textContent,errors:errShown}}
/* An older answer points at things by the keys it was given. Bring those keys back; a thing whose card was redrawn since
   is found again by its label and place. */
function helpUse(box){
  if(!box._map)return;const fresh=helpTargets(), now=HELP.map, old=new Map(box._map);
  for(const [k,el] of old){if(document.body.contains(el))continue;const m=(box._meta||{})[k];
    const same=m&&fresh.find(t=>t.label===m.label&&t.where===m.where);if(same)old.set(k,now.get(same.key))}
  HELP.map=old}
function helpAdd(cls,html){const d=document.createElement('div');d.className=cls;d.innerHTML=html;$('helpmsgs').appendChild(d);$('helpmsgs').scrollTop=1e9;return d}
async function helpAsk(text){
  const q=(text||val('helpq')).trim();if(!q||HELP.busy)return;
  $('helpq').value='';for(const s of document.querySelectorAll('.hsug'))s.remove();
  helpAdd('hq',esc(q));const wait=helpAdd('ha','Thinking…');HELP.busy=true;$('helpsend').disabled=true;
  const chat=HELP.chat, listed=helpTargets(), map=HELP.map, meta=HELP.meta;
  const r=await send('/api/help',{question:q,history:HELP.turns.slice(-6),targets:listed,state:helpState()});
  if(chat!==HELP.chat)return;   /* "New chat" was pressed while this was on its way: it is not shown and nothing is done */
  HELP.busy=false;$('helpsend').disabled=false;wait.remove();HELP.map=map;HELP.meta=meta;
  if(r.error){helpAdd('ha','<b style="color:var(--bad)">I could not answer:</b> '+esc(r.error));return}
  HELP.turns.push({q:q,a:r.answer+' '+r.steps.map(s=>s.text).join(' ')});
  const id=HELP.turns.length-1, pts=r.steps.filter(s=>s.target&&HELP.map.has(s.target)).length, acts=r.steps.filter(s=>s.act&&HELP.map.has(s.target)).length;
  const box=helpAdd('ha',esc(r.answer)+(r.steps.length?'<ol>'+r.steps.map((s,i)=>'<li data-li="'+i+'">'+esc(s.text)+(s.yours?'<span class="mine">you press this yourself</span>':'')+(s.target&&HELP.map.has(s.target)?'<button class="show" data-step="'+i+'">Show me</button>':'')+'</li>').join('')+'</ol>':'')
    +((pts>1||acts)?'<div class="tour">'+(acts?'<button class="btn primary" data-do="1">Do it for me</button>':'')+(pts>1?'<button class="btn'+(acts?'':' primary')+'" data-tour="1">Show me step by step</button>':'')+'</div>':'')+(r.note?'<small>'+esc(r.note)+'</small>':''));
  box._steps=r.steps;box._map=HELP.map;box._meta=HELP.meta;box._turn=id;
  if((r.follow_ups||[]).length)helpAdd('hsug',r.follow_ups.map(f=>'<button type="button" data-q="'+esc(f)+'">'+esc(f)+'</button>').join(''));
  $('helpmsgs').scrollTop=1e9;$('helpq').focus();
  /* done by itself only while the user is still looking at this chat; otherwise the button is there for them */
  if(r.run&&acts&&!$('helpbox').hidden&&!HELP.el)helpDo(box);
}
/* ---- doing the steps for the user: one at a time, in front of them, with a way to stop ---- */
const pause=ms=>new Promise(r=>setTimeout(r,ms));
/* Presses that are never done for the user, whatever an answer says (the server takes them out as well). */
const HELP_YOURS=/\b(approve|approves|approving|reject|rejects|rejecting|delet\w*|remov\w*|eras\w*|discard\w*|clear\w*|wipe\w*|forget\w*|reset\w*|updat\w*|upgrad\w*|install|installs|installing|reinstall\w*|restart\w*|repair\w*|back to review|back to automatic|take it off)\b/i;
function helpYours(el){const l=helpLabel(el);return !!(el.closest('.clip,#boxes,#stopbox,[data-yours]')||HELP_YOURS.test(l)||/^(×|x|close)$/i.test(l.trim()))}
function helpColour(v){   /* a colour name or code as #rrggbb, or '' when it is not a colour */
  v=String(v).trim();if(/^#[0-9a-f]{6}$/i.test(v))return v.toLowerCase();
  const c=document.createElement('canvas').getContext('2d');c.fillStyle='#000001';c.fillStyle=v;const a=c.fillStyle;c.fillStyle='#000002';c.fillStyle=v;
  return (a===c.fillStyle&&/^#[0-9a-f]{6}$/i.test(a))?a:''}
function helpSet(el,value){   /* put a value into a box, a list or a slider the way a person would: the page's own handlers run */
  if(el.tagName==='SELECT'){
    const want=String(value).trim().toLowerCase(), opts=[...el.options].filter(o=>!o.disabled), text=o=>o.textContent.trim().toLowerCase();
    if(!want)return 'no choice was named';
    /* the exact choice; failing that a start or a part of one, but only when a single choice fits ("5" must not become "15 seconds") */
    let fit=opts.filter(o=>text(o)===want||o.value.toLowerCase()===want);
    if(!fit.length)fit=opts.filter(o=>text(o).startsWith(want));
    if(!fit.length)fit=opts.filter(o=>text(o).includes(want));
    if(!fit.length)return 'that list has no choice called "'+value+'"';
    if(fit.length>1)return '"'+value+'" fits more than one choice of that list ('+fit.slice(0,3).map(o=>o.textContent.trim()).join(', ')+')';
    el.value=fit[0].value}
  else if(el.type==='range'||el.type==='number'){
    const t=String(value).trim();if(!/^-?\d+(\.\d+)?$/.test(t))return '"'+value+'" is not a plain number';
    const n=parseFloat(t);
    if((el.min!==''&&n<+el.min)||(el.max!==''&&n>+el.max))return n+' is outside what that box takes ('+(el.min||'any')+' to '+(el.max||'any')+')';
    el.value=n}
  else if(el.type==='color'){const c=helpColour(value);if(!c)return '"'+value+'" is not a colour I can set';el.value=c}
  else el.value=String(value);
  el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}));return ''}
function helpAct(step,el){   /* returns '' when done, or why it could not be done */
  if(el.disabled)return 'it is switched off right now';
  if(step.act==='type'){if(!/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName)||el.type==='checkbox'||el.type==='radio'||el.type==='password'||el.type==='file')return 'nothing can be typed there';return helpSet(el,step.value)}
  if(step.act==='tick'||step.act==='untick'){
    const box=el.tagName==='INPUT'?el:el.querySelector('input[type=checkbox],input[type=radio]');
    if(!box)return 'it is not a tick box';
    if(box.checked!==(step.act==='tick'))box.click();return ''}
  if(step.act==='press'){
    if(el.tagName==='SUMMARY'&&el.parentElement&&el.parentElement.open)return '';   /* a fold-out that is already open stays open */
    el.click();return ''}
  return 'I do not know how to do that'}
async function helpDo(box){
  if(HELP.doing)return;
  HELP.doing=true;HELP.stop=false;HELP.tour=null;
  const steps=box._steps, done=[];let why='', stoppedAt=-1, yours=-1, waitAt=-1;
  const mark=(i,cls)=>{const li=box.querySelector('[data-li="'+i+'"]');if(li)li.className=cls};
  const before=errShown.join(' || ');
  try{
    helpUse(box);
    for(const b of box.querySelectorAll('[data-do]'))b.remove();
    const can=i=>steps[i].act&&HELP.map.has(steps[i].target), todo=steps.map((s,i)=>i).filter(can);
    for(let n=0;n<steps.length;n++){
      const s=steps[n];
      if(s.yours&&s.target&&HELP.map.has(s.target)){yours=n;break}   /* a decision: from here on it is the user's turn */
      if(!can(n)){
        /* a step that is not an action, in the middle of the actions: something has to happen first (a job to finish, a choice of
           the user's). Carrying on past it would use the page before it is ready, so the run ends here and says so. */
        if(done.length&&todo.some(i=>i>n)){waitAt=n;break}
        continue}
      if(HELP.stop){stoppedAt=n;break}
      const real=HELP.map.get(s.target), shown=helpReveal(real);
      if(!shown||shown!==real){why='it is not on the page right now';stoppedAt=n;break}
      /* the same rule as the server, checked again here on the real thing: decisions and deleting are never done for the user */
      if(helpYours(real)){yours=n;break}
      HELP.el=real;$('spot').hidden=false;$('helpbox').hidden=true;$('spotnext').hidden=true;$('spotdone').textContent='Stop';
      $('spottext').textContent='Doing it for you ('+(todo.indexOf(n)+1)+' of '+todo.length+'): '+s.text;
      real.scrollIntoView({block:'center',behavior:'smooth'});spotPlace();await pause(400);spotPlace();await pause(650);
      if(HELP.stop){stoppedAt=n;break}
      if(!document.body.contains(real)){why='the page redrew that part just now; ask again';stoppedAt=n;break}
      HELP.said='';
      why=helpAct(s,real);
      if(why){stoppedAt=n;break}
      await pause(900);   /* long enough for the page to answer the press */
      if(HELP.said){why='the page answered: '+HELP.said;stoppedAt=n;break}   /* a press the page refused is not a step done */
      mark(n,'did');done.push(s.text);
    }
  }catch(e){why='the page hit a fault of its own ('+e+')';if(stoppedAt<0)stoppedAt=Math.max(0,done.length)}
  finally{$('spot').hidden=true;HELP.el=null;$('spotdone').textContent='Done';$('helpbox').hidden=false}
  try{
    await pause(600);   /* let the page show what the last press led to */
    const after=errShown.join(' || '), bad=stoppedAt>=0||(after&&after!==before);
    let msg=done.length?('Done: '+done.length+' step'+(done.length>1?'s':'')+'.'):'';
    if(stoppedAt>=0){mark(stoppedAt,'fail');msg+=(msg?' ':'')+(HELP.stop&&!why?'Stopped, as you asked. Nothing after that was done.':'I stopped at "'+steps[stoppedAt].text+'" because '+why+'. Nothing after that was done.')}
    if(waitAt>=0)msg+=(msg?' ':'')+'I stopped before "'+steps[waitAt].text+'": that has to happen first, so the steps after it are left for you (or ask me again when it is done).';
    if(after&&after!==before)msg+=' The page now shows a problem: '+errShown[0];
    if(HELP.turns[box._turn])HELP.turns[box._turn].a+=' ['+(msg||'nothing was done')+']';
    if(msg)helpAdd('ha',(bad?'<b style="color:var(--bad)">':'<b>')+esc(msg)+'</b>');
  }finally{HELP.doing=false;$('helpq').focus()}
  if(yours>=0){helpAdd('ha','You must press the next step yourself, so I only show it: '+esc(steps[yours].text));HELP.tour=steps;HELP.at=yours;
    spotShow(steps[yours],steps.slice(yours+1).some(s=>s.target&&HELP.map.has(s.target)))}
}
/* Bring a thing into view: open its view, its tab and every fold-out around it. Returns the thing to highlight (the nearest visible one). */
function helpReveal(el){
  if(!document.body.contains(el))return null;
  const page=el.closest('.page');if(page&&page.hidden)go(Object.keys(PAGES).find(k=>PAGES[k]===page.id));
  const part=el.closest('#tab-vod,#tab-own,#view-board,#view-words');if(part&&part.hidden)sub(Object.keys(SUBS).find(k=>SUBS[k]===part.id));
  if(el.closest('#sortrow'))$('sortrow').hidden=false;
  if(el.closest('#drawer'))actToggle(true);
  const clip=el.closest('.clip');if(clip&&!clip.classList.contains('open')&&clip.offsetParent===null&&filter!=='all')setFilter('all');
  if(clip&&el.closest('.info,.edhead,.frow,.vtabs')&&!clip.classList.contains('open')&&clip._c){const pane=el.closest('details.pane');openClip(clip._c.key,pane?pane.dataset.tab:'text')}
  else if(clip&&clip.classList.contains('open')){const pane=el.closest('details.pane');if(pane&&!pane.open)edGo(clip._c.key,pane.dataset.tab)}
  for(let d=el.closest('details');d;d=d.parentElement&&d.parentElement.closest('details'))if(!d.open&&!d.classList.contains('pane')&&d.querySelector('summary')!==el)d.open=true;
  let show=el;while(show&&show.offsetParent===null&&show.parentElement)show=show.parentElement;   /* hidden right now: point at what holds it */
  return (show===document.body||show===document.documentElement||show.id==='boxes')?null:show}
function view_(n){view(n)}
function spotPlace(){
  const el=HELP.el;if(!el||!document.body.contains(el)){if(!HELP.doing)spotEnd();return}   /* during a run the runner itself notices and says why */
  const r=el.getBoundingClientRect(),p=6,W=innerWidth,H=innerHeight,x=Math.max(0,r.left-p),y=Math.max(0,r.top-p),x2=Math.min(W,r.right+p),y2=Math.min(H,r.bottom+p);
  const set=(id,l,t,w,h)=>{const s=$(id).style;s.left=l+'px';s.top=t+'px';s.width=Math.max(0,w)+'px';s.height=Math.max(0,h)+'px'};
  set('sp-t',0,0,W,y);set('sp-b',0,y2,W,H-y2);set('sp-l',0,y,x,y2-y);set('sp-r',x2,y,W-x2,y2-y);set('spotring',x,y,x2-x,y2-y);
  const tip=$('spottip'),tw=Math.min(340,W-24),below=H-y2>170||y<170;tip.style.width=tw+'px';tip.style.left=Math.max(12,Math.min(W-tw-12,x))+'px';
  tip.style.top=below?(y2+12)+'px':'';tip.style.bottom=below?'':(H-y+12)+'px'}
function spotShow(step,more){
  const el=helpReveal(HELP.map.get(step.target));
  if(!el){toast('That is not on the page right now. It may only appear after an earlier step.',true);if(more)spotNext();return}
  HELP.el=el;$('spot').hidden=false;$('helpbox').hidden=true;
  $('spottext').textContent=step.text+(el!==HELP.map.get(step.target)?' (It is not showing right now, so the area it belongs to is highlighted.)':'');
  $('spotnext').hidden=!more;el.scrollIntoView({block:'center',behavior:'smooth'});
  spotPlace();setTimeout(spotPlace,350);setTimeout(spotPlace,800)}
function spotNext(){const t=HELP.tour;if(!t){spotEnd();return}
  HELP.at++;while(HELP.at<t.length&&!(t[HELP.at].target&&HELP.map.has(t[HELP.at].target)))HELP.at++;
  if(HELP.at>=t.length){spotEnd();return}
  spotShow(t[HELP.at],t.slice(HELP.at+1).some(s=>s.target&&HELP.map.has(s.target)))}
function spotEnd(){if(HELP.doing){HELP.stop=true;return}$('spot').hidden=true;HELP.el=null;HELP.tour=null;$('helpbox').hidden=false;$('helpq').focus()}
function helpInit(){
  $('helpmsgs').addEventListener('click',e=>{
    const q=e.target.closest('[data-q]');if(q){helpAsk(q.dataset.q);return}
    const box=e.target.closest('.ha');if(!box||!box._steps||HELP.doing||HELP.busy)return;
    if(e.target.closest('[data-do]')){helpDo(box);return}
    helpUse(box);
    const one=e.target.closest('[data-step]');if(one){HELP.tour=null;spotShow(box._steps[+one.dataset.step],false);return}
    if(e.target.closest('[data-tour]')){HELP.tour=box._steps;HELP.at=-1;spotNext()}});
  $('spotnext').addEventListener('click',spotNext);$('spotdone').addEventListener('click',spotEnd);
  for(const id of ['sp-t','sp-b','sp-l','sp-r'])$(id).addEventListener('click',spotEnd);
  window.addEventListener('resize',()=>{if(HELP.el)spotPlace()});window.addEventListener('scroll',()=>{if(HELP.el)spotPlace()},true);
  document.addEventListener('keydown',e=>{if(e.key==='Escape'&&(escTop==='spot'||escTop==='help')){if(HELP.el)spotEnd();else if(!$('helpbox').hidden)helpToggle()}});
}
helpInit();

