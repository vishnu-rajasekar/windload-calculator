import {useState} from 'react';
import type {RefObject} from 'react';
import type {Address,CodeInfo,Edit,Mass,Planned,Study,Val} from '../api';
import {api,fmt,rectangle} from '../api';
import {ConfigSection,IconButton} from './Controls';
import {DraftNumber,ParamField} from './Fields';
import {Icon} from './Icon';
import {MapLayers} from './MapLayers';
import type {MapsState} from './MapLayers';

export type Step='site'|'profile'|'massing'|'zones'|'export';
export const WORKFLOW:[Step,string][]=[['site','Site'],['profile','Wind profile'],['massing','Massing'],['zones','Zone pressures'],['export','Export']];
export interface Options {elementArea:number;cpiPos:number;cpiNeg:number;stripHeight:number|null;north:number;parapet:number;floorToFloor:number}
export interface Box {x:number;y:number;width:number;depth:number;height:number;angle:number}

interface Props {
  open:boolean;step:Step;trayRef:RefObject<HTMLElement|null>;onCollapse:()=>void;
  codes:CodeInfo[];planned:Planned[];codeKey:string;onCode:(key:string)=>void;
  lat:number;lon:number;address:Address|null;onLocation:(lat:number,lon:number)=>void;
  values:Record<string,Val>;onValue:(key:string,v:Val)=>void;inferring:boolean;inferError:string;onInfer:()=>void;
  profileHeight:number;onProfileHeight:(h:number)=>void;profileAuto:boolean;tallest:number|null;onProfileAuto:()=>void;profileDir:number|null;onProfileDir:(d:number|null)=>void;
  baseMasses:Mass[];edits:Edit[];onEdits:(e:Edit[])=>void;onImport:(masses:Mass[],north?:number)=>void;study:Study|null;
  options:Options;onOptions:(o:Options)=>void;direction:number;onDirection:(d:number)=>void;
  onExport:()=>void;exportReady:boolean;onExportPanels:()=>void;onNotify:(m:string)=>void;maps:MapsState;
}

export function LeftTray(props:Props){
  const {step,codes,codeKey,values}=props;
  const code=codes.find(c=>c.key===codeKey);
  const index=WORKFLOW.findIndex(([s])=>s===step);
  return <aside ref={props.trayRef} className={`tray model-tray workflow-tray ${props.open?'':'collapsed'}`} inert={!props.open} aria-label="Inputs">
    <div className="tray-heading"><div><span className="eyebrow">INPUTS / {String(index+1).padStart(2,'0')}</span><h2>{WORKFLOW[index][1]}</h2></div><IconButton icon="panel-left" label="Collapse inputs" onClick={props.onCollapse}/></div>
    <div className="tray-body">
      <div className="project-card"><span className="project-icon"><Icon name="wind"/></span><div><strong>{code?code.id:'Wind code'}</strong><span>{code?.annex==='CEN'?'Recommended values':code?`${code.annex} National Annex`:'Loading codes…'}</span></div><span className="tiny-tag">{code?.status==='partial'?'PART':'V0.1'}</span></div>
      {step==='site'&&<SiteInputs {...props} code={code} values={values}/>}
      {step==='profile'&&<div className="setup-content">
        <label className="field">Structure height<span className="number-field"><DraftNumber label="Structure height" value={props.profileHeight} onCommit={n=>n&&n>0&&props.onProfileHeight(n)} step={0.5}/><span>m</span></span></label>
        {props.profileAuto?<p className="scope-note">Follows the tallest mass. Type a height to fix it.</p>
          :<button className="text-button" onClick={props.onProfileAuto} disabled={props.tallest===null}>{props.tallest===null?'No masses to follow yet':`Follow the tallest mass (${fmt(props.tallest,1)} m)`}<Icon name="reset"/></button>}
        <label className="field">Wind direction<select value={props.profileDir===null?'all':String(props.profileDir)} onChange={e=>props.onProfileDir(e.target.value==='all'?null:Number(e.target.value))}><option value="all">Most onerous</option>{Array.from({length:12},(_,i)=><option key={i} value={i*30}>From {String(i*30).padStart(3,'0')}°</option>)}</select></label>
        <p className="scope-note">The profile uses the smoothest terrain and largest directional factor within ±45° of the direction, or over all directions.</p>
      </div>}
      {step==='massing'&&<MassingInputs {...props}/>}
      {step==='zones'&&<ZoneInputs {...props}/>}
      {step==='export'&&<div className="setup-content">
        <button className="button primary run-analysis" onClick={props.onExport} disabled={!props.exportReady}><Icon name="download"/>Download study (JSON)</button>
        {!props.exportReady&&<p className="scope-note warn">Export waits for results that match the current inputs. If the last calculation failed, the results tray says why.</p>}
        <button className="button" style={{width:'100%',marginTop:8}} onClick={props.onExportPanels}><Icon name="download"/>Download panel request example</button>
        <div className="definition-card"><strong>CurtainWallFrameSizer</strong><p>Send panels (mass, face, u and v extents) to <code>POST /api/panels</code>. Each panel gets the governing net pressure over the four wind directions, with the direction and zone that caused it. See docs/CONTRACT.md.</p></div>
        <p className="scope-note">Every value carries its source: stated, inferred, assumed, derived or missing. Missing values stay missing in the export.</p>
      </div>}
    </div>
    <div className="tray-footer"><span className="status-dot"/><div><strong>{props.study?`Study ${props.study.input_hash.slice(0,8)}`:'No study yet'}</strong><span>{props.study?`${props.study.code.key} · ${fmt(props.study.runtime_ms,1)} ms`:'Inputs incomplete'}</span></div></div>
  </aside>;
}

