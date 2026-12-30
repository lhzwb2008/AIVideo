/* A seekable, data-only finance animation interpreter. Coordinates use 900×1600.
   Title safe area and subtitle baseline are independent of model transforms. */
(() => {
'use strict';
let c=document.querySelector('canvas').getContext('2d',{alpha:false});
const shots=board.shots,pi=Math.PI,deg=pi/180,TAU=2*pi;
// Use the four highlighters and paper from explainer_template.html. The model
// chooses a motif and its accent for each shot, never a full-screen colour.
const ink='#232323',sheet='#FBF6E4',paper='#FFFDF4',deep='#176C65';
const pop='#FFE066',popInk=ink;
const hi='rgba(255,221,87,.88)',hi2='rgba(196,170,236,.85)';
const hot='#E15A4A',gold=pop;
const P={ink,paper,hot,gold,mint:'#7ED0C6',blue:'#C4AAEC'};
const accents={forest:deep,ivory:'#7B5CC4',scarlet:hot,midnight:'#7B5CC4',amber:gold,sea:'#1F8A80'};
const clamp=(v,a=0,b=1)=>Math.min(b,Math.max(a,v)),lerp=(a,b,p)=>a+(b-a)*p;
function sm(a,b,v){const p=clamp((v-a)/(b-a));return p*p*(3-2*p)}
function fill(f,s,n=5){if(f){c.fillStyle=f;c.fill()}if(s){c.strokeStyle=s;c.lineWidth=n;c.stroke()}}
function box(x,y,w,h,f,s=null,n=5,r=0){c.beginPath();c.roundRect(x,y,w,h,r);fill(f,s,n)}
function oval(x,y,w,h,f,s=null,n=5){c.beginPath();c.ellipse(x,y,w,h,0,0,TAU);fill(f,s,n)}
function polygon(pts,f,s,n){c.beginPath();c.moveTo(pts[0],pts[1]);for(let j=2;j<pts.length;j+=2)c.lineTo(pts[j],pts[j+1]);c.closePath();fill(f,s,n)}
function line(x,y,a,b,s,w){c.beginPath();c.moveTo(x,y);c.lineTo(a,b);fill(null,s,w)}
function pose(x,y,r,z,fn){c.save();c.translate(x,y);c.rotate(r*deg);c.scale(z,z);fn();c.restore()}
function fade(k,fn){if(k<=0)return;c.save();c.globalAlpha*=clamp(k);fn();c.restore()}
function star(x,y,d,k,f,s,n,points=4,a=0){
 let v=[];for(let j=0;j<points*2;j++){let t=j*pi/points+a,w=j%2?d*k:d;v.push(x+Math.cos(t)*w,y+Math.sin(t)*w)}polygon(v,f,s,n)
}
const subtitleFont='"Hiragino Sans GB","SimHei","Microsoft YaHei","PingFang SC",sans-serif';
const font='Marker,"PingFang SC","Microsoft YaHei","Microsoft JhengHei",sans-serif';
function word(s,x,y,size,w,f,stroke=null,b=0,face=font){
 if(!s)return;
 c.save();c.translate(x,y);c.font='400 '+size+'px '+face;c.textAlign='center';c.textBaseline='alphabetic';
 const m=c.measureText(s),dy=((m.actualBoundingBoxAscent||.71*size)-(m.actualBoundingBoxDescent||.08*size))*.5;
 c.scale(Math.min(w/Math.max(1,m.width),1),1);
 if(stroke){c.lineWidth=b;c.strokeStyle=stroke;c.strokeText(s,0,dy)}
 c.fillStyle=f;c.fillText(s,0,dy);
 c.restore()
}
function wave(x,y,w,a,period,color,weight){
 c.beginPath();
 for(let j=0;j<=w;j+=2)c.lineTo(x+j,y+a*Math.sin(TAU*j/period));
 fill(null,color,weight)
}
function ground(s,cy,t,u){
 box(0,0,900,1600,sheet);
 // Anchor the paper to the screen. The illustration moves on the page.
 const grid='rgba(150,140,110,.16)';
 for(let x=-10;x<900;x+=45)line(x,0,x,1600,grid,1.67);
 for(let y=-10;y<1600;y+=45)line(0,y,900,y,grid,1.67);
 const vig=c.createRadialGradient(414,736,428,414,736,1040);
 vig.addColorStop(0,'rgba(70,50,20,0)');vig.addColorStop(1,'rgba(70,50,20,.13)');
 box(0,0,900,1600,vig);
 // Keep the director's patterns as marginal pencil marks behind the objects.
 const color=accents[s.tone]||deep;
 fade(.24,()=>pose(450,cy,0,1,()=>{
  if(s.back==='burst'){
   for(let j=0;j<27;j++){
    c.rotate(TAU/27);
    line(256+17*Math.sin(j+t),0,302+35*Math.cos(7*j-t),0,color,j%3?3:6)
   }
  }else if(s.back==='wood'||s.back==='grid'){
   // A ledger or circuit traces, without invented market values.
   if(s.back==='grid'){
    for(let j=-3;j<=3;j++)line(-345,j*80,345,j*80,deep,2);
    for(let j=-2;j<=2;j++)line(j*150,-240,j*150,240,deep,2)
   }else for(const sign of [-1,1]){
    for(let j=-2;j<=2;j++){
     const y=j*77;
     line(0,y,sign*249,y,deep,3);
     line(sign*249,y,sign*306,y-48,deep,3);
     oval(sign*314,y-55,9,9,null,deep,3)
    }
   }
  }else if(s.back==='tunnel'||s.back==='spotlight'){
   c.setLineDash([17,12]);c.lineDashOffset=-30*t;
   oval(0,0,311,301,null,color,4);
   if(s.back==='tunnel')oval(0,0,335,328,null,deep,2);
  }else if(s.back==='diagonal'||s.back==='split'){
   c.lineCap='butt';const y=18*Math.sin(pi*u);
   line(-361,159+y,361,-169+y,hi,81);line(-324,221+y,362,-92+y,hi2,42)
  }
 }))
}
function drawFree(l){
 c.save();c.scale(4,4);c.translate(-50,-50);
 for(let [op,col,...a] of l.paint){
  let f=P[col];if(op==='path')polygon(a,f,ink,1.6);
  if(op==='line')line(...a,f,2.5);
  if(op==='box')box(...a,f,ink,1.6,2);
  if(op==='circle')oval(a[0],a[1],a[2],a[2],f,ink,1.6)
 }
 c.restore()
}
function deco(l,u,t,f){
 const caption=l.text,kind=l.kind;
 if(kind==='paint'){drawFree(l);return}
 if(kind==='stamp'||kind==='tag'){
  let stamp=kind==='stamp',h=stamp?154:115,col=stamp?pop:f;
  box(-190,-h/2+9,394,h,ink,null,0,11);
  box(-197,-h/2,394,h,col,ink,6,10);
  box(-185,-h/2+11,370,h-22,null,stamp?popInk:ink,3,6);
  const fg=stamp||f===pop?popInk:f===ink?paper:ink;
  if(caption)word(caption,0,0,stamp?91:71,344,fg,fg,1.3);
  else for(let j=0;j<5;j++)star(-136+68*j,0,26,.46,paper,ink,3,5,-pi/2)
 }else if(kind==='magnifier'){
  line(-26,-37,181,177,ink,62);line(-32,-38,181,177,f,39);
  oval(-59,-59,133,133,paper+'2A',ink,25);oval(-59,-59,132,132,null,f,13);
  c.beginPath();c.arc(-59,-59,97,pi*1.07,pi*1.42);fill(null,paper,16)
 }else if(kind==='lock'){
  c.beginPath();c.arc(0,-74,125,pi,TAU);fill(null,ink,59);fill(null,paper,35);
  box(-185,-71,370,278,gold,ink,13,30);
  for(let i=-2;i<=2;i++)line(i*69-25,170,i*69+2,133,ink,23);
  oval(0,21,42,42,ink);polygon([-18,30,-32,101,32,101,18,30],ink);
 }else if(kind==='calendar'){
  box(-181,-156,372,336,ink,null,0,19);
  box(-188,-165,372,336,paper,ink,10,17);box(-184,-161,364,79,hot,ink,5,9);
  for(let i of [-1,1]){line(i*102,-183,i*102,-121,ink,34);line(i*102,-183,i*102,-121,gold,18)}
  if(caption)word(caption,0,44,128,342,ink,ink,3);
  else for(let i=0;i<15;i++)box(-148+(i%5)*62,-46+Math.floor(i/5)*60,47,44,i<=u*15?hot:ink,null,0,4)
 }else if(kind==='tape'){
  box(-202,-43,404,86,gold,ink,5);
  for(let i=-4;i<5;i++)polygon([i*42-19,39,i*42+4,-39,i*42+26,-39,i*42+3,39],ink);
  if(caption){box(-137,-36,274,72,gold);word(caption,0,0,49,258,ink,ink,2)}
 }else if(kind==='arrow'){
  polygon([-196,-29,78,-17,67,-62,196,0,68,64,75,17,-196,33],f,ink,7)
 }else if(kind==='ring'){
  c.beginPath();c.ellipse(0,5,188,174,0,-pi*.55,pi*1.49);fill(null,ink,25);fill(null,f,14)
 }else if(kind==='slash'||kind==='cross'){
  strike(kind==='slash'?1:2,1)
 }else if(kind==='burst'){
  star(0,0,201,.79,f,ink,6,14);word(caption,0,0,92,293,f===ink?paper:ink)
 }else if(kind==='bar'){
  box(-196,-51,392,102,paper,ink,8,10);
  for(let j=0;j<10;j++)box(-182+j*37,-39,31,78,j<sm(.06,.76,u)*10?f:ink+'22',ink,2)
 }else if(kind==='trail'){
  c.setLineDash([17,16]);c.lineDashOffset=-t*75;c.beginPath();
  c.moveTo(-200,67);c.quadraticCurveTo(-2,-193,200,47);fill(null,f,9)
 }
}
function strike(n,p){
 for(let j=0;j<n;j++){
  let d=j===0?1:-1,v=sm(.44*j,.55+.44*j,p);
  if(v>0){line(-171,151*d,-171+345*v,(151-312*v)*d,paper,53);line(-171,151*d,-171+345*v,(151-312*v)*d,hot,37)}
 }
}
const ratios={...MarketArt.ratios,stamp:.4,tape:.2,tag:.3,arrow:.32,trail:.4,bar:.3,lock:1.16};
// Sample the same time-based curve in all workers, also for random seeks.
function place(l,u){
 const a=l.track,at=u*(a.length-1),i=Math.min(a.length-2,Math.floor(at));
 return a[i].map((v,j)=>lerp(v,a[i+1][j],at-i))
}
// A partially transparent stamp must fade as a single object. Otherwise
// its shadow, background and letters overlap at different apparent opacities.
let buffer;
function composite(alpha,draw){
 if(alpha>=.9999){draw();return}
 const dst=c;
 if(!buffer)buffer=new OffscreenCanvas(dst.canvas.width,dst.canvas.height).getContext('2d');
 buffer.resetTransform();
 buffer.clearRect(0,0,buffer.canvas.width,buffer.canvas.height);
 buffer.setTransform(dst.getTransform());
 buffer.lineCap=buffer.lineJoin='round';
 c=buffer;
 try{draw()}finally{c=dst}
 c.save();c.resetTransform();c.globalAlpha=alpha;c.drawImage(buffer.canvas,0,0);c.restore()
}
function layer(l,u,t,tint){
 let [x,y,w,r,a,hit]=place(l,u);if(a<.2||w<1)return;
 const d=u-l.when/100;
 const aspect=ratios[l.kind]||1,cos=Math.abs(Math.cos(r*deg)),sin=Math.abs(Math.sin(r*deg));
 // Constrain an item's rotated outline, including model overshoot. Keep an item
 // partially offscreen only during its explicitly faded entrances and exits.
 // A round outline does not change its bounding box as it turns.
 const round=['ball','coin','ring'].includes(l.kind);
 const bw=round?1:cos+aspect*sin,bh=round?1:sin+aspect*cos;
 w=Math.min(w,842/bw,760/bh);
 const q=sm(24,86,a),dx=.5*w*bw,dy=.5*w*bh;
 x=lerp(x,clamp(x,18+dx,882-dx),q);y=lerp(y,clamp(y,6+dy,774-dy),q);
 const f=P[l.color],accent=tint===f?(f===gold?P.mint:gold):tint;
 composite(a/100,()=>pose(x,y,r,w/400,()=>{
  if(l.action==='fold')c.scale(1-(l.text ? .21 : .58)*hit,1);
  if(l.action==='draw'){c.beginPath();c.rect(-215,-450,430*sm(0,.32,u),900);c.clip()}
  if(Object.hasOwn(MarketArt.ratios,l.kind))MarketArt.draw(c,l.kind,400,u,{color:f,accent,ink,paper,text:l.text});
  else deco(l,u,t,f);
  if(l.action==='cancel')strike(2,sm(-.035,.102,d));
  if(l.action==='hit'||l.action==='shake')fade(hit,()=>{for(let j=0;j<6;j++){
   let k=TAU*j/6+.08;line(210*Math.cos(k),198*aspect*Math.sin(k),246*Math.cos(k),226*aspect*Math.sin(k),accent,10)
  }});
 }))
}
function headline(text,y,maxSize,emphasis,progress){
 if(!text||progress<=0)return;
 const x=63,limit=765;
 c.font='400 '+maxSize+'px '+font;
 const width=c.measureText(text).width;
 const size=maxSize*Math.min(1,limit/Math.max(1,width)),w=Math.min(width,limit);
 c.save();
 c.lineCap='butt';
 if(emphasis){
  wave(x,y+size*.56,w*progress,4,29,deep,3.6)
 }else{
  c.globalCompositeOperation='multiply';
  line(x-8,y+size*.17,x-8+(w+20)*progress,y+size*.14,hi,size*.53)
 }
 c.restore();
 word(text,x+w/2,y,size,limit,emphasis?deep:ink)
}
function title(s,t,u){
 const tag=s.emph&&s.emph!==s.head?s.emph:'';
 const p=tag?sm(s.emphAt/100-.035,s.emphAt/100+.075,u):0;
 const y=s.flip?974:247;
 headline(s.head,y,tag?72:86,false,sm(-.12,.33,t-s.start));
 fade(p,()=>headline(tag,y+104+13*(1-p),91,true,p))
}
function scene(i,t){
 const s=shots[i],u=clamp((t-s.start)/(s.end-s.start));
 const tag=s.emph&&s.emph!==s.head;
 // Keep the 900×780 coordinate space, with breathing room for a second heading.
 const cy=s.flip?557:tag?781:730;
 c.save();
 ground(s,cy,t,u);
 c.translate(450,cy);c.scale(.9,.9);c.translate(-450,-390);
 c.beginPath();c.rect(-40,-15,980,810);c.clip();
 for(let l of s.layers)layer(l,u,t,accents[s.tone]||pop);
 c.restore();
 title(s,t,u)
}
function lettering(i,t){
 const s=shots[i],q=s.cues.find(z=>z.at<=t+.022&&z.end>t);
 if(window.badgeImage)c.drawImage(window.badgeImage,0,0,900,400/1.2);
 else word(board.brand||'AI财知道',176,146,36,225,deep);
 const two=n=>String(n).padStart(2,'0');
 word(two(i+1)+'/'+two(shots.length),780,114,33,120,ink);
 wave(733,140,99,3,22,deep,3);
 let lines=[];
 c.font='400 45px '+subtitleFont;
 if(q){
  const txt=q.text;
  if(c.measureText(txt).width<=787)lines=[txt];
  else{
   const mid=txt.length/2;
   let k=Math.floor(mid);
   for(let j=2;j<=txt.length-2;j++)if(Math.abs(j-mid)<4&&/[ ，。；：、]/.test(txt[j-1]))k=j;
   while(k<txt.length-1&&/[0-9a-zA-Z]/.test(txt[k-1])&&/[0-9a-zA-Z]/.test(txt[k]))k++;
   if(k>=txt.length-2)k=Math.floor(mid);
   lines=[txt.slice(0,k),txt.slice(k)]
  }
 }else if(s.outro&&board.outro_subline)lines=[board.outro_subline];
 if(lines.length){
  const w=Math.min(790,Math.max(...lines.map(text=>c.measureText(text).width)))+40;
  const h=lines.length===1?94:147;
  box(450-w/2,1233-h/2,w,h,'rgba(0,0,0,.55)');
  lines.forEach((text,j)=>word(text,450,1233+53*(j-(lines.length-1)/2),45,w-40,'#fff','#000',5,subtitleFont))
 }
 word(board.disclaimer||board.tagline||'',450,1465,24,746,'#665F51')
}
// Prefer complete clauses. Balance longer lines and keep quantities with their units.
const noteCache=new Map();
function noteLines(text,size){
 const key=size+':'+text;
 if(noteCache.has(key))return noteCache.get(key);
 c.font='400 '+size+'px '+font;
 const width=s=>c.measureText(s).width;
 const clauses=text.match(/[^，。！？、；：,!?]+[，。！？、；：,!?]*/g)||[text];
 const tidy=clauses.join('')===text && clauses.length<=4 && clauses.every(v=>width(v)>=size*2.5 && width(v)<694);
 const words=Array.from(new Intl.Segmenter('zh',{granularity:'word'}).segment(text),x=>x.segment);
 const rows=[];
 if(width(text)<=655)rows.push(text);
 else if(tidy)rows.push(...clauses);
 else {
  let line='',left=width(text);
  for(const token of words){
   const target=left/Math.max(1,Math.ceil(left/610));
   const joined=width(line+token),next=width(token);
   if(line && joined>target+next/2 && !/^[，。！？、；：,.!?%％”）]/.test(token)
      && !(/\d$/.test(line)&&/^(万|亿|元|克|分|秒|倍|年|月|日|个|场|次)/.test(token))){
    rows.push(line);left-=width(line);line=''
   }
   line+=token
  }
  if(line)rows.push(line)
 }
 noteCache.set(key,rows);
 return rows
}
function closingNote(t,card){
 ground({back:'paper'},770,0,0);
 if(window.badgeImage)c.drawImage(window.badgeImage,0,0,900,400/1.2);
 else word(board.brand,176,146,36,225,deep);
 const topic=noteLines(board.title||board.brand||'',46);
 const lines=noteLines(card.text,66);
 const step=Math.min(103,485/lines.length);
 // Fix all text positions before revealing the marker. The last frame can stand alone.
 box(72,291,713,849,ink,ink,5,16);box(63,281,713,849,paper,ink,5,16);
 box(324,254,181,56,hi,ink,3,6);
 const n=Math.min(62,161/topic.length);
 topic.forEach((v,j)=>word(v,420,438+n*(j-(topic.length-1)/2),Math.min(48,n*.78),636,deep,deep,1.2));
 line(110,554,721,554,deep,3);
 const y=814-step*(lines.length-1)/2;
 const x=sm(0,.54,t-card.at);
 box(114,y+step*(lines.length-1)-8,608*x,43,hi);
 lines.forEach((v,j)=>word(v,420,y+j*step,Math.min(66,step*.79),629,ink,ink,1.7));
 word(board.disclaimer||board.tagline||'',420,1370,27,710,'#665F51')
}
window.paintFrame=t=>{
 // The publisher submits only the MP4. No subtitle, flash, fade or model layer
 // may obscure the complete title from the very first frame.
 if(window.coverImage&&t<board.coverSeconds){
  c.resetTransform();
  c.drawImage(window.coverImage,0,0);
  return
 }
 let i=shots.findIndex(s=>s.end>t);if(i<0)i=shots.length-1;
 let s=shots[i],left=s.end-t,cut=s.cut;
 c.setTransform(1.2,0,0,1.2,0,0);c.lineCap=c.lineJoin='round';
 if(board.closing && t>=board.closing.at){closingNote(t,board.closing);return}
 scene(i,t);
 if(board.closing && s.end>=board.closing.at)cut='match';
 if(i+1<shots.length&&left<.34&&cut!=='match'){
  const p=sm(.34,0,left);
  c.save();c.beginPath();
  if(cut==='iris')c.arc(450,750,1000*p,0,TAU);
  else if(cut==='shutter')c.rect(0,800-801*p,900,1602*p);
  else if(cut==='curtain'){c.rect(0,0,p*452,1600);c.rect(900-452*p,0,452*p,1600)}
  else if(cut==='wipe')c.rect(0,0,900,1601*p);
  else {const a=-411+1340*p;c.moveTo(0,0);c.lineTo(a+405,0);c.lineTo(a,1600);c.lineTo(0,1600);c.closePath()}
  c.clip();scene(i+1,s.end);c.restore();
  if(cut==='iris')oval(450,750,1000*p,1000*p,null,hi,6);
  if(cut==='slant'){const a=-411+1340*p;line(a+405,0,a,1600,hi,14)}
  if(cut==='wipe')line(0,1601*p,900,1601*p,hi,9)
 }
 lettering(i,t)
};
})();
