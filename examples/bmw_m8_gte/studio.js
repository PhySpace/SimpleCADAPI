// Inspect the SDK triangulation in a small, offline studio.
const T=THREE, $=id=>document.getElementById(id);
const canvas=$('viewport'), renderer=new T.WebGLRenderer({canvas,antialias:true,alpha:true,preserveDrawingBuffer:true});
const scene=new T.Scene(), centre=new T.Vector3(2450,0,579);
const camera=new T.PerspectiveCamera(26,1,15,44000);
camera.up.set(0,0,1);
const controls=new T.OrbitControls(camera,canvas);
controls.enableDamping=false;
controls.minDistance=600;
controls.maxDistance=32000;
const layers={}, mode={value:0}, angle={value:0.78}, density={value:12};
const render=()=>renderer.render(scene,camera);
controls.addEventListener('change',render);

function lettering(text,size,bg) {
  const texture=document.createElement("canvas");
  texture.width=1024;texture.height=512;
  const c=texture.getContext('2d');
  c.fillStyle=bg;c.fillRect(0,0,1024,512);c.fillStyle='#fff';
  c.textAlign="center";c.textBaseline="middle";c.font="bold "+size+"px Arial";
  c.fillText(text,512,272,968);
  return new T.CanvasTexture(texture);
}
const plate=lettering("1",406,"#0c1118"), banner=lettering("M  Motorsport",118,"#10161f");
const vertexShader=`
varying vec3 P,N;
void main(){
  P=position; N=normal;
  gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
}`;
const fragmentShader=`
varying vec3 P,N;
uniform float mode,angle,density,category,gloss,shine;
uniform vec3 paint;
uniform sampler2D plate,banner;
float band(float x,float a,float b,float t){
 return smoothstep(a-t,a+t,x)*(1.-smoothstep(b-t,b+t,x));
}
vec3 motorsport(vec3 base,vec3 n){
 float x=P.x,y=P.y,z=P.z, a=abs(y);
 vec3 navy=vec3(.038,.094,.236),blue=vec3(.116,.498,.907),red=vec3(.878,.044,.143);
 if(category==1.){
   if(a>810. && x>1370. && x<4610.) {
     float v=z-0.22*(x-2300.)-70.*sin(x*.002)+64.;
     float h=clamp((x-1470.)/1200.,0.,1.);
     if(x>1600. && z>185. && z<857.){
        if(v>75. && v<292.) base=red;
        if(v>292. && v<527.) base=navy;
        if(v>527. && v<766.) base=blue;
        if(x<2250. && z>225.+.96*(x-1750.)) base=paint;
        if(x>3380. && a>907. && z>740.+(x-3530.)*.26) base=paint;
     }
     if(x>1988. && x<2390. && z>270. && z<661.){
       vec2 uv=vec2((x-1988.)/402.,(z-270.)/391.);
        uv.x=.5+.621*(uv.x-.5);
        if(y>0.)uv.x=1.-uv.x;
       base=texture2D(plate,uv).rgb;
       if(uv.y>.796)base=vec3(.08);
       if(uv.y<.056)base=red;
       if(uv.x<.01||uv.x>.99||uv.y<.01||uv.y>.99)base=vec3(.87);
     }
   }
   if(x<1530. && a<740. && z>488.){
     float d=y+.298*x;
     if(d>62. && d<444.)base=navy;
     if(d>-140. && d<=62.)base=blue;
     if(d>-262. && d<=-140.)base=red;
   }
   if(x>4270. && z>521. && z<640. && a<940.)base=blue;
 }
 if(category==2. && x>1980. && x<2440. && a<650.){
   float r=x-2040.-y*y*.00028;
   if(r>0.) base=texture2D(banner,vec2(.5-y/1310.,.5+(r-90.)/440.)).rgb;
 }
 if(category==3. && abs(y)<555.){
    float d=y+.15*(x-2510.);
    if(d>-360. && d<-225.)base=blue;
    if(d>=-225. && d<-77.)base=navy;
    if(d>=-77. && d<50.)base=red;
 }
 return base;
}
void main(){
 vec3 v=normalize(cameraPosition-P);
 vec3 n=normalize(N);
 if(dot(v,n)<0.)n=-n;
 vec3 R=reflect(-v,n);
 float f=pow(1.-max(0., dot(n,v)),3.);
 float sky=smoothstep(-.35,.56,R.z);
 float key=max(0.,dot(n,normalize(vec3(-.45,-.25,.86))));
 float edge=band(R.z-.048*R.y,.53,.88,.027)+.73*band(R.z,-.13,-.055,.015);
 float softbox=pow(max(0.,dot(R,normalize(vec3(-.65,-.08,.55)))),24.);
 float strip=band(R.y+.35*R.x,-.15,.08,.02)*smoothstep(.18,.44,R.z);
 float light=.52+.286*key+.079*n.z+.052*n.y;
 vec3 base=mode==0.?motorsport(paint,n):paint;
 if(category==2.)light=.63;
 vec3 c=base*light+(vec3(.80,.90,1.)*(.075*sky+.1*softbox+.088*edge+.067*strip)+.22*f)*gloss;
 c+=vec3(1.,.92,.83)*shine*.25*(edge+softbox+strip);
 c*=.60+.4*smoothstep(0.,340.,P.z);
 if(category==4.)c=paint*(1.+.45*key);
 if(category==5.)c*=.46;
 if(mode==2. && category!=4. && category!=5.){
    vec3 axis=normalize(vec3(.83*cos(angle),sin(angle),.57));
    float phase=density*3.1416*dot(R,axis);
    float k=max(.005,fwidth(phase));
    float stripe=mix(smoothstep(-.55*k,.55*k,cos(phase)),.5,smoothstep(2.,4.,k));
    c=mix(vec3(.042,.065,.087),vec3(.94,.97,.99),stripe);
 }
 if(mode==3.)c=mix(c,vec3(.27,.64,.81),.16);
 gl_FragColor=vec4(c,1.);
}`;

