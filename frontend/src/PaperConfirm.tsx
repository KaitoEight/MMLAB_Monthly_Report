import {apiFetch, apiUrl, appBase} from '@/lib/urls';
import {useEffect,useState} from 'react';
import {CheckCircle2,AlertCircle} from 'lucide-react';
import Logo from './Logo';
import ChoiceSelect from './ChoiceSelect';
import {ROLE,INDEX,RANKING_PAPER} from '@/lib/choices';

type Fields={title:string;authors:string;venue:string;role:string;index:string;ranking:string};
type ErrorField={field:string;reason:string};
type Record={id:string;fields:Fields;errors:ErrorField[];status:string;confirmationSource?:string;revision:number;warnings:string[]};
const labels:{key:keyof Fields;label:string;hint:string}[]=[
 {key:'title',label:'Title of Work',hint:'Tên đầy đủ của bài báo'},
 {key:'authors',label:'All authors',hint:'Tất cả tác giả, gồm cả người ngoài lab'},
 {key:'venue',label:'Venue',hint:'Tên hội nghị hoặc tạp chí'},
 {key:'role',label:'Role',hint:'Vai trò của người báo cáo: First author hoặc Co-author'},
 {key:'index',label:'Index',hint:'Scopus, ISI hoặc Scopus; ISI'},
 {key:'ranking',label:'Ranking',hint:'A*, A, B, C, C-Unranked, Q1–Q4, Q-Unranked'},
];
export default function PaperConfirm({token}:{token:string}){
 const [record,setRecord]=useState<Record|null>(null),[fields,setFields]=useState<Fields>({title:'',authors:'',venue:'',role:'',index:'',ranking:''});
 const [errors,setErrors]=useState<ErrorField[]>([]),[error,setError]=useState(''),[busy,setBusy]=useState(false),[done,setDone]=useState(false),[warnings,setWarnings]=useState<string[]>([]);
 useEffect(()=>{let active=true;apiFetch('/api/paper-confirm',{headers:{Authorization:'Bearer '+token}}).then(async r=>{const data=await r.json();if(!r.ok)throw Error(data.error||'Không mở được form.');if(active){setRecord(data);setFields(data.fields);setErrors(data.errors);setDone(false)}}).catch(e=>{if(active)setError(e.message)});return()=>{active=false}},[token]);
 async function submit(e:React.FormEvent){e.preventDefault();if(!record)return;setBusy(true);setError('');try{const r=await apiFetch('/api/paper-confirm',{method:'POST',headers:{'Content-Type':'application/json',Authorization:'Bearer '+token},body:JSON.stringify({fields,revision:record.revision})});const data=await r.json();if(!r.ok){if(data.errors){setErrors(data.errors);setError('Vui lòng bổ sung hoặc sửa các trường được đánh dấu.');return}throw Error(data.error||'Chưa gửi được form.')}setDone(true);setRecord(old=>old?{...old,revision:data.revision,confirmationSource:data.confirmationSource||'sender'}:old);setWarnings(data.warnings||[])}catch(e){setError(e instanceof Error?e.message:'Không kết nối được máy chủ.')}finally{setBusy(false)}}
 return <main className="confirmation-page"><div className="confirmation-card"><div className="confirm-brand"><div className="brand-mark"><Logo size={26}/></div><span>MMLAB / UIT</span></div><p className="eyebrow">CHỈNH SỬA BÁO CÁO PAPER</p>
  <h1>{done?'Đã lưu thay đổi':'Kiểm tra thông tin bài báo'}</h1>
  {done?<div className="confirmation-success"><CheckCircle2 size={36}/><p>Dashboard của lab đã cập nhật. Bạn có thể đóng trang này.</p><button onClick={()=>setDone(false)}>Tiếp tục chỉnh sửa</button>{warnings.map((w,i)=><p key={i}>{w}</p>)}</div>:<>
   <p>Các ô bên dưới đã điền sẵn từ email của bạn. Chỉ cần bấm Lưu khi muốn sửa hoặc bổ sung, không cần đăng nhập.</p>
   {record&&<p className="confirmation-meta">Mã tiếp nhận #{record.id} · Type of Report: Paper</p>}
   {error&&<p role="alert" className="login-error"><AlertCircle size={16}/> {error}</p>}
   {!record&&!error&&<p>Đang tải thông tin…</p>}
   {record&&<form onSubmit={submit} noValidate><div className="confirmation-fields">{labels.map(({key,label,hint})=>{const issue=errors.filter(e=>e.field===key);const missing=!fields[key].trim();return <label className={`${(missing||issue.length)?'incomplete':''} ${(!missing||['role','index','ranking'].includes(key))?'filled':''}`} key={key}><span>{label} <b>*</b></span>
    {key==='role'||key==='index'||key==='ranking'?<ChoiceSelect aria-invalid={!!issue.length} value={fields[key]} onChange={v=>setFields({...fields,[key]:v})} options={key==='role'?ROLE:key==='index'?INDEX:RANKING_PAPER} blank={key==='role'?'Chọn vai trò':'Chọn…'}/>:<textarea rows={key==='title'||key==='authors'?2:1} aria-invalid={!!issue.length} value={fields[key]} placeholder=" " onChange={e=>setFields({...fields,[key]:e.target.value})}/>}<em>{missing?'Cần bổ sung · ':''}{hint}</em>{issue.map((v,i)=><strong className="field-error" key={i}>{v.reason}</strong>)}</label>})}</div>
    <button className="confirm-submit" disabled={busy}>{busy?'Đang lưu…':'Lưu thay đổi'}</button>
    <p className="confirmation-meta">Index/Ranking được lưu theo thông tin khai báo. Link này chỉ cấp quyền cho báo cáo trên.</p>
   </form>}
  </>}
 </div></main>;
}
