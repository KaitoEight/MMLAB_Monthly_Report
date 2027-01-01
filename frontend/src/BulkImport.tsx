import {useRef,useState} from 'react';
import {FileUp} from 'lucide-react';
import {Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle} from '@/components/ui/sheet';
import {apiFetch} from '@/lib/urls';
import {readApiResponse} from '@/lib/api';
import {categoryLabel,viDate} from '@/lib/research';

type Row={line:number;type:string;title:string;date:string;people:string;state:'new'|'duplicate'|'error';notes:string[]};
type Check={rows:Row[];ignored:string[];new:number;duplicate:number;error:number};
const KINDS=['Đề tài','Paper','NCS','Seminar','Giải thưởng'];
const STATE={new:'Sẽ thêm',duplicate:'Trùng, bỏ qua',error:'Lỗi, bỏ qua'} as const;
const TEMPLATE='Loại,Ngày,Tên công trình,Người phụ trách,Tác giả,Nơi công bố,Trạng thái,Vai trò,Index,Hạng\r\n'
 +'Đề tài,15/01/2026,Tên đề tài mẫu,Nguyễn Thành Danh,"Nguyễn Thành Danh, Trương Quốc Trường",UIT,Accepted,Chủ nhiệm,,CS1\r\n'
 +'Paper,20/02/2026,Tên bài báo mẫu,Nguyễn Thành Danh,"Nguyễn Thành Danh, Nguyễn Vinh Tiệp",SoICT 2026,Accepted,First author,Scopus,C-Unranked\r\n';
const MAX_BYTES=2*1024*1024;

function downloadTemplate(){
 const url=URL.createObjectURL(new Blob(['﻿'+TEMPLATE],{type:'text/csv'})),a=document.createElement('a');
 a.href=url;a.download='mmlab-mau-nhap-cong-trinh.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);
}
/** Admins only. The file is checked first and nothing is added until the admin confirms what the check shows. */
export default function BulkImport({open,onOpenChange,onAdded}:{open:boolean;onOpenChange:(open:boolean)=>void;onAdded:(added:number)=>void}){
 const [kind,setKind]=useState(KINDS[0]),[text,setText]=useState(''),[name,setName]=useState(''),[check,setCheck]=useState<Check|null>(null);
 const [busy,setBusy]=useState(false),[error,setError]=useState('');
 const input=useRef<HTMLInputElement>(null);
 const post=(path:string,value:string,type:string)=>apiFetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:value,defaultType:type})}).then(readApiResponse);
 async function verify(value:string,type:string){
  setBusy(true);setError('');setCheck(null);
  try{setCheck(await post('/api/reports/csv/check',value,type) as Check)}catch(e){setError(e instanceof Error?e.message:'Không đọc được file.')}finally{setBusy(false)}
 }
 async function choose(file:File){
  if(input.current)input.current.value='';
  if(file.size>MAX_BYTES){setError('File quá lớn, tối đa 2 MB.');return}
  const value=await file.text();setText(value);setName(file.name);await verify(value,kind);
 }
 async function add(){
  setBusy(true);setError('');
  try{const result=await post('/api/reports/csv/import',text,kind);setCheck(null);setText('');setName('');onAdded(result.added);onOpenChange(false)}
  catch(e){setError(e instanceof Error?e.message:'Không thêm được.')}finally{setBusy(false)}
 }
 return <Sheet open={open} onOpenChange={onOpenChange}><SheetContent className="mm-sheet mm-bulk"><SheetHeader><SheetTitle>Nhập nhiều công trình từ CSV</SheetTitle><SheetDescription>Mỗi dòng trong file là một công trình, ví dụ một danh sách đề tài. Hệ thống kiểm tra file trước, bạn xem rồi mới thêm.</SheetDescription></SheetHeader>
  <div className="mm-sheet-body manual-link-form">
   <p>Dòng đầu của file là tên cột như file mẫu. Ngày ghi dạng 15/01/2026. Không ghi trạng thái thì để Accepted.</p>
   <button className="mm-outline" type="button" onClick={downloadTemplate}>Tải file mẫu</button>
   <label>Loại cho dòng không ghi loại<select value={kind} disabled={busy} onChange={e=>{setKind(e.target.value);if(text)void verify(text,e.target.value)}}>{KINDS.map(k=><option key={k} value={k}>{categoryLabel(k)}</option>)}</select></label>
   <button className="mm-outline" type="button" disabled={busy} onClick={()=>input.current?.click()}><FileUp size={16}/> {name||'Chọn file CSV'}</button>
   <input ref={input} type="file" accept=".csv,text/csv" hidden onChange={e=>{const f=e.target.files?.[0];if(f)void choose(f)}}/>
   {error&&<p role="alert" className="login-error">{error}</p>}
   {check&&<div role="status"><p><strong>{check.new} dòng sẽ thêm · {check.duplicate} dòng trùng · {check.error} dòng lỗi</strong></p>{check.ignored.length>0&&<p>Bỏ qua các cột không nhận ra: {check.ignored.join(', ')}.</p>}
    <ul className="mm-bulk-rows">{check.rows.map(r=><li key={r.line} className={r.state}><strong>Dòng {r.line} · {STATE[r.state]}</strong><span>{r.title||'(chưa có tên)'}</span><small>{[categoryLabel(r.type||''),r.date&&viDate(r.date),r.people].filter(Boolean).join(' · ')}</small>{r.notes.map((note,i)=><small key={i}>{note}</small>)}</li>)}</ul>
    <button className="mm-primary" disabled={busy||!check.new} onClick={()=>void add()}>{busy?'Đang thêm…':`Thêm ${check.new} dòng`}</button></div>}
  </div></SheetContent></Sheet>;
}
