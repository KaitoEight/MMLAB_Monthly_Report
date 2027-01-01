import {useCallback,useEffect,useState} from 'react';
import {Sheet,SheetContent,SheetDescription,SheetHeader,SheetTitle} from '@/components/ui/sheet';
import {apiFetch} from '@/lib/urls';
import {readApiResponse} from '@/lib/api';

type Pause={from:string;until:string|null};
type Row={id:number;name:string;email:string;username:string;aliases:string[];added:boolean;role:'admin'|'member';paused:boolean;pause:Pause|null;code:string;student:boolean};
type Draft={away:boolean;from:string;until:string};
const monthLabel=(m:string)=>`${m.slice(5)}/${m.slice(0,4)}`;
const draftOf=(row:Row,current:string):Draft=>({away:!!row.pause,from:row.pause?.from??current,until:row.pause?.until??''});

function MemberCard({row,current,self,onRow,onRemoved}:{row:Row;current:string;self:boolean;onRow:(row:Row)=>void;onRemoved:(id:number)=>void}){
 const [draft,setDraft]=useState<Draft>(()=>draftOf(row,current)),[busy,setBusy]=useState(false),[error,setError]=useState(''),[saved,setSaved]=useState('');
 const [code,setCode]=useState(row.code||''),[student,setStudent]=useState(!!row.student);
 useEffect(()=>{setCode(row.code||'');setStudent(!!row.student)},[row.code,row.student]);
 const codeChanged=code.trim()!==(row.code||'')||(code.trim()!==''&&student!==!!row.student);
 const original=draftOf(row,current),saved_=JSON.stringify(row.pause);
 // The server's answer replaces the draft (another admin may have changed it); the confirmation text stays.
 useEffect(()=>{setDraft(draftOf(row,current))},[saved_,current]);// eslint-disable-line react-hooks/exhaustive-deps
 const changed=draft.away!==original.away||(draft.away&&(draft.from!==original.from||draft.until!==original.until));
 const invalid=draft.away&&(!draft.from||(draft.until!==''&&draft.until<draft.from));
 async function put(path:string,body:object):Promise<Row|null>{
  setBusy(true);setError('');setSaved('');
  try{return await apiFetch(`/api/members/${row.id}/${path}`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(readApiResponse) as Row}
  catch(e){setError(e instanceof Error?e.message:'Không lưu được.');return null}
  finally{setBusy(false)}
 }
 async function savePause(){
  const next=await put('pause',draft.away?{paused:true,from:draft.from,until:draft.until||null}:{paused:false});
  if(next){onRow(next);setDraft(draftOf(next,current));setSaved(next.pause?'Đã lưu tạm vắng.':'Đã bỏ tạm vắng.')}
 }
 async function removeMember(){
  if(!window.confirm(`Xóa ${row.name} khỏi danh sách thành viên?`))return;
  setBusy(true);setError('');
  try{await apiFetch(`/api/members/${row.id}`,{method:'DELETE'}).then(readApiResponse);onRemoved(row.id)}
  catch(e){setError(e instanceof Error?e.message:'Không xóa được.')}
  finally{setBusy(false)}
 }
 async function saveCode(){
  const next=await put('code',{code:code.trim(),student});
  if(next){onRow(next);setSaved(next.code?'Đã lưu mã.':'Đã xóa mã.')}
 }
 async function saveRole(role:'admin'|'member'){
  const next=await put('role',{role});
  if(next){onRow(next);setSaved(role==='admin'?'Đã cấp quyền admin.':'Đã chuyển về thành viên.')}
 }
 const id=`member-${row.id}`;
 return <li className="mm-mm-card">
  <div className="mm-mm-head"><div><strong>{row.name}</strong><small>{row.email}</small></div>
   <div className="mm-mm-tags">{row.added&&<span className="mm-mm-tag">Thêm sau</span>}{row.role==='admin'&&<span className="mm-mm-tag admin">Admin</span>}{row.paused&&<span className="mm-mm-tag away">Tạm vắng</span>}
    {row.added&&!self&&<button type="button" className="mm-mm-remove" disabled={busy} onClick={()=>void removeMember()}>Xóa</button>}</div></div>
  <div className="mm-mm-controls">
   <label className="mm-mm-field" htmlFor={`${id}-role`}><span>Quyền</span>
    <select id={`${id}-role`} value={row.role} disabled={self||busy} onChange={e=>void saveRole(e.target.value as 'admin'|'member')} aria-describedby={self?`${id}-rolehint`:undefined}>
     <option value="member">Thành viên</option><option value="admin">Admin</option></select>
    {self&&<small id={`${id}-rolehint`}>Không đổi được quyền của chính mình.</small>}</label>
   <div className="mm-mm-field"><label htmlFor={`${id}-code`}>Mã GV / MSSV</label>
    <div className="mm-mm-code"><input id={`${id}-code`} type="text" maxLength={30} pattern="[A-Za-z0-9._-]*" value={code} disabled={busy} onChange={e=>{setCode(e.target.value);setSaved('')}}/>
     <select aria-label="Giảng viên hay sinh viên" value={student?'sv':'gv'} disabled={busy} onChange={e=>{setStudent(e.target.value==='sv');setSaved('')}}><option value="gv">Giảng viên</option><option value="sv">Sinh viên / học viên</option></select>
     {codeChanged&&<button type="button" className="mm-mm-save" disabled={busy||!/^[A-Za-z0-9._-]*$/.test(code.trim())} onClick={()=>void saveCode()}>{busy?'Đang lưu…':'Lưu'}</button>}</div>
    <small>Ghi vào file bài báo nộp trường.</small></div>
   <div className="mm-mm-field"><label className="mm-mm-check"><input type="checkbox" checked={draft.away} disabled={busy} onChange={e=>{setDraft({...draft,away:e.target.checked});setSaved('')}}/><span>Đang tạm vắng</span></label>
    {draft.away&&<div className="mm-mm-months">
     <label>Từ tháng<input type="month" required value={draft.from} disabled={busy} onChange={e=>{setDraft({...draft,from:e.target.value});setSaved('')}}/></label>
     <label>Đến tháng (bỏ trống nếu chưa rõ)<input type="month" value={draft.until} min={draft.from||undefined} disabled={busy} onChange={e=>{setDraft({...draft,until:e.target.value});setSaved('')}}/></label></div>}
    {draft.away&&<small>{invalid?'Tháng cuối phải từ tháng bắt đầu trở đi.':`Từ tháng ${monthLabel(draft.from||current)}${draft.until?` đến tháng ${monthLabel(draft.until)}`:''}: không tính KPI và không gửi email nhắc.`}</small>}
    {changed&&<button type="button" className="mm-mm-save" disabled={busy||invalid} onClick={()=>void savePause()}>{busy?'Đang lưu…':'Lưu'}</button>}</div>
  </div>
  {error&&<p className="login-error" role="alert">{error}</p>}
  {saved&&<p className="mm-mm-saved" role="status">{saved}</p>}
 </li>;
}

/** Adds someone to the lab: name, e-mail (the part before @ is their sign-in name) and the names used in papers. */
function AddMember({onAdded}:{onAdded:(row:Row)=>void}){
 const [name,setName]=useState(''),[email,setEmail]=useState(''),[aliases,setAliases]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState(''),[done,setDone]=useState('');
 async function submit(e:React.FormEvent){
  e.preventDefault();setBusy(true);setError('');setDone('');
  try{
   const row=await apiFetch('/api/members',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name,email,aliases:aliases.split(/[,;\n]/).map(a=>a.trim()).filter(Boolean)})}).then(readApiResponse) as Row;
   onAdded(row);setDone(`Đã thêm ${row.name}. Bài báo có tên này sẽ được tính KPI từ lượt đọc thư tiếp theo.`);setName('');setEmail('');setAliases('');
  }catch(err){setError(err instanceof Error?err.message:'Không thêm được.')}
  finally{setBusy(false)}
 }
 return <form className="mm-mm-add" onSubmit={submit} aria-label="Thêm thành viên tính KPI">
  <h3>Thêm thành viên tính KPI</h3>
  <div className="mm-mm-addgrid">
   <label>Họ tên<input required value={name} maxLength={80} onChange={e=>setName(e.target.value)} placeholder="Nguyễn Văn A"/></label>
   <label>Email UIT<input required type="email" value={email} maxLength={254} onChange={e=>setEmail(e.target.value)} placeholder="anv@uit.edu.vn"/></label>
   <label className="wide">Tên trong bài báo, cách nhau dấu phẩy<input value={aliases} onChange={e=>setAliases(e.target.value)} placeholder="Van-A Nguyen, A Nguyen"/></label>
  </div>
  <button type="submit" className="mm-mm-save" disabled={busy||name.trim().length<2||!email.trim()}>{busy?'Đang thêm…':'Thêm thành viên'}</button>
  {error&&<p className="login-error" role="alert">{error}</p>}
  {done&&<p className="mm-mm-saved" role="status">{done}</p>}
 </form>;
}

