/* ---------- captions: edit the words ---------- */
async function initWords(key){
  const el=$(domId(key)), box=el.querySelector('.words'), c=known.find(x=>x.key===key);
  if(!box||box.dataset.ready||!c)return; box.dataset.ready='1';
  let words;try{const r=await fetch('/api/clip/'+key+'/words');if(!r.ok){box.textContent='The captions could not be read: '+await r.text();return}words=await r.json()}catch(e){box.textContent='The captions could not be read ('+e+').';return}
  el._words=words; const base=Number(c.fetch_start_s)||0, a=(c.cut_start_s??c.start_s)-base-0.5, b=(c.cut_end_s??c.end_s)-base+0.5;
  box.innerHTML=words.map((w,i)=>(w.start>=a&&w.start<=b)?'<input type="text" data-i="'+i+'" value="'+esc(w.word)+'" size="'+Math.max(2,String(w.word).length)+'" aria-label="caption word">':'').join('')
    ||'<span class="help">No words were heard in this part of the clip.</span>';
}
async function subFile(inp,key){
  const f=inp.files[0];inp.value='';if(!f)return;
  if(!confirm('Replace this clip\'s captions with the subtitles in '+f.name+'?'))return;
  let r;try{r=await fetch('/api/clip/'+key+'/captions-import',{method:'POST',body:await subText(f)})}catch(e){toast('The program is not answering: '+e,true);return}
  if(!r.ok){toast('The subtitle file was not used: '+await r.text(),true);return}
  const d=await r.json(), el=$(domId(key));if(document.activeElement)document.activeElement.blur();if(el){el.dataset.dirty='';el.dataset.wdirty='';el.dataset.m='';el._words=null}
  toast(d.lines+' subtitle lines are now this clip\'s captions. The draft is made again when you press Make videos.');loadClips();
}
/* A subtitle file's text, whatever it was saved as: "Unicode" (UTF-16) from older Notepad, UTF-8, or the old Windows letters. */
async function subText(f){
  const b=new Uint8Array(await f.arrayBuffer());
  if(b[0]===0xFF&&b[1]===0xFE)return new TextDecoder('utf-16le').decode(b.subarray(2));
  if(b[0]===0xFE&&b[1]===0xFF)return new TextDecoder('utf-16be').decode(b.subarray(2));
  try{return new TextDecoder('utf-8',{fatal:true}).decode(b)}catch(e){return new TextDecoder('windows-1252').decode(b)}
}
async function sendWords(key){
  const el=$(domId(key)); if(!el||!el._words)return true;
  for(const inp of el.querySelectorAll('.words input'))el._words[+inp.dataset.i].word=inp.value;
  let r;try{r=await fetch('/api/clip/'+key+'/words',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({words:el._words})})}catch(e){toast('The program is not answering: '+e,true);return false}
  if(!r.ok){toast('Captions not saved: '+await r.text(),true);return false}
  el.dataset.wdirty='';return true;
}
async function saveWords(key){
  const el=$(domId(key)); if(!el._words){toast('Open the captions first.',true);return}
  el.dataset.wdirty='1';
  if(await save(key))  /* saves the caption words and anything else you typed on this card, so nothing is thrown away */
    toast('Captions saved. The draft is made again when you press Make videos, or use "Make B preview".');
}

