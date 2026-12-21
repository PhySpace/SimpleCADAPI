// Meshes are triangulated by OCCT. Never weld vertices or average normals across a seam.
const SurfaceView = (() => {
  const T = THREE;
  const canvas = document.getElementById('model');
  const renderer = new T.WebGLRenderer({ canvas, alpha:true, antialias:true, preserveDrawingBuffer:true });
  const world = new T.Scene(), camera = new T.PerspectiveCamera(28, 1, .01, 10000);
  camera.up.set(0,0,1);
  const orbit = new T.OrbitControls(camera, canvas);
  orbit.enableDamping = false;
  const group = new T.Group(), marks = new T.Group(), section = new T.Group();
  world.add(group, marks, section);
  const uniforms = {
    zebra:{ value:true }, angle:{ value:.6 }, density:{ value:8 }, offset:{ value:0 }
  };
  const vertexShader = `
    varying vec3 N, P;
    void main(){
      N = normalMatrix * normal;
      vec4 pos = modelViewMatrix * vec4(position,1.);
      P = pos.xyz;
      gl_Position = projectionMatrix * pos;
    }`;
  // Equally spaced bands in a distant spherical reflector. Use the screen-space derivative
  // to filter stripes at grazing angles. The phase and light direction never depend on the mesh.
  const fragmentShader = `
    varying vec3 N, P;
    uniform float angle, density, offset, kind;
    uniform bool zebra;
    void main() {
      vec3 n = normalize(N), v = normalize(-P);
      if(dot(v,n)<0.) n = -n;
      vec3 r = reflect(-v,n);
      vec3 axis = vec3(cos(angle), sin(angle), 0.);
      float phase = asin(clamp(dot(r,axis),-.99999,.99999)) * density * 2. + offset;
      float width = max(.004, fwidth(phase));
      float band = smoothstep(-.52*width,.52*width,cos(phase)+.035);
      band = mix(band,.5,smoothstep(1.8,5.,width));
      float sky = .5+.5*r.y;
      float rim = pow(1.-max(0.,dot(v,n)),3.);
      float key = max(dot(n,normalize(vec3(-.45,.84,.5))),0.);
      float box = pow(max(0.,dot(r,normalize(vec3(-.55,.8,.22)))),20.);
      float lamp = smoothstep(.76,.79,r.y) + .7*smoothstep(.8,.84,-r.x);
      vec3 steel = mix(vec3(.20,.24,.30),vec3(.68,.77,.845),sky)*(.80+.22*key)
                   + .175*lamp + .32*box + rim*.13;
      vec3 ink = vec3(.058,.077,.10)+.055*sky+rim*.17+.055*box;
      vec3 pearl = vec3(.79,.82,.84)+.13*sky+.062*key;
      vec3 color = zebra ? mix(ink,pearl,band) : steel;
      if(kind==1. && !zebra) color = mix(steel,vec3(.92,.55,.19)*(.68+.46*sky+.19*box),.83);
      if(kind==2.) color = mix(vec3(.12,.20,.245),vec3(.45,.60,.65),sky)+.09*lamp+.16*rim;
      if(kind==3.) color = vec3(.045,.06,.08)+.075*sky+.065*rim;
      if(kind==4.) color = steel*1.12;
      gl_FragColor=vec4(color,1.);
    }`;
  const materials = {};
  ['body','accent','glass','trim','metal'].forEach((name,i) => {
    materials[name] = new T.ShaderMaterial({uniforms:{...uniforms,kind:{value:i}}, vertexShader,
      fragmentShader, side:T.DoubleSide, extensions:{derivatives:true}});
  });
  const markerMat = new T.MeshBasicMaterial({color:0xc8f772, depthTest:false,depthWrite:false});
  const marker = new T.Mesh(new T.SphereGeometry(1,18,14),markerMat);
  marker.renderOrder=8; marker.visible=false;
  world.add(marker);
  let current, bounds, radius, geometries=[], revision=0, moving=false, animation, framed=false;
  const paint = () => renderer.render(world,camera);
  orbit.addEventListener('change',paint);
  function resize(){
    const w=canvas.clientWidth, h=canvas.clientHeight;
    renderer.setPixelRatio(Math.min(devicePixelRatio,2));
    renderer.setSize(w,h,false);
    const previous = camera.aspect;
    camera.aspect=w/h;
    camera.updateProjectionMatrix();
    if (framed && Math.abs(previous-camera.aspect)>.01) home();
    paint();
  }
  orbit.addEventListener('start',()=>{framed=false});
  new ResizeObserver(resize).observe(canvas);
  resize();

  async function decode([nv, nt, code]){
    const bytes=Uint8Array.from(atob(code), ch=>ch.charCodeAt(0));
    const stream=new Blob([bytes]).stream().pipeThrough(new DecompressionStream('deflate'));
    const buf=await new Response(stream).arrayBuffer();
    const geometry=new T.BufferGeometry();
    geometry.setAttribute('position',new T.BufferAttribute(new Float32Array(buf,0,nv*3),3));
    geometry.setAttribute('normal',new T.BufferAttribute(new Int16Array(buf,12*nv,nv*3),3,true));
    // A 16-bit alignment between vertex and index blocks is possible.
    geometry.setIndex(new T.BufferAttribute(new Uint32Array(buf.slice(18*nv),0,nt*3),1));
    geometry.computeBoundingBox();
    return geometry;
  }
  function home(){
    if(!current || !bounds) return;
    const pivot = bounds.getCenter(new T.Vector3());
    // Use the full case for framing so switching a step never moves the camera.
    const eye=new T.Vector3(...current.eye).normalize();
    const right=camera.up.clone().cross(eye).normalize();
    const up=eye.clone().cross(right);
    const p=new T.Vector3(), slope=Math.tan(camera.fov*Math.PI/360);
    let dist=0;
    for (const mesh of geometries) {
      const positions=mesh.getAttribute('position');
      for(let i=0;i<positions.count;++i){
        p.fromBufferAttribute(positions,i).sub(pivot);
        const half=Math.max(Math.abs(p.dot(right))/(camera.aspect*.87),Math.abs(p.dot(up))/.77);
        dist=Math.max(dist,half/slope+p.dot(eye));
      }
    }
    camera.near=radius*.01;
    camera.far=radius*50;
    camera.position.copy(eye).multiplyScalar(dist).add(pivot);
    camera.updateProjectionMatrix();
    orbit.minDistance=radius*.32;
    orbit.maxDistance=radius*18;
    framed=true;
    orbit.target.copy(pivot);
    orbit.update();
    paint();
  }
  function detail(){
    if(!current)return;
    const targets = {
      corner: [38,-24,38],door: [0,-30,510],fade: [325,0,4],
      tee: [12,-11,25],repair: [18,4,38],window: [0,30,30]
    };
    const target=new T.Vector3(...targets[current.id]);
    camera.position.fromArray(current.eye).normalize().multiplyScalar(radius*1.57).add(target);
    orbit.target.copy(target);
    orbit.update();
    framed=false;
    paint();
  }
  function release(layer){
    layer.children.forEach(m=>{m.geometry.dispose();m.material.dispose()});
    layer.clear();
  }
  function stroke(points, layer, color, size){
    const pts=points.map(p=>new T.Vector3(...p)).filter((p,i,list)=>!i||p.distanceToSquared(list[i-1])>1e-16);
    if(pts.length<2) return;
    const path=new T.CatmullRomCurve3(pts);
    const tube=new T.TubeGeometry(path,Math.max(64,pts.length*2),size*radius,7,false);
    const line=new T.Mesh(tube,new T.MeshBasicMaterial({color}));
    layer.add(line);
  }
  async function display(scene, step, marked){
    const request=++revision;
    const changed=current!==scene;
    if(changed){
      const loaded=await Promise.all(scene.meshes.map(decode));
      if(request!==revision){loaded.forEach(g=>g.dispose());return false}
      geometries.forEach(g=>g.dispose());
      geometries=loaded; current=scene;
      bounds=new T.Box3();
      geometries.forEach(g=>bounds.union(g.boundingBox));
      radius=bounds.getSize(new T.Vector3()).length()*.5;
    }
    group.clear();
    step.meshes.forEach(([index,style])=>group.add(new T.Mesh(geometries[index],materials[style])));
    release(marks); release(section); marker.visible=false;
    step.lines.forEach(row=>stroke(row,marks,0xff9941,.004));
    marks.visible=marked;
    if(changed)home();
    paint();
    return true;
  }
  function setSweep(enable){
    moving=enable;
    cancelAnimationFrame(animation);
    let previous=performance.now();
    function tick(now){
      uniforms.offset.value=(uniforms.offset.value+Math.min(now-previous,80)*.0028)%(2*Math.PI);
      previous=now;
      paint(); animation=requestAnimationFrame(tick);
    }
    if(moving)animation=requestAnimationFrame(tick);
    else {uniforms.offset.value=0;paint()}
  }
  return {
    display,home,detail,setSweep,
    light(zebra,angle,density){
      uniforms.zebra.value=zebra; uniforms.angle.value=angle*Math.PI/180; uniforms.density.value=density; paint();
    },
    marks(on){marks.visible=on;paint()},
    cut(points){release(section);if(points)stroke(points,section,0xc8f772,.004);paint()},
    hover(point){
      marker.visible=!!point;
      if(point){marker.position.fromArray(point);marker.scale.setScalar(radius*.013)}
      paint();
    }
  };
})();
