/* ---------- your own clip ---------- */
function hms(p){return (+val(p+'h')||0)*3600+(+val(p+'m')||0)*60+(+val(p+'s')||0)}
function ownHint(){
  const mode=val('m-split'), toEnd=$('m-toend').checked, a=hms('m-s'), b=hms('m-e'), len=b-a;
  $('m-count').hidden=mode!=='count'; $('m-secs').hidden=mode!=='secs'; $('m-labelrow').hidden=mode==='one';
  for(const id of ['m-eh','m-em','m-es'])$(id).disabled=toEnd;
  $('b-own').textContent=mode==='one'?'Make the clip':'Make the parts';
  let t='';
  if(ownOver())t='Minutes and seconds go from 0 to 59. For 1 minute 39 seconds, put 1 in the minutes box and 39 in the seconds box.';
  else if(toEnd)t=mode==='one'?'One clip from the start time to the end of the video.':'From the start time to the end of the video, split into parts.';
  else if(len<=0)t='The end must be after the start.';
  else if(mode==='one')t='One clip, '+Math.round(len)+' seconds long.'+(len>90?' That is long for a short video; think about splitting it into parts.':'');
  else if(mode==='count'){const n=+val('m-parts')||1;t=n+' parts of about '+Math.round(len/n)+' seconds each.'}
  else{const p=+val('m-plen')||50, n=Math.max(1,Math.floor(len/p)), rest=len-n*p;t=(rest>=8?n+1:n)+' parts of '+p+' seconds'+(rest>=8?', the last one '+Math.round(rest)+' seconds.':(rest>0?', the last one a little longer.':'.'))}
  $('m-hint').textContent=t;
  const prob=ownProblem();$('m-timeprob').textContent=prob;$('m-timeprob').hidden=!prob;   /* beside the time boxes, where it is seen at once */
}
/* 99 typed into a seconds box: the browser's own limit only applies to the little arrows */
function ownOver(){return ['m-sm','m-ss'].concat($('m-toend').checked?[]:['m-em','m-es']).some(id=>+val(id)>59||+val(id)<0)}
function ownProblem(){if(ownOver())return 'Minutes and seconds go from 0 to 59. For 1 minute 39 seconds, put 1 in the minutes box and 39 in the seconds box.';
  return (!$('m-toend').checked&&hms('m-e')<=hms('m-s'))?'The end must be after the start.':''}
function makeOwn(){
  const mode=val('m-split'), body={source:val('m-src').trim(),start:hms('m-s'),end:hms('m-e'),to_end:$('m-toend').checked,part_label:$('m-label').checked};
  if(!body.source){toast('Paste a video link, or choose a file, first.',true);return}
  if(ownProblem()){ownHint();toast(ownProblem(),true);return}
  if(mode==='count')body.parts=+val('m-parts'); if(mode==='secs')body.part_seconds=+val('m-plen');
  act('/api/cut',body);
}
async function uploadFile(inp){
  const f=inp.files[0]; if(!f)return; const st=$('m-up'); st.className='saved'; st.textContent='Copying '+f.name+' ('+Math.round(f.size/1e6)+' MB)…';
  /* Sent with a request that reports how much has gone, so the copy shows a percentage. */
  try{const d=await new Promise((ok,bad)=>{const x=new XMLHttpRequest();x.open('POST','/api/upload?name='+encodeURIComponent(f.name));
      x.upload.onprogress=e=>{if(e.lengthComputable)st.textContent='Copying '+f.name+': '+Math.floor(100*e.loaded/e.total)+'% of '+Math.round(f.size/1e6)+' MB'};
      x.onload=()=>{if(x.status===200){try{ok(JSON.parse(x.responseText))}catch(e){bad('the answer could not be read')}}else bad(x.responseText||('error '+x.status))};
      x.onerror=()=>bad('the program is not answering');x.send(f)});
    $('m-src').value=d.path; st.textContent='Ready: '+f.name}
  catch(e){st.textContent='';toast('The file could not be copied: '+e,true)}
  inp.value='';
}
function saveLang(){
  /* Choosing Urdu or Hindi for the first time: write the text in Roman letters too, which is what most people want. */
  if(val('l-speech')!=='en'&&(last.speech_language||'en')==='en'&&val('l-text')==='English'){$('l-text').value=val('l-speech')==='hi'?'Hinglish':'Roman Urdu'}
  act('/api/options',{speech_language:val('l-speech'),caption_script:val('l-script'),text_language:val('l-text'),youtube_captions:val('l-yt')})}
function saveAiOn(){const on=$('a-on').checked;if(document.activeElement)document.activeElement.blur();act('/api/options',{llm_enabled:on})}
function saveAi(){act('/api/options',{llm_backend:val('a-backend'),llm_prefer:val('a-prefer'),llm_fallback:$('a-fallback').checked,llm_model:val('a-model'),ai_model:val('a-stream')})}
async function act2(url){if(await post(url))poll1()}
async function poll1(){try{const r=await fetch('/api/options');if(r.ok)show(await r.json())}catch(e){}}
function saveOpts(){const o={mode:mode(),opening:$('o-opening').checked};o.campaign=val('o-camp');act('/api/options',o)}
async function poll(){
  let s=null;
  try{const r=await fetch('/api/options');if(r.ok)s=await r.json();else setErr('The page could not read the program state: '+r.status+' '+await r.text())}
  catch(e){setErr('THE PROGRAM IS NOT ANSWERING. It has stopped or crashed: look at the terminal window (the text window that opened with the program); the reason is printed there.')}
  /* Drawing is kept apart from fetching: a fault in the page itself must not be reported as the program having stopped. */
  if(s){try{show(s)}catch(e){setErr('THE PAGE HIT A FAULT OF ITS OWN while drawing ('+e+'). The program is still running. Reload the page; if this stays, restart the program and report this line.')}}
  setTimeout(poll,(s&&(s.running||s.finishing||(s.health&&s.health.maint.running)))?1500:5000)}