function SiteInputs(props:Props&{code:CodeInfo|undefined;values:Record<string,Val>}){
  const [query,setQuery]=useState(''),[hits,setHits]=useState<{label:string;lat:number;lon:number}[]>([]),[searching,setSearching]=useState(false);
  const search=async()=>{if(!query.trim())return;setSearching(true);try{setHits(await api.search(query));}catch(error){props.onNotify(error instanceof Error?error.message:'Search failed.');}finally{setSearching(false);}};
  const groups=new Map<string,typeof props.codes[number]['parameters']>();
  for(const p of props.code?.parameters??[]){if(!groups.has(p.group))groups.set(p.group,[]);groups.get(p.group)!.push(p);}
  const a=props.address;
  return <>
    <div className="setup-content">
      <label className="field">Code<select aria-label="Wind code" value={props.codeKey} onChange={e=>props.onCode(e.target.value)}>{props.codes.map(c=><option key={c.key} value={c.key}>{c.key}{c.status==='partial'?' (partial)':''}</option>)}{props.planned.map(p=><option key={p.key} disabled>{p.key} (planned)</option>)}</select></label>
      {props.code?.status==='partial'&&<p className="scope-note warn">{props.code.notes}</p>}
      <form className="search-row" onSubmit={e=>{e.preventDefault();void search();}}><input aria-label="Search address" placeholder="Search a place or address" value={query} onChange={e=>setQuery(e.target.value)}/><button className="button small" disabled={searching}>{searching?'…':'Find'}</button></form>
      {hits.length>0&&<div className="search-hits">{hits.map(h=><button key={`${h.lat},${h.lon}`} onClick={()=>{props.onLocation(h.lat,h.lon);setHits([]);}}>{h.label}</button>)}</div>}
      <label className="field">Latitude<span className="number-field"><DraftNumber label="Latitude" value={Number(props.lat.toFixed(6))} onCommit={n=>n!==null&&props.onLocation(n,props.lon)} step={0.0001}/><span>deg</span></span></label>
      <label className="field">Longitude<span className="number-field"><DraftNumber label="Longitude" value={Number(props.lon.toFixed(6))} onCommit={n=>n!==null&&props.onLocation(props.lat,n)} step={0.0001}/><span>deg</span></span></label>
      {a&&<p className="small-copy muted address">{[a.street,a.postcode,a.city,a.country].filter(Boolean).join(', ')}</p>}
      <button className="text-button" onClick={props.onInfer} disabled={props.inferring}>{props.inferring?'Reading public data…':'Infer terrain, altitude and shoreline again'}<Icon name="reset"/></button>
      {props.inferError&&<p className="form-error" role="alert">{props.inferError}</p>}
    </div>
    <MapLayers maps={props.maps} code={props.code} codes={props.codes} planned={props.planned} onNotify={props.onNotify}/>
    {[...groups.entries()].map(([group,params])=><ConfigSection key={`${props.codeKey}-${group}`} title={group} open={group!=='Coefficients'}>{params.map(p=><ParamField key={p.key} param={p} value={props.values[p.key]} onChange={v=>props.onValue(p.key,v)}/>)}</ConfigSection>)}
  </>;
}

