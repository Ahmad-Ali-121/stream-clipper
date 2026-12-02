/* ---------- first steps: the four things the program does, for someone who has never seen it ---------- */
/* Shown above New clips until it is hidden with its button; the choice is kept in this browser. The link beside the page's name brings it back. */
function howDraw(){let hidden=false;try{hidden=localStorage.getItem('howto')==='hidden'}catch(e){}
  $('howto').hidden=hidden;$('howlink').hidden=!hidden}
function howHide(){try{localStorage.setItem('howto','hidden')}catch(e){}howDraw()}
function howShow(){try{localStorage.removeItem('howto')}catch(e){}howDraw()}
howDraw();
