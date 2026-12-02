/* ---------- tracker ---------- */
function view(n){if(n==='clips'||n==='track')go(n);else{go('new');sub(n)}}
async function send(url,body){
  try{const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body||{})});
    if(!r.ok)return {error:await r.text()}; return await r.json()}
  catch(e){return {error:'The program is not answering: '+e}}
}
let trackerData=null;
async function loadTracker(){
  let d;try{const r=await fetch('/api/tracker');if(!r.ok){toast(await r.text(),true);return}d=await r.json()}catch(e){toast('The program is not answering: '+e,true);return}
  trackerData=d; const t=d.totals, money=n=>'$'+Number(n||0).toFixed(2);
  $('t-totals').innerHTML=[['Posts',t.posts],['Views',Number(t.views).toLocaleString()],['Paid',money(t.payout)],['Rejected',t.rejected]].map(x=>'<div class="card tot"><b>'+x[1]+'</b><span>'+x[0]+'</span></div>').join('')
    +Object.entries(t.campaigns).filter(([n])=>n!=='(no campaign)').map(([n,c])=>'<div class="card tot"><b>'+money(c.payout)+'</b><span>'+esc(n)+': '+c.posts+' post(s), '+Number(c.views).toLocaleString()+' views'+(c.rejected?', '+c.rejected+' rejected':'')+'</span></div>').join('');
  const sel=(list,v)=>list.map(o=>'<option'+(o===v?' selected':'')+'>'+esc(o)+'</option>').join('');
  $('t-rows').innerHTML=d.rows.slice().reverse().map(r=>'<tr data-id="'+r.id+'"><td><b>'+esc(r.channel||'')+'</b><br><span style="color:var(--muted)">'+esc((r.clip||'').split('/').pop())+'<br>'+esc(r.posted_at||'')+'</span></td>'
    +'<td><input data-f="version" value="'+esc(r.version)+'" style="width:86px"></td>'
    +'<td><input data-f="campaign" value="'+esc(r.campaign)+'"></td>'
    +'<td><select data-f="platform">'+sel(d.platforms,r.platform)+'</select></td>'
    +'<td class="link"><input data-f="url" value="'+esc(r.url)+'" placeholder="https://...">'+(r.url?'<br><a href="'+esc(r.url)+'" target="_blank" rel="noopener" style="color:var(--accent);font-size:12px">open</a>':'')+'</td>'
    +'<td><select data-f="status">'+sel(d.statuses,r.status)+'</select></td>'
    +'<td class="num"><input data-f="views" type="number" min="0" value="'+(r.views??'')+'"></td>'
    +'<td class="num"><input data-f="payout" type="number" min="0" step="0.01" value="'+(r.payout??'')+'"></td>'
    +'<td><input data-f="reason" value="'+esc(r.reason||r.notes||'')+'" placeholder="why it was rejected, or a note"></td>'
    +'<td><button class="btn quiet" data-act="trdel" title="Remove this line from Posted and earnings">Remove</button></td></tr>').join('');
  $('t-empty').hidden=d.rows.length>0;
}
document.addEventListener('change',async e=>{
  const f=e.target.dataset&&e.target.dataset.f, tr=e.target.closest&&e.target.closest('#t-rows tr'); if(!f||!tr)return;
  const r=await send('/api/tracker/update',{id:tr.dataset.id,changes:{[f]:e.target.value}});
  if(r.error){toast('Not saved: '+r.error,true);loadTracker();return} toast('Saved');
  /* Redrawing the table drops whatever is being typed in the next box (Tab from Views to Paid): wait until the table is left. */
  const at=document.activeElement;
  if(at&&at!==e.target&&at.closest&&at.closest('#t-rows'))trackerLater=true;else loadTracker();
});
let trackerLater=false;
document.addEventListener('focusout',e=>{
  if(!trackerLater||!e.target.closest||!e.target.closest('#t-rows'))return;
  setTimeout(()=>{const at=document.activeElement;if(trackerLater&&!(at&&at.closest&&at.closest('#t-rows'))){trackerLater=false;loadTracker()}},400);
});
document.addEventListener('click',async e=>{
  const b=e.target.closest&&e.target.closest('[data-act]'); if(!b)return;
  if(b.dataset.act==='trdel'){if(!confirm('Remove this line from Posted and earnings? The post itself is not changed.'))return;
    const r=await send('/api/tracker/delete',{id:b.closest('tr').dataset.id}); if(r.error)toast(r.error,true); loadTracker(); return}
  if(b.dataset.act==='log'){const key=b.dataset.key, el=$(domId(key)), c=known.find(x=>x.key===key)||{}, g=n=>el.querySelector('[name='+n+']').value;
    const body={clip:key,channel:c.channel||'',title:c.title||'',platform:g('t_platform'),version:g('t_version'),url:g('t_url'),campaign:g('t_campaign')};
    let r=await send('/api/tracker/add',body);
    if(r.error&&/already logged/.test(r.error)){if(!confirm(r.error+String.fromCharCode(10,10)+'Add it anyway?'))return; r=await send('/api/tracker/add',Object.assign(body,{allow_duplicate:true}))}
    if(r.error){toast('Not added: '+r.error,true);return}
    el.querySelector('[name=t_url]').value=''; toast('Added. See it under Posted and earnings.')}
});
async function refreshViews(){const b=$('b-views');b.disabled=true;b.textContent='Reading views…';
  const r=await send('/api/tracker/refresh');b.disabled=false;b.textContent='Refresh views';
  if(r.error){toast(r.error,true);return}
  toast(r.updated+' view count(s) updated'+(r.problems.length?'. Could not read '+r.problems.length+': '+r.problems[0]:''),r.problems.length>0&&r.updated===0);loadTracker()}

