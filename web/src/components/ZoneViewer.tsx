import {useEffect,useRef,useState} from 'react';
import * as THREE from 'three';
import {OrbitControls} from 'three/examples/jsm/controls/OrbitControls.js';
import type {Cell,Mass,P3,Study,Zone} from '../api';
import {kpa} from '../api';

export type ZoneView='zones'|'suction'|'pressure';
export type Picked={kind:'zone';massId:string;zone:Zone}|{kind:'cell';massId:string;cell:Cell};

// Sign colours as in CurtainWallFrameSizer: green for suction (negative), orange for pressure.
export const ZONE_COLORS:Record<string,string>={D:'#EA560D',E:'#A7B1BA',A:'#2F6B3B',F:'#2F6B3B',B:'#5E9367',G:'#5E9367',C:'#A3C3A9',H:'#A3C3A9',I:'#DCE6DE'};
const LOW=new THREE.Color('#377944'),ZERO=new THREE.Color('#E6E8EA'),HIGH=new THREE.Color('#EA560D');

export function envelopeRange(study:Study|null,view:ZoneView){
  const cells=study?.blocks.flatMap(b=>b.envelope??[])??[];
  const vals=cells.map(c=>view==='suction'?c.w_min:c.w_max).filter((v):v is number=>v!==null);
  return vals.length?{min:Math.min(...vals),max:Math.max(...vals)}:null;
}
function rampColor(value:number|null,view:ZoneView,range:{min:number;max:number}|null){
  if(value===null||!range)return new THREE.Color('#cfd3d7');
  if(view==='suction')return ZERO.clone().lerp(LOW,range.min<0?Math.min(1,value/range.min):0);
  return ZERO.clone().lerp(HIGH,range.max>0?Math.min(1,value/range.max):0);
}

function quad(points:P3[],color:THREE.Color,offsetOut:THREE.Vector3){
  const g=new THREE.BufferGeometry();
  const v=points.map(p=>new THREE.Vector3(...p).add(offsetOut));
  g.setFromPoints([v[0],v[1],v[2],v[0],v[2],v[3]]);g.computeVertexNormals();
  const mesh=new THREE.Mesh(g,new THREE.MeshLambertMaterial({color,side:THREE.DoubleSide,polygonOffset:true,polygonOffsetFactor:1,polygonOffsetUnits:1}));
  const lines=new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(v),new THREE.LineBasicMaterial({color:'#3a434c',transparent:true,opacity:0.55}));
  return [mesh,lines] as const;
}

/** Free the graphics memory of everything under root (geometries and materials). */
function disposeTree(root:THREE.Object3D){
  root.traverse(o=>{const item=o as THREE.Object3D&{geometry?:THREE.BufferGeometry;material?:THREE.Material|THREE.Material[]};
    item.geometry?.dispose();const mat=item.material;if(Array.isArray(mat))mat.forEach(x=>x.dispose());else mat?.dispose();});
}
const SELECTED=new THREE.Color('#ffd400');
function samePick(a:Picked,b:Picked|null){
  if(!b||a.kind!==b.kind||a.massId!==b.massId)return false;
  return a.kind==='zone'?b.kind==='zone'&&a.zone===b.zone:b.kind==='cell'&&a.cell===b.cell;
}

function massSolid(m:Mass){
  if(m.solid){const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute(m.solid.vertices.flat(),3));g.setIndex(m.solid.triangles.flat());g.computeVertexNormals();return g;}
  const outer=m.footprint[0]??[];const shape=new THREE.Shape(outer.map(([x,y])=>new THREE.Vector2(x,y)));
  for(const hole of m.footprint.slice(1))shape.holes.push(new THREE.Path(hole.map(([x,y])=>new THREE.Vector2(x,y))));
  const g=new THREE.ExtrudeGeometry(shape,{depth:m.height_m,bevelEnabled:false});g.translate(0,0,m.base_m);return g;
}

