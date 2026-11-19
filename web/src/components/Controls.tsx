import {useEffect,useState} from 'react';
import type {ReactNode} from 'react';
import {Icon} from './Icon';

export function IconButton({icon,label,onClick,expanded}:{icon:string;label:string;onClick:()=>void;expanded?:boolean}){
  return <button className="icon-button" onClick={onClick} aria-label={label} title={label} aria-expanded={expanded}><Icon name={icon}/></button>;
}
export function ConfigSection({title,open=false,children}:{title:string;open?:boolean;children:ReactNode}){
  const [expanded,setExpanded]=useState(open);
  return <details className="config-section" open={expanded} onToggle={event=>setExpanded(event.currentTarget.open)}><summary>{title}<span className="detail-icon">{expanded?'−':'+'}</span></summary><div className="section-content">{children}</div></details>;
}
export function NumericField({label,value,min,max,step=1,unit,onChange}:{label:string;value:number;min:number;max:number;step?:number;unit:string;onChange:(value:number)=>void}){
  const [draft,setDraft]=useState(String(value));
  useEffect(()=>setDraft(String(value)),[value]);
  return <label className="field">{label}<span className="number-field"><input aria-label={label} type="number" value={draft} min={min} max={max} step={step}
    onChange={event=>{const text=event.target.value;setDraft(text);const next=Number(text);if(text.trim()&&Number.isFinite(next)&&next>=min&&next<=max&&(step!==1||Number.isInteger(next)))onChange(next);}}
    onBlur={()=>setDraft(String(value))}/><span>{unit}</span></span></label>;
}

export function PanelNumber({label,value,min,max,integer=false,onCommit}:{label:string;value:number;min:number;max:number;integer?:boolean;onCommit:(value:number)=>void}){
  const [draft,setDraft]=useState(String(value));
  useEffect(()=>setDraft(String(value)),[value]);
  return <input aria-label={label} type="number" value={draft} min={min} max={max} step={integer?1:.1} onChange={event=>setDraft(event.target.value)} onKeyDown={event=>{if(event.key==='Enter')event.currentTarget.blur();}} onBlur={()=>{const next=Number(draft);if(draft.trim()&&Number.isFinite(next)&&next>=min&&next<=max&&(!integer||Number.isInteger(next)))onCommit(next);setDraft(String(value));}}/>;
}
