const $ = id => document.getElementById(id);
const scenes = JSON.parse($('data').textContent);
const view = SurfaceView;
const metrics = { gap:['间隙','mm'], angle_deg:['法向角','°'], curvature_jump:['曲率差','mm⁻¹'] };
const padded = i => String(i+1).padStart(2,'0');
let scene, step, activeStep, comparing=false, zebra=true, marked=false, sweep=false;
let metric, traceIndex, hoverIndex, sourceText;
function button(parent,text,handler,active=false){
  const b = document.createElement('button');
  b.textContent = text;
  b.onclick=handler;
  pressed(b,active);
  parent.append(b);
  return b;
}
function pressed(b,state){
  b.classList.toggle('active',state);
  b.setAttribute('aria-pressed',String(state));
}
function number(x){
  if(x===0)return '0';
  if(Math.abs(x)<1e-16)return '<1e-16';
  if(Math.abs(x)<.001)return x.toExponential(2);
  return String(+x.toPrecision(4));
}
function highlight(source){
  const safe=s=>s.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
  const token=/(#[^\n]*|"""[^]*?"""|"[^"\n]*"|'[^'\n]*'|\b(?:import|as|from|def|return|for|in|if|and|or|assert|True|False|None)\b|\b\d+(?:\.\d+)?(?:e[+-]?\d+)?\b|\bs\.\w+)/g;
  return source.split(token).map((part,i)=>{
    if(!(i%2))return safe(part);
    const tag=part.startsWith('#')?'em':/^[\d]/.test(part)?'u':/^["']/.test(part)?'b':'i';
    return '<'+tag+'>'+safe(part)+'</'+tag+'>';
  }).join('');
}
function light(){
  const deg=+$('direction').value;
  $('degrees').textContent=deg+'°';
  for(const id of ['density','direction','sweep'])$(id).disabled=!zebra;
  pressed($('solid'),!zebra); pressed($('zebra'),zebra);
  view.light(zebra,deg,+$('density').value);
}
function animate(on){
  sweep=on; view.setSweep(on); pressed($('sweep'),on);
  $('sweep').textContent=on?'Ⅱ 暂停':'▷ 扫光';
}
function choose(index){
  scene=scenes[index];
  [...$('cases').children].forEach((b,i)=>pressed(b,i===index));
  $('cases').children[index].scrollIntoView({block:'nearest',inline:'nearest'});
  $('kicker').textContent=padded(index)+' / '+scene.label;
  $('title').textContent=scene.title;
  $('density').value=scene.density;
  $('direction').value=scene.angle;
  light();
  $('steps').replaceChildren();
  scene.steps.forEach((s,i)=>{
    const b=button($('steps'),s.name,()=>go(i));
    const n=document.createElement('span');n.textContent=padded(i);b.prepend(n);
  });
  go(scene.start);
}
function go(index){
  activeStep=Math.min(scene.steps.length-1,Math.max(index,0));
  comparing=false;
  marked=!!scene.steps[activeStep].lines.length && (activeStep===0 || (scene.id==='corner' && activeStep<5));
  refresh();
}
async function refresh(){
  const idx=comparing?scene.before:activeStep;
  step=scene.steps[idx];
  metric=step.metric;hoverIndex=null;
  $('stepid').textContent='STEP '+padded(idx)+' / '+scene.steps.length.toString().padStart(2,'0');
  $('progress').textContent=padded(idx)+' / '+padded(scene.steps.length-1);
  $('stepName').textContent=step.name;
  $('description').textContent=step.description;
  $('prev').disabled=idx===0; $('next').disabled=idx===scene.steps.length-1;
  $('compare').disabled=activeStep<=scene.before;
  $('compare').textContent=comparing?'回到编辑后':'编辑前';
  pressed($('compare'),comparing);
  $('mark').disabled=!step.lines.length;
  pressed($('mark'),marked && !!step.lines.length);
  [...$('steps').children].forEach((b,i)=>pressed(b,i===idx));
  $('snippet').innerHTML=highlight(step.code);
  $('snippet').scrollTop=0;
  $('facts').replaceChildren();
  for(const [key,val] of step.facts){
    const row=document.createElement('div'), output=document.createElement('output');
    output.textContent=val;row.append(key,output);$('facts').append(row);
  }
  $('readings').hidden=!step.traces.length;
  $('join').replaceChildren();
  if(step.traces.length){
    $('sampleCount').textContent=step.traces.length+' 条 × '+step.traces[0].gap.length+' 点';
    step.traces.forEach((r,i)=>$('join').add(new Option(r.label,i)));
    readings();
  }
  $('sections').replaceChildren();
  $('status').hidden=false;
  try{
    const ok=await view.display(scene,step,marked);
    if(!ok)return;
    $('status').hidden=true;
    if(step.sections)sectionPlot();
  }catch(e){
    $('status').textContent='载入失败，请使用支持 WebGL 和解压缩的新版浏览器。';
    console.error(e);
  }
}
function readings(){
  $('metrics').replaceChildren();
  for(const [key,[label,unit]] of Object.entries(metrics)){
    const maxima=step.traces.map(r=>Math.max(...r[key]));
    const max=Math.max(...maxima);
    const b=button($('metrics'),'',()=>{metric=key;readings()},key===metric);
    b.innerHTML='最大'+label+'<strong>'+number(max)+'</strong>'+unit;
    b.title='全部接缝最大值 · 点击查看该项曲线';
    if(key===metric)traceIndex=maxima.indexOf(max);
  }
  $('join').value=String(traceIndex);
  plot();
}
function plot(){
  if(!step || !step.traces.length)return;
  const trace=step.traces[traceIndex], values=trace[metric], max=Math.max(...values);
  const canvas=$('plot'),w=canvas.clientWidth,h=canvas.clientHeight,d=devicePixelRatio;
  canvas.width=Math.round(w*d);canvas.height=Math.round(h*d);
  const c=canvas.getContext('2d');c.scale(d,d);
  const x=i=>2+(w-4)*i/(values.length-1), y=v=>h-6-(h-12)*v/Math.max(max,1e-10);
  c.strokeStyle='#30363b';c.lineWidth=1;
  for(let j=0;j<=4;++j){
    const v=6+(h-12)*j/4;
    c.beginPath();c.moveTo(0,v);c.lineTo(w,v);c.stroke();
  }
  c.beginPath();values.forEach((v,i)=>c.lineTo(x(i),y(v)));
  c.strokeStyle='#c8f772';c.lineWidth=1.8;c.stroke();
  c.lineTo(w,h);c.lineTo(0,h);
  const grad=c.createLinearGradient(0,0,0,h);
  grad.addColorStop(0,'#bafa6038');grad.addColorStop(1,'#bafa6000');
  c.fillStyle=grad;c.fill();
  const i=hoverIndex??values.indexOf(max);
  c.beginPath();c.arc(x(i),y(values[i]),3.1,0,2*Math.PI);c.fillStyle='#c8f772';c.fill();
  $('chartValue').textContent=(hoverIndex==null?'峰值 ':Math.round(i*100/(values.length-1))+'% · ')+number(values[i])+' '+metrics[metric][1];
  view.hover(hoverIndex==null?null:trace.points[i]);
}
function sectionPlot(){
  const host=$('sections');
  host.innerHTML='<svg viewBox="0 0 330 110" aria-label="当前截面和其余五道截面"></svg><label>截面<input id="slice" type="range" min="0" max="5" step="1" value="2" aria-label="截面位置"><output id="height"></output></label>';
  const svg=host.firstElementChild;
  function select(){
    const current=+$('slice').value;
    const item=step.sections[current];
    $('height').textContent=(current*20)+'% · '+number(item.height)+' mm';
    const curve=(row,on)=>'<polyline fill="none" stroke="'+(on?'#c8f772':'#46535c')+'" stroke-width="'+(on?3:1.4)+'" points="'+row.points.map(p=>[165+p[1]*.9,36-p[2]*.82].join(',')).join(' ')+'"/>';
    svg.innerHTML=step.sections.map(r=>curve(r,false)).join('')+curve(item,true);
    view.cut(item.points);
  }
  $('slice').oninput=select; select();
}
function code(all){
  // Only the complete script is intended to run on its own.
  sourceText=all?scene.source:step.code;
  $('filename').textContent=scene.id+'.py'+(all?'':'  /  '+step.name);
  $('source').innerHTML=highlight(sourceText);
  $('copy').textContent='复制';
  $('save').hidden=!all;
  $('modal').showModal();$('source').scrollTop=0;
}
$('save').onclick=()=>{
  const link=document.createElement('a');
  link.href=URL.createObjectURL(new Blob([sourceText],{type:'text/plain;charset=utf-8'}));
  link.download=scene.id+'.py';link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),1000);
};
$('copy').onclick=async()=>{
  try{await navigator.clipboard.writeText(sourceText);$('copy').textContent='已复制'}
  catch{const range=document.createRange();range.selectNodeContents($('source'));const sel=getSelection();
    sel.removeAllRanges();sel.addRange(range);$('copy').textContent=document.execCommand('copy')?'已复制':'请手动复制'}
};
$('close').onclick=()=>$('modal').close();
$('allCode').onclick=()=>code(true);
$('expand').onclick=()=>code(false);
$('compare').onclick=()=>{comparing=!comparing;refresh()};
$('home').onclick=view.home;
$('focus').onclick=view.detail;
$('mark').onclick=()=>{marked=!marked;pressed($('mark'),marked);view.marks(marked)};
$('density').oninput=$('direction').oninput=light;
$('zebra').onclick=()=>{zebra=true;light()};
$('solid').onclick=()=>{zebra=false;animate(false);light()};
$('sweep').onclick=()=>animate(!sweep);
$('prev').onclick=()=>go(scene.steps.indexOf(step)-1);
$('next').onclick=()=>go(scene.steps.indexOf(step)+1);
$('join').onchange=()=>{traceIndex=+$('join').value;plot()};
$('plot').onpointermove=e=>{
  const f=Math.max(0,Math.min(1,e.offsetX/$('plot').clientWidth));
  hoverIndex=Math.round(f*(step.traces[traceIndex].points.length-1));plot();
};
$('plot').onpointerleave=()=>{hoverIndex=null;plot()};
new ResizeObserver(plot).observe($('plot'));
window.addEventListener('keydown',e=>{
  if($('modal').open || ['INPUT','SELECT'].includes(e.target.tagName))return;
  if(e.key==='ArrowLeft')$('prev').click();
  if(e.key==='ArrowRight')$('next').click();
});
scenes.forEach((s,i)=>button($('cases'),s.title,()=>{
  history.replaceState(null,'','#'+s.id);choose(i);
}));
choose(Math.max(0,scenes.findIndex(s=>s.id===location.hash.slice(1))));
