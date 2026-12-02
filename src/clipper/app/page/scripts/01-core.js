"use strict";
const $=id=>document.getElementById(id), val=id=>$(id).value;
const NL=String.fromCharCode(10);
const esc=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const clock=s=>{s=Math.max(0,Math.round(s));const h=Math.floor(s/3600),m=Math.floor(s%3600/60),x=s%60;return h+':'+String(m).padStart(2,'0')+':'+String(x).padStart(2,'0')};
const HAS_PANEL=__HAS_PANEL__, PAGE_STAMP=__STAMP__;
/* Errors in plain words. The tools report faults in their own technical language; this table (kept in clipper/plain.py)
   says for each kind what happened and what to do. The original text is never dropped: it sits under "Technical details". */
const PLAIN=__PLAIN__, PLAIN_RX=PLAIN.rules.map(r=>new RegExp(r[0],'i')), TECH_RX=new RegExp(PLAIN.technical,'i');
function plainOf(msg,onlyTechnical){
  msg=String(msg||''); const i=PLAIN_RX.findIndex(rx=>rx.test(msg)), tech=TECH_RX.test(msg);
  if(!(tech||(i>=0&&!onlyTechnical)))return null;   /* a sentence the program wrote for a person is left as it is */
  const body=msg.replace(/^\s*(\d\d:\d\d:\d\d\s+)?((ERROR|WARNING)\s+[\w.]+:\s*)?((draft|finish|render) failed:\s*)?/i,''), m=/^(.{3,80}?) failed: /i.exec(body);
  return {what:i>=0?PLAIN.rules[i][1]:PLAIN.unknown[0], todo:i>=0?PLAIN.rules[i][2]:PLAIN.unknown[1], step:m?m[1].trim():''};
}
function plainHtml(msg,lead){
  const p=plainOf(msg), head=lead?'<b>'+esc(lead)+'</b> ':'';
  if(!p)return head+esc(msg);
  return head+esc(p.what)+'<br><b>What to do:</b> '+esc(p.todo)+(p.step?'<br><span class="errstep">It happened during: '+esc(p.step)+'</span>':'')
    +'<details class="errtech"><summary>Technical details (for whoever set this up)</summary><div>'+esc(msg)+'</div></details>';
}
const LOG_LEAD='A background job reported a problem. ';
const MODES={chat:['A','Chat only','Makes a clip when the chat suddenly gets very busy. Uses almost no internet.'],
  audio:['B','Chat + sound','Also catches loud moments that the chat missed. Uses about 70 MB of internet an hour for each channel.'],
  video:['C','Chat + picture','Also catches fast action on screen. Uses about 100 MB of internet an hour for each channel.'],
  all:['D','Chat + sound + picture','Uses all three. Uses about 100 MB of internet an hour for each channel.']};
let drawn=false, toastTimer=0, toastAt=0, last={};

let errShown=[]; const errClosed=new Set();
/* The red banner can be closed. Each message is remembered once closed, so it stays closed;
   only a message that was not there before brings the banner back. */
let errHtml='';
function setErr(lines){if(typeof lines==='string')lines=lines?[lines]:[];errShown=lines;
  const open=lines.filter(l=>!errClosed.has(l));
  const html=open.map(l=>'<div class="errline">'+(l.startsWith(LOG_LEAD)?plainHtml(l.slice(LOG_LEAD.length),'A job in the background hit a problem (it is also in the Activity log, in red):'):plainHtml(l))+'</div>').join('');
  if(html!==errHtml){errHtml=html;$('errtext').innerHTML=html}   /* only when it changed: an opened "Technical details" must not snap shut every second */
  $('errbox').style.display=open.length?'block':'none';
  $('b-restart').hidden=!(open.some(l=>l.startsWith('THE PROGRAM NEEDS A RESTART'))&&last.health&&last.health.launcher)}
function closeErr(){for(const l of errShown)errClosed.add(l);$('errbox').style.display='none'}
async function restartNow(){const r=await send('/api/restart');if(r.error){toast(r.error,true);return}
  toast('Restarting… this page reconnects by itself.');setTimeout(()=>location.reload(),6000)}
