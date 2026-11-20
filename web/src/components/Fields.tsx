import {useEffect,useId,useState} from 'react';
import type {Param,Source,Val} from '../api';
import {SECTOR_LABELS} from '../api';
import {TERRAIN_COLORS} from './SiteMap';

export function SourceTag({source,note}:{source:Source;note?:string}){
  return <span className={`source-tag ${source}`} title={note||source}>{source}</span>;
}

/** One code parameter. Typing a value marks it as stated; the tag says where each value came from. */
export function ParamField({param,value,onChange}:{param:Param;value:Val|undefined;onChange:(v:Val)=>void}){
  const v=value??{value:null,unit:param.unit,source:'missing' as Source,note:''};
  if(param.kind==='sectors')return <SectorField param={param} value={v} onChange={onChange}/>;
  return <label className="field param-field" title={param.help}>
    <span className="param-label">{param.label}{param.symbol&&<i>{param.symbol}</i>}</span>
    <span className="param-input"><DraftNumber value={typeof v.value==='number'?v.value:null} onCommit={n=>onChange({value:n,unit:param.unit,source:n===null?'missing':'stated',note:''})}/><span className="unit">{param.unit}</span><SourceTag source={v.source} note={v.note}/></span>
  </label>;
}

export function DraftNumber({value,onCommit,label,step=0.01}:{value:number|null;onCommit:(v:number|null)=>void;label?:string;step?:number}){
  const [draft,setDraft]=useState(value===null?'':String(value));
  useEffect(()=>setDraft(value===null?'':String(value)),[value]);
  return <input aria-label={label} type="number" step={step} value={draft} placeholder="—" onChange={e=>setDraft(e.target.value)}
    onKeyDown={e=>{if(e.key==='Enter')e.currentTarget.blur();}}
    onBlur={()=>{const t=draft.trim();if(!t){onCommit(null);return;}const n=Number(t);if(Number.isFinite(n))onCommit(n);else setDraft(value===null?'':String(value));}}/>;
}

function SectorField({param,value,onChange}:{param:Param;value:Val;onChange:(v:Val)=>void}){
  const list:unknown[]=Array.isArray(value.value)?value.value as unknown[]:Array(12).fill(value.value);
  const set=(i:number,x:unknown)=>{const next=[...list];next[i]=x;onChange({value:next,unit:param.unit,source:'stated',note:'edited by user'});};
  const setAll=(x:unknown)=>onChange({value:Array(12).fill(x),unit:param.unit,source:'stated',note:'same in all sectors'});
  const id=useId();
  // A named group, so each sector box is read out with its parameter, not only its bearing.
  return <div className="sector-field" role="group" aria-labelledby={id}>
    <div className="sector-head"><span id={id}>{param.label}{param.unit&&` / ${param.unit}`}</span><SourceTag source={value.source} note={value.note}/></div>
    <div className="sector-grid">{SECTOR_LABELS.map((label,i)=><label key={label} className="sector-cell"><small>{label}</small>
      {param.choices.length?<select aria-label={`${param.label} ${label}`} value={list[i]===null||list[i]===undefined?'':String(list[i])} style={{borderLeftColor:TERRAIN_COLORS[String(list[i])]??'#e4e6e8'}} onChange={e=>set(i,e.target.value||null)}><option value="">—</option>{param.choices.map(c=><option key={c}>{c}</option>)}</select>
      :<DraftNumber value={typeof list[i]==='number'?list[i] as number:null} onCommit={n=>set(i,n)} label={`${param.label} ${label}`}/>}</label>)}</div>
    {param.choices.length>0&&<div className="sector-all">Set all<span>{param.choices.map(c=><button key={c} onClick={()=>setAll(c)}>{c}</button>)}</span></div>}
  </div>;
}