// Keep each OCCT face separate. Interior tessellation edges occur twice in that face.
function boundaries(g){
 const arr=g.index.array, n=g.attributes.position.count, open=new Map();
 for(let i=0;i<arr.length;i+=3){
   for(let k=0;k<3;k++){
     const a=arr[i+k],b=arr[i+(k+1)%3],id=Math.min(a,b)*n+Math.max(a,b);
     if(!open.delete(id))open.set(id,[a,b]);
   }
 }
 const geo=new T.BufferGeometry();
 geo.setAttribute("position",g.attributes.position);
 geo.setIndex([...open.values()].flat());
 return geo;
}

async function mesh([name,style,count,blob]){
  const stream=new Blob([Uint8Array.from(atob(blob),ch=>ch.charCodeAt(0))]).stream().pipeThrough(new DecompressionStream('deflate'));
  const bytes=await new Response(stream).arrayBuffer();
  const g=new T.BufferGeometry();
  g.setAttribute('position',new T.BufferAttribute(new Float32Array(bytes,0,count*3),3));
  g.setAttribute('normal',new T.BufferAttribute(new Int16Array(bytes,count*12,count*3),3,true));
  g.setIndex(new T.BufferAttribute(new Uint32Array(bytes.slice(count*18)),1));
  const category=style==='pearl'?1:style==='glass'||style==='smoke'?2:style==='roof'?3:
    ['red','led','amber'].includes(style)?4:style==='intake'?5:0;
  const gloss=({pearl:1.04,glass:1.24,smoke:.82,roof:1.14,carbon:.61,rubber:.25,tireEdge:.28,
    trim:.53,bronze:.82,alloy:.57,chrome:1.,intake:.1,gunmetal:.39,lamp:.56,led:0})[style]??.75;
  const mat=new T.ShaderMaterial({vertexShader,fragmentShader,side:T.DoubleSide,extensions:{derivatives:true},
    uniforms:{paint:{value:new T.Color('#'+data.colors[style])},category:{value:category},mode,angle,density,
      gloss:{value:gloss},shine:{value:['bronze','chrome','alloy','bright'].includes(style)?1:0},
      banner:{value:banner},plate:{value:plate}}});
  const group=layers[name]??=new T.Group();
  group.add(new T.Mesh(g,mat));
  if(['Coachwork','Canopy','Wing','Mirrors'].includes(name)){
    const outline=new T.LineSegments(boundaries(g),new T.LineBasicMaterial({color:0x113c54}));
    outline.visible=false;outline.name="seams";group.add(outline);
  }
}