function toast(msg,err){if(err&&typeof msg==='string'&&/^[a-z]/.test(msg))msg=msg.charAt(0).toUpperCase()+msg.slice(1);toastAt=Date.now();if(err&&typeof HELP!=='undefined')HELP.said=String(msg);const t=$('toast'), p=err?plainOf(msg,true):null;
  if(p)$('toasttext').innerHTML=plainHtml(msg);else $('toasttext').textContent=msg;
  t.className=err?'err':'';t.style.display='block';clearTimeout(toastTimer);
  /* an error stays until it is closed or the page is changed: a message that says what to do must not vanish while it is being read */
  if(!err)toastTimer=setTimeout(()=>t.style.display='none',2500)}
let curTab='vod', tabRunning=false;
function tab(name){if(name==='live'){go('live');return}go('new');sub(name)}
function mode(){return (document.querySelector('[name=o-mode]:checked')||{}).value}
/* A finished file's line ("READY ...He FAILED the jump.mp4"), a clip left for later and ordinary INFO lines are not errors, whatever words a clip's title holds. */
function isBad(l){return !/^(\d\d:\d\d:\d\d )?(READY |INFO |left for later )/.test(l)&&/ERROR|FAILED|NOT MADE|Traceback|Error:|fatal exception|STOPPED BY ITSELF/.test(l)}
function logTo(id,lines){const el=$(id), key=lines.join(NL), sel=window.getSelection&&getSelection();
  if(el._shown===key)return;   /* nothing new: leave it alone */
  /* lines are being selected to copy: redrawing would drop the selection. For half a minute; a selection forgotten there must not freeze the log */
  if(sel&&!sel.isCollapsed&&el.contains(sel.anchorNode)){el._held=el._held||Date.now();if(Date.now()-el._held<30000)return}
  el._held=0;
  el._shown=key;const stick=el.scrollTop+el.clientHeight>=el.scrollHeight-30;el.textContent='';
  for(const l of lines){const d=document.createElement('div');d.textContent=l||' ';if(isBad(l))d.className='lerr';else if(/WARNING/.test(l))d.className='lwarn';el.appendChild(d)}
  if(stick)el.scrollTop=el.scrollHeight}
/* A bar with a real percentage once the job reports one; the moving stripe only until then. */
function setBar(id,active,p){
  const bar=$(id+'-bar'),t=$(id+'-pct');bar.hidden=!active;t.hidden=!active;if(!active)return;
  if(!p){bar.classList.add('indet');bar.firstElementChild.style.width='';t.textContent='Starting…';return}
  bar.classList.remove('indet');bar.firstElementChild.style.width=Math.max(1,Math.min(100,p.percent))+'%';
  const el=p.at-p.started, left=p.percent>=5&&p.percent<100&&el>20?el*(100-p.percent)/p.percent:0;
  t.innerHTML=(p.steps?'':'<b>'+Math.floor(p.percent)+'%</b> · ')+(p.stages>1&&p.stage_no?'Step '+p.stage_no+' of '+p.stages+': ':'')+esc(p.stage)+(p.text?' · '+esc(p.text):'')
    +(left?' · roughly '+(left<90?'a minute':Math.round(left/60)+' minutes')+' left':'');
}
/* A job's newest line, as a person can read it: without the clock and the program part's name in front, without the lines
   of libraries talking to the internet, and with the one slow step (loading the speech model) said in plain words. */
function tidyLine(l){l=l.replace(/^\d\d:\d\d:\d\d (INFO|WARNING|ERROR) [\w.]+: /,'');
  return /loading whisper model/.test(l)?'Loading the speech model (a minute or two the first time)…':l}
function lastLine(lines){for(let i=lines.length-1;i>=0;i--){const l=lines[i];if(l.trim()&&!/ (httpx\w*|urllib3|huggingface_hub|filelock)[\w.]*: /.test(l))return tidyLine(l)}return ''}
function doneNote(s){const l=lastLine(s.run_log);
  return '<b>Done.</b> '+esc(l)+(/draft/.test(l)?' <button class="btn" style="margin-left:8px" onclick="go(\'clips\');setFilter(\'candidate\')">Open My clips</button>':'')}

