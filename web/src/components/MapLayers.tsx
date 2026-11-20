import {useState} from 'react';
import type {CodeInfo,MapImport,MapLayer,MapList,MapLookup,Planned} from '../api';
import {fmt} from '../api';
import {ConfigSection,IconButton} from './Controls';
import {Icon} from './Icon';

export interface MapsState {
  list:MapList|null;visible:string[];hit:MapLookup|null;
  toggle:(id:string)=>void;focus:(id:string)=>void;
  importLayer:(body:MapImport)=>Promise<MapLayer>;remove:(id:string)=>Promise<void>;
}
interface Geo {type?:string;features?:{properties?:Record<string,unknown>|null;geometry?:{type?:string}|null}[];windcalc?:Record<string,unknown>}

const slug=(s:string)=>s.toLowerCase().replace(/[^a-z0-9._-]+/g,'-').replace(/^[^a-z0-9]+|-+$/g,'').slice(0,64);
const firstInput=(code:CodeInfo|undefined)=>code?.parameters.find(p=>p.kind==='number'&&p.key.startsWith('vb'))??code?.parameters.find(p=>p.kind==='number');

/** Map layers: the code input read from a map at the site (wind speed now; seismic layers use the same format). */
export function MapLayers({maps,code,codes,planned,onNotify}:{maps:MapsState;code:CodeInfo|undefined;codes:CodeInfo[];planned:Planned[];onNotify:(m:string)=>void}){
  const [importing,setImporting]=useState(false);
  const layers=maps.list?.layers??[];
  const serving=layers.filter(l=>code&&l.codes.includes(code.key));
  const hits=code&&maps.hit?.code===code.key?maps.hit.layers:[];
  const symbol=(key:string)=>code?.parameters.find(p=>p.key===key)?.symbol||key;
  const remove=(l:MapLayer)=>{if(window.confirm(`Delete ${l.file}? This removes the file from your disk.`))maps.remove(l.id).then(()=>onNotify(`Deleted ${l.title}.`)).catch(e=>onNotify(e instanceof Error?e.message:'Delete failed.'));};
  return <ConfigSection title={`Map layers (${layers.length})`} open>
    {hits.map(h=><div key={h.layer} className="map-hit">
      <div><span>{symbol(h.parameter)}</span><strong>{h.value.source==='missing'?'—':`${fmt(h.value.value as number,2)} ${h.value.unit}`}</strong></div>
      <small>{h.title}: {h.how}</small>
      {h.issues.map(i=><p key={i.message} className="scope-note warn">{i.message}</p>)}
    </div>)}
    {code&&!serving.length&&<p className="scope-note">No map layer serves {code.key} yet. Type the wind speed from your national annex, or import a map you have traced (docs/MAP_LAYERS.md).</p>}
    {layers.map(l=><div key={l.id} className={`map-layer ${code&&l.codes.includes(code.key)?'':'other'}`}>
      <label><input type="checkbox" checked={maps.visible.includes(l.id)} onChange={()=>maps.toggle(l.id)}/>
        <span><strong>{l.title}</strong><small>{l.parameter} · {l.kind} · {fmt(l.min,1)} to {fmt(l.max,1)} {l.unit}</small><small>{l.codes.join(', ')} · {l.folder==='auto'?'automatic, open data':l.folder==='licensed'?'licensed, not in git':'open licence'}</small></span></label>
      <IconButton icon="fit" label={`Zoom to ${l.title}`} onClick={()=>maps.focus(l.id)}/>
      {l.folder!=='auto'&&<IconButton icon="close" label={`Delete ${l.title}`} onClick={()=>remove(l)}/>}
    </div>)}
    {maps.list?.problems.map(p=><p key={p.file} className="scope-note warn"><b>{p.file}</b>: {p.errors.join('; ')}</p>)}
    {importing?<ImportForm codes={codes} planned={planned} start={code} onCancel={()=>setImporting(false)} onImport={async body=>{const l=await maps.importLayer(body);setImporting(false);onNotify(`Imported ${l.title}: ${l.features} ${l.kind==='zones'?'zones':'lines'}.`);}}/>
      :<button className="button small map-import-open" onClick={()=>setImporting(true)}><Icon name="plus"/>Import map layer</button>}
  </ConfigSection>;
}

