import type {RefObject} from 'react';
import type {Issue,Profile,Step as CalcStep,Study} from '../api';
import {fmt,kpa} from '../api';
import {IconButton} from './Controls';
import {Icon} from './Icon';
import type {Step} from './LeftTray';
import {ProfileCharts} from './ProfileCharts';
import type {Picked,ZoneView} from './ZoneViewer';
import {SourceTag} from './Fields';

interface Props {open:boolean;trayRef:RefObject<HTMLElement|null>;onCollapse:()=>void;step:Step;view:ZoneView|'map';profile:Profile|null;study:Study|null;direction:number;picked:Picked|null;error:string}

export function RightTray(props:Props){
  const {profile,study,picked}=props;
  const block=study?.blocks.find(b=>b.mass_id===picked?.massId)??study?.blocks.find(b=>b.in_scope);
  const dir=block?.directions?.[props.direction];
  const showProfile=props.step==='site'||props.step==='profile'||props.view==='map';
  const issues:Issue[]=showProfile?profile?.issues??[]:study?.issues??[];
  return <aside ref={props.trayRef} className={`tray results-tray ${props.open?'':'collapsed'}`} inert={!props.open} aria-label="Results">
    <div className="tray-heading"><div><span className="eyebrow">{showProfile?'SITE WIND':'ZONE PRESSURES'}</span><h2>{showProfile?'Wind profile':props.view==='zones'?'Zones':'Envelope'}</h2></div><IconButton icon="panel-right" label="Collapse results" onClick={props.onCollapse}/></div>
    <div className="tray-body">
      {props.error&&<div className="result-summary"><div className="result-status"><Icon name="info"/>Service error</div><p>{props.error}</p></div>}
      {showProfile?<>
        <div className="result-section"><ProfileCharts profile={profile}/></div>
        <div className="result-section"><div className="section-label"><span>Derivation at the top height</span></div><Derivation steps={profile?.steps??[]}/></div>
      </>:<>
        {picked?.kind==='zone'&&<div className="zone-card"><span className="eyebrow">SELECTED ZONE / {picked.massId}</span><h3>Zone {picked.zone.zone} <small>{picked.zone.surface}</small></h3>
          <dl><dt>Pos. pressure</dt><dd>{kpa(picked.zone.w_max)} kN/m²</dd><dt>Neg. pressure</dt><dd>{kpa(picked.zone.w_min)} kN/m²</dd><dt>Width × height</dt><dd>{fmt(picked.zone.u1-picked.zone.u0)} × {fmt(picked.zone.v1-picked.zone.v0)} m</dd><dt>z<sub>e</sub></dt><dd>{fmt(picked.zone.ze)} m</dd><dt>q<sub>p</sub>(z<sub>e</sub>)</dt><dd>{kpa(picked.zone.q)} kN/m²</dd><dt>c<sub>pe,10</sub> / c<sub>pe,1</sub></dt><dd>{picked.zone.cpe10.map(c=>fmt(c)).join(', ')} / {picked.zone.cpe1.map(c=>fmt(c)).join(', ')}</dd><dt>c<sub>pe</sub> used</dt><dd>{picked.zone.cpe.map(c=>fmt(c,3)).join(', ')}</dd><dt>c<sub>pi</sub></dt><dd>{picked.zone.cpi.map(c=>fmt(c)).join(', ')}</dd></dl></div>}
        {picked?.kind==='cell'&&<div className="zone-card"><span className="eyebrow">ENVELOPE / {picked.massId}</span><h3>{picked.cell.surface} <small>{fmt(picked.cell.u1-picked.cell.u0)} × {fmt(picked.cell.v1-picked.cell.v0)} m</small></h3>
          <dl><dt>Max pressure</dt><dd>{kpa(picked.cell.w_max)} kN/m²</dd><dd className="wide">{picked.cell.governs_max}</dd><dt>Max suction</dt><dd>{kpa(picked.cell.w_min)} kN/m²</dd><dd className="wide">{picked.cell.governs_min}</dd></dl></div>}
        {!picked&&<p className="small-copy muted">Click a zone in the model to inspect it.</p>}
        {props.view==='zones'&&dir&&<div className="result-section"><div className="section-label"><span>Wind from {String(Math.round(dir.wind_from_deg)).padStart(3,'0')}° on {dir.windward} · b {fmt(dir.b,1)} m · d {fmt(dir.d,1)} m</span></div>
          <table className="zone-table"><thead><tr><th>Zone</th><th>Face</th><th>z<sub>e</sub></th><th>c<sub>pe</sub></th><th>w+</th><th>w−</th></tr></thead><tbody>{dir.zones.map((z,i)=><tr key={i}><td><b>{z.zone}</b></td><td>{z.surface}</td><td>{fmt(z.ze,1)}</td><td>{z.cpe.map(c=>fmt(c)).join(' / ')}</td><td>{kpa(z.w_max,2)}</td><td>{kpa(z.w_min,2)}</td></tr>)}</tbody></table>
          <details className="result-section"><summary>Derivation for this direction</summary><Derivation steps={dir.steps}/></details></div>}
        {props.view!=='zones'&&block?.envelope&&<div className="result-section"><div className="section-label"><span>Envelope by face / kN/m²</span></div>
          <table className="zone-table"><thead><tr><th>Face</th><th>Facing</th><th>max w+</th><th>max w−</th></tr></thead><tbody>{['F1','F2','F3','F4','R'].map(s=>{const cells=block.envelope!.filter(c=>c.surface===s);const hi=cells.map(c=>c.w_max).filter((v):v is number=>v!==null),lo=cells.map(c=>c.w_min).filter((v):v is number=>v!==null);const f=block.faces?.find(x=>x.id===s);return <tr key={s}><td><b>{s}</b></td><td>{f?`${String(Math.round(f.facing_deg)).padStart(3,'0')}°`:'roof'}</td><td>{hi.length?kpa(Math.max(...hi),2):'—'}</td><td>{lo.length?kpa(Math.min(...lo),2):'—'}</td></tr>;})}</tbody></table></div>}
      </>}
      <div className="result-section"><div className="section-label"><span>Checks and scope ({issues.length})</span></div>{issues.length?issues.map((i,k)=><div key={k} className={`issue-row ${i.level}`}><span>{i.level.replace('_',' ')}</span><p>{i.message}</p></div>):<p className="small-copy muted">Nothing outside scope or missing.</p>}</div>
    </div>
    <div className="results-footer"><Icon name="info"/><p>{study?`${study.method_version} · input ${study.input_hash}`:'Results are tied to the inputs that made them.'}</p></div>
  </aside>;
}

function Derivation({steps}:{steps:CalcStep[]}){
  if(!steps.length)return <p className="small-copy muted">No derivation yet.</p>;
  return <table className="derivation"><tbody>{steps.map((s,i)=><tr key={i} title={[s.formula,s.ref,s.note].filter(Boolean).join(' · ')}><td className="sym">{s.symbol}</td><td>{s.label}{s.formula&&<small>{s.formula}</small>}</td><td className="num">{s.value===null?s.formula&&!s.unit?'':'—':fmt(s.value,Math.abs(s.value)>=100?1:3)} <span>{s.unit}</span></td><td><SourceTag source={s.source}/></td></tr>)}</tbody></table>;
}
