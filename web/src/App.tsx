import {useCallback,useEffect,useMemo,useRef,useState} from 'react';
import type {Address,CodeInfo,Edit,Inferred,Mass,Planned,Profile,Study,StudyRequest,Val} from './api';
import {api,kpa,rectangle} from './api';
import {Icon} from './components/Icon';
import {IconButton} from './components/Controls';
import {LeftTray,WORKFLOW} from './components/LeftTray';
import type {Options,Step} from './components/LeftTray';
import {RightTray} from './components/RightTray';
import {SiteMap,TERRAIN_COLORS} from './components/SiteMap';
import {envelopeRange,ZONE_COLORS,ZoneViewer} from './components/ZoneViewer';
import type {Picked,ZoneView} from './components/ZoneViewer';

type View='map'|ZoneView;
// Start where the Dlubal example starts: Lambeth Palace Road, London.
const START={lat:51.5,lon:-0.116667};
const FIRST_BOX={x:0,y:0,width:30,depth:15,height:24,angle:0};
const FIRST_EDITS:Edit[]=[{id:'add-M1',kind:'add',targets:[],params:{mass_id:'M1',box:FIRST_BOX,footprint:[rectangle(0,0,30,15,0)],height_m:24,floors:8},note:'Box',enabled:true}];

function defaults(code:CodeInfo):Record<string,Val>{
  const out:Record<string,Val>={};
  for(const p of code.parameters)out[p.key]=p.default===null||p.default===undefined?{value:null,unit:p.unit,source:'missing',note:''}:{value:p.default,unit:p.unit,source:'assumed',note:'code default'};
  return out;
}
/** Stated values win; then inferred values; then code defaults. Nothing missing becomes a number. */
function mergeValues(code:CodeInfo,current:Record<string,Val>,inferred:Inferred|null){
  const out=defaults(code);
  for(const p of code.parameters){
    const inf=inferred?.values[p.key];
    if(inf&&inf.source!=='missing')out[p.key]=inf;
    const cur=current[p.key];
    if(cur?.source==='stated')out[p.key]=cur;
  }
  return out;
}

