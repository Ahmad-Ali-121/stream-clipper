/* ---------- caption looks and branding ---------- */
let lookSeen='';
function hex(c){return '#'+String(c||'FFFFFF').replace('#','')}
function drawLooks(s){
  const pre=s.caption_presets||{}, mine=s.caption_profiles||{}, now=s.caption_now||{}, sel=$('o-cap');
  const sig=JSON.stringify([Object.keys(pre),Object.keys(mine)]);
  if(sig!==sel.dataset.sig){sel.dataset.sig=sig;
    sel.innerHTML=Object.entries(pre).map(([k,p])=>'<option value="'+k+'">'+esc(p.label)+'</option>').join('')
      +Object.keys(mine).map(k=>'<option value="mine:'+esc(k)+'">Your saved style: '+esc(k)+'</option>').join('')+'<option value="">Your own style (set below)</option>';
    $('o-anim').innerHTML=Object.entries(s.caption_animations||{}).map(([k,t])=>'<option value="'+k+'">'+esc(t)+'</option>').join('')}
  const cur=s.caption_preset in pre?s.caption_preset:(s.caption_preset in mine?'mine:'+s.caption_preset:'');
  if(document.activeElement!==sel)sel.value=cur;
  if(document.activeElement!==$('o-anim'))$('o-anim').value=now.animation||'highlight';
  $('k-del').hidden=!(s.caption_preset in mine);
  /* The form follows the style in use, unless you are in the middle of changing it. */
  const key=JSON.stringify(now);
  if(key!==lookSeen&&!$('lookbox').contains(document.activeElement)){lookSeen=key;
    $('k-font').value=now.font||'';fontPick(s,now.font);$('k-size').value=now.font_size||88;$('k-outline').value=now.outline??6;$('k-words').value=now.max_words||3;
    $('k-text').value=hex(now.text_color);$('k-active').value=hex(now.active_color);$('k-upper').checked=!!now.uppercase}
  const cp=$('capprev'), t=now.uppercase?['NO WAY','HE','DID THAT']:['No way','he','did that'];
  const bf=fontOf(s,now.font);if(bf)fontLoad(bf);cp.style.fontFamily='"'+(now.font||'Arial Black')+'",Arial,sans-serif';cp.style.fontWeight=bf&&bf.weight<600?'normal':900;cp.style.webkitTextStroke=Math.max(1,(now.outline||0)/4)+'px #000';cp.style.paintOrder='stroke fill';
  cp.innerHTML='<span style="color:'+hex(now.text_color)+'">'+t[0]+' </span><span style="color:'+hex(now.active_color)+';font-size:112%">'+t[1]+'</span><span style="color:'+hex(now.text_color)+'"> '+t[2]+'</span>';
  const b=s.brand||{};
  if(!$('brandbox').contains(document.activeElement)){$('g-corner').value=b.logo_corner||'top-left';$('g-size').value=Math.round((b.logo_size||.16)*100);$('g-op').value=Math.round((b.logo_opacity||.9)*100);
    $('g-outro').value=b.outro_text||'';$('g-vol').value=Math.round((b.music_volume||0)*100)}
  $('g-logoname').textContent=b.logo_name?'In use: '+b.logo_name:'No logo';$('g-logooff').hidden=!b.logo_name;
  $('g-musicname').textContent=b.music_name?'In use: '+b.music_name:'No music';$('g-musicoff').hidden=!b.music_name;
  posDraw(s);voiceDraw(s);keysDraw(s);modelDraw(s);
}
/* ---------- the fonts that come with the program ---------- */
const FL=new Set();
function fontOf(s,name){const n=String(name||'').toLowerCase();return ((s&&s.fonts)||[]).find(f=>f.family.toLowerCase()===n||f.label.toLowerCase()===n)}
/* the caption sample on the page is drawn in the font itself: it is fetched from the program, once */
function fontLoad(f){if(FL.has(f.family))return;FL.add(f.family);
  try{new FontFace(f.family,'url(/fonts/'+encodeURIComponent(f.file)+')').load().then(x=>document.fonts.add(x)).catch(e=>console.warn('font not shown on the page',f.family,e))}catch(e){}}
function fontPick(s,name){const sel=$('k-pick'),KIND={sans:'Bold and clean',condensed:'Tall and narrow',rounded:'Round and friendly',comic:'Comic',marker:'Hand-written',display:'Showy'};
  if(!sel.options.length){const fs=(s&&s.fonts)||[];
    sel.innerHTML='<option value="">'+(fs.length?'Choose one of the '+fs.length+' fonts…':'No fonts came with this copy')+'</option>'
      +fs.map(f=>'<option value="'+esc(f.family)+'">'+esc(f.label)+(KIND[f.kind]?' · '+KIND[f.kind]:'')+'</option>').join('')}
  const f=fontOf(s,name);sel.value=f?f.family:''}
function pickFont(){const v=val('k-pick');if(!v)return;$('k-font').value=v;useLook()}
/* ---------- where the captions sit ---------- */
function posText(){const up=+val('p-up'),side=+val('p-side');
  $('p-upv').textContent=Math.round(up/1920*100)+'% up from the bottom';
  $('p-sidev').textContent=side===0?'in the middle':Math.round(Math.abs(side)/1080*100)+'% to the '+(side<0?'left':'right')}
function posDraw(s){const p=s.caption_position;if(!p||document.activeElement===$('p-up')||document.activeElement===$('p-side'))return;
  $('p-up').value=p.margin_v;$('p-side').value=p.offset_x||0;posText()}
function savePos(){if(document.activeElement)document.activeElement.blur();act('/api/options',{caption_position:{margin_v:+val('p-up'),offset_x:+val('p-side')}})}