function show(s){
  last=s;
  /* An older program may be answering (it was updated but not restarted). Draw what it sends without breaking. */
  s.ai=s.ai||{backend:'api',backends:{},model:'',stream_model:'',models:[],problem:'this running program is older than the page; restart it'};
  s.run_log=s.run_log||[]; s.watch_log=s.watch_log||[]; s.finish_log=s.finish_log||[];
  if(!drawn){
    $('o-modes').innerHTML=Object.keys(s.modes).map(k=>{const m=MODES[k]||['?',k,s.modes[k]];
      return '<label class="mode" data-k="'+k+'"><input type="radio" name="o-mode" value="'+k+'" onchange="pickMode()"><b>'+m[0]+'</b><span>'+m[1]+'</span><em>'+m[2]+'</em></label>'}).join('');
    $('o-channels').value=s.channels; drawn=true;
    $('o-camp').innerHTML='<option value="">No campaign</option>'+(s.campaigns||[]).map(c=>'<option value="'+esc(c.id)+'">'+esc(c.name)+(c.problem?' (file has a problem)':'')+'</option>').join('');
    $('o-thumb').innerHTML=Object.entries(s.thumbnails||{off:'Off'}).map(([k,t])=>'<option value="'+k+'">'+esc(t)+'</option>').join('');
    $('o-cap').innerHTML=Object.entries(s.caption_presets||{}).map(([k,p])=>'<option value="'+k+'">'+esc(p.label)+'</option>').join('');
    $('a-backend').innerHTML=Object.entries(s.ai.backends).map(([k,t])=>'<option value="'+k+'">'+esc(t)+'</option>').join('');
    $('a-prefer').innerHTML=Object.entries(s.ai.ways||{}).map(([k,w])=>'<option value="'+k+'">'+esc(w.name)+'</option>').join('');
    const names={'claude-haiku-5-5':'Haiku (fastest, cheapest)','claude-sonnet-5-5':'Sonnet (balanced)','claude-opus-5-5':'Opus (best judgement)','claude-fable-5-2':'Fable (most capable)'};
    const opts=s.ai.models.map(m=>'<option value="'+m+'">'+esc(names[m]||m)+'</option>').join('');
    $('a-model').innerHTML=opts; $('a-stream').innerHTML=opts;
  }
  if(!document.querySelector('#a-backend:focus,#a-model:focus,#a-stream:focus,#a-prefer:focus')){$('a-backend').value=s.ai.backend;$('a-model').value=s.ai.model;$('a-stream').value=s.ai.stream_model;$('a-prefer').value=s.ai.prefer}
  if(document.activeElement!==$('a-on'))$('a-on').checked=s.ai.enabled!==false;
  $('a-fallback').checked=!!s.ai.fallback; $('a-auto').hidden=s.ai.backend!=='auto';
  const ways=s.ai.ways||{};
  $('a-ways').innerHTML=Object.entries(ways).map(([k,w])=>{
    const st=w.missing?['#98a1b0','Not set up',w.missing]:(w.ok===true?['var(--ok)','Works','']:(w.ok===false?['var(--bad)','Does not work',w.problem]:['var(--warn)',s.ai.checking?'Checking…':'Not checked yet','']));
    return '<div style="display:flex;gap:8px;align-items:baseline;font-size:12.5px;padding:3px 0"><span class="dot" style="background:'+st[0]+';flex:none;position:relative;top:-1px"></span><span><b>'+esc(w.name)+'</b>: '+st[1]+(st[2]?'<br><span style="color:var(--muted)">'+esc(st[2])+'</span>':'')+'</span></div>'}).join('');
  const la=s.ai.local||{};
  $('a-local').innerHTML='<b>Free AI on this computer:</b> '+(la.ready?'ready ('+esc(la.model)+'). It writes clip text when Claude cannot be reached. Its text is simpler than what Claude writes. It cannot look at pictures from the clip or read whole streams.'
    :(!la.supported?'not used on this computer ('+esc(la.why||'it cannot run it')+'). Nothing is downloaded for it.'
      :'this computer can run it. Setting it up installs Ollama (a free program that runs AI) and one AI model, about 3 GB in all.'));
  $('b-localai').hidden=!!la.ready||!la.supported; $('b-localai').disabled=!!(s.health&&s.health.maint.running);
  const use=ways[s.ai.using];
  $('a-note').innerHTML=(s.ai.problem?'<b>Claude cannot be used yet:</b> '+esc(s.ai.problem)+'.'
    :'<b>Using now:</b> '+esc(use?use.name:'')+'. '+(s.ai.using==='claude-code'?'Nothing is billed per use, but it counts towards your plan\'s usage limits.':'Each use costs money and is written to the usage log.'))
    +(s.ai.note?'<br><b style="color:var(--warn)">'+esc(s.ai.note)+'</b>':'');
  $('b-aicheck').disabled=!!s.ai.checking; $('b-aicheck').textContent=s.ai.checking?'Checking…':'Check again';
  const r=document.querySelector('[name=o-mode][value='+s.mode+']'); if(r&&!r.checked&&!document.querySelector('[name=o-mode]:focus'))r.checked=true;
  for(const m of document.querySelectorAll('.mode'))m.classList.toggle('on',m.querySelector('input').checked);
  $('o-opening').checked=s.opening;
  if(document.activeElement!==$('o-thumb'))$('o-thumb').value=s.thumbnail||'off';
  $('o-face').checked=s.thumbnail_face!==false;
  if(document.activeElement!==$('o-avoid')&&!avoidDirty)$('o-avoid').value=s.thumbnail_avoid||'';
  $('thumb-sum').textContent=(s.thumbnail_face!==false?'face big and excited':'face not always big')+(s.thumbnail_avoid?' · you have a list of things to leave out':' · no list of things to leave out');
  const gpt=s.chatgpt||{text:'this running program is older than the page; restart it'};
  $('thumb-note').innerHTML=({off:'No thumbnail is made automatically. You can still make one for any clip: press Edit on it and open its <b>Thumbnail</b> tab.',
    frame:'Free, no AI: the sharpest picture from the clip with its opening text in big letters. Saved beside the video with the same name.',
    chatgpt:'ChatGPT looks at still pictures from the clip and draws the thumbnail itself; you write nothing. It takes one to three minutes per clip. The pictures, the title and the words of the clip are sent to OpenAI, and it counts towards your ChatGPT plan.'}[s.thumbnail||'off'])
    +((s.thumbnail==='chatgpt'||gpt.signed_in)?'<br><b>ChatGPT:</b> <span style="color:'+(gpt.signed_in?'var(--ok)':(gpt.checking?'var(--muted)':'var(--bad)'))+'">'+esc(gpt.text)+'</span>':'');
  drawLooks(s);drawFrame(s);
  if(!document.querySelector('#langbox select:focus')){$('l-speech').value=s.speech_language||'en';$('l-script').value=s.caption_script||'roman';$('l-text').value=s.text_language||'English';$('l-yt').value=s.youtube_captions||'auto'}
  $('lang-sum').textContent=({en:'English',ur:'Urdu',hi:'Hindi',auto:'detected automatically'})[s.speech_language||'en']+((s.speech_language||'en')!=='en'?', captions in '+(s.caption_script==='roman'?'Latin letters':'its own letters')+', text in '+(s.text_language||'English'):'');
  if(document.activeElement!==$('o-camp'))$('o-camp').value=s.campaign||'';
  const cc=(s.campaigns||[]).find(c=>c.id===s.campaign);
  $('camp-rules').textContent=cc?(cc.problem?'This campaign file cannot be read: '+cc.problem:'Rules: '+(cc.rules||'none that can be checked automatically')+'.'):'Pick a campaign and the program checks every clip against its rules for length, hashtags and the ad label. Rule files are in the briefs folder.';
  const fp=s.finish_progress||{done:0,total:0,now:''};
  setBar('f',s.finishing,s.finish_percent); setBar('r',s.running,s.run_progress); setBar('m',s.running,s.run_progress); setBar('cb',s.running,s.run_progress);
  const hm=s.health?s.health.maint:null, hs=hm&&hm.step;
  setBar('h',!!(hm&&hm.running),hs?{percent:(hs[0]-.5)/hs[1]*100,stage:hs[2],stage_no:hs[0],stages:hs[1],text:'',at:0,started:0,steps:true}:null);
  const pw=$('p-watch'); pw.className='pill'+(s.watching?' live':''); pw.lastElementChild.textContent=s.watching?'Watching '+(s.channels||'').split(' ').filter(Boolean).join(', '):'Not watching';
  $('b-start').disabled=s.watching; $('b-stop').disabled=!s.watching; $('b-clipnow').disabled=!s.watching;
  if(document.activeElement!==$('o-auto'))$('o-auto').checked=!!s.watch_autostart;
  /* Who is live, and a hype meter of each chat against its own usual pace. */
  const HC={quiet:'var(--muted)','getting busy':'var(--accent)','very busy':'var(--warn)','at its busiest':'var(--bad)'};
  $('w-live').innerHTML=Object.entries(s.live||{}).map(([n,c])=>'<div class="live1"><b>'+esc(n)+'</b>'+(c.live
      ?'<span class="hbar"><i style="width:'+c.percent+'%;background:'+(HC[c.label]||'var(--accent)')+'"></i></span><span title="How busy this chat is right now, compared with its own usual pace in this stream. 100% is the busiest it gets. A clip is made when it suddenly jumps.">'+c.percent+'% · '+esc(c.label)+' · '+c.per_minute+' chat messages a minute'+(c.waiting?' · clip being made':'')+'</span>'
      :'<span style="color:var(--muted)">not live yet; checked every half minute</span>')+'</div>').join('');
  $('w-note').innerHTML=s.watching?'<b>Watching.</b> Drafts appear under My clips as moments happen. '+esc(lastLine(s.watch_log)):(s.watch_problem?'<b>Stopped with a problem.</b> Open the activity log.':'Not watching.');
  logTo('wlog',s.watch_log);
  $('b-run').disabled=s.running; $('b-runstop').disabled=!s.running;
  $('r-note').innerHTML=s.running?'<b>Working…</b> '+esc(lastLine(s.run_log)):(s.run_problem?'<b>It stopped with a problem.</b> Open the activity log.':(s.run_log.length?(/ stopped$/.test(lastLine(s.run_log))?'<b>Stopped by you.</b>':doneNote(s)):'Nothing running.'));
  logTo('rlog',s.run_log);
  const ready=s.finish_log.filter(l=>l.startsWith('READY ')), notMade=s.finish_log.filter(l=>l.startsWith('NOT MADE ')||l.startsWith('FAILED'));
  $('f-note').innerHTML=s.finishing?'<b>Working…</b> '+(fp.total?'clip '+Math.min(fp.total,fp.done+1)+' of '+fp.total+(fp.now?': '+esc(fp.now):''):'starting')+'. The bar above shows how far it is.'
      +(s.finish_stopping==='after'?' <b>Stopping after this video.</b>':(s.finish_stopping==='now'?' <b>Stopping now…</b>':''))
    :(s.finish_log.length?(s.finish_stopped?'<b>Stopped by you.</b> ':'')+(ready.length?'<b>'+ready.length+' video file'+(ready.length>1?'s':'')+' made.</b> ':(s.finish_stopped?'No video was finished before the stop. ':(notMade.length?'':'<b>Nothing to make:</b> no approved clip is waiting for its videos. ')))+(notMade.length?notMade.length+' could not be made. ':'')+(ready.length?'They are in the <b>ready</b> folder inside your data folder; press Open the videos folder.':'')+(s.finish_stopped?(s.finish_left?' '+s.finish_left+' clip'+(s.finish_left>1?'s were':' was')+' not made and '+(s.finish_left>1?'are':'is')+' still under Approved.':' Nothing else was waiting.'):''):'Nothing made yet since the program was started.');
  $('f-ready').innerHTML=ready.map(l=>'<li>'+esc(l.slice(6).split(/[\\/]/).pop())+'</li>').join('')+notMade.map(l=>'<li class="nm">'+esc(l)+'</li>').join('');
  /* How far the making of the videos is, at the top of the page too: it is seen from wherever you are. */
  const pm=$('p-make'), fq=s.finish_percent; pm.hidden=!s.finishing;
  if(s.finishing){pm.firstElementChild.firstElementChild.style.width=(fq?Math.max(2,Math.min(100,fq.percent)):2)+'%';
    pm.lastElementChild.textContent='Making videos '+(fq?Math.floor(fq.percent)+'%':'…')+(fp.total?' · clip '+Math.min(fp.total,fp.done+1)+' of '+fp.total:'')+(s.finish_stopping?' · stopping':'')}
  $('b-finish').disabled=s.finishing; $('b-fstop').disabled=!s.finishing||s.finish_stopping==='now';
  if(!$('stopbox').hidden){if(!s.finishing)stopAsk(false);else stopText(s)}
  logTo('flog',s.finish_log);
  if(s.health)drawHealth(s.health);
  suDraw(s);
  /* The newest red line of EACH log: one log's old error must not hide another log's new one. */
  const lastBad=a=>{a=(a||[]).filter(isBad);return a.length?[a[a.length-1]]:[]};
  const bad=[...new Set([...lastBad(s.watch_log),...lastBad(s.finish_log),...lastBad(s.run_log),...lastBad(s.health&&s.health.maint.lines)])], probs=[s.watch_problem,s.run_problem].filter(Boolean);
  if(s.stamp&&s.stamp!==PAGE_STAMP)probs.unshift('THE PROGRAM NEEDS A RESTART. Its files were updated, but the copy that is running is still the old one, so some buttons will not work. '
    +(s.health&&s.health.launcher?'Press Restart now.':'Close its window (or press Ctrl+C in it), then double-click Stream-Clipper.cmd to start it again.'));
  /* One banner line per distinct error, without counts, so closing it once keeps it closed. */
  setErr(probs.concat(bad.map(l=>LOG_LEAD+l)));
  if(s.running&&!tabRunning&&curTab==='live')tab('vod');
  tabRunning=s.running;
  $('b-own').disabled=s.running; $('b-ownstop').disabled=!s.running;
  $('m-note').innerHTML=s.running?'<b>Working…</b> '+esc(lastLine(s.run_log)):(s.run_problem?'<b>It stopped with a problem.</b> Open the activity log.':(s.run_log.length?(/ stopped$/.test(lastLine(s.run_log))?'<b>Stopped by you.</b>':doneNote(s)):'Nothing running.'));
  logTo('mlog',s.run_log);
  $('b-board').disabled=s.running; $('cb-stop').disabled=!s.running; $('cb-note').innerHTML=$('m-note').innerHTML;
  if(cbRunning!==s.running){cbRunning=s.running;if(CB)cbRows();if(TW)twDraw()}
  /* A job started from this page has ended: go where its result is. */
  if(cbWasRunning&&!s.running&&cbJob){const job=cbJob;cbJob='';
    const here=curPage==='new'&&!openKey;   /* still where the job was started: go on to the next step. Anywhere else: only say so */
    if(!s.run_problem&&job==='range'){CB=null;if(here){view('board');toast('Downloaded. Mark your cuts on the timeline.')}else toast('Downloaded. Open New clips, Cutting board, to mark your cuts.')}
    if(!s.run_problem&&job==='pieces'){if(here){view('clips');setFilter('candidate');toast('Your clips are ready to review.')}else{loadClips();toast('Your clips are ready: My clips, To review.')}}
    if(s.run_problem)toast('It stopped with a problem. The Activity log (bottom of the menu) says why.',true)}
  cbWasRunning=s.running;
}
async function act(url,body){
  try{const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    if(!r.ok){toast(await r.text(),true);return false} show(await r.json());if(curPage==='look')lookSoon();return true}
  catch(e){toast('The program is not answering: '+e,true);return false}
}
