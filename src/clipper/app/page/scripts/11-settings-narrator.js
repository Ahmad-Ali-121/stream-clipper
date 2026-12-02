/* ---------- the narrator of explainer videos ---------- */
const VOICE={audio:null,seen:''};
function voiceDraw(s){const v=s.voice;if(!v)return;const at=document.activeElement, c=v.check;
  /* the free model has other voices for Hindi and Urdu than for English: the list follows what the narrator speaks */
  if(VOICE.lang!==v.language||!$('v-kokoro').options.length){VOICE.lang=v.language;$('v-kokoro').innerHTML=v.kokoro_voices.map(x=>'<option value="'+esc(x[0])+'">'+esc(x[1])+'</option>').join('')}
  if(at!==$('v-lang'))$('v-lang').value=v.language;
  const ln=$('v-langnote');ln.hidden=v.language==='English';
  if(v.language!=='English')ln.innerHTML='The narrator reads '+(v.language==='Hindi'?'Hindi letters':'Urdu letters')+' only. With AI switched on, the narrator\'s lines of new clips are written that way by themselves; '
    +'for a clip you already have, press <b>Write again with AI</b> or type the line yourself (clip, Versions, What the narrator says). A line in English letters is refused with a message, never spoken wrongly. '
    +'<b>Press Listen</b> to hear whether you like the voice: it was checked by a speech model, not yet by a person.'
    +(v.language==='Urdu'?' Urdu writing leaves out short vowels, so an English word written in Urdu letters can be said a little wrong; Hindi is read more reliably.':'')
    +(v.backend==='elevenlabs'&&v.english_only?' <b style="color:var(--bad)">The ElevenLabs model chosen speaks English only: choose Multilingual v2 below.</b>':'');
  if(at!==$('v-back'))$('v-back').value=v.backend;
  if(at!==$('v-kokoro'))$('v-kokoro').value=v.kokoro_voice;
  if(at!==$('v-speed')){$('v-speed').value=v.speed;$('v-speedv').textContent=v.speed+'×'}
  $('v-local').hidden=v.backend!=='kokoro';$('v-eleven').hidden=v.backend!=='elevenlabs';
  const key=JSON.stringify([c&&c.at,c&&c.ok,v.eleven_model,v.eleven_voice]);
  if(key!==VOICE.seen&&at!==$('v-emodel')&&at!==$('v-evoice')){VOICE.seen=key;
    const ms=(c&&c.ok&&c.models.length?c.models.slice():[]);if(!ms.some(m=>m.id===v.eleven_model))ms.push({id:v.eleven_model,name:v.eleven_model});
    $('v-emodel').innerHTML=ms.map(m=>'<option value="'+esc(m.id)+'">'+esc(m.name)+(c&&c.ok&&m.id===c.best_model?' · recommended':'')+'</option>').join('');$('v-emodel').value=v.eleven_model;
    const vs=(c&&c.ok&&c.voices.length?c.voices.slice():[]);if(!vs.some(x=>x.id===v.eleven_voice))vs.unshift({id:v.eleven_voice,name:'The voice in your settings',about:''});
    $('v-evoice').innerHTML=vs.map(x=>'<option value="'+esc(x.id)+'">'+esc(x.name)+(x.about?' ('+esc(x.about.replace(/_/g,' '))+')':'')+'</option>').join('');$('v-evoice').value=v.eleven_voice}
  $('v-state').innerHTML=!v.key?'<b>No ElevenLabs key is set.</b> Paste your key under Keys on this page and press Save, then press Check ElevenLabs.'
    :!c?'A key is set. Press <b>Check ElevenLabs</b> to see whether it works and to fill the two lists.'
    :c.ok?'<b style="color:var(--ok)">ElevenLabs answers</b> (asked at '+esc(c.at)+').'+(c.left!=null?' Characters left on your plan: '+Number(c.left).toLocaleString()+'.':'')+(c.note?' '+esc(c.note):'')+(c.changed?' '+esc(c.changed):'')
    :'<b style="color:var(--bad)">ElevenLabs cannot be used:</b> '+esc(c.why);
  $('v-help').textContent=v.backend==='elevenlabs'?'Each explainer video uses characters of your ElevenLabs plan, about one for every letter spoken. Listen uses about 60.'+(v.language==='English'?' Speech is in English.':' Speech is in '+v.language+', with a many-language model such as Multilingual v2.')
    :'The free voice costs nothing and works without the internet. Speech is in '+v.language+'.'}
