import {useEffect,useState} from 'react';
import {Button} from '@/components/ui/button';
import {apiFetch} from '@/lib/urls';
import {readApiResponse} from '@/lib/api';

type Kind='form'|'url'|'text'|'emails'|'hour'|'weekday'|'count';
type Setting={key:string;label:string;help:string;kind:Kind;value:string;default:string;changed:boolean;
 options?:{value:string;label:string}[];min?:number;max?:number};
type Group={id:string;label:string;settings:Setting[]};
type Answer={groups:Group[]};

/** Admin only: the links and times the lab changes from time to time, so nobody has to edit .env and build again.
 *  A box left as it is keeps the value the server already uses. */
export default function ConfigPage(){
 const [groups,setGroups]=useState<Group[]>([]);
 const [draft,setDraft]=useState<Record<string,string>>({});
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[done,setDone]=useState('');
 const [when,setWhen]=useState({reminder:'',digest:''});
 // The two dates the times above work out to, so a change can be checked without waiting for the mail.
 const readSchedule=()=>apiFetch('/api/monthly/schedule').then(readApiResponse).then(d=>{
  const at=(iso:string)=>d.enabled?new Date(iso).toLocaleString('vi-VN',{timeZone:'Asia/Ho_Chi_Minh'}):'Đã tắt';
  setWhen({reminder:at(d.nextReminder),digest:at(d.nextRun)});
 }).catch(()=>{});
 function load(data:Answer){
  setGroups(data.groups);
  setDraft(Object.fromEntries(data.groups.flatMap(group=>group.settings.map(s=>[s.key,s.value]))));
 }
 useEffect(()=>{apiFetch('/api/config').then(readApiResponse).then(load)
  .catch(e=>setError(e instanceof Error?e.message:'Không tải được cấu hình.'));void readSchedule()},[]);  // eslint-disable-line react-hooks/exhaustive-deps
 const all=groups.flatMap(group=>group.settings);
 const changed=all.filter(s=>(draft[s.key]??s.value)!==s.value);
 function set(key:string,text:string){setDraft(current=>({...current,[key]:text}));setDone('')}
 async function save(){
  setBusy(true);setError('');setDone('');
  try{
   const values=Object.fromEntries(changed.map(s=>[s.key,draft[s.key]]));
   load(await apiFetch('/api/config',{method:'PUT',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({values})}).then(readApiResponse) as Answer);
   setDone('Đã lưu.');void readSchedule();
  }catch(e){setError(e instanceof Error?e.message:'Không lưu được.')}
  finally{setBusy(false)}
 }
 function box(s:Setting){
  const value=draft[s.key]??s.value,id=`cfg-${s.key}`;
  if(s.kind==='weekday')return <select id={id} value={value} onChange={e=>set(s.key,e.target.value)}>
   {(s.options??[]).map(option=><option key={option.value} value={option.value}>{option.label}</option>)}</select>;
  if(s.kind==='hour')return <select id={id} value={value} onChange={e=>set(s.key,e.target.value)}>
   {Array.from({length:24},(_,hour)=><option key={hour} value={String(hour)}>{String(hour).padStart(2,'0')}:00</option>)}</select>;
  if(s.kind==='count')return <input id={id} type="number" min={s.min} max={s.max} value={value} onChange={e=>set(s.key,e.target.value)}/>;
  return <input id={id} value={value} inputMode={s.kind==='url'||s.kind==='form'?'url':undefined} onChange={e=>set(s.key,e.target.value)}/>;
 }
 const saveButton=<Button disabled={busy||changed.length===0} onClick={()=>void save()}>{busy?'Đang lưu…':changed.length?`Lưu ${changed.length} thay đổi`:'Lưu'}</Button>;
 return <section className="mm-glass mm-config" aria-label="Cấu hình">
  <div className="mm-panel-title"><div><h2>Cấu hình</h2></div>
   <div className="mm-config-save">{done&&<span role="status">{done}</span>}{saveButton}</div></div>
  {error&&<p className="login-error" role="alert">{error}</p>}
  {groups.map(group=><div key={group.id} className="mm-config-group">
   <h3>{group.label}</h3>
   {group.id==='time'&&when.digest&&<p className="mm-config-next">Lần tới: nhắc {when.reminder}, tổng hợp {when.digest}</p>}
   {group.settings.map(s=><div key={s.key} className="mm-config-row">
    <label className="mm-config-label" htmlFor={`cfg-${s.key}`}>{s.label}</label>
    <div className="mm-config-box">{box(s)}</div>
   </div>)}
  </div>)}
  {changed.length>0&&<div className="mm-config-save bottom">{saveButton}</div>}
 </section>;
}