/** Admins add and remove members, mark them away and decide who is an admin; nobody removes or demotes themselves. */
export default function MemberManager({open,onOpenChange,onChanged}:{open:boolean;onOpenChange:(open:boolean)=>void;onChanged:()=>void}){
 const [rows,setRows]=useState<Row[]|null>(null),[you,setYou]=useState<number|null>(null),[current,setCurrent]=useState(''),[error,setError]=useState('');
 const load=useCallback(async()=>{
  setError('');
  try{const d=await apiFetch('/api/members').then(readApiResponse);setRows(d.members);setYou(d.you??null);setCurrent(d.currentPeriod)}
  catch(e){setError(e instanceof Error?e.message:'Không tải được danh sách thành viên.')}
 },[]);
 useEffect(()=>{if(open)void load()},[open,load]);
 const update=(row:Row)=>{setRows(list=>list&&list.map(r=>r.id===row.id?row:r));onChanged()};
 return <Sheet open={open} onOpenChange={onOpenChange}><SheetContent className="mm-sheet mm-member-manager">
  <SheetHeader><SheetTitle>Quản lý thành viên</SheetTitle><SheetDescription>Thêm, xóa, đặt tạm vắng và chọn ai là admin.</SheetDescription></SheetHeader>
  <div className="mm-sheet-body">
   {error&&<p className="login-error" role="alert">{error}</p>}
   {rows===null&&!error&&<p role="status">Đang tải…</p>}
   {rows&&<AddMember onAdded={row=>{setRows(list=>list&&[...list,row]);onChanged()}}/>}
   {rows&&<ul className="mm-mm-list">{rows.map(row=><MemberCard key={row.id} row={row} current={current} self={row.id===you} onRow={update} onRemoved={id=>{setRows(list=>list&&list.filter(r=>r.id!==id));onChanged()}}/>)}</ul>}
  </div>
 </SheetContent></Sheet>;
}