export function App(){
  const [codes,setCodes]=useState<CodeInfo[]>([]),[planned,setPlanned]=useState<Planned[]>([]),[codeKey,setCodeKey]=useState('EN1991-1-4/CEN');
  const [loc,setLoc]=useState(START),[address,setAddress]=useState<Address|null>(null);
  const [inferred,setInferred]=useState<Inferred|null>(null),[inferring,setInferring]=useState(false),[inferError,setInferError]=useState('');
  const [values,setValues]=useState<Record<string,Val>>({});
  const [step,setStep]=useState<Step>('site'),[view,setView]=useState<View>('map');
  const [profileHeight,setProfileHeight]=useState(24),[profileDir,setProfileDir]=useState<number|null>(null);
  const [baseMasses,setBaseMasses]=useState<Mass[]>([]),[edits,setEdits]=useState<Edit[]>(FIRST_EDITS);
  const [options,setOptions]=useState<Options>({elementArea:1,cpiPos:0.2,cpiNeg:-0.3,stripHeight:null,north:90,parapet:0,floorToFloor:3});
  const [direction,setDirection]=useState(0),[picked,setPicked]=useState<Picked|null>(null);
  const [profile,setProfile]=useState<Profile|null>(null),[study,setStudy]=useState<Study|null>(null),[error,setError]=useState('');
  const [leftOpen,setLeftOpen]=useState(()=>window.innerWidth>740),[rightOpen,setRightOpen]=useState(()=>window.innerWidth>1120);
  const [toast,setToast]=useState('');
  const leftRef=useRef<HTMLElement>(null),rightRef=useRef<HTMLElement>(null);
  const code=codes.find(c=>c.key===codeKey);
  const notify=useCallback((m:string)=>setToast(m),[]);
  useEffect(()=>{if(!toast)return;const t=setTimeout(()=>setToast(''),4400);return()=>clearTimeout(t);},[toast]);

  useEffect(()=>{api.codes().then(r=>{setCodes(r.available);setPlanned(r.planned);}).catch(e=>setError(`API not reachable: ${e instanceof Error?e.message:e}. Start it with: uv run uvicorn windcalc.api.app:app --port 8010`));},[]);
  useEffect(()=>{if(code)setValues(current=>mergeValues(code,current,inferred));},[code,inferred]);

  const infer=useCallback(async(lat:number,lon:number)=>{
    setInferring(true);setInferError('');
    try{const r=await api.infer(lat,lon);setInferred(r);}catch(e){setInferError(e instanceof Error?e.message:'Site inference failed.');}finally{setInferring(false);}
    api.reverse(lat,lon).then(setAddress).catch(()=>setAddress(null));
  },[]);
  useEffect(()=>{void infer(START.lat,START.lon);},[infer]);
  const moveTo=(lat:number,lon:number)=>{setLoc({lat,lon});setInferred(null);setValues(v=>Object.fromEntries(Object.entries(v).filter(([,x])=>x.source==='stated')));void infer(lat,lon);};

  const request=useMemo<StudyRequest>(()=>({code:codeKey,values,masses:baseMasses,edits,element_area_m2:options.elementArea,cpi:[options.cpiPos,options.cpiNeg],strip_height_m:options.stripHeight,north_deg:options.north,parapet_m:options.parapet,floor_to_floor:options.floorToFloor}),[codeKey,values,baseMasses,edits,options]);
  useEffect(()=>{if(!code)return;const ac=new AbortController();const t=setTimeout(()=>{
    api.study(request,ac.signal).then(s=>{setStudy(s);setPicked(null);setError('');}).catch(e=>{if(!ac.signal.aborted)setError(e instanceof Error?e.message:String(e));});
    api.profile(codeKey,values,profileHeight,profileDir,ac.signal).then(setProfile).catch(()=>{});
  },150);return()=>{clearTimeout(t);ac.abort();};},[request,code,codeKey,values,profileHeight,profileDir]);
  useEffect(()=>{const hs=study?.masses.map(m=>m.base_m+m.height_m)??[];if(hs.length)setProfileHeight(Math.max(...hs));},[study?.input_hash]);// eslint-disable-line react-hooks/exhaustive-deps

  const navigate=(s:Step)=>{setStep(s);setLeftOpen(true);if(s==='site'||s==='profile')setView('map');else if(s==='zones'&&view==='map')setView('zones');else if(s==='massing'&&view==='map')setView('zones');setRightOpen(window.innerWidth>900);};
  const terrainKey=code?.parameters.find(p=>p.key==='terrain_category'||p.key==='terrain_uk')?.key;
  const tv=terrainKey?values[terrainKey]:undefined;
  const sectors=(Array.isArray(tv?.value)?tv!.value as (string|null)[]:Array(12).fill(tv?.value??null)) as (string|null)[];
  const download=(name:string,data:unknown)=>{const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download=name;a.click();URL.revokeObjectURL(url);};
  const range=view==='map'||view==='zones'?null:envelopeRange(study,view);
  const missing=Object.values(values).filter(v=>v.source==='missing').length;
  const topQ=profile?.qp[profile.qp.length-1]??null;

  return <><a className="skip-link" href="#viewer">Skip to viewer</a>
    <header className="topbar"><a className="brand" href="./" aria-label="Wind Load Calculator home"><span className="brand-mark"><i/><i/><i/></span><span>Wind Load <b>Calculator</b></span></a>
      <nav className="main-nav" aria-label="Workspace navigation"><button className="nav-item active">Workspace</button></nav>
      <div className="header-actions"><button className="button small" onClick={()=>study&&download(`wind-study-${study.input_hash}.json`,study)} disabled={!study}><Icon name="download"/><span>Export study</span></button></div></header>
    <main className={`workspace workflow-workspace ${leftOpen?'model-open':''} ${rightOpen?'results-open':''}`}>
      <aside className="tool-rail" aria-label="Workflow">{WORKFLOW.map(([value,label],i)=><button key={value} className={`rail-button ${step===value?'active':''}`} aria-label={label} title={`${i+1}. ${label}`} onClick={()=>navigate(value)}><Icon name={({site:'route',profile:'chart',massing:'cube',zones:'wind',export:'download'} as const)[value]}/></button>)}<div className="rail-spacer"/></aside>
      <section id="viewer" className="viewer" aria-label={view==='map'?'Site map':'Massing with wind zones'}>
        {view==='map'?<SiteMap lat={loc.lat} lon={loc.lon} sectors={sectors} onPick={moveTo}/>:<ZoneViewer study={study} view={view} direction={direction} selected={picked} onPick={setPicked}/>}
        <div className="viewer-heading"><div className="eyebrow">WIND WORKSPACE</div><h1>{address?.city||'Site'} <span>/</span> <small>{codeKey}</small></h1><p>{loc.lat.toFixed(5)}, {loc.lon.toFixed(5)}<span>·</span>{inferring?'reading public data…':inferred?'site data inferred':'no site data'}</p></div>
        <div className="view-tabs" aria-label="Viewer display">{([['map','Site map'],['zones','Zones'],['suction','Envelope suction'],['pressure','Envelope pressure']] as [View,string][]).map(([v,label])=><button key={v} className={view===v?'active':''} onClick={()=>{setView(v);setPicked(null);if(v!=='map'&&(step==='site'||step==='profile'))setStep('zones');}}>{label}</button>)}</div>
        <div className="viewer-top-right"><IconButton icon="panel-left" label="Toggle inputs" expanded={leftOpen} onClick={()=>setLeftOpen(o=>!o)}/><IconButton icon="panel-right" label="Toggle results" expanded={rightOpen} onClick={()=>setRightOpen(o=>!o)}/></div>
        <div className="drawing-title"><span className="sheet-symbol">{view==='map'?'SITE':'WL'}</span><div><strong>{view==='map'?'UPWIND TERRAIN / 12 SECTORS':view==='zones'?`ZONES / WIND FROM ${String(Math.round(study?.blocks.find(b=>b.in_scope)?.directions?.[direction]?.wind_from_deg??0)).padStart(3,'0')}°`:`ENVELOPE / ${view==='suction'?'NEGATIVE':'POSITIVE'} NET PRESSURE`}</strong><span>{view==='map'?'Rings at 250, 500, 1000 and 2000 m · click to move the site':'Perspective · metres · right drag to orbit, Shift + right drag to pan'}</span></div></div>
        <div className="viewer-bottom-right"><div className="canvas-legend">
          {view==='map'?(terrainKey==='terrain_uk'?['sea','country','town']:['0','I','II','III','IV']).map(c=><span key={c}><i style={{background:TERRAIN_COLORS[c]}}/>{terrainKey==='terrain_uk'?c:`Category ${c}`}</span>)
          :view==='zones'?['D','E','A','B','C','F','G','H','I'].map(z=><span key={z}><i style={{background:ZONE_COLORS[z]}}/>Zone {z}</span>)
          :<><span className="legend-ramp">{range?kpa(view==='suction'?range.min:0,2):'—'}<i style={{background:view==='suction'?'linear-gradient(90deg,#377944,#E6E8EA)':'linear-gradient(90deg,#E6E8EA,#EA560D)'}}/>{range?kpa(view==='suction'?0:range.max,2):'—'}</span><span>kN/m² · worst of four directions</span></>}
        </div></div>
      </section>
      <LeftTray open={leftOpen} step={step} trayRef={leftRef} onCollapse={()=>setLeftOpen(false)} codes={codes} planned={planned} codeKey={codeKey} onCode={setCodeKey}
        lat={loc.lat} lon={loc.lon} address={address} onLocation={moveTo} values={values} onValue={(k,v)=>setValues(cur=>({...cur,[k]:v}))} inferring={inferring} inferError={inferError} onInfer={()=>void infer(loc.lat,loc.lon)}
        profileHeight={profileHeight} onProfileHeight={setProfileHeight} profileDir={profileDir} onProfileDir={setProfileDir}
        baseMasses={baseMasses} edits={edits} onEdits={setEdits} onImport={(m,north)=>{setBaseMasses(m);if(north!==undefined)setOptions(o=>({...o,north}));}} study={study}
        options={options} onOptions={setOptions} direction={direction} onDirection={d=>{setDirection(d);setView('zones');}}
        onExport={()=>study&&download(`wind-study-${study.input_hash}.json`,study)}
        onExportPanels={()=>download('panels-request.json',{...request,panels:[{id:'P1',mass_id:study?.blocks.find(b=>b.in_scope)?.mass_id??'M1',surface:'F1',u0:0,u1:1.5,v0:0,v1:3.6}]})} onNotify={notify}/>
      <RightTray open={rightOpen} trayRef={rightRef} onCollapse={()=>setRightOpen(false)} step={step} view={view} profile={profile} study={study} direction={direction} picked={picked} error={error}/>
      <section className="bottom-tray" aria-label="Workflow"><div className="workflow-bar"><span className="workflow-toggle"><Icon name="pipeline"/><strong>Workflow</strong></span>
        <div className="workflow-steps">{WORKFLOW.map(([value,label],i)=><button key={value} className={step===value?'active':''} onClick={()=>navigate(value)}><i>0{i+1}</i>{label}</button>)}</div>
        <span className="workflow-status"><span className="status-dot"/>{missing?`${missing} input${missing===1?'':'s'} missing`:study?'Live result':'Waiting for the API'}</span></div></section>
      <footer className="statusbar"><span><span className="status-dot"/>{study?`${study.code.key} · ${study.input_hash.slice(0,8)}`:'No study'}</span><span>{topQ!==null?`qp(${profileHeight.toFixed(1)} m) = ${kpa(topQ)} kN/m²`:'qp needs every input'}</span><span>m / kN/m² / degrees from north</span></footer>
    </main>{toast&&<div className="toast" role="status" aria-live="polite">{toast}</div>}</>;
}
