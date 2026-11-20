import {useEffect,useMemo,useRef,useState} from 'react';
import maplibregl from 'maplibre-gl';
import type {FeatureCollection} from 'geojson';
import type {GeoJSONSource,LayerSpecification,Map as MLMap} from 'maplibre-gl';
import type {CodeInfo,Coverage,CoverageTopic} from '../api';
import {api,fmt} from '../api';
import {IconButton} from './Controls';

type Topic=CoverageTopic['key'];
// Same palette as the site map: stronger colour means more the tool can do there. Planned is hatched.
const COLORS:Record<Topic,Record<string,string>>={
  wind:{annex:'#EA560D',annex_partial:'#F08A55',recommended:'#F4B48F'},
  maps:{layer:'#EA560D',no_layer:'#D9DDE1'},
  site:{global:'#F4B48F'},
  seismic:{layer:'#EA560D'},
};
const HATCHED:Record<Topic,string[]>={wind:['planned'],maps:[],site:[],seismic:['planned']};
const NONE='rgba(0,0,0,0)';
type Fill=NonNullable<Extract<LayerSpecification,{type:'fill'}>['paint']>['fill-color'];
type Filter=Extract<LayerSpecification,{type:'fill'}>['filter'];

function fillColor(topic:Topic):Fill{
  const pairs=Object.entries(COLORS[topic]).flat();
  return ['match',['get',topic],...pairs,NONE] as unknown as Fill;
}
function hatchFilter(topic:Topic):Filter{
  const statuses=HATCHED[topic];
  if(!statuses.length)return ['==',['get','iso'],'__none__'];
  const any:unknown[]=['any',['in',['get',topic],['literal',statuses]]];
  if(topic==='wind')any.push(['==',['get','wind_planned'],true]);
  return any as Filter;
}
function hatchImage(){
  const size=8,data=new Uint8Array(size*size*4);
  for(let y=0;y<size;y++)for(let x=0;x<size;x++){const on=(x+y)%size<2,i=(y*size+x)*4;data.set(on?[234,86,13,150]:[255,255,255,0],i);}
  return {width:size,height:size,data};
}

interface Picked {iso:string;name:string;lat:number;lon:number}

