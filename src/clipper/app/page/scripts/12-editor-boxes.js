/* ---------- face box and video box ---------- */
let BX=null;
function openBoxes(key){
  if(!$('boxes').hidden)return;
  if(document.activeElement)document.activeElement.blur();
  const c=known.find(x=>x.key===key);
  if(!c||!c.framing||!(c.videos||[]).includes('source.mp4')){toast('This clip is not downloaded yet, so its boxes cannot be set.',true);return}
  const f=c.framing, now=f.boxes[f.layout]||{};
  /* One face box and one video box. Each takes the shape the chosen layout shows it in, so what is inside is what is seen. */
  BX={key:key,layout:f.layout,sw:f.source[0],sh:f.source[1],shapes:f.shapes,top:f.split_top,corner:f.face_corner,size:f.face_size,
    face:(now.face||f.boxes.split.face||[0,0,.25,.25]).slice(),video:(now.video||f.boxes.crop.video).slice()};
  $('bx-layout').innerHTML=Object.entries(f.names).map(([k,t])=>'<option value="'+k+'">'+esc(t)+'</option>').join('');
  $('bx-corner').innerHTML=f.corners.map(k=>'<option value="'+k+'">'+k.replace('-',' ')+'</option>').join('');
  $('bx-layout').value=BX.layout;$('bx-corner').value=BX.corner;$('bx-fsize').value=Math.round(BX.size*100);
  $('bx-others').checked=false;$('bx-streamer').checked=false;$('bx-note').textContent='';
  $('bx-strow').hidden=!c.channel;$('bx-stlabel').textContent='Remember these boxes for new clips of '+(c.channel||'');
  const v=$('bx-video');v.src='/media/'+key+'/source.mp4?v='+c.mtime;
  v.onloadedmetadata=()=>{v.currentTime=Math.max(0,((c.cut_start_s??c.start_s)-(Number(c.fetch_start_s)||0))+1)};v.onended=()=>{$('bx-play').textContent='Play'};
  $('bx-stage').style.aspectRatio=BX.sw+' / '+BX.sh;$('bx-play').textContent='Play';
  for(const b of ['bx-save','bx-auto','bx-cancel'])$(b).disabled=false;
  $('boxes').hidden=false;bxLayout();bxLoop();
}
function bxHasFace(){return !!BX.shapes[BX.layout].face}
function bxAsp(which){return BX.shapes[BX.layout][which]}
/* Height of a box (as a share of the picture) that goes with its width, for the shape it is shown in. */
function bxH(w,asp){return w*BX.sw/(BX.sh*asp)}
function bxFit(b,asp){let w=b[2],h=bxH(w,asp);if(h>1){h=1;w=asp*BX.sh/BX.sw}if(w>1){w=1;h=bxH(1,asp)}
  const cx=b[0]+b[2]/2,cy=b[1]+b[3]/2;return [Math.min(Math.max(0,cx-w/2),1-w),Math.min(Math.max(0,cy-h/2),1-h),w,h]}
/* The layout changed: bring both boxes to the shapes it shows them in. */
function bxLayout(){
  if(BX.layout==='blur'){if(!BX.kept)BX.kept=BX.video.slice();BX.video=bxFit([0,0,1,1],bxAsp('video'))}
  else{if(BX.kept){BX.video=BX.kept;BX.kept=null}BX.video=bxFit(BX.video,bxAsp('video'))}
  if(bxHasFace())BX.face=bxFit(BX.face,bxAsp('face'));
  $('bx-small').hidden=!(BX.layout==='pip'||BX.layout==='circle');
  bxDraw();
}
function bxDraw(){
  const put=(el,b)=>{el.style.left=(b[0]*100)+'%';el.style.top=(b[1]*100)+'%';el.style.width=(b[2]*100)+'%';el.style.height=(b[3]*100)+'%'};
  put($('bx-v'),BX.video);put($('bx-f'),BX.face);$('bx-f').hidden=!bxHasFace();$('bx-f').style.borderRadius=BX.layout==='circle'?'50%':'0';
  $('bx-size').textContent='Video box: '+Math.round(BX.video[2]*BX.sw)+' × '+Math.round(BX.video[3]*BX.sh)+' of '+BX.sw+' × '+BX.sh
    +(bxHasFace()?' · Face box: '+Math.round(BX.face[2]*BX.sw)+' × '+Math.round(BX.face[3]*BX.sh):'');
}
/* The small picture on the right: the same arrangement the finished clip gets. */
function bxLoop(){
  if(!BX)return;const v=$('bx-video'),cv=$('bx-prev'),g=cv.getContext('2d'),W=cv.width,H=cv.height;
  if(v.readyState>=2){const vw=v.videoWidth,vh=v.videoHeight,L=BX.layout,f=BX.face,b=BX.video;
    const part=(box,x,y,w,h)=>g.drawImage(v,box[0]*vw,box[1]*vh,box[2]*vw,box[3]*vh,x,y,w,h);
    try{g.filter='none';g.clearRect(0,0,W,H);
      if(L==='split'||L==='split_under'){const th=Math.round(H*BX.top);if(L==='split'){part(f,0,0,W,th);part(b,0,th,W,H-th)}else{part(b,0,0,W,H-th);part(f,0,H-th,W,th)}}
      else if(L==='blur'){const fh=Math.min(H,W*(b[3]*vh)/(b[2]*vw));g.filter='blur(10px) brightness(.8)';g.drawImage(v,vw/2-vh*W/H/2,0,vh*W/H,vh,-12,-12,W+24,H+24);g.filter='none';part(b,0,(H-fh)/2,W,fh)}
      else{part(b,0,0,W,H);
        if(L==='pip'||L==='circle'){const sw=W*BX.size,sh=L==='circle'?sw:sw*3/4,m=W*36/1080,x=BX.corner.endsWith('left')?m:W-sw-m,y=BX.corner.startsWith('top')?H*360/1920:H-sh-H*150/1920;
          g.save();g.beginPath();if(L==='circle')g.arc(x+sw/2,y+sh/2,sw/2,0,7);else{g.fillStyle='#fff';g.fillRect(x-2,y-2,sw+4,sh+4);g.rect(x,y,sw,sh)}g.clip();part(f,x,y,sw,sh);g.restore()}}
    }catch(e){}
    if(!v.paused&&v.duration)$('bx-seek').value=Math.round(v.currentTime/v.duration*1000)}
  requestAnimationFrame(bxLoop);
}
function bxDrag(which,resize){return e=>{
  if(!BX||(!resize&&e.target.tagName==='I'))return;e.preventDefault();e.stopPropagation();
  const asp=bxAsp(which),st=$('bx-stage').getBoundingClientRect(),b0=BX[which].slice(),x0=e.clientX,y0=e.clientY;
  const move=ev=>{const dx=(ev.clientX-x0)/st.width,dy=(ev.clientY-y0)/st.height,b=BX[which];
    if(resize){let w=Math.max(.06,b0[2]+dx);w=Math.min(w,1-b0[0]);if(b0[1]+bxH(w,asp)>1)w=(1-b0[1])*BX.sh*asp/BX.sw;b[2]=w;b[3]=bxH(w,asp)}
    else{b[0]=Math.min(Math.max(0,b0[0]+dx),1-b0[2]);b[1]=Math.min(Math.max(0,b0[1]+dy),1-b0[3])}
    bxDraw()};
  const up=()=>{window.removeEventListener('pointermove',move);window.removeEventListener('pointerup',up)};
  window.addEventListener('pointermove',move);window.addEventListener('pointerup',up)}}