async function voiceCheck(use){if(document.activeElement)document.activeElement.blur();$('b-vcheck').disabled=true;
  const ok=await act('/api/voice/check',{use:!!use});$('b-vcheck').disabled=false;
  if(!ok)poll1();else if(use)toast('The narrator now speaks with ElevenLabs, with the best model it offers. You can change the model and the voice below.')}
function voiceLang(){if(document.activeElement)document.activeElement.blur();act('/api/options',{voice_language:val('v-lang')})}
function voiceBack(){if(val('v-back')==='elevenlabs')voiceCheck(true);else{if(document.activeElement)document.activeElement.blur();act('/api/options',{voice_backend:'kokoro'})}}
async function voiceListen(btn){
  if(last&&last.voice&&last.voice.backend==='elevenlabs'&&!confirm('Listen to the ElevenLabs voice?'+NL+NL+'It uses about 60 characters of your ElevenLabs plan.'))return;
  const was=btn.textContent;btn.disabled=true;btn.textContent='Making the sample…';
  try{const r=await fetch('/api/voice/sample',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
    if(!r.ok)toast('The voice could not be played: '+await r.text(),true);
    else{const u=URL.createObjectURL(await r.blob());if(VOICE.audio)VOICE.audio.pause();VOICE.audio=new Audio(u);VOICE.audio.onended=()=>URL.revokeObjectURL(u);await VOICE.audio.play()}}
  catch(e){toast('The voice could not be played: '+e,true)}
  btn.disabled=false;btn.textContent=was}
function lookForm(){return {font:val('k-font').trim(),font_size:+val('k-size'),outline:+val('k-outline'),max_words:+val('k-words'),text_color:val('k-text').slice(1),active_color:val('k-active').slice(1),
  uppercase:$('k-upper').checked,animation:val('o-anim')}}
function pickLook(){const v=val('o-cap');
  if(v.startsWith('mine:')){const name=v.slice(5),p=(last.caption_profiles||{})[name];if(p)act('/api/options',{caption_look:Object.assign({},p,{name:name})});return}
  if(v)act('/api/options',{caption_preset:v});else{$('lookbox').open=true;$('k-font').focus()}}
function useLook(asProfile){
  const look=lookForm();
  if(asProfile){const name=(prompt('A name for this caption style:',last.caption_preset in (last.caption_profiles||{})?last.caption_preset:'')||'').trim();if(!name)return;
    look.name=name;if(document.activeElement)document.activeElement.blur();act('/api/options',{caption_profile_save:look});return}
  if(document.activeElement)document.activeElement.blur();act('/api/options',{caption_look:look});
}
function delLook(){const name=last.caption_preset;if(!confirm('Delete your saved caption style "'+name+'"? Clips already made keep their look.'))return;
  act('/api/options',{caption_profile_delete:name,caption_preset:'bold'})}
function saveBrand(){if(document.activeElement)document.activeElement.blur();
  act('/api/options',{brand_logo_corner:val('g-corner'),brand_logo_size:val('g-size')/100,brand_logo_opacity:val('g-op')/100,brand_outro_text:val('g-outro'),brand_music_volume:val('g-vol')/100,brand_music_rise_s:+val('g-rise')})}
async function brandFile(inp,kind){
  const f=inp.files[0];inp.value='';if(!f)return;
  try{const r=await fetch('/api/brand/upload?kind='+kind+'&name='+encodeURIComponent(f.name),{method:'POST',body:f});
    if(!r.ok){toast('The file could not be copied: '+await r.text(),true);return}
    show(await r.json());if(curPage==='look')lookSoon();toast(kind==='logo'?'Logo set. It is added to drafts and videos made from now on.':'Music set. It is added to drafts and videos made from now on.')}
  catch(e){toast('The program is not answering: '+e,true)}
}

