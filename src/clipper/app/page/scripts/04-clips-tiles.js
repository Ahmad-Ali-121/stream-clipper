/* ---------- clips ---------- */
const STATUS_TEXT={candidate:'To review',approved:'Approved, videos not made yet',pending:'Pending: taken back from Approved',done:'Done: videos made',rejected:'Rejected',bin:'In the bin'};
/* Where a clip is listed: an approved clip whose videos are made (and not edited since) is Done. */
function place(c){return c.binned?'bin':(c.made?'done':(c.status==='candidate'&&c.held?'pending':c.status))}
let filter='candidate';
function foundBy(c){const t=String(c.trigger||'chat'), parts=[];
  if(t.includes('chat'))parts.push('Chat '+c.score+'× busier than usual');
  if(t.includes('audio'))parts.push('Loud moment');
  if(t.includes('video'))parts.push('Fast action');
  if(t.includes('said'))parts.push('Excited words');
  else if(c.said>=5)parts.push('Excited words');
  if(t==='ai')parts.push('Found by AI from the speech');
  if(t==='manual')return [c.parts?'Part '+c.part+' of '+c.parts:'Chosen by you'];
  return parts.length?parts:[t]}
const coverText=new Map();   /* a thumbnail description being typed, kept through redraws and failures */
const coverOpen=new Set(), COVER_BY={frame:'Made from the clip',chatgpt:'Drawn by ChatGPT',prompt:'Drawn by ChatGPT from your description'};
function cardHtml(c){
  /* a clip whose own record cannot be read: say so, and offer the one thing that can be done about it */
  if(c.broken&&c.temporary)return '<div class="tile" style="grid-column:1/-1"><div class="cliperr" style="white-space:normal">'+esc(c.error||'')+'</div></div>';
  if(c.broken)return '<div class="tile" style="grid-column:1/-1"><div class="cliperr" style="white-space:normal"><b>This clip is damaged.</b> '+esc(c.error||'')+'</div><div style="margin-top:10px"><button class="btn quiet" title="Remove this clip and its files forever" onclick="delClip(\''+c.key+'\')">Delete</button></div></div>';
  const cv=c.cover||{}, k=c.key, shown=c.video?(c.video==='final.mp4'?(c.made?'The finished video':'Draft with captions'):'Downloaded video only, draft not finished'):'';
  const VN={'final.mp4':'A','final_b.mp4':'B','explained.mp4':'Explained A','explained_b.mp4':'Explained B','source.mp4':'Original'};
  const tabs=(c.videos||[]).length>1||(c.videos||[]).includes('final.mp4')?'<div class="vtabs">'+(c.videos||[]).map(n=>'<button class="'+(n===c.video?'on':'')+'" onclick="showVid(\''+k+'\',\''+n+'\',this)">'+VN[n]+'</button>').join('')
    +(cv.made?'<button onclick="showCover(\''+k+'\',this)" title="This clip\'s thumbnail">Thumbnail</button>':'')
    +((c.videos||[]).includes('final.mp4')&&!(c.videos||[]).includes('final_b.mp4')?'<button onclick="makeB(\''+k+'\',this)" title="Make version B now so you can compare it with version A">Make B preview</button>':'')+'</div>':'';
  /* The picture: fill the screen (some of a wide stream is cut off), or the whole picture with a blurred copy above and below. */
  const fm=c.framing, whole=fm&&fm.layout==='blur', boxes=fm&&!whole&&fm.custom;
  const wk=WORK.get(k), dis=wk?' disabled':'';
  const frow=fm&&(c.videos||[]).includes('source.mp4')?'<div class="frow"><span>'+(wk?esc(wk):'Picture:')+'</span>'
    +'<button class="'+(!whole&&!boxes?'on':'')+'" title="The program chooses what to show: the video fills the screen, and the face of the streamer goes on top when the stream has a face camera"'+dis+' onclick="quickFrame(\''+k+'\',\'auto\',this)">Automatic</button>'
    +'<button class="'+(whole?'on':'')+'" title="Nothing is cut off: the whole stream picture in the middle, with a blurred, moving copy of it filling the space above and below"'+dis+' onclick="quickFrame(\''+k+'\',\'whole\',this)">Whole picture</button>'
    +'<button class="'+(boxes?'on':'')+'" title="Draw yourself what is shown: a box for the face and a box for the video. The boxes keep the right shape by themselves"'+dis+' onclick="openBoxes(\''+k+'\')">Choose boxes…</button></div>':'';
  const vid=c.video?'<video'+(openKey===k?' controls':'')+' preload="metadata" src="/media/'+k+'/'+c.video+'?v='+c.mtime+(openKey===k?'':'#t=1.5')+'"></video>'+tabs+'<small>'+shown+'</small>'+frow
    :'<div class="none">'+(c.error?'This clip could not be made.':'The video is not ready yet.')+'</div>';
  const pc=c.points>=70?'good':(c.points>=40?'':'meh');
  const chips='<span class="chip '+pc+'" title="One score from chat, sound, picture and AI. Higher is better."><b>Score '+c.points+'</b></span>'
    +(c.ai_rating!=null?'<span class="chip" title="How good AI thinks this clip is. It judges from the words and three still pictures">AI rating '+c.ai_rating+'</span>':'')
    +foundBy(c).map(x=>'<span class="chip">'+esc(x)+'</span>').join('')
    +(c.activity!=null&&c.trigger!=='manual'?'<span class="chip">'+esc(c.activity)+' people chatting</span>':'')
    +(c.ai_pick?'<span class="chip good">AI pick</span>':'')
    +(c.ai_judged?(c.copy_source==='plain'?'<span class="chip meh">Text written without AI</span>'
        :'<span class="chip '+(c.ai_keep?'good':'meh')+'">'+(c.ai_keep?'AI: worth posting':'AI: probably not worth posting')+'</span>'):'')
    +(String(c.copy_source||'').startsWith('local')?'<span class="chip" title="Claude could not be reached, so the free AI on this computer wrote the text. It is redone by Claude when Claude is available.">Text by the free AI</span>':'')
    +(c.words_from==="YouTube's captions"?'<span class="chip" title="The captions are YouTube\'s own words for this video. This program did not listen to the speech itself. Fix any wrong word under Captions.">Captions from YouTube</span>':'')
    +(c.exported?'<span class="chip good">Videos made</span>':'')
    +(cv.made?'<span class="chip good" title="'+esc(COVER_BY[cv.by]||'')+'">Thumbnail made</span>':'');
  const lay=[['','Automatic'],['split','Face on top, video below'],['crop','Video only, full height'],['split_under','Video on top, face below'],['blur','Whole picture on a blurred background'],['pip','Face in a corner over the video'],['circle','Face in a circle over the video']].map(o=>'<option value="'+o[0]+'"'+((c.layout||'')===o[0]?' selected':'')+'>'+o[1]+'</option>').join('');
  const title=c.title||c.hook||String(c.transcript||'').slice(0,70)||'Untitled clip', who=c.channel||c.stream_title||'Your video', secs=Math.round((c.cut_end_s??c.end_s)-(c.cut_start_s??c.start_s));
  const where=place(c), isOpen=openKey===k;
  const etabs=[['text','Text'],['versions','Versions']].concat(c.has_words?[['captions','Captions']]:[],[['trim','Start, end and picture'],['thumb','Thumbnail',!!cv.error]],c.exported?[['posted','Posted']]:[]);
  let tabNow=isOpen?(edTab.get(k)||'text'):'';if(isOpen&&!etabs.some(t=>t[0]===tabNow))tabNow='text';
  const P=n=>' class="sec pane" data-tab="'+n+'"'+(tabNow===n?' open':'');
  const decide=''
   +(c.status!=='approved'?'<button class="btn ok" onclick="save(\''+k+'\',{status:\'approved\'})">Approve</button>':'')
   +(c.status==='approved'&&!c.made?'<button class="btn ok" title="Make the videos of this one clip now, and leave the other approved clips for later" onclick="makeOne(\''+k+'\')">Make this clip\'s videos now</button>':'')
   +(c.status==='approved'&&c.made?'<button class="btn" title="Make videos leaves finished clips alone. Press this if its file is gone from the videos folder, or you changed the caption look and want this clip made with the new one" onclick="makeOne(\''+k+'\',true)">Make its videos again</button>':'')
   +(c.status==='approved'?'<button class="btn" title="Takes it out of Approved without mixing it into To review: it waits in the Pending list" onclick="save(\''+k+'\',{status:\'candidate\',held:true})">Move to Pending</button>':'')
   +(c.status!=='candidate'||c.held?'<button class="btn" onclick="save(\''+k+'\',{status:\'candidate\',held:false})">Back to review</button>':'')
   +(c.status!=='rejected'?'<button class="btn bad" onclick="save(\''+k+'\',{status:\'rejected\'})">Reject</button>':'');
  /* On the tile: the one or two things most people do next. Everything else is in the editor. */
  /* A clip whose video could not be made (its download failed) can only be tried again or given up: there is nothing to approve yet. */
  const failed=!!c.error&&!c.video&&where!=='bin'&&where!=='rejected';
  const quick=failed?'<button class="btn primary" title="Download this moment again and make its draft. The moment stays on the site for days, so nothing is lost" onclick="redo([\''+k+'\'])">Try again</button>'
      +(where==='candidate'?'<button class="btn bad" title="Give this clip up: it goes to the Rejected list" onclick="save(\''+k+'\',{status:\'rejected\'})">Reject</button>':'')
    :where==='candidate'?'<button class="btn ok" title="Approve: its videos are made when you press Make videos" onclick="save(\''+k+'\',{status:\'approved\'})">'+ICON.check+'Approve</button><button class="btn bad" title="Reject: it goes to the Rejected list and no video is made of it. You can take it back from there" onclick="save(\''+k+'\',{status:\'rejected\'})">Reject</button>'
    :where==='pending'?'<button class="btn ok" onclick="save(\''+k+'\',{status:\'approved\'})">'+ICON.check+'Approve</button>'
    :where==='approved'?'<button class="btn" title="Make the videos of this one clip now, and leave the other approved clips for later" onclick="makeOne(\''+k+'\')">Make now</button>'
    :where==='rejected'?'<button class="btn" onclick="save(\''+k+'\',{status:\'candidate\',held:false})">Back to review</button>'
    :where==='bin'?'<button class="btn ok" title="Put this clip back in the list it was in" onclick="restoreClip(\''+k+'\')">Bring back</button><button class="btn quiet" title="Remove this clip and its files for good, now" onclick="delClip(\''+k+'\',true)">Delete forever</button>':'';
  return '<div class="edhead"><button class="btn" onclick="closeClip()" title="Back to the list (Esc). Changes are saved.">'+ICON.back+'Clips</button><h3>'+esc(title)+'</h3><span class="badge">'+STATUS_TEXT[where]+'</span>'
   +'<span class="when">'+esc(who)+' · at '+clock(c.start_s)+' in the stream · '+secs+' s</span><span class="sp"></span>'+decide+'</div>'
   +'<div class="vid">'+vid+'<label class="pk" title="Tick to select this clip"><input type="checkbox" aria-label="Select this clip"'+(SEL.has(k)?' checked':'')+' onchange="selSet(\''+k+'\',this.checked)"></label><span class="score num '+pc+'" title="One score from chat, sound, picture and AI. Higher is better.">Score '+c.points+'</span><span class="dur num">'+Math.floor(secs/60)+':'+String(secs%60).padStart(2,'0')+'</span></div>'
   +'<div class="tile"><button class="tt" onclick="openClip(\''+k+'\')" title="Open this clip to edit it">'+esc(title)+'</button>'
   +'<div class="tm"><span class="who">'+esc(who)+'</span><span class="newtag" title="Made in the last hour and not reviewed yet"'+(isNew(c)?'':' hidden')+'>NEW</span>'
   +'<span class="when2" title="When this clip was made'+(c.decided_at?'. Decided '+esc(c.decided_at):'')+'">'+madeText(c.made_at)+'</span></div>'
   +'<div class="tstat">'+esc(STATUS_TEXT[where]||'')+'</div>'
   +'<div class="tfound" title="Why this clip is here. Press Edit for the details.">'+(c.binned?'In the bin · '+c.bin_days_left+(c.bin_days_left===1?' day left':' days left'):esc(foundBy(c).concat(c.ai_pick?['AI pick']:[]).join(' · ')))+'</div>'
   +(c.error?'<div class="tprob">Has a problem. Open it to read why.</div>':'')
   +'<div class="ta">'+quick+(where==='bin'?'':'<button class="btn" onclick="openClip(\''+k+'\')" title="Change its text, captions, start and end, picture, thumbnail and versions">'+ICON.edit+'Edit</button>')+'</div></div>'
   +'<div class="info">'
   +'<div class="chips">'+chips+'</div>'
   +(c.ai_pick?'<div class="ai"><b>Why AI picked it:</b> '+esc(c.ai_pick)+'</div>':'')
   +(c.ai_judged&&c.copy_source==='plain'?'<div class="ai"><b>The opening text and titles below are basic ones,</b> because AI was not used: '+esc(c.copy_problem||'no reason recorded')+'. Type your own, or press "Write text with AI".</div>'
     :(c.ai_judged&&c.ai_reason?'<div class="ai">'+esc(c.ai_reason)+'</div>':''))
   +(c.campaign?'<div class="issues"><b>'+esc(c.campaign)+':</b> '+((c.campaign_issues||[]).some(i=>i.level==='fail')?'<span style="color:var(--bad)">does not meet the rules yet</span>':'meets the rules that can be checked')
      +((c.campaign_issues||[]).length?'<ul>'+c.campaign_issues.map(i=>'<li class="'+(i.level==='fail'?'fail':'')+'">'+(i.level==='fail'?'Fix: ':'Check by hand: ')+esc(i.message)+'</li>').join('')+'</ul>':'')+'</div>':'')
   +(c.error?'<div class="cliperr">'+plainHtml(c.error,'This clip has a problem'+(/^\d\d:\d\d:\d\d /.test(c.error)?' (at '+c.error.slice(0,5)+')':'')+':')+'<button class="x" title="Close this message" aria-label="Close this message" onclick="clearErr(\''+k+'\')">×</button>'
      +(!c.video?'<div class="btns" style="margin-top:8px"><button class="btn primary" onclick="redo([\''+k+'\'])" title="Download this moment again and make its draft">Try again</button></div>':'')+'</div>':'')
   +(c.notes?'<div class="ai"><b>Note:</b> '+esc(c.notes)+'</div>':'')
   +((c.files||[]).length?'<div class="ai"><b>Finished file'+(c.files.length>1?'s':'')+' in the ready folder:</b> '+c.files.map(esc).join(' · ')+'</div>':'')
   +'<div class="said">'+(c.transcript?'“'+esc(c.transcript)+'”':'<span style="color:var(--muted)">The words of this clip are not written down yet.</span>')+'</div>'
   +(String(c.transcript||'').length>260?'<button class="more" onclick="this.previousElementSibling.classList.toggle(\'open\');this.textContent=this.textContent===\'Show all\'?\'Show less\':\'Show all\'">Show all</button>':'')
   +'<div class="edtabs">'+etabs.map(t=>'<button class="'+(tabNow===t[0]?'on':'')+(t[2]?' flag':'')+'" data-tab="'+t[0]+'" onclick="edGo(\''+k+'\',\''+t[0]+'\')">'+t[1]+'</button>').join('')+'</div>'
   +'<details'+P('text')+'><summary>Text <small>opening text, title, description and hashtags</small></summary>'
   +'<div class="two"><div><label class="f">Opening text on the video (version A)</label><input type="text" name="hook" value="'+esc(c.hook)+'"></div>'
   +'<div><label class="f">Opening text, version B <small>(empty = same as A)</small></label><input type="text" name="hook_b" value="'+esc(c.hook_b)+'"></div></div>'
   +'<div class="two"><div><label class="f">Title (version A)</label><input type="text" name="title" value="'+esc(c.title)+'"></div>'
   +'<div><label class="f">Title, version B</label><input type="text" name="title_b" value="'+esc(c.title_b)+'"></div></div>'
   +'<label class="f">Description</label><textarea name="description">'+esc(c.description)+'</textarea>'
   +'<label class="f">Hashtags (separated by spaces)</label><input type="text" name="tags" value="'+esc((c.tags||[]).join(' '))+'"></details>'
   +'<details'+P('versions')+'><summary>Versions to make <small>now: '+(c.simple===false?'the explainer only':(c.explainer?'the normal video and an explainer':'the normal video'))+(c.ab!==false?', each as A and B':', version A only')+'</small></summary>'
   +'<label class="check"><input type="checkbox" name="simple"'+(c.simple!==false?' checked':'')+'> Make the normal video (the clip as it is, without a narrator)</label>'
   +'<label class="check"><input type="checkbox" name="ab"'+(c.ab!==false?' checked':'')+'> Make a version B too <small style="color:var(--muted)">(the same clip with the other opening text and title, to test which does better; this clip only)</small></label>'
   +'<label class="check"><input type="checkbox" name="explainer"'+(c.explainer?' checked':'')+'> Make an explainer version (a narrator voice introduces the moment first, then the clip plays)</label>'
   +'<div class="two"><div><label class="f">What the narrator says (version A)'+(last&&last.voice&&last.voice.language&&last.voice.language!=='English'?' <small>in '+esc(last.voice.language)+' letters</small>':'')+'</label><input type="text" name="intro" value="'+esc(c.intro)+'"></div>'
   +'<div><label class="f">Narrator, version B <small>(empty = same as A)</small></label><input type="text" name="intro_b" value="'+esc(c.intro_b)+'"></div></div></details>'
   +(c.has_words?'<details'+P('captions')+' ontoggle="if(this.open)initWords(\''+k+'\')"><summary>Captions <small>fix a wrong word, or empty a box to remove it</small></summary>'
     +'<div class="words"></div><div class="btns"><button class="btn" onclick="saveWords(\''+k+'\')">Save captions</button>'
     +'<a class="btn" href="/api/clip/'+k+'/captions.srt" download>Download .srt</a><a class="btn" href="/api/clip/'+k+'/captions.vtt" download>Download .vtt</a>'
     +'<button class="btn" onclick="this.nextElementSibling.click()">Use a subtitle file…</button><input type="file" accept=".srt,.vtt,.txt" hidden onchange="subFile(this,\''+k+'\')"></div>'
     +'<p class="help" style="margin-top:6px">The two Download buttons save these captions as subtitle files (.srt or .vtt) that other video apps can open. The button Use a subtitle file replaces these captions with a file of your own. The times in that file must count from the start of the clip.</p></details>':'')
   +'<details'+P('trim')+' ontoggle="if(this.open)initTrim(\''+k+'\')"><summary>Start, end and picture <small>where it starts and ends, what the clip shows, ad label</small></summary>'
   +'<div class="trim"></div>'
   +'<div class="three"><div><label class="f">Start (seconds into the stream)</label><input type="number" step="0.5" name="cut_start_s" value="'+esc(c.cut_start_s??c.start_s)+'"></div>'
   +'<div><label class="f">End</label><input type="number" step="0.5" name="cut_end_s" value="'+esc(c.cut_end_s??c.end_s)+'"></div>'
   +'<div><label class="f">What the clip shows</label><select name="layout">'+lay+'</select></div></div>'
   +'<p class="help" style="margin-top:6px">Start and end can be anywhere from '+esc(c.lo)+' to '+esc(c.hi)+' seconds. What the clip shows now: '+esc(c.layout_reason||'not checked yet')+'.</p>'
   +((c.videos||[]).includes('source.mp4')?'<div class="btns wrow" style="margin-top:0;align-items:center"><span class="help" style="margin:0">'+(wk?esc(wk):'Need more of the stream?')+'</span>'
       +'<button class="btn" title="Download 15 more seconds in front of what this clip has, so its start can be moved earlier"'+dis+' onclick="widen(\''+k+'\',15,0,this)">Add 15 s before</button>'
       +'<button class="btn" title="Download 15 more seconds after what this clip has, so its end can be moved later"'+dis+' onclick="widen(\''+k+'\',0,15,this)">Add 15 s after</button>'
       +'<button class="btn" title="Download 30 more seconds on each side"'+dis+' onclick="widen(\''+k+'\',30,30,this)">Add 30 s on both sides</button></div>':'')
   +(c.framing?'<div class="btns" style="margin-top:0"><button class="btn" onclick="openBoxes(\''+k+'\')">Set the face box and the video box</button>'
       +'<button class="btn" title="Make the draft of every unfinished clip of this video again, with the caption style, template, logo and music chosen now" onclick="remakeAll(\''+k+'\')">Make this video\'s drafts again</button></div>':'')
   +'<label class="check"><input type="checkbox" name="disclosure"'+(c.disclosure?' checked':'')+'> Show an on-screen ad label (for paid campaign clips)</label></details>'
   +'<details'+P('thumb')+' ontoggle="this.open?coverOpen.add(\''+k+'\'):coverOpen.delete(\''+k+'\')"><summary>Thumbnail <small>a cover picture for Shorts, Reels and TikTok (optional)'+(cv.made?' · made':'')+(cv.error?' · <b style="color:var(--bad)">could not be made</b>':'')+'</small></summary>'
   +(cv.made?'<img class="cover" alt="This clip\'s thumbnail" src="/media/'+k+'/cover.jpg?v='+cv.mtime+'"><p class="help" style="margin:0 0 6px">'+esc(COVER_BY[cv.by]||'Made')+(cv.at?' · '+esc(cv.at):'')+(cv.words&&cv.by!=='frame'?' · words on it: '+esc(cv.words):'')+'. '+(c.exported?'It is saved beside the finished video, with the same name.':'It is put beside the finished video, with the same name, when the videos are made.')+'</p>'
     :'<p class="help" style="margin-top:8px">No thumbnail yet. You do not have to make one: a thumbnail is optional.</p>')
   +(cv.error?'<div class="cliperr"><b>The thumbnail could not be made:</b> '+esc(cv.error)+'</div>':'')
   +'<div class="btns" style="margin-top:0"><button class="btn" title="Free, no AI: the sharpest picture from the clip with its opening text" onclick="makeCover(\''+k+'\',\'frame\',this)">Make it from the clip (free)</button>'
   +'<button class="btn" title="ChatGPT looks at the clip and decides the picture itself. Uses your ChatGPT plan; one to three minutes" onclick="makeCover(\''+k+'\',\'chatgpt\',this)">Let ChatGPT make it</button></div>'
   +'<label class="f">Or describe the picture yourself <small>(ChatGPT draws it; it still sees the clip)</small></label>'
   +'<textarea name="t_cover" maxlength="2000" style="min-height:64px" oninput="coverText.set(\''+k+'\',this.value)" placeholder="For example: the streamer shocked on the left, the bike upside down in the air on the right, big yellow text NO WAY">'+esc(coverText.has(k)?coverText.get(k):(cv.prompt||''))+'</textarea>'
   +'<label class="f">Not wanted in this clip\'s thumbnail <small>(optional; added to your general list on the Look and branding page)</small></label>'
   +'<input type="text" name="t_cover_avoid" maxlength="500" oninput="coverAvoid.set(\''+k+'\',this.value)" value="'+esc(coverAvoid.has(k)?coverAvoid.get(k):(c.cover_avoid||''))+'" placeholder="For example: no blood, do not show the other player\'s name, no red arrows">'
   +'<div class="btns"><button class="btn" onclick="makeCover(\''+k+'\',\'prompt\',this)">Make it from my description</button>'
   +(cv.made?'<a class="btn" href="/media/'+k+'/cover.jpg" download="thumbnail.jpg">Download</a><button class="btn quiet" onclick="makeCover(\''+k+'\',\'none\',this)">Remove thumbnail</button>':'')+'</div></details>'
   +(c.exported?'<details'+P('posted')+'><summary>Posted <small>log where you posted it; keeps views, payouts and rejections under Posted and earnings</small></summary>'
     +'<div class="three"><div><label class="f">Where</label><select name="t_platform"><option>YouTube Shorts</option><option>TikTok</option><option>Instagram Reels</option><option>Facebook Reels</option><option>Other</option></select></div>'
     +'<div><label class="f">Version</label><select name="t_version"><option>A</option><option>B</option><option>Explained A</option><option>Explained B</option></select></div>'
     +'<div><label class="f">Link to the post</label><input type="text" name="t_url" placeholder="https://..."></div></div>'
     +'<label class="f">Campaign (leave empty if none)</label><input type="text" name="t_campaign" value="'+esc(c.campaign)+'">'
     +'<div class="btns"><button class="btn" data-act="log" data-key="'+esc(k)+'">Add to Posted and earnings</button></div></details>':'')
   +'<div class="acts"><div class="tools"><button class="btn" onclick="save(\''+k+'\')">Save changes</button>'
   +'<button class="btn" onclick="rewrite(\''+k+'\',this)">Write text with AI</button>'
   +'<span class="saved"></span><button class="btn quiet" title="Remove this clip and its files forever" onclick="delClip(\''+k+'\')">Delete</button></div></div></div>';
}
function domId(k){return 'c-'+k.replace('/','--')}
function busy(el){return el.dataset.dirty==='1'||[...el.querySelectorAll('video')].some(v=>!v.paused)||el.contains(document.activeElement)}
function drawFilters(clips,shownList){
  const n={candidate:0,approved:0,pending:0,done:0,rejected:0,bin:0};for(const c of clips){const p=place(c);n[p]=(n[p]||0)+1}
  $('filters').innerHTML=[['candidate','To review'],['approved','Approved'],['pending','Pending'],['done','Done'],['rejected','Rejected'],['all','All']].concat(n.bin||filter==='bin'?[['bin','Bin']]:[]).map(f=>
    '<button class="chipbtn'+(filter===f[0]?' on':'')+(['pending','rejected','all','bin'].includes(f[0])?' minor':'')+'" onclick="setFilter(\''+f[0]+'\')">'+f[1]+'<i>'+(f[0]==='all'?clips.length-n.bin:(n[f[0]]||0))+'</i></button>').join('');
  if(filter==='rejected'&&n.rejected)$('filters').insertAdjacentHTML('beforeend','<button class="chipbtn act" style="color:var(--bad)" onclick="delRejected('+n.rejected+')">Move all rejected to the bin</button>');
  /* every clip of this list whose video could not be made, in one press */
  const fails=clips.filter(c=>c.error&&!c.video&&!c.binned&&c.status!=='rejected'&&(filter==='all'||place(c)===filter)).length;
  if(fails&&HAS_PANEL)$('filters').insertAdjacentHTML('beforeend','<button class="chipbtn act" title="Downloads each of these moments again and makes its draft, one after another" onclick="redoAll()">Try the '+fails+' failed clip'+(fails>1?'s':'')+' again</button>');
  if(filter==='bin'&&n.bin)$('filters').insertAdjacentHTML('beforeend','<button class="chipbtn act" data-yours style="color:var(--bad)" title="Removes every clip in the bin for good, now" onclick="cleanNow(\'bin\')">Empty the bin now</button>');
  if(filter==='approved'&&n.approved)$('filters').insertAdjacentHTML('beforeend','<button class="chipbtn act" data-yours title="Takes every approved clip out of Make videos. They wait in the Pending list, not mixed into To review" onclick="holdApproved('+n.approved+')">Move all '+n.approved+' to Pending</button>');
  $('n-count').textContent=n.candidate||'';$('n-count').dataset.n=n.candidate;drawVideos(clips);
  $('p-count').textContent=n.candidate+' to review · '+n.approved+' approved · '+(n.pending?n.pending+' pending · ':'')+n.done+' done';
  if(HAS_PANEL)$('b-finish').textContent=n.approved?'Make videos ('+n.approved+')':'Make videos';
  const shown=shownList.filter(c=>filter==='all'?place(c)!=='bin':place(c)===filter).length, em=$('empty');
  em.hidden=shown>0;
  em.innerHTML=(clips.length&&shownList.length<clips.length&&(filter==='all'?clips.length:n[filter])>0)?(val('s-find').trim()?'<b>No clip matches your search.</b>Empty the search box to see all the clips again.':'<b>No clip matches the filters.</b>Press Sort and filter, then Clear filters.'):clips.length?'<b>Nothing here.</b>No clips are '+({candidate:'waiting for review',approved:'approved and waiting for their videos',pending:'in Pending. A clip you take back from Approved with "Move to Pending" waits here',done:'finished yet. Approve a clip and press Make videos',rejected:'rejected'}[filter]||'in this list')+'.'
    :'<b>No clips yet.</b>'+(HAS_PANEL?'Paste a finished stream under New clips, or start watching under Live channels.':'Run find first.');
}
function setFilter(f){filter=f;$('clips').dataset.filter=f;for(const o of document.querySelectorAll('#clips .clip:not(.open) video'))o.pause();loadClips()}
let known=[];
/* What a card was drawn from: when any of this changes, the card is drawn again. */
function sig(c){return [c.mtime,c.status,c.made,c.points,c.campaign,(c.campaign_issues||[]).length,(c.videos||[]).join(),c.held,c.simple,(c.files||[]).join(),(c.cover||{}).mtime,(c.cover||{}).error].join('|')}
let loadTurn=0, clipsWhy='';
