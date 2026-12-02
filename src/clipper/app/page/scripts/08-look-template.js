/* ---------- template, opening text, moment mix, safe zones ---------- */
function drawFrame(s){
  const f=s.frame||{}, tp=$('t-tpl'), bg=$('t-bg');
  if(!tp.options.length&&f.templates){tp.innerHTML=Object.entries(f.templates).map(([k,t])=>'<option value="'+k+'">'+esc(t)+'</option>').join('');
    bg.innerHTML=Object.entries(f.backgrounds).map(([k,t])=>'<option value="'+k+'">'+esc(t)+'</option>').join('');
    $('r-mix').innerHTML=(s.moment_mixes||[]).map(k=>'<option value="'+k+'">'+({balanced:'Balanced: a bit of everything',action:'Action: loud, fast, shouted',dialogue:'Dialogue: stories, jokes, what is said'}[k]||k)+'</option>').join('')}
  if(!$('tplbox').contains(document.activeElement)){tp.value=f.template||'none';bg.value=f.card_bg||'blur';$('t-c1').value=hex(f.card_color||'151225');$('t-c2').value=hex(f.card_color2||'FF3D8B');
    $('t-name').value=f.post_name||'';$('t-handle').value=f.post_handle||'';$('t-hook').value=s.hook_seconds||3;$('t-hookv').textContent=Math.round(s.hook_seconds||3)}
  const t=tp.value, b=bg.value;
  $('t-card').hidden=t!=='card';$('t-post').hidden=!t.startsWith('xpost');$('t-cols').hidden=!(b==='color'||b==='gradient');$('t-c2w').hidden=b!=='gradient';$('t-img').hidden=b!=='image';
  $('t-imgname').textContent=f.card_image_name?'In use: '+f.card_image_name:'No image chosen';
  if(document.activeElement!==$('r-mix'))$('r-mix').value=s.moment_mix||'balanced';
  const b2=s.brand||{};if(!$('brandbox').contains(document.activeElement)){$('g-rise').value=Math.round(b2.music_rise_s||0);$('g-risev').textContent=Math.round(b2.music_rise_s||0)}
}
function saveFrame(){if(document.activeElement)document.activeElement.blur();
  act('/api/options',{template:val('t-tpl'),card_bg:val('t-bg'),card_color:val('t-c1').slice(1),card_color2:val('t-c2').slice(1),post_name:val('t-name'),post_handle:val('t-handle')})}
/* Where each app covers the video with its own buttons and text. Shown over the previews only; never in the video. */
const ZONES={tiktok:{top:8,bottom:22,right:15},reels:{top:10,bottom:24,right:14},shorts:{top:8,bottom:20,right:13}};
function setZones(){const z=val('z-pick');try{localStorage.setItem('zones',z)}catch(e){}
  const c=$('clips');c.dataset.zones=z;const k=ZONES[z];
  if(k){c.style.setProperty('--zt',k.top+'%');c.style.setProperty('--zb',k.bottom+'%');c.style.setProperty('--zr',k.right+'%')}}
async function remakeAll(key){
  if(!confirm('Make the drafts of every unfinished clip of this video again, with the caption style, template, logo and music chosen now?'+NL+NL+'This takes about half a minute per clip. Their text, start and end, and boxes are kept.'))return;
  const r=await send('/api/clip/'+key+'/remake-all'); if(r.error){toast(r.error,true);return}
  toast(r.clips+' draft'+(r.clips===1?' is':'s are')+' being made again. Each card updates when its draft is ready.');
}