function MassingInputs(props:Props){
  const {edits,onEdits,options,onOptions}=props;
  const boxes=edits.filter(e=>e.kind==='add'&&e.params.box);
  const setBox=(id:string,box:Box)=>onEdits(edits.map(e=>e.id===id?{...e,params:{...e.params,box,footprint:[rectangle(box.x,box.y,box.width,box.depth,box.angle)],height_m:box.height,floors:Math.max(1,Math.round(box.height/options.floorToFloor))}}:e));
  // The first unused name: counting masses would reuse a name after a removal, and the core refuses a duplicate.
  const addBox=()=>{const used=new Set([...props.baseMasses.map(m=>m.id),...edits.filter(e=>e.kind==='add').map(e=>String(e.params.mass_id))]);
    let n=1;while(used.has(`M${n}`)||edits.some(e=>e.id===`add-M${n}`))n++;const id=`M${n}`;const box:Box={x:0,y:(n-1)*30,width:30,depth:15,height:24,angle:0};
    onEdits([...edits,{id:`add-${id}`,kind:'add',targets:[],params:{mass_id:id,box,footprint:[rectangle(box.x,box.y,box.width,box.depth,box.angle)],height_m:box.height,floors:Math.round(box.height/options.floorToFloor)},note:'Box',enabled:true}]);};
  const importFile=async(file:File)=>{try{const data=JSON.parse(await file.text());const masses:Mass[]=Array.isArray(data)?data:data.masses;if(!Array.isArray(masses)||!masses.every(m=>m.id&&m.footprint&&m.height_m))throw new Error('Expected {"masses":[Mass...]} as written by the Rhino script.');props.onImport(masses,typeof data.north_deg==='number'?data.north_deg:undefined);props.onNotify(`Imported ${masses.length} mass${masses.length===1?'':'es'}.`);}catch(error){props.onNotify(error instanceof Error?error.message:'Import failed.');}};
  const blocks=props.study?.blocks??[];
  return <>
    <div className="setup-content">
      <div className="table-caption"><strong>Masses</strong><span>Plans pushed up, as in Multitude</span></div>
      <div className="mass-actions"><button className="button small" onClick={addBox}><Icon name="plus"/>Box</button><label className="button small file-button"><Icon name="download"/>Import from Rhino<input type="file" accept=".json,application/json" onChange={e=>{const f=e.target.files?.[0];if(f)void importFile(f);e.target.value='';}}/></label></div>
      {props.baseMasses.map(m=>{const b=blocks.find(x=>x.mass_id===m.id);return <div key={m.id} className="mass-card"><div className="mass-card-head"><strong>{m.id}</strong><span className={b?.in_scope===false?'scope out':'scope'}>{b?.in_scope===false?'outside code scope':'imported'}</span></div><small>{m.footprint[0]?.length?`${m.footprint[0].length-1} corners · `:''}{fmt(m.height_m,1)} m high{m.base_m?` · base ${fmt(m.base_m,1)} m`:''}</small>{b?.reason&&<small className="warn-text">{b.reason}</small>}<button className="text-button" onClick={()=>props.onImport(props.baseMasses.filter(x=>x.id!==m.id))}>Remove</button></div>;})}
      {boxes.map(e=>{const box=e.params.box as Box;const id=String(e.params.mass_id);const b=blocks.find(x=>x.mass_id===id);return <div key={e.id} className="mass-card">
        <div className="mass-card-head"><strong>{id}</strong><span className="scope">{b?.in_scope?'rectangular block':'—'}</span></div>
        <div className="box-grid">{([['x','X','m'],['y','Y','m'],['width','Width','m'],['depth','Depth','m'],['height','Height','m'],['angle','Rotation','°']] as [keyof Box,string,string][]).map(([k,label,unit])=><label key={k}><small>{label}</small><span className="number-field"><DraftNumber label={`${id} ${label}`} value={box[k]} onCommit={n=>{if(n===null)return;if((k==='width'||k==='depth'||k==='height')&&n<=0)return;setBox(e.id,{...box,[k]:n});}} step={0.5}/><span>{unit}</span></span></label>)}</div>
        <button className="text-button" onClick={()=>onEdits(edits.filter(x=>x.id!==e.id))}>Remove</button></div>;})}
      {!props.baseMasses.length&&!boxes.length&&<div className="empty-state">Add a box or import masses from Rhino.</div>}
    </div>
    <ConfigSection title="Model settings" open>
      <label className="field">North<span className="number-field"><DraftNumber label="North angle" value={options.north} onCommit={n=>n!==null&&onOptions({...options,north:n})} step={1}/><span>°</span></span></label>
      <p className="scope-note">Angle of true north from +x, anticlockwise. 90 means +y is north (Rhino and Multitude default).</p>
      <label className="field">Parapet height<span className="number-field"><DraftNumber label="Parapet" value={options.parapet} onCommit={n=>n!==null&&n>=0&&onOptions({...options,parapet:n})} step={0.1}/><span>m</span></span></label>
      <label className="field">Floor to floor<span className="number-field"><DraftNumber label="Floor to floor" value={options.floorToFloor} onCommit={n=>n&&n>0&&onOptions({...options,floorToFloor:n})} step={0.1}/><span>m</span></span></label>
    </ConfigSection>
    <ConfigSection title={`Edit history (${edits.length})`}>
      {edits.length?edits.map(e=><div key={e.id} className="edit-row"><code>{e.kind}</code><span>{e.note||e.targets.join(', ')||String(e.params.mass_id??'')}</span><input type="checkbox" aria-label={`Enable ${e.id}`} checked={e.enabled} onChange={()=>onEdits(edits.map(x=>x.id===e.id?{...x,enabled:!x.enabled}:x))}/></div>):<p className="small-copy muted">No edits.</p>}
      <p className="scope-note">Changes are kept as Multitude edits and played in order by the API. Gumball and drawing tools come with the Multitude viewport (roadmap phase 2).</p>
    </ConfigSection>
  </>;
}

