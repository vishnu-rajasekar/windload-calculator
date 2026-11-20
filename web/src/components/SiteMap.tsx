import {useEffect,useRef,useState} from 'react';
import maplibregl from 'maplibre-gl';
import type {Feature,FeatureCollection} from 'geojson';
import type {GeoJSONSource,LayerSpecification,Map as MLMap,Marker} from 'maplibre-gl';
import type {MapLayer} from '../api';
import {offset,SECTOR_LABELS} from '../api';

// Smooth terrain gives more wind, so the most onerous categories carry the accent colour.
export const TERRAIN_COLORS:Record<string,string>={'0':'#EA560D',I:'#F08A55',II:'#F4B48F',III:'#AEB6BE',IV:'#7E8791',sea:'#EA560D',country:'#F4B48F',town:'#AEB6BE'};
const RADIUS_M=2000;
// Map layers run from the neutral grey to the accent: higher hazard, stronger colour.
export const MAP_RAMP=['#F4B48F','#EA560D'] as const;
export interface ShownLayer {info:MapLayer;data:FeatureCollection}
type Color=NonNullable<Extract<LayerSpecification,{type:'line'}>['paint']>['line-color'];
type Text=NonNullable<Extract<LayerSpecification,{type:'symbol'}>['layout']>['text-field'];

/** MapLibre layers for one map layer: filled zones or coloured contour lines, labelled with their values. */
function hazardLayers(info:MapLayer):LayerSpecification[]{
  const id=info.id,source=`hz-${id}`,value=['to-number',['get',info.value_field]];
  const color=(info.max>info.min?['interpolate',['linear'],value,info.min,MAP_RAMP[0],info.max,MAP_RAMP[1]]:MAP_RAMP[1]) as Color;
  const isValue=['!=',['get','role'],'coverage'] as ['!=',['get',string],string];
  const text=(info.kind==='zones'?['coalesce',['get',info.label_field],['concat',['to-string',value],' ',info.unit]]:['concat',['to-string',value],' ',info.unit]) as Text;
  const font=['Noto Sans Regular'];
  const out:LayerSpecification[]=[];
  if(info.kind==='zones'){
    out.push({id:`${source}-fill`,type:'fill',source,filter:isValue,paint:{'fill-color':color,'fill-opacity':0.3}});
    out.push({id:`${source}-line`,type:'line',source,filter:isValue,paint:{'line-color':'#9a4a1d','line-width':0.8,'line-opacity':0.6}});
    out.push({id:`${source}-label`,type:'symbol',source,filter:isValue,layout:{'text-field':text,'text-size':11,'text-font':font},paint:{'text-color':'#9a4a1d','text-halo-color':'#ffffff','text-halo-width':1.4}});
  }else{
    out.push({id:`${source}-line`,type:'line',source,filter:isValue,paint:{'line-color':color,'line-width':1.8}});
    out.push({id:`${source}-label`,type:'symbol',source,filter:isValue,layout:{'symbol-placement':'line','text-field':text,'text-size':10,'text-font':font},paint:{'text-color':'#9a4a1d','text-halo-color':'#ffffff','text-halo-width':1.4}});
  }
  out.push({id:`${source}-cover`,type:'line',source,filter:['==',['get','role'],'coverage'],paint:{'line-color':'#7e8791','line-width':0.8,'line-dasharray':[2,2]}});
  return out;
}

function sectorsGeoJSON(lat:number,lon:number,values:(string|null)[]):FeatureCollection{
  const features:Feature[]=[];
  for(let s=0;s<12;s++){
    const ring:[number,number][]=[[lon,lat]];
    for(let a=-15;a<=15;a+=2.5){const [la,lo]=offset(lat,lon,s*30+a,RADIUS_M);ring.push([lo,la]);}
    ring.push([lon,lat]);
    const value=values[s];
    const [la,lo]=offset(lat,lon,s*30,RADIUS_M*0.72);
    features.push({type:'Feature',properties:{kind:'wedge',color:value?TERRAIN_COLORS[value]??'#cfd3d7':'#e4e6e8',label:value??'?'},geometry:{type:'Polygon',coordinates:[ring]}});
    features.push({type:'Feature',properties:{kind:'label',label:`${SECTOR_LABELS[s]}  ${value??'?'}`},geometry:{type:'Point',coordinates:[lo,la]}});
  }
  for(const r of [250,500,1000]){
    const ring:[number,number][]=[];
    for(let a=0;a<=360;a+=5){const [la,lo]=offset(lat,lon,a,r);ring.push([lo,la]);}
    features.push({type:'Feature',properties:{kind:'ring'},geometry:{type:'LineString',coordinates:ring}});
  }
  return {type:'FeatureCollection',features};
}