/** Interactive coverage map: what the tool can do in each country, by topic. */
export function CoverageMap({codes,version,onUse}:{codes:CodeInfo[];version:unknown;onUse:(lat:number,lon:number,code:string)=>void}){
  const hostRef=useRef<HTMLDivElement>(null),mapRef=useRef<MLMap|null>(null);
  const [geo,setGeo]=useState<FeatureCollection|null>(null),[cov,setCov]=useState<Coverage|null>(null),[error,setError]=useState('');
  const [topic,setTopic]=useState<Topic>('wind'),[ready,setReady]=useState(false);
  const [hover,setHover]=useState<{iso:string;name:string;x:number;y:number}|null>(null),[picked,setPicked]=useState<Picked|null>(null);

  useEffect(()=>{api.coverageCountries().then(setGeo).catch(e=>setError(`Country outlines: ${e instanceof Error?e.message:e}`));},[]);
  useEffect(()=>{api.coverage().then(setCov).catch(e=>setError(`Coverage: ${e instanceof Error?e.message:e}`));},[version]);

  // Country outlines with each topic's status written into the properties, so styles can read them.
  const data=useMemo<FeatureCollection|null>(()=>{
    if(!geo||!cov)return null;
    return {type:'FeatureCollection',features:geo.features.map(f=>{
      const iso=String(f.properties?.iso??''),c=cov.countries[iso];
      return {...f,properties:{...f.properties,wind:c?.wind??'none',wind_planned:!!c?.wind_planned,maps:c?.maps??'none',seismic:c?.seismic??'none',site:'global'}};
    })};
  },[geo,cov]);

  useEffect(()=>{
    if(!hostRef.current)return;
    const map=new maplibregl.Map({container:hostRef.current,style:'https://tiles.openfreemap.org/styles/positron',center:[30,28],zoom:1.5,renderWorldCopies:false,attributionControl:false});
    map.addControl(new maplibregl.AttributionControl({compact:true,customAttribution:'Country outlines: Natural Earth'}),'bottom-right');
    map.addControl(new maplibregl.NavigationControl({showCompass:false}),'top-right');
    mapRef.current=map;
    map.on('load',()=>{
      map.addImage('hatch',hatchImage());
      map.addSource('countries',{type:'geojson',data:{type:'FeatureCollection',features:[]}});
      const before=map.getStyle().layers?.find(l=>l.type==='symbol')?.id;
      const add=(spec:LayerSpecification)=>map.addLayer(spec,before);
      add({id:'cov-fill',type:'fill',source:'countries',paint:{'fill-color':fillColor('wind'),'fill-opacity':0.78}});
      add({id:'cov-hatch',type:'fill',source:'countries',filter:hatchFilter('wind'),paint:{'fill-pattern':'hatch'}});
      add({id:'cov-line',type:'line',source:'countries',paint:{'line-color':'#ffffff','line-width':0.6}});
      add({id:'cov-hover',type:'line',source:'countries',filter:['==',['get','iso'],''],paint:{'line-color':'#EA560D','line-width':1.6}});
      add({id:'cov-picked',type:'line',source:'countries',filter:['==',['get','iso'],''],paint:{'line-color':'#31383f','line-width':2}});
      setReady(true);
    });
    map.on('mousemove','cov-fill',e=>{const p=e.features?.[0]?.properties;if(p){map.getCanvas().style.cursor='pointer';setHover({iso:String(p.iso),name:String(p.name),x:e.point.x,y:e.point.y});}});
    map.on('mouseleave','cov-fill',()=>{map.getCanvas().style.cursor='';setHover(null);});
    map.on('click','cov-fill',e=>{const p=e.features?.[0]?.properties;if(p)setPicked({iso:String(p.iso),name:String(p.name),lat:e.lngLat.lat,lon:e.lngLat.lng});});
    return ()=>{map.remove();mapRef.current=null;};
  },[]);
  useEffect(()=>{if(ready&&data)(mapRef.current?.getSource('countries') as GeoJSONSource|undefined)?.setData(data);},[ready,data]);
  useEffect(()=>{const map=mapRef.current;if(!ready||!map)return;map.setPaintProperty('cov-fill','fill-color',fillColor(topic));map.setFilter('cov-hatch',hatchFilter(topic));},[ready,topic]);
  useEffect(()=>{if(ready)mapRef.current?.setFilter('cov-hover',['==',['get','iso'],hover?.iso??'']);},[ready,hover?.iso]);
  useEffect(()=>{if(ready)mapRef.current?.setFilter('cov-picked',['==',['get','iso'],picked?.iso??'']);},[ready,picked?.iso]);

  const t=cov?.topics.find(x=>x.key===topic);
  const statusOf=(iso:string,k:Topic)=>k==='site'?'global':(cov?.countries[iso]?.[k] as string|undefined)??'none';
  const labelOf=(k:Topic,s:string)=>cov?.topics.find(x=>x.key===k)?.items.find(i=>i.status===s)?.label??(s==='none'?'Not covered':s);
  const count=(k:Topic,s:string)=>k==='site'?(geo?.features.length??0):cov?.counts[k]?.[s]??0;
  const c=picked?cov?.countries[picked.iso]:undefined;
  const code=c?.code?.code?codes.find(x=>x.key===c.code!.code):undefined;

  return <div className="coverage">
    <div ref={hostRef} className="coverage-map" aria-label="Coverage map. Click a country for details."/>
    <section className="coverage-panel" aria-label="Coverage legend">
      <span className="eyebrow">COVERAGE</span>
      <h2>What the tool can do where</h2>
      <div className="segmented coverage-tabs" role="tablist">{(cov?.topics??[]).map(x=><button key={x.key} role="tab" aria-selected={topic===x.key} className={topic===x.key?'active':''} onClick={()=>setTopic(x.key)}>{x.title}</button>)}</div>
      {t&&<p className="coverage-summary">{t.summary}</p>}
      {t?.items.map(i=><div key={i.status} className="coverage-item">
        <i className={HATCHED[topic].includes(i.status)?'hatched':''} style={{background:COLORS[topic][i.status]}}/>
        <div><strong>{i.label}<span>{count(topic,i.status)}</span></strong><small>{i.help}</small></div>
      </div>)}
      {error&&<p className="form-error" role="alert">{error}</p>}
      {!cov&&!error&&<p className="scope-note">Loading coverage…</p>}
      <p className="scope-note">Click a country for details. Country outlines: Natural Earth (public domain).</p>
    </section>
    {hover&&!picked&&<div className="coverage-tip" style={{left:hover.x+14,top:hover.y+14}}><strong>{hover.name}</strong><span>{labelOf(topic,statusOf(hover.iso,topic))}</span></div>}
    {picked&&<section className="coverage-card" aria-label={`${picked.name} details`}>
      <div className="coverage-card-head"><div><span className="eyebrow">{picked.iso}</span><h3>{picked.name}</h3></div><IconButton icon="close" label="Close details" onClick={()=>setPicked(null)}/></div>
      <dl>
        <dt>Wind code</dt><dd><b>{labelOf('wind',c?.wind??'none')}</b>{c?.code?.code&&<code>{c.code.code}</code>}{c?.code?.note&&<small>{c.code.note}</small>}{c?.code?.planned&&<small>Planned: {c.code.planned_title||c.code.planned}</small>}{!c?.code&&<small>No code module serves this country yet.</small>}</dd>
        <dt>Wind maps</dt><dd>{c?.wind_layers.length?c.wind_layers.map(l=><div key={l.id} className="coverage-layer"><b>{l.title}</b><small>{l.parameter} {fmt(l.min,1)} to {fmt(l.max,1)} {l.unit} · {l.folder==='auto'?'automatic, open data':l.folder}</small></div>)
          :<small>{c?.code?.code?'No map layer: the basic wind velocity is typed by hand.':'—'}</small>}</dd>
        <dt>Site data</dt><dd><small>Elevation, land cover by direction and distance to the sea: worldwide.</small></dd>
        <dt>Seismic</dt><dd><small>{c?.seismic_code?`Not started. Would follow ${c.seismic_code}.`:'Not planned yet.'}</small></dd>
      </dl>
      {code?<button className="button primary run-analysis" onClick={()=>onUse(picked.lat,picked.lon,code.key)}>Use {code.key} at this point</button>
        :<p className="scope-note">Nothing to calculate with here yet.</p>}
    </section>}
  </div>;
}