function ImportForm({codes,planned,start,onCancel,onImport}:{codes:CodeInfo[];planned:Planned[];start:CodeInfo|undefined;onCancel:()=>void;onImport:(body:MapImport)=>Promise<void>}){
  const [doc,setDoc]=useState<Geo|null>(null),[file,setFile]=useState('');
  const [title,setTitle]=useState(''),[id,setId]=useState(''),[codeKey,setCodeKey]=useState(start?.key??'');
  const [parameter,setParameter]=useState(firstInput(start)?.key??''),[unit,setUnit]=useState(firstInput(start)?.unit??'m/s');
  const [field,setField]=useState('value'),[labelField,setLabelField]=useState(''),[kind,setKind]=useState<'zones'|'contours'>('contours'),[rule,setRule]=useState('linear');
  const [source,setSource]=useState(''),[edition,setEdition]=useState(''),[folder,setFolder]=useState<'licensed'|'open'>('licensed'),[replace,setReplace]=useState(false);
  const [busy,setBusy]=useState(false),[error,setError]=useState('');
  const code=codes.find(c=>c.key===codeKey);
  const inputs=code?.parameters.filter(p=>p.kind==='number')??[];
  const fields=Object.keys(doc?.features?.find(f=>f.properties?.role!=='coverage')?.properties??{});
  const read=async(f:File)=>{
    setError('');
    try{
      const d=JSON.parse(await f.text()) as Geo;
      if(d.type!=='FeatureCollection'||!Array.isArray(d.features))throw new Error('Expected a GeoJSON FeatureCollection.');
      const types=new Set(d.features.filter(x=>x.properties?.role!=='coverage').map(x=>x.geometry?.type));
      const m=d.windcalc??{};
      const name=typeof m.title==='string'?m.title:f.name.replace(/\.[^.]+$/,'');
      setDoc(d);setFile(f.name);setTitle(name);setId(typeof m.id==='string'?m.id:slug(name));
      setKind(m.kind==='zones'||m.kind==='contours'?m.kind:types.has('Polygon')||types.has('MultiPolygon')?'zones':'contours');
      if(typeof m.source==='string')setSource(m.source);
      if(typeof m.edition==='string')setEdition(m.edition);
      if(typeof m.rule==='string')setRule(m.rule);
      const props=Object.keys(d.features.find(x=>x.properties?.role!=='coverage')?.properties??{});
      setField(typeof m.value_field==='string'?m.value_field:props.includes('value')?'value':props[0]??'value');
      setLabelField(typeof m.label_field==='string'?m.label_field:['label','name','zone','Name','NAME','Zone'].find(k=>props.includes(k))??'');
    }catch(e){setDoc(null);setError(e instanceof Error?e.message:'Could not read the file.');}
  };
  const pickCode=(key:string)=>{setCodeKey(key);const p=firstInput(codes.find(c=>c.key===key));if(p){setParameter(p.key);setUnit(p.unit);}};
  const submit=async()=>{
    if(!doc){setError('Choose a GeoJSON file first.');return;}
    if(!source.trim()){setError('Say where the map came from: standard, figure, edition, and who traced it.');return;}
    setBusy(true);setError('');
    const meta:Record<string,unknown>={id,title,hazard:'wind',kind,codes:[codeKey],parameter,unit,source,edition,value_field:field,label_field:labelField,licence:folder==='licensed'?'licensed standard, own copy':'open licence'};
    if(kind==='contours')meta.rule=rule;
    try{await onImport({layer:doc,meta,folder,replace});}catch(e){setError(e instanceof Error?e.message:'Import failed.');}finally{setBusy(false);}
  };
  return <div className="map-import">
    <label className="button small file-button"><Icon name="file"/>{file||'Choose GeoJSON'}<input type="file" accept=".geojson,.json,application/geo+json,application/json" onChange={e=>{const f=e.target.files?.[0];if(f)void read(f);e.target.value='';}}/></label>
    <p className="scope-note">Longitude and latitude (EPSG:4326). Lines of equal value for a contour map, polygons for a zone map. QGIS: Layer, Export, Save Features As, GeoJSON.</p>
    {doc&&<>
      <label className="field">Title<input type="text" value={title} onChange={e=>{setTitle(e.target.value);setId(slug(e.target.value));}}/></label>
      <label className="field">Layer id<input type="text" value={id} onChange={e=>setId(slug(e.target.value))}/></label>
      <label className="field">Code<select value={codeKey} onChange={e=>pickCode(e.target.value)}>{codes.map(c=><option key={c.key} value={c.key}>{c.key}</option>)}{planned.map(p=><option key={p.key} value={p.key}>{p.key} (planned)</option>)}</select></label>
      <label className="field">Fills input{inputs.length?<select value={parameter} onChange={e=>{setParameter(e.target.value);setUnit(inputs.find(p=>p.key===e.target.value)?.unit??'');}}>{inputs.map(p=><option key={p.key} value={p.key}>{p.symbol||p.key} · {p.label}</option>)}</select>:<input type="text" value={parameter} onChange={e=>setParameter(e.target.value)} placeholder="input key"/>}</label>
      <label className="field">Unit<input type="text" value={unit} onChange={e=>setUnit(e.target.value)}/></label>
      <label className="field">Value property<select value={field} onChange={e=>setField(e.target.value)}>{(fields.length?fields:['value']).map(f=><option key={f}>{f}</option>)}</select></label>
      <label className="field">Label property<select value={labelField} onChange={e=>setLabelField(e.target.value)}><option value="">none</option>{fields.filter(f=>f!==field).map(f=><option key={f}>{f}</option>)}</select></label>
      <label className="field">Kind<select value={kind} onChange={e=>setKind(e.target.value as 'zones'|'contours')}><option value="contours">Contour lines</option><option value="zones">Zones</option></select></label>
      {kind==='contours'&&<label className="field">Between lines<select value={rule} onChange={e=>setRule(e.target.value)}><option value="linear">Interpolate</option><option value="upper">Take the higher line</option></select></label>}
      <label className="field stacked">Where it came from<textarea rows={2} value={source} onChange={e=>setSource(e.target.value)} placeholder="BS EN 1991-1-4 UK NA, Figure NA.1, traced from my copy"/></label>
      <label className="field">Edition<input type="text" value={edition} onChange={e=>setEdition(e.target.value)} placeholder="optional"/></label>
      <div className="segmented map-folder">
        <button className={folder==='licensed'?'active':''} onClick={()=>setFolder('licensed')}>Licensed standard<small>kept out of git</small></button>
        <button className={folder==='open'?'active':''} onClick={()=>setFolder('open')}>Open licence<small>may be shared</small></button>
      </div>
      <label className="field"><span>Replace a layer with this id</span><input type="checkbox" checked={replace} onChange={e=>setReplace(e.target.checked)}/></label>
    </>}
    {error&&<p className="form-error" role="alert">{error}</p>}
    <div className="mass-actions"><button className="button small primary" disabled={!doc||busy} onClick={()=>void submit()}>{busy?'Checking…':'Check and save'}</button><button className="button small" onClick={onCancel}>Cancel</button></div>
  </div>;
}