export function SiteMap({lat,lon,sectors,layers,focus,onPick}:{lat:number;lon:number;sectors:(string|null)[];layers:ShownLayer[];focus:{bbox:[number,number,number,number]}|null;onPick:(lat:number,lon:number)=>void}){
  const hostRef=useRef<HTMLDivElement>(null),mapRef=useRef<MLMap|null>(null),markerRef=useRef<Marker|null>(null);
  const [ready,setReady]=useState(false),shownRef=useRef(new Map<string,ShownLayer>());
  const pickRef=useRef(onPick);pickRef.current=onPick;
  const dataRef=useRef(sectorsGeoJSON(lat,lon,sectors));dataRef.current=sectorsGeoJSON(lat,lon,sectors);
  useEffect(()=>{
    if(!hostRef.current)return;
    const map=new maplibregl.Map({container:hostRef.current,style:'https://tiles.openfreemap.org/styles/positron',center:[lon,lat],zoom:13,attributionControl:false});
    map.addControl(new maplibregl.AttributionControl({compact:true}),'bottom-left');
    mapRef.current=map;
    map.addControl(new maplibregl.NavigationControl({showCompass:true}),'top-right');
    map.addControl(new maplibregl.ScaleControl({unit:'metric'}),'bottom-left');
    markerRef.current=new maplibregl.Marker({color:'#EA560D'}).setLngLat([lon,lat]).addTo(map);
    map.on('load',()=>{
      map.addSource('sectors',{type:'geojson',data:dataRef.current});
      map.addLayer({id:'wedges',type:'fill',source:'sectors',filter:['==',['get','kind'],'wedge'],paint:{'fill-color':['get','color'],'fill-opacity':0.28}});
      map.addLayer({id:'wedge-lines',type:'line',source:'sectors',filter:['==',['get','kind'],'wedge'],paint:{'line-color':'#ffffff','line-width':1.2}});
      map.addLayer({id:'rings',type:'line',source:'sectors',filter:['==',['get','kind'],'ring'],paint:{'line-color':'#7e8791','line-width':0.6,'line-dasharray':[3,3]}});
      map.addLayer({id:'labels',type:'symbol',source:'sectors',filter:['==',['get','kind'],'label'],layout:{'text-field':['get','label'],'text-size':10,'text-font':['Noto Sans Regular']},paint:{'text-color':'#31383f','text-halo-color':'#ffffff','text-halo-width':1.4}});
      setReady(true);
    });
    map.on('click',event=>pickRef.current(event.lngLat.lat,event.lngLat.lng));
    return ()=>{map.remove();mapRef.current=null;};
  // The map is created once; position and data updates follow below.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  },[]);
  useEffect(()=>{
    const map=mapRef.current;if(!map)return;
    markerRef.current?.setLngLat([lon,lat]);
    const src=map.getSource('sectors') as GeoJSONSource|undefined;
    src?.setData(dataRef.current);
    const center=map.getCenter();
    if(Math.abs(center.lat-lat)>0.02||Math.abs(center.lng-lon)>0.03)map.easeTo({center:[lon,lat]});
  },[lat,lon,sectors]);
  // Map layers sit under the terrain wedges. A layer whose data or description changed is drawn again.
  useEffect(()=>{
    const map=mapRef.current;if(!map||!ready)return;
    const shown=shownRef.current,want=new Map(layers.map(l=>[l.info.id,l]));
    for(const [id,old] of [...shown]){
      if(want.get(id)?.data===old.data&&want.get(id)?.info===old.info)continue;
      for(const spec of hazardLayers(old.info))if(map.getLayer(spec.id))map.removeLayer(spec.id);
      if(map.getSource(`hz-${id}`))map.removeSource(`hz-${id}`);
      shown.delete(id);
    }
    for(const l of layers){
      if(shown.has(l.info.id))continue;
      map.addSource(`hz-${l.info.id}`,{type:'geojson',data:l.data});
      for(const spec of hazardLayers(l.info))map.addLayer(spec,'wedges');
      shown.set(l.info.id,l);
    }
  },[ready,layers]);
  useEffect(()=>{const map=mapRef.current;if(!map||!focus)return;const [x0,y0,x1,y1]=focus.bbox;map.fitBounds([[x0,y0],[x1,y1]],{padding:60,duration:700});},[focus]);
  return <div ref={hostRef} className="site-map" aria-label="Site map. Click to place the site."/>;
}