function ZoneInputs(props:Props){
  const {options,onOptions,study}=props;
  const block=study?.blocks.find(b=>b.in_scope);
  return <>
    <div className="setup-content">
      <h3 className="setup-subtitle">Wind direction</h3>
      <div className="segmented direction-tabs">{[0,1,2,3].map(i=>{const d=block?.directions?.[i];return <button key={i} className={props.direction===i?'active':''} onClick={()=>props.onDirection(i)}>{d?`${String(Math.round(d.wind_from_deg)).padStart(3,'0')}°`:`F${i+1}`}<small>on F{i+1}</small></button>;})}</div>
      <label className="field">Element loaded area<span className="number-field"><DraftNumber label="Element loaded area" value={options.elementArea} onCommit={n=>n&&n>0&&onOptions({...options,elementArea:n})} step={0.5}/><span>m²</span></span></label>
      <p className="scope-note">Panel or fixing area. 1 m² or less uses c<sub>pe,1</sub>; 10 m² or more uses c<sub>pe,10</sub>; between, the log rule of Figure 7.2.</p>
      <label className="field"><span>Internal c<sub>pi</sub> positive</span><span className="number-field"><DraftNumber label="cpi positive" value={options.cpiPos} onCommit={n=>n!==null&&onOptions({...options,cpiPos:n})}/><span>-</span></span></label>
      <label className="field"><span>Internal c<sub>pi</sub> negative</span><span className="number-field"><DraftNumber label="cpi negative" value={options.cpiNeg} onCommit={n=>n!==null&&onOptions({...options,cpiNeg:n})}/><span>-</span></span></label>
      <p className="scope-note">+0.2 and −0.3 when openings are not known (7.2.9 NOTE 2). Use the dominant opening rule where one exists.</p>
      <label className="field">Strip height<span className="number-field"><DraftNumber label="Strip height" value={options.stripHeight} onCommit={n=>onOptions({...options,stripHeight:n&&n>0?n:null})} step={0.5}/><span>m</span></span></label>
      <p className="scope-note">Windward wall strips when h &gt; 2b (Figure 7.4). Blank uses strips of height b.</p>
    </div>
  </>;
}