export function ZoneViewer({study,view,direction,selected,onPick}:{study:Study|null;view:ZoneView;direction:number;selected:Picked|null;onPick:(p:Picked|null)=>void}){
  const hostRef=useRef<HTMLDivElement>(null);
  const ctx=useRef<{renderer:THREE.WebGLRenderer;scene:THREE.Scene;camera:THREE.PerspectiveCamera;controls:OrbitControls;group:THREE.Group;pickables:THREE.Mesh[];fitted:string}|null>(null);
  const pickRef=useRef(onPick);pickRef.current=onPick;
  const [tip,setTip]=useState<{x:number;y:number;text:string;sub:string}|null>(null);
  const [error,setError]=useState('');
  useEffect(()=>{
    const host=hostRef.current;if(!host)return;
    let renderer:THREE.WebGLRenderer;
    try{renderer=new THREE.WebGLRenderer({antialias:true,alpha:true});}catch{setError('The 3D view could not start (WebGL unavailable).');return;}
    renderer.setPixelRatio(Math.min(2,window.devicePixelRatio));host.appendChild(renderer.domElement);
    const scene=new THREE.Scene();
    const camera=new THREE.PerspectiveCamera(35,1,0.5,5000);camera.up.set(0,0,1);camera.position.set(-60,-80,60);
    scene.add(new THREE.HemisphereLight('#ffffff','#c9ced3',2.2));
    const sun=new THREE.DirectionalLight('#ffffff',1.1);sun.position.set(-40,-70,120);scene.add(sun);
    const grid=new THREE.GridHelper(400,40,'#d9dcdf','#eceef0');grid.rotation.x=Math.PI/2;scene.add(grid);
    const group=new THREE.Group();scene.add(group);
    const controls=new OrbitControls(camera,renderer.domElement);
    // Same navigation as CurtainWallFrameSizer: right drag orbits, Shift + right drag pans, wheel zooms.
    controls.mouseButtons={LEFT:null as unknown as THREE.MOUSE,MIDDLE:THREE.MOUSE.PAN,RIGHT:THREE.MOUSE.ROTATE};
    controls.enableDamping=true;
    const state={renderer,scene,camera,controls,group,pickables:[] as THREE.Mesh[],fitted:''};ctx.current=state;
    const resize=()=>{const w=host.clientWidth,h=host.clientHeight;renderer.setSize(w,h);camera.aspect=w/Math.max(1,h);camera.updateProjectionMatrix();};
    const ro=new ResizeObserver(resize);ro.observe(host);resize();
    let frame=0;const loop=()=>{frame=requestAnimationFrame(loop);controls.update();renderer.render(scene,camera);};loop();
    const ray=new THREE.Raycaster(),mouse=new THREE.Vector2();
    const hit=(event:PointerEvent)=>{const r=renderer.domElement.getBoundingClientRect();mouse.set(((event.clientX-r.left)/r.width)*2-1,-((event.clientY-r.top)/r.height)*2+1);ray.setFromCamera(mouse,camera);return ray.intersectObjects(state.pickables,false)[0]?.object.userData.picked as Picked|undefined;};
    const move=(event:PointerEvent)=>{const p=hit(event);if(!p){setTip(null);return;}const r=host.getBoundingClientRect();
      setTip(p.kind==='zone'?{x:event.clientX-r.left+14,y:event.clientY-r.top-40,text:`Zone ${p.zone.zone} · ${p.zone.surface}`,sub:`+${kpa(p.zone.w_max)} / ${kpa(p.zone.w_min)} kN/m²`}:{x:event.clientX-r.left+14,y:event.clientY-r.top-40,text:`${p.cell.surface} envelope`,sub:`+${kpa(p.cell.w_max)} / ${kpa(p.cell.w_min)} kN/m²`});};
    let down:{x:number;y:number}|null=null;
    const pdown=(e:PointerEvent)=>{if(e.button===0)down={x:e.clientX,y:e.clientY};};
    const pup=(e:PointerEvent)=>{if(e.button!==0||!down)return;if(Math.hypot(e.clientX-down.x,e.clientY-down.y)<4)pickRef.current(hit(e)??null);down=null;};
    const el=renderer.domElement;el.addEventListener('pointermove',move);el.addEventListener('pointerdown',pdown);el.addEventListener('pointerup',pup);el.addEventListener('contextmenu',e=>e.preventDefault());
    return ()=>{cancelAnimationFrame(frame);ro.disconnect();controls.dispose();disposeTree(scene);renderer.dispose();el.remove();ctx.current=null;};
  },[]);

  // Rebuild the model only when the study, view or direction changes; selection just recolours (below).
  useEffect(()=>{
    const c=ctx.current;if(!c)return;
    disposeTree(c.group);c.group.clear();c.pickables=[];
    if(!study)return;
    const range=envelopeRange(study,view);
    const box=new THREE.Box3();
    for(const m of study.masses){
      const block=study.blocks.find(b=>b.mass_id===m.id);
      const solid=massSolid(m);solid.computeBoundingBox();box.union(solid.boundingBox!);
      if(!block?.in_scope){
        const mesh=new THREE.Mesh(solid,new THREE.MeshLambertMaterial({color:'#d6dade',transparent:true,opacity:0.8}));
        c.group.add(mesh,new THREE.LineSegments(new THREE.EdgesGeometry(solid,20),new THREE.LineBasicMaterial({color:'#8a939c'})));continue;
      }
      solid.dispose();// only needed for the bounds
      // Faces are drawn a hair outside the block so their outlines read cleanly.
      const out=(surface:string)=>{if(surface==='R')return new THREE.Vector3(0,0,0.02);const f=block.faces!.find(x=>x.id===surface)!;return new THREE.Vector3(f.normal[0]*0.02,f.normal[1]*0.02,0);};
      if(view==='zones'){
        const dir=block.directions![direction];
        for(const z of dir.zones){
          const color=new THREE.Color(ZONE_COLORS[z.zone]??'#cfd3d7');
          const [mesh,lines]=quad(z.polygon,color,out(z.surface));mesh.userData={picked:{kind:'zone',massId:m.id,zone:z},base:color};c.pickables.push(mesh);c.group.add(mesh,lines);
        }
        const f=block.faces![direction];const mid=new THREE.Vector3((f.start[0]+f.end[0])/2,(f.start[1]+f.end[1])/2,(block.height_m??10)*0.5+(block.base_m??0));
        const n=new THREE.Vector3(f.normal[0],f.normal[1],0);const len=Math.max(8,(block.height_m??10)*0.45);
        c.group.add(new THREE.ArrowHelper(n.clone().negate(),mid.clone().add(n.clone().multiplyScalar(len+4)),len,0xEA560D,len*0.25,len*0.14));
      }else{
        for(const cell of block.envelope!){
          const color=rampColor(view==='suction'?cell.w_min:cell.w_max,view,range);
          const [mesh,lines]=quad(cell.polygon,color,out(cell.surface));mesh.userData={picked:{kind:'cell',massId:m.id,cell},base:color};c.pickables.push(mesh);c.group.add(mesh,lines);
        }
      }
    }
    // North marker, from the study's own north angle (degrees from +x, anticlockwise; 90 means +y).
    const nb=box.isEmpty()?new THREE.Box3(new THREE.Vector3(-10,-10,0),new THREE.Vector3(10,10,10)):box;
    const size=nb.getSize(new THREE.Vector3()),centre=nb.getCenter(new THREE.Vector3());
    const t=(study.inputs?.north_deg??90)*Math.PI/180,toNorth=new THREE.Vector3(Math.cos(t),Math.sin(t),0);
    const len=Math.max(6,Math.max(size.x,size.y)*0.25),mid=new THREE.Vector3(nb.min.x-size.x*0.35-6,nb.min.y+len/2,0);
    c.group.add(new THREE.ArrowHelper(toNorth,mid.clone().addScaledVector(toNorth,-len/2),len,0x47515c,2.5,1.4));
    const key=study.masses.map(m=>m.id).join();
    if(c.fitted!==key){c.fitted=key;const r=Math.max(size.x,size.y,size.z,10);c.controls.target.copy(centre);c.camera.position.copy(centre).add(new THREE.Vector3(-2.1*r,-2.9*r,1.9*r));c.camera.updateProjectionMatrix();}
  },[study,view,direction]);

  useEffect(()=>{
    for(const mesh of ctx.current?.pickables??[]){const ud=mesh.userData as {picked:Picked;base:THREE.Color};(mesh.material as THREE.MeshLambertMaterial).color.copy(samePick(ud.picked,selected)?SELECTED:ud.base);}
  },[study,view,direction,selected]);

  return <div ref={hostRef} className="zone-viewer">{error&&<div className="viewer-render-error" role="alert">{error}</div>}{tip&&<div className="viewer-tooltip" style={{left:tip.x,top:tip.y}}>{tip.text}<small>{tip.sub}</small></div>}</div>;
}
