import {useCallback,useEffect,useMemo,useRef,useState} from 'react';
import type {FeatureCollection} from 'geojson';
import type {Address,CodeInfo,Edit,Freshness,Inferred,MapList,MapLookup,Mass,Planned,Profile,Study,StudyRequest,Val} from './api';
import {api,kpa,rectangle} from './api';
import {Icon} from './components/Icon';
import {IconButton} from './components/Controls';
import {LeftTray,WORKFLOW} from './components/LeftTray';
import type {Options,Step} from './components/LeftTray';
import {RightTray} from './components/RightTray';
import {CoverageMap} from './components/CoverageMap';
import {MAP_RAMP,SiteMap,TERRAIN_COLORS} from './components/SiteMap';
import type {ShownLayer} from './components/SiteMap';
import type {MapsState} from './components/MapLayers';
import {envelopeRange,ZONE_COLORS,ZoneViewer} from './components/ZoneViewer';
import type {Picked,ZoneView} from './components/ZoneViewer';

type View='map'|ZoneView;
const PHONE=700;
const isPhone=()=>window.innerWidth<=PHONE;
const message=(e:unknown)=>e instanceof Error?e.message:String(e);
// Start where the Dlubal example starts: Lambeth Palace Road, London.
const START={lat:51.5,lon:-0.116667};
const FIRST_BOX={x:0,y:0,width:30,depth:15,height:24,angle:0};
const FIRST_EDITS:Edit[]=[{id:'add-M1',kind:'add',targets:[],params:{mass_id:'M1',box:FIRST_BOX,footprint:[rectangle(0,0,30,15,0)],height_m:24,floors:8},note:'Box',enabled:true}];

