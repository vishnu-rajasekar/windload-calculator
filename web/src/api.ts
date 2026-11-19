// Types mirror the Python contract (src/windcalc). The API owns every number shown here.
export type Source='stated'|'inferred'|'assumed'|'derived'|'missing';
export interface Val {value:unknown;unit:string;source:Source;note:string}
export interface Param {key:string;label:string;symbol:string;unit:string;kind:'number'|'choice'|'bool'|'sectors';default:unknown;choices:string[];group:string;help:string;inferable:boolean}
export interface CodeInfo {key:string;id:string;annex:string;title:string;status:'complete'|'partial';notes:string;parameters:Param[]}
export interface Planned {key:string;title:string;notes:string}
export interface Step {symbol:string;label:string;value:number|null;unit:string;formula:string;ref:string;source:Source;note:string}
export interface Issue {level:'info'|'check'|'outside_scope'|'missing';message:string;ref:string}
export interface Profile {heights:number[];vm:(number|null)[];iv:(number|null)[];qp:(number|null)[];direction_deg:number|null;steps:Step[];issues:Issue[]}
export type Ring=[number,number][];
// Multitude's Mass and Edit contracts (backend/multitude/contracts.py), unchanged.
export interface Mass {id:string;role:string;footprint:Ring[];base_m:number;floors:number;height_m:number;locked:boolean;created_by:string;solid?:{vertices:[number,number,number][];triangles:[number,number,number][]}|null}
export interface Edit {id:string;kind:string;targets:string[];params:Record<string,unknown>;note:string;enabled:boolean}
export type P3=[number,number,number];
export interface Zone {surface:string;zone:string;u0:number;u1:number;v0:number;v1:number;ze:number;q:number|null;cpe10:number[];cpe1:number[];cpe:number[];cpi:number[];w_max:number|null;w_min:number|null;label:string;polygon:P3[]}
export interface Direction {index:number;wind_from_deg:number;windward:string;b:number;d:number;steps:Step[];zones:Zone[]}
export interface Cell {surface:string;u0:number;u1:number;v0:number;v1:number;w_max:number|null;w_min:number|null;governs_max:string;governs_min:string;polygon:P3[]}
export interface Face {id:string;length_m:number;normal:[number,number];facing_deg:number;start:[number,number];end:[number,number]}
export interface Block {mass_id:string;in_scope:boolean;reason?:string;corners?:[number,number][];base_m?:number;height_m?:number;faces?:Face[];directions?:Direction[];envelope?:Cell[]}
export interface Study {schema:string;method_version:string;code:{key:string;title:string;status:string};units:Record<string,string>;sign:string;input_hash:string;masses:Mass[];blocks:Block[];issues:Issue[];runtime_ms:number}
export interface Inferred {values:Record<string,Val>;issues:Issue[];detail:{sectors?:{sector_deg:number;category:string;rings:{ring_m:number[];z0_eff:number;category:string;cover:Record<string,number>;built:number;water:number}[]}[];orography?:{max_slope:number;sector_deg:number;distance_m:number}}}
export interface Address {label:string;street:string;postcode:string;city:string;country:string;country_code:string}
export interface StudyRequest {code:string;values:Record<string,Val>;masses:Mass[];edits:Edit[];element_area_m2:number;cpi:number[];strip_height_m:number|null;north_deg:number;parapet_m:number;floor_to_floor:number}

async function call<T>(path:string,body?:unknown,signal?:AbortSignal):Promise<T>{
  const response=await fetch(path,{method:body===undefined?'GET':'POST',headers:body===undefined?undefined:{'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body),signal});
  if(!response.ok){let message=`${response.status} ${response.statusText}`;try{const j=await response.json();message=typeof j.detail==='string'?j.detail:JSON.stringify(j.detail);}catch{/* keep status text */}throw new Error(message);}
  return response.json() as Promise<T>;
}
export const api={
  codes:()=>call<{available:CodeInfo[];planned:Planned[]}>('/api/codes'),
  profile:(code:string,values:Record<string,Val>,height:number,windFrom:number|null,signal?:AbortSignal)=>call<Profile>('/api/profile',{code,values,height_m:height,points:16,wind_from_deg:windFrom},signal),
  study:(req:StudyRequest,signal?:AbortSignal)=>call<Study>('/api/study',req,signal),
  infer:(lat:number,lon:number)=>call<Inferred>('/api/site/infer',{lat,lon}),
  search:(q:string)=>call<{label:string;lat:number;lon:number}[]>(`/api/geocode/search?q=${encodeURIComponent(q)}`),
  reverse:(lat:number,lon:number)=>call<Address>(`/api/geocode/reverse?lat=${lat}&lon=${lon}`),
};

export const SECTOR_LABELS=Array.from({length:12},(_,i)=>String(i*30).padStart(3,'0'));
export function fmt(value:number|null|undefined,digits=2){return value===null||value===undefined||!Number.isFinite(value)?'—':value.toFixed(digits);}
export function kpa(pa:number|null|undefined,digits=3){return pa===null||pa===undefined?'—':(pa/1000).toFixed(digits);}
export function rectangle(x:number,y:number,width:number,depth:number,angleDeg:number):Ring{
  const t=angleDeg*Math.PI/180,ux=Math.cos(t),uy=Math.sin(t),vx=-uy,vy=ux;
  const p:Ring=[[x,y],[x+width*ux,y+width*uy],[x+width*ux+depth*vx,y+width*uy+depth*vy],[x+depth*vx,y+depth*vy]];
  const r=p.map(([a,b])=>[Math.round(a*1e6)/1e6,Math.round(b*1e6)/1e6] as [number,number]);
  return [...r,r[0]];
}
/** Point along a compass bearing, small distances (same as windcalc.site.infer.offset). */
export function offset(lat:number,lon:number,bearingDeg:number,distM:number):[number,number]{
  const R=6371008.8,b=bearingDeg*Math.PI/180;
  return [lat+(distM*Math.cos(b)/R)*180/Math.PI,lon+(distM*Math.sin(b)/(R*Math.cos(lat*Math.PI/180)))*180/Math.PI];
}
