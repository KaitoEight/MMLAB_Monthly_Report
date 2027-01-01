import {useEffect,useRef,useState} from 'react';
import {ChevronLeft,ChevronRight,FileSpreadsheet,Folder,FolderCheck} from 'lucide-react';
import {Button} from '@/components/ui/button';
import {apiFetch} from '@/lib/urls';
import {readApiResponse} from '@/lib/api';

type Form={url:string;contentEntry:string;maxLength:number;month:string;unit:string};
type Month={period:string;content:string;fileName:string;savedAt:string;openedAt:string|null;form:Form};
type Read={period:string;content:string;warnings:string[];form:Form|null};
const MAX_BYTES=5*1024*1024;
const title=(period:string)=>`Tháng ${Number(period.slice(5))} năm ${period.slice(0,4)}`;
/** The school sends the attendance of a month early in the next one, so the page opens on last month. */
function lastMonth(){
 const [year,month]=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Ho_Chi_Minh',year:'numeric',month:'2-digit'}).format(new Date()).split('-').map(Number);
 return month===1?`${year-1}-12`:`${year}-${String(month-1).padStart(2,'0')}`;
}
const send=(path:string,method:string,body:unknown)=>apiFetch(path,{method,headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(readApiResponse);

/** Admins only, a tab of its own, laid out like the monthly report: a folder per month, each month's content kept on the
 *  server and ready until the form is sent. A file dropped anywhere on the page fills its own month. The form needs a Google
 *  sign-in, so the app only opens it filled in; the person presses Gửi there. */
export default function AttendanceForm(){
 const [months,setMonths]=useState<Record<string,Month>>({}),[period,setPeriod]=useState(lastMonth),[year,setYear]=useState(()=>Number(lastMonth().slice(0,4)));
 const [text,setText]=useState(''),[dirty,setDirty]=useState(false),[name,setName]=useState(''),[warnings,setWarnings]=useState<string[]>([]),[empty,setEmpty]=useState(false);
 const [busy,setBusy]=useState(false),[opening,setOpening]=useState(false),[error,setError]=useState(''),[dragging,setDragging]=useState(false);
 const input=useRef<HTMLInputElement>(null);
 const keep=(month:Month)=>setMonths(all=>({...all,[month.period]:month}));
 useEffect(()=>{
  apiFetch('/api/attendance').then(readApiResponse).then(data=>{
   const all=Object.fromEntries((data.months as Month[]).map(m=>[m.period,m]));
   setMonths(all);setText(current=>current||all[lastMonth()]?.content||'');
  }).catch(e=>setError(e instanceof Error?e.message:'Không tải được.'));
 },[]);
 /** Shows another month; unsaved edits are not dropped without asking. */
 function show(next:string,ask=true){
  if(ask&&dirty&&next!==period&&!window.confirm('Bỏ thay đổi chưa lưu và đổi tháng?'))return false;
  setPeriod(next);setYear(Number(next.slice(0,4)));setText(months[next]?.content||'');setDirty(false);setWarnings([]);setEmpty(false);setName('');setError('');
  return true;
 }
 async function choose(file:File){
  if(input.current)input.current.value='';
  setError('');
  if(file.size>MAX_BYTES){setError('File quá lớn, tối đa 5 MB.');return}
  setBusy(true);
  try{
   const read=await apiFetch('/api/attendance',{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:file}).then(readApiResponse) as Read;
   const same=read.period===period,before=same&&dirty?text:months[read.period]?.content||'';
   if(!same&&!show(read.period))return;
   setWarnings(read.warnings);setEmpty(!read.form);
   if(!read.form){setName(file.name);return}
   if(before.trim()&&before.trim()!==read.content.trim()&&!window.confirm(`${title(read.period)} đã có nội dung. Thay bằng nội dung từ file mới?`))return;
   const month=await send(`/api/attendance/${read.period}`,'PUT',{content:read.content,fileName:file.name}) as Month;
   keep(month);setText(month.content);setDirty(false);setName('');
  }catch(e){setError(e instanceof Error?e.message:'Không đọc được file.')}
  finally{setBusy(false)}
 }
 // A file let go anywhere on the page is read here; without this the browser would open or download it instead.
 const latest=useRef(choose);latest.current=choose;
 useEffect(()=>{
  const files=(e:DragEvent)=>!!e.dataTransfer&&[...e.dataTransfer.types].includes('Files');
  const over=(e:DragEvent)=>{if(files(e)){e.preventDefault();setDragging(true)}};
  const leave=(e:DragEvent)=>{if(!e.relatedTarget)setDragging(false)};
  const drop=(e:DragEvent)=>{if(!files(e))return;e.preventDefault();setDragging(false);const file=e.dataTransfer?.files[0];if(file)void latest.current(file)};
  window.addEventListener('dragover',over);window.addEventListener('dragleave',leave);window.addEventListener('drop',drop);
  return()=>{window.removeEventListener('dragover',over);window.removeEventListener('dragleave',leave);window.removeEventListener('drop',drop)};
 },[]);
 async function save(){
  setBusy(true);setError('');
  try{const month=await send(`/api/attendance/${period}`,'PUT',{content:text}) as Month;keep(month);setText(month.content);setDirty(false)}
  catch(e){setError(e instanceof Error?e.message:'Không lưu được.')}
  finally{setBusy(false)}
 }
 /** The tab is opened inside the click, because a browser blocks a window opened after waiting for the server. */
 async function openForm(){
  if(opening)return;
  const tab=window.open('','_blank');
  tab?.document.write('<p style="font:18px system-ui,sans-serif;padding:24px">Đang mở form…</p>');
  setOpening(true);setError('');
  try{
   const info=await send(`/api/attendance/${period}/open`,'POST',{content:text}) as {prefillUrl:string;saved?:Month};
   const target=tab??window.open(info.prefillUrl,'_blank','noopener');
   if(!target)throw new Error('Trình duyệt chặn cửa sổ mới. Cho phép cửa sổ bật lên cho trang này rồi bấm lại.');
   if(tab){tab.opener=null;tab.location.href=info.prefillUrl}
   if(info.saved){keep(info.saved);setText(info.saved.content);setDirty(false)}
  }catch(e){tab?.close();setError(e instanceof Error?e.message:'Không mở được form.')}
  finally{setOpening(false)}
 }
 const month=months[period],form=month?.form;
 const fits=!form||`${form.url}&${form.contentEntry}=${encodeURIComponent(text.trim())}`.length<=form.maxLength;
 const folders=Array.from({length:12},(_,i)=>`${year}-${String(i+1).padStart(2,'0')}`);
 return <div className="mm-document-layout">
  <section className="mm-glass mm-folder-panel mm-attendance-folders">
   <div className="mm-folders"><div className="mm-folder-heading"><button type="button" aria-label="Năm trước" onClick={()=>setYear(year-1)}><ChevronLeft size={18}/></button><strong>Năm {year}</strong><button type="button" aria-label="Năm sau" onClick={()=>setYear(year+1)}><ChevronRight size={18}/></button></div>
    <div className="mm-folder-list">{folders.map(key=><button key={key} type="button" className={`mm-month-folder ${key===period?'selected':''}`} aria-pressed={key===period} onClick={()=>show(key)}>
     {months[key]?<FolderCheck size={18} className="mm-folder-sent" aria-hidden="true"/>:<Folder size={18} aria-hidden="true"/>}<span>Tháng {Number(key.slice(5))}</span></button>)}</div></div>
  </section>
  <section className="mm-glass mm-monthly-wrap"><div className="monthly-workspace mm-attendance">
   <button type="button" className={`mm-attendance-drop ${month?'compact':''} ${dragging?'dragover':''}`} disabled={busy} onClick={()=>input.current?.click()}>
    <FileSpreadsheet size={month?24:34} aria-hidden="true"/><strong>{busy?'Đang đọc file…':dragging?'Thả file vào đây':'Kéo thả file Excel vào đây'}</strong><small>{name||month?.fileName||'hoặc bấm để chọn file .xlsx'}</small>
   </button>
   <input ref={input} type="file" accept=".xlsx" hidden onChange={e=>{const file=e.target.files?.[0];if(file)void choose(file)}}/>
   {error&&<p className="login-error" role="alert">{error}</p>}
   {warnings.map((warning,i)=><p key={i} className="editor-hint" role="alert">{warning}</p>)}
   {empty&&<p role="status">File không có ghi chú giải trình nào.</p>}
   {form&&<div className="monthly-step">
    <div className="monthly-section">
     <label><strong>Nội dung</strong><textarea rows={Math.min(18,Math.max(4,text.split('\n').length+2))} value={text} onChange={e=>{setText(e.target.value);setDirty(true)}}/></label>
    </div>
    {!fits&&<p className="monthly-step-hint">Nội dung quá dài để điền sẵn. Chép nội dung ở trên dán vào ô Nội dung trong form.</p>}
    <div className="mm-attendance-actions"><Button variant="outline" disabled={!dirty||busy||!text.trim()} onClick={()=>void save()}>Lưu</Button><Button disabled={opening||busy||!text.trim()} onClick={()=>void openForm()}>{opening?'Đang mở form…':'Điền form giải trình'}</Button></div>
   </div>}
  </div></section>
 </div>;
}
