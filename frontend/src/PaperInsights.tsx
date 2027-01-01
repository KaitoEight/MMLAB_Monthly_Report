import {Bar,BarChart,BarStack,CartesianGrid,ResponsiveContainer,Tooltip,XAxis,YAxis} from 'recharts';
import {CONFERENCE_RANKS,JOURNAL_RANKS,NO_RANK,publicationKind,rankCounts,rankOf,uniqueWorks,trend,type MonthRange,type Report} from '@/lib/research';

// Ranks are ordered, so each family is one ramp from the highest rank (dark) to the lowest (light); "unranked" is gray.
// Journal is cool (blue -> cyan), conference warm (orange -> gold): the two are the furthest apart a screen can put them,
// which is what keeps the side-by-side stacks apart for colour-blind readers too. Steps were built in OKLCH with even
// lightness, so no two neighbouring ranks are closer than any other pair.
const COLOR:Record<string,string>={Q1:'#004396',Q2:'#0074b2',Q3:'#02a5d5',Q4:'#01d8f7','Q-Unranked':'#94a3b8','A*':'#973100',A:'#be6000',B:'#e48e00',C:'#ffc345','C-Unranked':'#94a3b8',[NO_RANK]:'#cbd5e1'};
const FAMILIES=[['journal','Tạp chí',JOURNAL_RANKS],['conference','Hội nghị',CONFERENCE_RANKS],['unknown','Chưa rõ loại',[NO_RANK]]] as const;
type Point={label:string;title:string}&Record<string,number|string>;

function Count({value}:{value:number}){return <>{value.toLocaleString('vi-VN')}</>}
function RankTooltip({point}:{point:Point}){
 return <div className="mm-rank-tooltip"><strong>{point.title}</strong>{FAMILIES.map(([id,name,ranks])=>{
  const held=ranks.filter(rank=>point[rank]);
  return held.length>0&&<p key={id}>{name}: {held.map(rank=>`${rank}: ${point[rank]}`).join(', ')}</p>})}</div>;
}
export default function PaperInsights({reports,paperTotal,range}:{reports:Report[];paperTotal:number;range:MonthRange}){
 const papers=uniqueWorks(reports.filter(r=>r.type==='Paper'));
 const journal=papers.filter(r=>publicationKind(r)==='journal').length;
 const conference=papers.filter(r=>publicationKind(r)==='conference').length;
 const unknown=papers.length-journal-conference;
 const counts=rankCounts(papers);
 const points=trend(papers,range).map(point=>{
  const row:Point={label:point.label,title:point.title};
  for(const [,,ranks] of FAMILIES)for(const rank of ranks)row[rank]=0;
  for(const r of point.items)row[rankOf(r)]=Number(row[rankOf(r)])+1;
  return row;
 });
 const families=FAMILIES.filter(([id])=>id!=='unknown'||unknown>0);
 const summary=families.map(([,name,ranks])=>`${name}: ${ranks.map(rank=>`${rank} ${counts.get(rank)??0}`).join(', ')}`).join('; ');
 return <section className="mm-paper-insights mm-glass" aria-label="Thống kê bài tạp chí và hội nghị">
  <div className="mm-panel-title"><div><h2>Tạp chí & bài báo hội nghị</h2></div></div>
  {/* The two middle numbers wear their family's colour, so a number can be matched to its bars without reading the legend. */}
  <div className="mm-paper-counts"><div><span>Bài tính KPI</span><strong><Count value={papers.length}/></strong></div><div className="mm-of-journal"><span>Bài tạp chí</span><strong><Count value={journal}/></strong></div><div className="mm-of-conference"><span>Bài hội nghị</span><strong><Count value={conference}/></strong></div>{unknown>0&&<div><span>Chưa rõ loại</span><strong><Count value={unknown}/></strong></div>}</div>
  {paperTotal>papers.length&&<p className="mm-paper-note">{paperTotal-papers.length} bài chưa tính vào KPI vì chưa gắn thành viên hoặc thành viên đang tạm vắng. Các bài này vẫn có trong bảng bên dưới.</p>}
  <div className="mm-chart" role="img" aria-label={summary}>
   <ResponsiveContainer width="100%" height="100%" minWidth={1} minHeight={1}><BarChart data={points} barGap={4} maxBarSize={24} margin={{top:12,right:16,bottom:5,left:-20}}><CartesianGrid stroke="#e2e8f0" vertical={false}/><XAxis dataKey="label" stroke="#475569" tickLine={false} axisLine={false} interval={points.length>14?Math.ceil(points.length/12)-1:0}/><YAxis stroke="#475569" allowDecimals={false} tickLine={false} axisLine={false}/><Tooltip cursor={{fill:'#f1f5f9'}} content={({active,payload})=>{const point=payload?.[0]?.payload as Point|undefined;return active&&point?<RankTooltip point={point}/>:null}}/>
    {families.map(([id,,ranks])=><BarStack key={id} stackId={id} radius={[4,4,0,0]}>{ranks.map(rank=><Bar key={rank} isAnimationActive={false} dataKey={rank} name={rank} fill={COLOR[rank]} stroke="#fff" strokeWidth={2}/>)}</BarStack>)}
   </BarChart></ResponsiveContainer>
  </div><div className="mm-chart-legend mm-rank-legend">{families.map(([id,name,ranks])=><p key={id}><strong>{name}</strong>{ranks.map(rank=><span key={rank}><i style={{background:COLOR[rank]}}/>{rank}: <Count value={counts.get(rank)??0}/></span>)}</p>)}</div>
 </section>;
}
