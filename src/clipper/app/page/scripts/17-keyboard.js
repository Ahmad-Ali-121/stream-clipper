/* ---------- keyboard ---------- */
let cur=null;
function shownCards(){return [...$('clips').children].filter(e=>e.offsetParent!==null)}
function setCur(el){if(cur)cur.classList.remove('cur');cur=el||null;if(cur){cur.classList.add('cur');cur.scrollIntoView({block:'center',behavior:'smooth'})}}
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'){if(escTop==='drawer')actToggle(false);else if(escTop==='clip'&&openKey){closeClip();e.preventDefault()}return}
  if($('view-clips').hidden||!$('boxes').hidden||!$('stopbox').hidden||!$('spot').hidden||!$('helpbox').hidden||HELP.doing)return;   /* words meant for the chat must never approve or reject */
  if(e.ctrlKey||e.metaKey||e.altKey||(e.target.closest&&e.target.closest('input,textarea,select,button,summary,[contenteditable]')))return;
  if(openKey)return;   /* in the editor the keys belong to what is being edited */
  const cards=shownCards(); if(cur&&!cards.includes(cur)){cur.classList.remove('cur');cur=null}
  const i=cards.indexOf(cur), k=e.key.toLowerCase();
  if(k==='j'||k==='arrowdown'){setCur(cards[Math.min(cards.length-1,i+1)]);e.preventDefault()}
  else if(k==='k'||k==='arrowup'){setCur(cards[Math.max(0,i<0?0:i-1)]);e.preventDefault()}
  else if(cur&&(k==='a'||k==='r')){if(e.repeat){e.preventDefault();return}   /* a key held down decides one clip, not every clip after it */
    const key=(cur._c&&cur._c.key)||cur.id.slice(2).replace('--','/'), next=cards[i+1]||cards[i-1]||null;
    if(cur._c&&cur._c.broken){toast('This clip is damaged and cannot be approved or rejected. Press Delete on its tile to remove it.',true);e.preventDefault();return}
    save(key,{status:k==='a'?'approved':'rejected'});setCur(next);e.preventDefault()}
  else if(cur&&(k==='enter'||k==='e')&&cur._c&&!cur._c.broken){openClip(cur._c.key);e.preventDefault()}
  else if(cur&&k===' '){const v=cur.querySelector('.vid video');if(v)playTile(v);e.preventDefault()}
});
async function clipLoop(){try{await loadClips()}catch(e){setErr('THE PAGE HIT A FAULT OF ITS OWN while drawing the clips ('+e+'). The program is still running. Reload the page; if this stays, report this line.')}
  setTimeout(clipLoop,8000)}

