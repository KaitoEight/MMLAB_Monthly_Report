import {useEffect,useState} from 'react';
import {apiFetch} from '@/lib/urls';
import {readApiResponse} from '@/lib/api';
import {statusChoices,rankingChoices,INDEX} from '@/lib/choices';
import {CheckCircle2} from 'lucide-react';
import Logo from './Logo';

type Member={id:number;name:string;email:string};
type Fields={type:string;date:string;title:string;authors:string;venue:string;status:string;role:string;index:string;ranking:string};
/** What the form asks for each kind. `place`: only papers and projects have a venue, status, role and rank. */
const KINDS=[
 {type:'Paper',label:'Bài báo',title:'Tên bài báo',people:'Tất cả tác giả',hint:'Điền đầy đủ đồng tác giả, gồm cả thành viên ngoài lab.',place:'Hội nghị / tạp chí'},
 {type:'Đề tài',label:'Đề tài',title:'Tên đề tài',people:'Chủ nhiệm và thành viên',hint:'Điền đủ họ tên, gồm cả người ngoài lab.',place:'Đơn vị quản lý'},
 {type:'NCS',label:'Nghiên cứu sinh',title:'Nội dung',people:'Người thực hiện',hint:'Họ tên đầy đủ.',place:''},
 {type:'Seminar',label:'Seminar',title:'Tên seminar',people:'Người trình bày',hint:'Họ tên đầy đủ, cách nhau bằng dấu phẩy.',place:''},
 {type:'Giải thưởng',label:'Giải thưởng',title:'Tên giải và cuộc thi',people:'Người đạt giải',hint:'Họ tên đầy đủ, cách nhau bằng dấu phẩy.',place:''},
];
const blank:Fields={type:'Paper',date:'',title:'',authors:'',venue:'',status:'Accepted',role:'',index:'',ranking:''};
export default function ManualPaper({token}:{token:string}){
 const [member,setMember]=useState<Member|null>(null),[today,setToday]=useState('');
 const [fields,setFields]=useState<Fields>(blank),[submissionId,setSubmissionId]=useState(()=>crypto.randomUUID());
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[result,setResult]=useState<{id:string;duplicate:boolean;warnings:string[]}|null>(null);
 useEffect(()=>{let alive=true;apiFetch('/api/manual-papers',{headers:{Authorization:'Bearer '+token}}).then(readApiResponse).then(data=>{if(alive){setMember(data.member);setToday(data.today);setFields({...blank,authors:data.member.name})}}).catch(e=>{if(alive)setError(e.message)});return()=>{alive=false}},[token]);
 const change=(key:keyof Fields,value:string)=>setFields(old=>({...old,[key]:value}));
 const kind=KINDS.find(k=>k.type===fields.type)||KINDS[0],paper=fields.type==='Paper',project=fields.type==='Đề tài',work=paper||project;
 // What belongs to the old kind goes; what was already typed stays.
 const changeKind=(type:string)=>setFields(old=>({...blank,type,date:old.date,title:old.title,authors:old.authors,venue:type==='Đề tài'?'UIT':''}));
 async function submit(e:React.FormEvent){
  e.preventDefault();if(busy)return;setBusy(true);setError('');
  try{const data=await apiFetch('/api/manual-papers',{method:'POST',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},body:JSON.stringify({...fields,submissionId})}).then(readApiResponse);setResult(data)}
  catch(e){setError(e instanceof Error?e.message:'Không lưu được công trình.')}
  finally{setBusy(false)}
 }
 function next(){setResult(null);setError('');setSubmissionId(crypto.randomUUID());setFields({...blank,type:fields.type,date:fields.date,authors:member?.name||'',venue:project?'UIT':''})}
 return <main className="confirmation-page"><div className="confirmation-card manual-paper"><div className="confirm-brand"><div className="brand-mark"><Logo size={26}/></div><span>MMLAB / UIT</span></div><h1>Nhập công trình</h1>
 <p>Dành cho kết quả không có email để chuyển tiếp: bài báo, đề tài, nghiên cứu sinh, seminar, giải thưởng. Mỗi lần gửi là một mục.</p>
 {member&&<p><strong>{member.name}</strong> · {member.email}</p>}
 {error&&<p role="alert" className="login-error">{error}</p>}
 {!member&&!error&&<p>Đang mở biểu mẫu…</p>}
 {result?<section role="status" className="confirmation-success"><CheckCircle2 size={32}/><h2>{result.duplicate?'Mục này đã có trong hệ thống':'Đã lưu'}</h2><p>{result.duplicate?'Không tạo thêm bản ghi trùng.':'Mục này sẽ hiện trên dashboard và trong báo cáo của tháng bạn chọn.'}</p>{result.warnings.map((text,i)=><p key={i}>{text}</p>)}<button onClick={next}>Nhập mục tiếp theo</button></section>:member&&<form onSubmit={submit}>
 <fieldset disabled={busy} className="manual-paper-fields"><label>Loại *<select required value={fields.type} onChange={e=>changeKind(e.target.value)}>{KINDS.map(k=><option key={k.type} value={k.type}>{k.label}</option>)}</select></label>
 <label>Ngày có kết quả *<input type="date" required min="2000-01-01" max={today} value={fields.date} onChange={e=>change('date',e.target.value)}/><small>Ngày này quyết định mục được tính vào báo cáo tháng nào.</small></label>
 <label>{kind.title} *<textarea required minLength={work?5:1} maxLength={10000} rows={3} value={fields.title} onChange={e=>change('title',e.target.value)}/></label>
 <label>{kind.people} *<textarea required maxLength={30000} rows={3} value={fields.authors} onChange={e=>change('authors',e.target.value)}/><small>{kind.hint}</small></label>
 {work&&<label>{kind.place} *<input required maxLength={3000} value={fields.venue} onChange={e=>change('venue',e.target.value)}/></label>}
 {work&&<label>Kết quả thực tế *<select required value={fields.status} onChange={e=>change('status',e.target.value)}>{statusChoices(fields.type).map(([value,label])=><option key={value} value={value}>{label}</option>)}</select></label>}
 {work&&<label>Vai trò của bạn<select value={fields.role} onChange={e=>change('role',e.target.value)}><option value="">Chưa rõ</option><option value="First author">{project?'Chủ nhiệm':'First author'}</option><option value="Co-author">{project?'Thành viên':'Co-author'}</option></select></label>}
 {paper&&<label>Chỉ mục<select value={fields.index} onChange={e=>change('index',e.target.value)}><option value="">Chưa rõ</option>{INDEX.map(([value,label])=><option key={value} value={value}>{label}</option>)}</select></label>}
 {work&&<label>{project?'Cấp đề tài':'Hạng'}<select value={fields.ranking} onChange={e=>change('ranking',e.target.value)}><option value="">Chưa rõ</option>{rankingChoices(fields.type).map(([value,label])=><option key={value} value={value}>{label}</option>)}</select></label>}
 </fieldset>{work&&<p>Mục nào chưa rõ thì để trống, bổ sung sau cũng được.</p>}<button className="confirm-submit" disabled={busy}>{busy?'Đang lưu…':'Lưu công trình'}</button><p className="confirmation-meta">Link riêng của bạn, dùng được 30 ngày và không cần đăng nhập. Chỉ dùng để thêm công trình, không cấp quyền quản trị.</p>
 </form>}
 </div></main>
}