function defaults(code:CodeInfo):Record<string,Val>{
  const out:Record<string,Val>={};
  for(const p of code.parameters)out[p.key]=p.default===null||p.default===undefined?{value:null,unit:p.unit,source:'missing',note:''}:{value:p.default,unit:p.unit,source:'assumed',note:'code default'};
  return out;
}
/** Stated values win; then values read from map layers and public data; then code defaults. Nothing missing becomes a number. */
function mergeValues(code:CodeInfo,current:Record<string,Val>,inferred:Inferred|null,maps:MapLookup|null){
  const out=defaults(code);
  for(const p of code.parameters){
    for(const inf of [inferred?.values[p.key],maps?.code===code.key?maps.values[p.key]:undefined])if(inf&&inf.source!=='missing')out[p.key]=inf;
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
  // The profile height follows the tallest mass until the user types one.
  const [profileHeight,setProfileHeight]=useState(24),[profileAuto,setProfileAuto]=useState(true),[profileDir,setProfileDir]=useState<number|null>(null);
  const [baseMasses,setBaseMasses]=useState<Mass[]>([]),[edits,setEdits]=useState<Edit[]>(FIRST_EDITS);
  const [options,setOptions]=useState<Options>({elementArea:1,cpiPos:0.2,cpiNeg:-0.3,stripHeight:null,north:90,parapet:0,floorToFloor:3});
  const [direction,setDirection]=useState(0),[picked,setPicked]=useState<Picked|null>(null);
  // Each result keeps the key of the inputs that made it, so an old result is never shown or exported as current.
  const [profileRun,setProfileRun]=useState<{key:string;profile:Profile}|null>(null),[profileError,setProfileError]=useState('');
  const [studyRun,setStudyRun]=useState<{key:string;study:Study}|null>(null),[studyError,setStudyError]=useState('');
  const [error,setError]=useState('');
  const [leftOpen,setLeftOpen]=useState(()=>window.innerWidth>740),[rightOpen,setRightOpen]=useState(()=>window.innerWidth>1120);
  const [toast,setToast]=useState(''),[page,setPage]=useState<'workspace'|'coverage'>('workspace');
  const [mapList,setMapList]=useState<MapList|null>(null),[visibleMaps,setVisibleMaps]=useState<string[]>([]),[mapData,setMapData]=useState<Record<string,FeatureCollection>>({});
  const [mapHit,setMapHit]=useState<MapLookup|null>(null),[mapFocus,setMapFocus]=useState<{bbox:[number,number,number,number]}|null>(null);
  const requestedMaps=useRef(new Set<string>());
  const leftRef=useRef<HTMLElement>(null),rightRef=useRef<HTMLElement>(null);
  const code=codes.find(c=>c.key===codeKey);
  const notify=useCallback((m:string)=>setToast(m),[]);
  useEffect(()=>{if(!toast)return;const t=setTimeout(()=>setToast(''),4400);return()=>clearTimeout(t);},[toast]);

  useEffect(()=>{api.codes().then(r=>{setCodes(r.available);setPlanned(r.planned);}).catch(e=>setError(`API not reachable: ${e instanceof Error?e.message:e}. Start it with: uv run uvicorn windcalc.api.app:app --port 8010`));},[]);
  useEffect(()=>{if(code)setValues(current=>mergeValues(code,current,inferred,mapHit));},[code,inferred,mapHit]);

  // Map layers: list them, show the ones that serve the chosen code, read their value at the site.
  const refreshMaps=useCallback(async()=>{try{setMapList(await api.maps());}catch{setMapList(null);}},[]);
  useEffect(()=>{void refreshMaps();},[refreshMaps]);
  useEffect(()=>{if(mapList)setVisibleMaps(mapList.layers.filter(l=>l.codes.includes(codeKey)).map(l=>l.id));},[mapList,codeKey]);
  useEffect(()=>{for(const id of visibleMaps)if(!requestedMaps.current.has(id)){requestedMaps.current.add(id);api.mapData(id).then(d=>setMapData(m=>({...m,[id]:d}))).catch(()=>requestedMaps.current.delete(id));}},[visibleMaps]);
  useEffect(()=>{
    if(!mapList?.layers.some(l=>l.codes.includes(codeKey))){setMapHit(null);return;}
    const ac=new AbortController();api.mapLookup(loc.lat,loc.lon,codeKey,ac.signal).then(setMapHit).catch(()=>{});return()=>ac.abort();
  },[loc,codeKey,mapList]);
  const forget=(id:string)=>{requestedMaps.current.delete(id);setMapData(m=>{const n={...m};delete n[id];return n;});};
  const maps:MapsState={list:mapList,visible:visibleMaps,hit:mapHit,
    toggle:id=>setVisibleMaps(v=>v.includes(id)?v.filter(x=>x!==id):[...v,id]),
    focus:id=>{const l=mapList?.layers.find(x=>x.id===id);if(l){setView('map');setMapFocus({bbox:l.bbox});}},
    importLayer:async body=>{const l=await api.mapImport(body);forget(l.id);await refreshMaps();return l;},
    remove:async id=>{await api.mapDelete(id);forget(id);await refreshMaps();}};
  const shownMaps=useMemo<ShownLayer[]>(()=>visibleMaps.flatMap(id=>{const info=mapList?.layers.find(l=>l.id===id),data=mapData[id];return info&&data?[{info,data}]:[];}),[visibleMaps,mapList,mapData]);
  const legendMap=shownMaps.find(l=>l.info.codes.includes(codeKey))?.info;

  // Only the latest site's answers are kept: an older, slower request must not overwrite a newer site.
  const inferSeq=useRef(0);
  const infer=useCallback(async(lat:number,lon:number)=>{
    const n=++inferSeq.current;
    setInferring(true);setInferError('');
    api.reverse(lat,lon).then(a=>{if(n===inferSeq.current)setAddress(a);}).catch(()=>{if(n===inferSeq.current)setAddress(null);});
    try{const r=await api.infer(lat,lon);if(n===inferSeq.current)setInferred(r);}
    catch(e){if(n===inferSeq.current)setInferError(e instanceof Error?e.message:'Site inference failed.');}
    finally{if(n===inferSeq.current)setInferring(false);}
  },[]);
  useEffect(()=>{void infer(START.lat,START.lon);},[infer]);
  const moveTo=(lat:number,lon:number)=>{setLoc({lat,lon});setInferred(null);setMapHit(null);setValues(v=>Object.fromEntries(Object.entries(v).filter(([,x])=>x.source==='stated')));void infer(lat,lon);};

  const request=useMemo<StudyRequest>(()=>({code:codeKey,values,masses:baseMasses,edits,element_area_m2:options.elementArea,cpi:[options.cpiPos,options.cpiNeg],strip_height_m:options.stripHeight,north_deg:options.north,parapet_m:options.parapet,floor_to_floor:options.floorToFloor}),[codeKey,values,baseMasses,edits,options]);
  const studyKey=useMemo(()=>JSON.stringify(request),[request]);
  const profileKey=useMemo(()=>JSON.stringify([codeKey,values,profileHeight,profileDir]),[codeKey,values,profileHeight,profileDir]);
  useEffect(()=>{if(!code)return;const ac=new AbortController(),key=studyKey;setStudyError('');const t=setTimeout(()=>{
    api.study(request,ac.signal).then(s=>{setStudyRun({key,study:s});setPicked(null);}).catch(e=>{if(!ac.signal.aborted)setStudyError(message(e));});
  },150);return()=>{clearTimeout(t);ac.abort();};},[code,request,studyKey]);
  useEffect(()=>{if(!code)return;const ac=new AbortController(),key=profileKey;setProfileError('');const t=setTimeout(()=>{
    api.profile(codeKey,values,profileHeight,profileDir,ac.signal).then(p=>setProfileRun({key,profile:p})).catch(e=>{if(!ac.signal.aborted)setProfileError(message(e));});
  },150);return()=>{clearTimeout(t);ac.abort();};},[code,codeKey,values,profileHeight,profileDir,profileKey]);
  const study=studyRun?.study??null,profile=profileRun?.profile??null;
  const studyFresh:Freshness=studyRun?.key===studyKey?'current':studyError?'failed':'pending';
  const profileFresh:Freshness=profileRun?.key===profileKey?'current':profileError?'failed':'pending';
  const exportable=studyFresh==='current'?study:null;
  // Follow the tallest mass only when the massing heights change, not on every other input.
  const tallest=useMemo(()=>{const hs=study?.masses.map(m=>m.base_m+m.height_m)??[];return hs.length?Math.max(...hs):null;},[study]);
  useEffect(()=>{if(profileAuto&&tallest!==null)setProfileHeight(tallest);},[profileAuto,tallest]);

  // On a phone only one tray fits: opening one closes the other.
  const openLeft=(next:boolean)=>{setLeftOpen(next);if(next&&isPhone())setRightOpen(false);};
  const openRight=(next:boolean)=>{setRightOpen(next);if(next&&isPhone())setLeftOpen(false);};
  useEffect(()=>{const fit=()=>{if(isPhone()&&leftOpen&&rightOpen)setRightOpen(false);};fit();window.addEventListener('resize',fit);return()=>window.removeEventListener('resize',fit);},[leftOpen,rightOpen]);

  const navigate=(s:Step)=>{setStep(s);openLeft(true);if(s==='site'||s==='profile')setView('map');else if(s==='zones'&&view==='map')setView('zones');else if(s==='massing'&&view==='map')setView('zones');setRightOpen(window.innerWidth>900);};
  const terrainKey=code?.parameters.find(p=>p.key==='terrain_category'||p.key==='terrain_uk')?.key;
  const tv=terrainKey?values[terrainKey]:undefined;
  const sectors=(Array.isArray(tv?.value)?tv!.value as (string|null)[]:Array(12).fill(tv?.value??null)) as (string|null)[];
  const download=(name:string,data:unknown)=>{const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download=name;a.click();URL.revokeObjectURL(url);};
  const range=view==='map'||view==='zones'?null:envelopeRange(study,view);
  const missing=Object.values(values).filter(v=>v.source==='missing').length;
  const topQ=profile?.qp[profile.qp.length-1]??null;

  return <><a className="skip-link" href="#viewer">Skip to viewer</a>
    <header className="topbar"><a className="brand" href="./" aria-label="Wind Load Calculator home"><span className="brand-mark"><i/><i/><i/></span><span>Wind Load <b>Calculator</b></span></a>
      <nav className="main-nav" aria-label="Pages">{([['workspace','Workspace'],['coverage','Coverage']] as const).map(([p,label])=><button key={p} className={`nav-item ${page===p?'active':''}`} aria-current={page===p?'page':undefined} onClick={()=>setPage(p)}>{label}</button>)}</nav>
      <div className="header-actions"><button className="button small" onClick={()=>exportable&&download(`wind-study-${exportable.input_hash}.json`,exportable)} disabled={!exportable} title={exportable?'Download the study as JSON':'Export waits for results that match the current inputs'}><Icon name="download"/><span>Export study</span></button></div></header>
    {page==='coverage'?<main className="coverage-page"><CoverageMap codes={codes} version={mapList} onUse={(lat,lon,key)=>{setCodeKey(key);moveTo(lat,lon);setPage('workspace');navigate('site');notify(`Site moved; code set to ${key}.`);}}/></main>:
    <main className={`workspace workflow-workspace ${leftOpen?'model-open':''} ${rightOpen?'results-open':''}`}>
      <aside className="tool-rail" aria-label="Workflow">{WORKFLOW.map(([value,label],i)=><button key={value} className={`rail-button ${step===value?'active':''}`} aria-label={label} title={`${i+1}. ${label}`} onClick={()=>navigate(value)}><Icon name={({site:'route',profile:'chart',massing:'cube',zones:'wind',export:'download'} as const)[value]}/></button>)}<div className="rail-spacer"/></aside>
      <section id="viewer" className="viewer" aria-label={view==='map'?'Site map':'Massing with wind zones'}>
        {view==='map'?<SiteMap lat={loc.lat} lon={loc.lon} sectors={sectors} layers={shownMaps} focus={mapFocus} onPick={moveTo}/>:<ZoneViewer study={study} view={view} direction={direction} selected={picked} onPick={setPicked}/>}
        <div className="viewer-heading"><div className="eyebrow">WIND WORKSPACE</div><h1>{address?.city||'Site'} <span>/</span> <small>{codeKey}</small></h1><p>{loc.lat.toFixed(5)}, {loc.lon.toFixed(5)}<span>·</span>{inferring?'reading public data…':inferred?'site data inferred':'no site data'}{view!=='map'&&studyFresh!=='current'&&<><span>·</span><b className="stale-note">{studyFresh==='failed'?'results out of date':'updating results…'}</b></>}</p></div>
        <div className="view-tabs" aria-label="Viewer display">{([['map','Site map'],['zones','Zones'],['suction','Envelope suction'],['pressure','Envelope pressure']] as [View,string][]).map(([v,label])=><button key={v} className={view===v?'active':''} onClick={()=>{setView(v);setPicked(null);if(v!=='map'&&(step==='site'||step==='profile'))setStep('zones');}}>{label}</button>)}</div>
        <div className="viewer-top-right"><IconButton icon="panel-left" label="Toggle inputs" expanded={leftOpen} onClick={()=>openLeft(!leftOpen)}/><IconButton icon="panel-right" label="Toggle results" expanded={rightOpen} onClick={()=>openRight(!rightOpen)}/></div>
        <div className="drawing-title"><span className="sheet-symbol">{view==='map'?'SITE':'WL'}</span><div><strong>{view==='map'?'UPWIND TERRAIN / 12 SECTORS':view==='zones'?`ZONES / WIND FROM ${String(Math.round(study?.blocks.find(b=>b.in_scope)?.directions?.[direction]?.wind_from_deg??0)).padStart(3,'0')}°`:`ENVELOPE / ${view==='suction'?'NEGATIVE':'POSITIVE'} NET PRESSURE`}</strong><span>{view==='map'?'Rings at 250, 500, 1000 and 2000 m · click to move the site':'Perspective · metres · right drag to orbit, Shift + right drag to pan'}</span></div></div>
        <div className="viewer-bottom-right"><div className="canvas-legend">
          {view==='map'?<>{(terrainKey==='terrain_uk'?['sea','country','town']:['0','I','II','III','IV']).map(c=><span key={c}><i style={{background:TERRAIN_COLORS[c]}}/>{terrainKey==='terrain_uk'?c:`Category ${c}`}</span>)}
            {legendMap&&<span className="legend-ramp map-legend">{legendMap.min}<i style={{background:`linear-gradient(90deg,${MAP_RAMP[0]},${MAP_RAMP[1]})`}}/>{legendMap.max} {legendMap.unit} · {legendMap.parameter}</span>}</>
          :view==='zones'?['D','E','A','B','C','F','G','H','I'].map(z=><span key={z}><i style={{background:ZONE_COLORS[z]}}/>Zone {z}</span>)
          :<><span className="legend-ramp">{range?kpa(view==='suction'?range.min:0,2):'—'}<i style={{background:view==='suction'?'linear-gradient(90deg,#377944,#E6E8EA)':'linear-gradient(90deg,#E6E8EA,#EA560D)'}}/>{range?kpa(view==='suction'?0:range.max,2):'—'}</span><span>kN/m² · worst of four directions</span></>}
        </div></div>
      </section>
      <LeftTray open={leftOpen} step={step} trayRef={leftRef} onCollapse={()=>setLeftOpen(false)} codes={codes} planned={planned} codeKey={codeKey} onCode={setCodeKey}
        lat={loc.lat} lon={loc.lon} address={address} onLocation={moveTo} values={values} onValue={(k,v)=>setValues(cur=>({...cur,[k]:v}))} inferring={inferring} inferError={inferError} onInfer={()=>void infer(loc.lat,loc.lon)}
        profileHeight={profileHeight} onProfileHeight={h=>{setProfileAuto(false);setProfileHeight(h);}} profileAuto={profileAuto} tallest={tallest} onProfileAuto={()=>setProfileAuto(true)} profileDir={profileDir} onProfileDir={setProfileDir}
        baseMasses={baseMasses} edits={edits} onEdits={setEdits} onImport={(m,north)=>{setBaseMasses(m);if(north!==undefined)setOptions(o=>({...o,north}));}} study={study}
        options={options} onOptions={setOptions} direction={direction} onDirection={d=>{setDirection(d);setView('zones');}}
        onExport={()=>exportable&&download(`wind-study-${exportable.input_hash}.json`,exportable)} exportReady={exportable!==null}
        maps={maps} onExportPanels={()=>download('panels-request.json',{...request,panels:[{id:'P1',mass_id:study?.blocks.find(b=>b.in_scope)?.mass_id??'M1',surface:'F1',u0:0,u1:1.5,v0:0,v1:3.6}]})} onNotify={notify}/>
      <RightTray siteIssues={[...(inferred?.issues??[]),...(mapHit?.code===codeKey?mapHit.issues:[])]} open={rightOpen} trayRef={rightRef} onCollapse={()=>setRightOpen(false)} step={step} view={view} profile={profile} study={study} direction={direction} picked={picked} onPick={setPicked} error={error}
        studyFresh={studyFresh} studyError={studyError} profileFresh={profileFresh} profileError={profileError}/>
      <section className="bottom-tray" aria-label="Workflow"><div className="workflow-bar"><span className="workflow-toggle"><Icon name="pipeline"/><strong>Workflow</strong></span>
        <div className="workflow-steps">{WORKFLOW.map(([value,label],i)=><button key={value} className={step===value?'active':''} onClick={()=>navigate(value)}><i>0{i+1}</i>{label}</button>)}</div>
        <span className="workflow-status"><span className="status-dot"/>{missing?`${missing} input${missing===1?'':'s'} missing`:!study?'Waiting for the API':studyFresh==='current'?'Live result':studyFresh==='failed'?'Out of date: last calculation failed':'Updating…'}</span></div></section>
      <footer className="statusbar"><span><span className="status-dot"/>{study?`${study.code.key} · ${study.input_hash.slice(0,8)}`:'No study'}</span><span>{profileFresh!=='current'?'qp updating…':topQ!==null?`qp(${profileHeight.toFixed(1)} m) = ${kpa(topQ)} kN/m²`:'qp needs every input'}</span><span>m / kN/m² / degrees from north</span></footer>
    </main>}{toast&&<div className="toast" role="status" aria-live="polite">{toast}</div>}</>;
}