function shade(x,y,w,h,opacity,p){
  const shadow=new T.Mesh(new T.PlaneGeometry(w,h),new T.ShaderMaterial({
    vertexShader:'varying vec2 p; void main(){p=2.*uv-1.;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',
    fragmentShader:'varying vec2 p; void main(){float d=pow(abs(p.x),'+p+'.)+pow(abs(p.y),'+p+'.);gl_FragColor=vec4(.043,.053,.063,'+opacity+'*(1.-smoothstep(.08,1.,d)));}',
    transparent:true,depthWrite:false}));
  shadow.position.set(x,y,-2);scene.add(shadow);
}
let current=0;
function frame(i){
  current=i;
  const aspect=canvas.clientWidth/canvas.clientHeight;
  const pos=[[-.86,-1.23,.38],[-1,0,.009],[0,-1,.008],[0,0,1],[.86,-1.23,.43]][i];
  camera.up.set(0,0,1);
  if(i===3)camera.up.set(0,1,0);
  const scale=Math.max([5920,2920,5900,6060,6340][i]/aspect, [2950,2250,2250,3300,2950][i]);
  camera.fov=i===0||i===4?22:3;
  const dist=scale/(2*Math.tan(camera.fov*Math.PI/360));
  camera.near=dist*.024;camera.far=dist*6;camera.aspect=aspect;
  controls.maxDistance=dist*3;controls.minDistance=dist*.08;
  controls.target.copy(centre);
  camera.position.set(...pos).normalize().multiplyScalar(dist).add(centre);
  camera.updateProjectionMatrix();controls.update();render();
}
function size(){
 renderer.setPixelRatio(Math.min(devicePixelRatio,2));
 renderer.setSize(canvas.clientWidth,canvas.clientHeight,false);
 frame(current);
}
function buttons(id,action){
 const items=[...$(id).children];
 const pick=i=>{items.forEach((b,j)=>b.setAttribute('aria-pressed',i===j));action(i)};
 items.forEach((b,i)=>b.onclick=()=>pick(i));pick(0);
}
async function start(){
 await Promise.all(data.meshes.map(mesh));
 const names={Coachwork:"车身",Canopy:"座舱",Intakes:"进气与散热",Aero:"前唇与侧裙",Lighting:"灯组",
    Wheels:"轮毂",Tires:"轮胎",Trim:"饰件",Mirrors:"后视镜",Diffuser:"扩散器",Wing:"尾翼"};
 for(const [key,label] of Object.entries(names)){
   const layer=layers[key];scene.add(layer);
   const wrap=document.createElement('label'), input=document.createElement('input');
   input.type="checkbox";input.checked=true;input.onchange=()=>{layer.visible=input.checked;render()};
   wrap.append(input,label);$('layers').append(wrap);
 }
 shade(2440,0,6750,3100,.41,4);shade(2540,0,5530,2280,.69,6);
 for(let x of [920,3800])for(let y of [-840,840])shade(x,y,1050,780,.86,2);
 const checks=data.checks;
 for(const [name,label] of Object.entries({length:'车长',width:'车宽',height:'车高',wheelbase:'轴距'}))
    $('metrics').innerHTML+='<div><small>'+label+'</small><strong>'+Math.round(checks[name])+'</strong></div>';
 for(const [key,m] of Object.entries(data.joins))
    $('checks').innerHTML+='<tr><td>'+key+'</td><td>'+m.max_angle_deg.toExponential(1)+'°</td></tr>';
 $('facts').textContent=checks.objects+' 个几何对象 · 前后轮间隙 '+checks.clearance[0]+' / '+checks.clearance[2]+' mm';
 for(const [filename,content] of Object.entries(files)){
   const button=document.createElement('button');
   button.textContent=filename.split('.').pop().toUpperCase();
   button.onclick=async()=>{
     const raw=Uint8Array.from(atob(content),ch=>ch.charCodeAt(0));
     const bytes=await new Response(new Blob([raw]).stream().pipeThrough(new DecompressionStream('deflate'))).blob();
     const link=document.createElement('a');link.href=URL.createObjectURL(bytes);link.download=filename;
     link.click();setTimeout(()=>URL.revokeObjectURL(link.href),30000);
   };
   $('downloads').append(button);
 }
 size();window.addEventListener('resize',size);
 buttons('views',frame);
 buttons('modes',i=>{mode.value=i;$('zebra').hidden=i!==2;
   scene.traverse(o=>{if(o.name==='seams')o.visible=i===3});render()});
 $('angle').oninput=e=>{angle.value=e.target.value*Math.PI/180;render()};
 $('density').oninput=e=>{density.value=Number(e.target.value);render()};
 $('status').hidden=true;
}
start().catch(e=>{$('status').textContent=e.message;console.error(e)});
