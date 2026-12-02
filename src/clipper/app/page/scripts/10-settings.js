/* ---------- Settings: which speech model writes the captions ---------- */
function modelDraw(s){const sel=$('l-model');if(!s.speech_model)return;
  if(document.activeElement!==sel){if(![...sel.options].some(o=>o.value===s.speech_model))sel.insertAdjacentHTML('beforeend','<option value="'+esc(s.speech_model)+'">'+esc(s.speech_model)+' (set in the settings file)</option>');sel.value=s.speech_model}
  $('l-modelnote').innerHTML=s.speech_model_there?'This speech model is on this computer.'
    :'<b style="color:var(--warn)">This speech model is not on this computer yet.</b> Open <b>Set up</b>, go to the Captions step and press <b>Download and try it</b>. Until then no clips can be made.'}
function saveModel(){if(document.activeElement)document.activeElement.blur();act('/api/options',{speech_model:val('l-model')})}
/* ---------- Settings: keys of paid services, and disk space ---------- */
function keysDraw(s){const k=s.keys||{};
  for(const n of ['claude','elevenlabs','groq']){const st=$('keyst-'+n);st.textContent=k[n]?'· a key is saved':'· no key';st.style.color=k[n]?'var(--ok)':'';$('keyrm-'+n).hidden=!k[n]}
  const c=s.cleanup||{};if(document.activeElement!==$('cl-rej'))$('cl-rej').value=String(c.rejected_days??14);if(document.activeElement!==$('cl-fin'))$('cl-fin').value=String(c.finished_days||0)}
/* the key goes straight to the program on this computer; the box is emptied at once and the key is never drawn on the page again */
async function saveKey(n,remove){const inp=$('key-'+n), v=remove?'':inp.value.trim();
  if(!remove&&!v){toast('Paste the key into the box first.',true);inp.focus();return}
  if(remove&&!confirm('Remove this key from this computer?'))return;
  if(document.activeElement)document.activeElement.blur();
  const ok=await act('/api/keys/save',{name:n,value:v});inp.value='';
  if(ok)toast(remove?'The key was removed from this computer.':'Key saved on this computer. '+(n==='elevenlabs'?'Press Check ElevenLabs under Narrator voice to try it.':n==='claude'?'Press Check again under AI to try it.':''))}
function mbText(mb){return mb>=1000?(mb/1000).toFixed(1)+' GB':Math.round(mb)+' MB'}
async function diskDraw(){let d;try{const r=await fetch('/api/disk');if(!r.ok){$('disk-now').textContent='The space could not be counted: '+await r.text();return}d=await r.json()}catch(e){$('disk-now').textContent='The space could not be counted: '+e;return}
  $('disk-now').textContent='Downloads and drafts take '+mbText(d.work)+' on this computer, finished videos '+mbText(d.ready)+'. Clearing rejected clips would free '+mbText(d.rejected)
    +(d.finished?', clearing finished clips\' downloads '+mbText(d.finished):'')+'. The bin holds '+mbText(d.bin)+' (kept '+d.bin_days+' days).'}
async function cleanNow(what){
  if(what==='bin'&&!confirm('Empty the bin now?'+NL+NL+'Every clip in it is removed for good.'))return;
  if(what==='rejected'&&!confirm('Clear the downloads and drafts of every rejected clip now?'+NL+NL+'The clips stay in the Rejected list, but they cannot be played or brought back to review any more.'))return;
  const r=await send('/api/clean',{what:what});if(r.error){toast(r.error,true);return}
  show(r);toast(r.cleaned||'Done.');if(curPage==='settings')diskDraw();for(const el of document.querySelectorAll('#clips .clip'))el.dataset.m='';loadClips()}