function closeBoxes(){const v=$('bx-video');v.pause();v.removeAttribute('src');v.load();$('boxes').hidden=true;BX=null}
async function saveBoxes(auto){
  const key=BX.key,body=auto?{auto:true}:{layout:BX.layout,game:BX.video,facecam:BX.face,face_corner:BX.corner,face_size:BX.size,others:$('bx-others').checked,streamer:$('bx-streamer').checked};
  for(const b of ['bx-save','bx-auto','bx-cancel'])$(b).disabled=true;
  const card=$(domId(key));
  /* what was typed on the card is saved first; if that is refused the boxes are not saved either, so nothing typed is thrown away */
  if(card&&card.dataset.dirty==='1'&&!(await save(key))){for(const b of ['bx-save','bx-auto','bx-cancel'])$(b).disabled=false;$('bx-note').textContent='';return}
  $('bx-note').className='saved';$('bx-note').textContent='Making the draft again… this takes up to a minute.';
  const r=await send('/api/clip/'+key+'/framing',body);
  if(r.error){for(const b of ['bx-save','bx-auto','bx-cancel'])$(b).disabled=false;$('bx-note').textContent='';toast((/^the boxes are saved/i.test(r.error)?'':'The boxes were not saved: ')+r.error,true);if(/^the boxes are saved/i.test(r.error)){closeBoxes();loadClips()}return}
  closeBoxes();const el=$(domId(key));if(el){el.dataset.dirty='';el.dataset.m=''}
  toast(auto?'Back to the automatic picture. The draft is made again.':'Boxes saved. The draft is made again'+(r.others?'; '+r.others+' other clip'+(r.others>1?'s are':' is')+' being made again too.':'.')
    +((r.skipped||[]).length?' Not applied to '+r.skipped.length+' clip(s) that could not take them: '+r.skipped.join(', ')+'.':''),(r.skipped||[]).length>0);loadClips();
}
function bxInit(){
  $('bx-v').addEventListener('pointerdown',bxDrag('video',false));$('bx-f').addEventListener('pointerdown',bxDrag('face',false));
  $('bx-v').querySelector('i').addEventListener('pointerdown',bxDrag('video',true));$('bx-f').querySelector('i').addEventListener('pointerdown',bxDrag('face',true));
  $('bx-layout').addEventListener('change',()=>{BX.layout=val('bx-layout');bxLayout()});
  $('bx-corner').addEventListener('change',()=>{BX.corner=val('bx-corner')});
  $('bx-fsize').addEventListener('input',()=>{BX.size=val('bx-fsize')/100});
  $('bx-seek').addEventListener('input',()=>{const v=$('bx-video');if(v.duration)v.currentTime=val('bx-seek')/1000*v.duration});
  $('bx-play').addEventListener('click',()=>{const v=$('bx-video');if(v.paused){v.play().catch(()=>{});$('bx-play').textContent='Pause'}else{v.pause();$('bx-play').textContent='Play'}});
  $('bx-save').addEventListener('click',()=>saveBoxes(false));$('bx-auto').addEventListener('click',()=>saveBoxes(true));$('bx-cancel').addEventListener('click',closeBoxes);
}
bxInit();

