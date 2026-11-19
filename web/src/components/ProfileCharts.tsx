import type {Profile} from '../api';
import {fmt} from '../api';

// Three small profiles, as in the Dlubal wind profile view: mean velocity, turbulence, peak pressure.
function Chart({title,unit,heights,values,scale=1,digits=1}:{title:string;unit:string;heights:number[];values:(number|null)[];scale?:number;digits?:number}){
  const W=250,H=150,L=34,B=22,T=10,R=12;
  const pts=heights.map((h,i)=>[h,values[i]===null?null:(values[i] as number)*scale] as const);
  const known=pts.filter(p=>p[1]!==null) as [number,number][];
  if(!known.length)return <div className="profile-chart empty"><strong>{title}</strong><span>Missing inputs</span></div>;
  const hmax=Math.max(...heights,1),vmax=Math.max(...known.map(p=>p[1]))*1.08||1;
  const x=(v:number)=>L+(v/vmax)*(W-L-R),y=(h:number)=>H-B-(h/hmax)*(H-B-T);
  const line=known.map(([h,v],i)=>`${i?'L':'M'}${x(v).toFixed(1)},${y(h).toFixed(1)}`).join('');
  const top=known[known.length-1];
  return <figure className="profile-chart"><figcaption><strong>{title}</strong><span>{fmt(top[1],digits)} {unit} at {fmt(top[0],1)} m</span></figcaption>
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${title} against height`}>
      <line x1={L} y1={H-B} x2={W-R} y2={H-B} className="axis"/><line x1={L} y1={T} x2={L} y2={H-B} className="axis"/>
      {known.filter((_,i)=>i%2===0||i===known.length-1).map(([h,v])=><line key={h} x1={L} y1={y(h)} x2={x(v)} y2={y(h)} className="bar"/>)}
      <path d={line} className="curve"/>
      <text x={L-4} y={T+3} className="tick" textAnchor="end">{fmt(hmax,0)}</text><text x={L-4} y={H-B+3} className="tick" textAnchor="end">0</text>
      <text x={W-R} y={H-6} className="tick" textAnchor="end">{fmt(vmax,digits)}</text><text x={L} y={H-6} className="tick">0</text>
      <text x={8} y={(H-B)/2} className="tick" transform={`rotate(-90 8 ${(H-B)/2})`} textAnchor="middle">z [m]</text>
    </svg></figure>;
}

export function ProfileCharts({profile}:{profile:Profile|null}){
  if(!profile)return <div className="empty-state">No profile yet.</div>;
  return <div className="profile-charts">
    <Chart title="Mean wind velocity" unit="m/s" heights={profile.heights} values={profile.vm}/>
    <Chart title="Turbulence intensity" unit="%" heights={profile.heights} values={profile.iv} scale={100}/>
    <Chart title="Peak velocity pressure" unit="kN/m²" heights={profile.heights} values={profile.qp} scale={0.001} digits={3}/>
  </div>;
}
