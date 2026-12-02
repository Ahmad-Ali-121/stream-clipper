/* ---------- the setup guide: what this computer still needs, one step per screen ---------- */
const SU={at:-1,skipped:new Set(),fastUntil:0,timer:0,wait:''};
function suDraw(s){
  const g=(s&&s.setup)||{}, steps=g.steps||[], flag=$('n-setup-flag'), left=(g.required_left||[]).length;
  /* The guide never opens by itself, and nothing is downloaded until a step's own button is pressed (Ahmad, 2026-11-27).
     While something the program needs is missing, the menu entry turns into a warning that says how many steps are left;
     with only optional steps left it shows their number quietly. */
  const nb=$('n-setup'), names=(g.required_left||[]).map(id=>(steps.find(x=>x.id===id)||{}).title||id).join(', ');
  const opt=g.finished?0:steps.filter(x=>x.optional&&x.state==='todo'&&!(g.skipped||[]).includes(x.id)).length;
  nb.classList.toggle('attn',left>0);nb.querySelector('use').setAttribute('href',left?'#i-warn':'#i-check');
  flag.textContent=left?left+' to do':(opt?String(opt):'');flag.dataset.n=left||opt;
  nb.title=left?'Needed before clips can be made: '+names+'. Open this page and press the button of each step. Nothing is downloaded before you press.'
    :(opt?opt+' optional step'+(opt>1?'s':'')+' not done yet. ':'')+'Install what the program needs and sign in, one step at a time';
  if(curPage!=='setup')return;
  const box=$('su-body');
  /* before the program has answered there is nothing to say yet: never "This computer is ready" on no evidence */
  if(!steps.length){const w='<div class="card"><div class="body"><h2 class="sutitle">Checking this computer…</h2><p class="suwhat">'+(g.problem?'The setup steps could not be checked: '+esc(g.problem):'This takes a few seconds.')+'</p></div></div>';
    if(box._h!==w){box._h=w;box.innerHTML=w}return}
  if(SU.wait){const w=steps.find(x=>x.id===SU.wait);if(!w||w.state==='done'){SU.wait='';SU.fastUntil=0}}   /* what was waited for has happened: no more asking every few seconds */
  const n=steps.length; if(SU.at<0)SU.at=steps.findIndex(x=>x.state!=='done');if(SU.at<0||SU.at>n)SU.at=n;
  const at=SU.at, m=(s.health||{}).maint||{}, running=!!m.running;
  let h='<div class="suprog" aria-label="Steps">'+steps.map((x,i)=>'<button class="'+(i===at?'on ':'')+(x.state==='done'?'ok':'')+'" onclick="suGo('+i+')" title="'+esc(x.title)+(x.state==='done'?': done':'')+'">'+(i+1)+'</button>').join('')
    +'<button class="'+(at===n?'on':'')+'" onclick="suGo('+n+')">Finish</button></div>';
  if(g.problem)h+='<div class="cliperr" style="white-space:normal">The setup steps could not be checked: '+esc(g.problem)+'</div>';
  if(at<n){
    const x=steps[at], done=x.state==='done', signin=x.actions.some(a=>a.do==='signin');
    h+='<div class="card"><div class="body"><div class="sukick">Step '+(at+1)+' of '+n+(x.optional?' · optional, you can skip it':'')+'</div><h2 class="sutitle">'+esc(x.title)+'</h2><p class="suwhat">'+esc(x.what)+'</p>'
      +'<div class="sustate '+x.state+'"><span class="dot"></span><span>'+esc(x.detail)+'</span></div>'
      +(x.actions.length?'<div class="btns">'+x.actions.map(a=>'<button class="btn primary big" data-yours'+(running?' disabled':'')+' onclick="suAct(\''+a.do+'\',\''+a.what+'\')">'+esc(a.label)+'</button>').join('')
         +(signin?'':'<span class="saved">Download: '+esc(x.size)+'</span>')+'</div>':'')
      +(signin?'<p class="help" style="margin-top:10px">A window opens and then your browser. Sign in there with your own account. This program never sees your password. When you are done, come back here: the step turns green by itself.</p>':'')
      +(running?'<div class="bar indet"><i></i></div><div class="pct supct"></div><pre class="log sulog"></pre>':'')
      +'</div></div>'
      +'<div class="btns sunav"><button class="btn"'+(at===0?' disabled':'')+' onclick="suGo('+(at-1)+')">Back</button><span class="sp"></span>'
      +(!done&&x.optional?'<button class="btn" onclick="suSkip(\''+x.id+'\')">Skip this</button>':'')
      +'<button class="btn'+(done?' primary':'')+'"'+(!done&&!x.optional?' disabled title="This step is needed before clips can be made"':'')+' onclick="suGo('+(at+1)+')">Next</button></div>';
  }else{
    h+='<div class="card"><div class="body"><div class="sukick">Finish</div><h2 class="sutitle">'+(left?'Almost there':'This computer is ready')+'</h2>'
      +'<p class="suwhat">'+(left?'The steps marked below are still needed before clips can be made.':'You can change any of this later: Set up stays in the menu.')+'</p><ul class="sulist">'
      +steps.map((x,i)=>'<li><span class="dot" style="background:'+(x.state==='done'?'var(--ok)':(x.optional?'var(--faint)':'var(--bad)'))+'"></span><span><b>'+esc(x.title)+'</b><br><small>'+esc(x.state==='done'?x.detail:(x.optional?'Skipped. '+x.detail:'Still needed. '+x.detail))+'</small></span>'
        +(x.state==='done'?'':'<button class="btn" onclick="suGo('+i+')">Open</button>')+'</li>').join('')+'</ul>'
      +'<div class="btns"><button class="btn primary big" onclick="suFinish()">Start using Stream Clipper</button></div></div></div>'
      +'<div class="btns sunav"><button class="btn" onclick="suGo('+(n-1)+')">Back</button></div>';
  }
  if(box._h!==h){box._h=h;box.innerHTML=h}
  /* the lines of a running install change every second: only their text is replaced, so buttons keep their focus and
     text you are selecting to copy stays selected */
  const lg=box.querySelector('.sulog'), pc=box.querySelector('.supct');
  if(pc){const t=(m.name||'Working')+' · '+((m.step||[])[2]||'working');if(pc.textContent!==t)pc.textContent=t}
  if(lg){const t=(m.lines||[]).slice(-7).join(NL), sel=window.getSelection&&window.getSelection();
    if(lg.textContent!==t&&!(sel&&!sel.isCollapsed&&lg.contains(sel.anchorNode)))lg.textContent=t}
  /* while a sign-in is awaited the tools are asked more often, so the step turns green soon after */
  if(Date.now()<SU.fastUntil&&!SU.timer)SU.timer=setTimeout(async()=>{SU.timer=0;if(curPage==='setup'&&Date.now()<SU.fastUntil){const r=await send('/api/setup/refresh',{});if(!r.error)show(r)}},6000);
}
function suGo(i){SU.at=i;if(last)suDraw(last);window.scrollTo(0,0)}
function suSkip(id){SU.skipped.add(id);suGo(SU.at+1)}
async function suAct(what,thing){
  const step=((last&&last.setup&&last.setup.steps)||[])[SU.at];
  const ok=await act('/api/setup/'+(what==='signin'?'signin':'install'),{what:thing});
  if(ok&&what==='signin'){SU.fastUntil=Date.now()+5*60*1000;toast('A sign-in window opened. Sign in there, then come back here.')}
  if(ok&&what==='install')SU.fastUntil=Date.now()+60*1000;
  if(ok&&step)SU.wait=step.id;
  if(last)suDraw(last)}
async function suRefresh(){const b=$('su-again');b.disabled=true;const r=await send('/api/setup/refresh',{});b.disabled=false;if(r.error){toast(r.error,true);return}show(r);toast('Checked again')}
async function suFinish(){if(await act('/api/setup/finish',{skipped:[...SU.skipped]}))go('new')}   /* a failure has said why, and the guide stays open */
