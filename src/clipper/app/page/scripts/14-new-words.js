/* ---------- transcript: search the words, pick stretches, chatbot parts ---------- */
let TW=null;
async function twGet(){
  const url=val('tw-url').trim(); if(!url){toast('Paste a video link first.',true);return}
  $('tw-get').disabled=true;$('tw-note').innerHTML='<b>Getting the words…</b> a few seconds for a YouTube video.';
  const r=await send('/api/words',{url:url}); $('tw-get').disabled=false;
  if(r.error){$('tw-note').textContent='Not loaded.';toast(r.error,true);return}
  TW={url:r.url,title:r.title,dur:r.duration_s,lines:r.lines,parts:r.parts,a:null,b:null,picks:[]};
  $('tw-note').innerHTML='<b>'+esc(r.title||'Video')+'</b> · '+r.lines.length+' lines from '+esc(r.from)+' · '+clock(r.duration_s)+' long';
  $('tw-body').hidden=false;$('tw-q').value='';
  $('tw-parts').innerHTML=r.parts.map(p=>'<button class="btn" data-part="'+p.n+'">Copy part '+p.n+' <small style="font-weight:400;color:var(--muted)">'+clock(p.start_s)+' to '+clock(p.end_s)+'</small></button>').join('');
  twDraw();
}
function twDraw(){
  if(!TW)return;const q=val('tw-q').trim().toLowerCase(), box=$('tw-lines');
  const hits=[];for(let i=0;i<TW.lines.length&&hits.length<400;i++){const l=TW.lines[i];if(!q||l.text.toLowerCase().includes(q))hits.push(i)}
  const total=q?TW.lines.filter(l=>l.text.toLowerCase().includes(q)).length:TW.lines.length;
  $('tw-count').textContent=q?(total+' line'+(total===1?'':'s')+' with "'+val('tw-q').trim()+'"'+(total>hits.length?', the first '+hits.length+' shown':'')):(total>hits.length?'The first '+hits.length+' of '+total+' lines. Search to narrow it down.':total+' lines.');
  const lo=TW.a, hi=TW.b;
  box.innerHTML=hits.map(i=>{const l=TW.lines[i], inside=lo!=null&&(hi!=null?l.t>=lo&&l.t<hi:l.t===lo);
    let text=esc(l.text);if(q){const at=l.text.toLowerCase().indexOf(q);if(at>=0)text=esc(l.text.slice(0,at))+'<mark>'+esc(l.text.slice(at,at+q.length))+'</mark>'+esc(l.text.slice(at+q.length))}
    return '<div class="twl'+(inside?' on':'')+'" data-i="'+i+'"><b>'+clock(l.t)+'</b><span>'+text+'</span></div>'}).join('')||'<p class="help">Nothing found.</p>';
  const len=lo!=null&&hi!=null?hi-lo:0, bad=len&&(len<8||len>300);
  $('tw-sel').innerHTML=lo==null?'Click a line to mark where a clip starts, then a later line for where it ends.'
    :(hi==null?'Starts at <b>'+clock(lo)+'</b>. Now click the line where it should end.'
      :'From <b>'+clock(lo)+'</b> to <b>'+clock(hi)+'</b> · '+Math.round(len)+' seconds'+(bad?' · <span style="color:var(--bad)">a clip must be 8 seconds to 5 minutes long</span>':''));
  $('tw-add').disabled=!(len&&!bad);
  $('tw-picks').innerHTML=TW.picks.map((p,i)=>'<div class="cbrow"><b>Clip '+(i+1)+'</b><span>'+clock(p[0])+' to '+clock(p[1])+(p[2]?' · '+esc(p[2]):'')+'</span><span>'+Math.round(p[1]-p[0])+' s</span><span></span><button class="btn" data-drop="'+i+'">Remove</button></div>').join('');
  $('tw-make').disabled=!TW.picks.length||cbRunning;$('tw-make').textContent=TW.picks.length>1?'Make these '+TW.picks.length+' clips':'Make this clip';
}
function twAdd(){if(TW.a==null||TW.b==null)return;
  if(TW.picks.some(p=>TW.a<p[1]&&TW.b>p[0])){toast('That part overlaps one you already picked.',true);return}
  TW.picks.push([TW.a,TW.b,'']);TW.picks.sort((x,y)=>x[0]-y[0]);TW.a=TW.b=null;twDraw()}
async function twMake(){
  const r=await send('/api/cut',{source:TW.url,ranges:TW.picks.map(p=>[p[0],p[1]])}); if(r.error){toast(r.error,true);return}
  cbJob='pieces';cbWasRunning=true;show(r);toast('Making '+TW.picks.length+' clip'+(TW.picks.length>1?'s':'')+'. They appear under My clips when they are ready; the Activity log shows the progress.');TW.picks=[];twDraw();
}
async function twAnswers(){
  const r=await send('/api/words/answers',{text:val('tw-ans'),duration_s:TW.dur}); if(r.error){toast(r.error,true);return}
  let added=0;for(const m of r.moments){if(!TW.picks.some(p=>m.start_s<p[1]&&m.end_s>p[0])){TW.picks.push([m.start_s,m.end_s,m.title]);added++}}
  TW.picks.sort((x,y)=>x[0]-y[0]);twDraw();
  toast(added+' moment'+(added===1?'':'s')+' added to your picks.'+(r.skipped.length?' Left out: '+r.skipped.join('; ')+'.':'')+(!r.moments.length&&!r.skipped.length?' No lines like 1:02:30-1:03:15 | title were found.':''),!added);
}
function twInit(){
  $('tw-lines').addEventListener('click',e=>{const row=e.target.closest('.twl');if(!row||!TW)return;const l=TW.lines[+row.dataset.i];
    if(TW.a==null||TW.b!=null||l.e<=TW.a){TW.a=l.t;TW.b=null}else TW.b=l.e;twDraw()});
  $('tw-picks').addEventListener('click',e=>{const b=e.target.closest('[data-drop]');if(b){TW.picks.splice(+b.dataset.drop,1);twDraw()}});
  $('tw-parts').addEventListener('click',async e=>{const b=e.target.closest('[data-part]');if(!b)return;const p=TW.parts.find(x=>x.n===+b.dataset.part);
    try{await navigator.clipboard.writeText(p.prompt);toast('Part '+p.n+' copied ('+p.lines+' lines). Paste it into the chatbot.')}
    catch(err){$('tw-ans').value=p.prompt;toast('Copying is blocked in this browser, so part '+p.n+' was put in the box below: select all of it and copy it from there.',true)}});
}
twInit();

