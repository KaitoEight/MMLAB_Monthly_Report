import {useState} from 'react';
import {apiFetch} from '@/lib/urls';
import {readApiResponse} from '@/lib/api';
import {Sheet, SheetContent, SheetHeader, SheetTitle, SheetDescription} from '@/components/ui/sheet';
import {Button} from '@/components/ui/button';
import type {Report} from '@/lib/research';

type Props={report:Report;onClose:()=>void;onSaved:(report:Report)=>void};

export default function MemberReportEditor({report,onClose,onSaved}:Props){
 const [title,setTitle]=useState(report.title),[status,setStatus]=useState(report.status||'');
 const [venue,setVenue]=useState(report.venue||''),[role,setRole]=useState(report.role||'');
 const [ranking,setRanking]=useState(report.ranking||''),[index,setIndex]=useState(report.index||'');
 const [doneNull,setDoneNull]=useState(report.monthlyTasks?.done==null),[plannedNull,setPlannedNull]=useState(report.monthlyTasks?.planned==null);
 const [done,setDone]=useState(report.monthlyTasks?.done?.map(task=>(task.date?task.date+', ':'')+task.content).join('\n')||'');
 const [planned,setPlanned]=useState(report.monthlyTasks?.planned?.join('\n')||'');
 const [busy,setBusy]=useState(false),[error,setError]=useState('');
 const monthly=report.type==='Báo cáo tháng',work=report.type==='Paper'||report.type==='Đề tài';
 function parseDone(){return done.split('\n').map(line=>line.trim()).filter(Boolean).map(line=>{
  const match=line.match(/^(\d{1,2}\/\d{1,2}(?:\/\d{4})?|\d{4}-\d{2}-\d{2})\s*,\s*(.*)$/);
  return match?{date:match[1],content:match[2]}:{date:'',content:line};
 })}
 async function save(event:React.FormEvent){event.preventDefault();setBusy(true);setError('');
  try{const changes=monthly?{title,monthlyTasks:{done:doneNull?null:parseDone(),planned:plannedNull?null:planned.split('\n').map(x=>x.trim()).filter(Boolean)}}:
   work?{title,status,venue,role,ranking,index}:{title};
   const result=await readApiResponse(await apiFetch(`/api/reports/${report.id}/mine`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({revision:report.reportVersion||0,...changes})}));
   onSaved(result.report);
  }catch(e){setError(e instanceof Error?e.message:'Không lưu được báo cáo.')}finally{setBusy(false)}
 }
 return <Sheet open onOpenChange={open=>{if(!open&&!busy)onClose()}}><SheetContent className="report-sheet admin-editor"><SheetHeader><SheetTitle>Sửa báo cáo của tôi</SheetTitle><SheetDescription>Chỉ nội dung thuộc bản ghi của bạn được cập nhật. Tác giả và thành viên ghi nhận do admin quản lý.</SheetDescription></SheetHeader>
  <form onSubmit={save} className="admin-edit-form">
   <label>Tiêu đề<textarea required maxLength={10000} rows={3} value={title} onChange={e=>setTitle(e.target.value)}/></label>
   {work&&<><label>Trạng thái<input maxLength={300} value={status} onChange={e=>setStatus(e.target.value)}/></label><label>Venue<input maxLength={3000} value={venue} onChange={e=>setVenue(e.target.value)}/></label><label>Role<input maxLength={300} value={role} onChange={e=>setRole(e.target.value)}/></label><label>Index<input maxLength={1000} value={index} onChange={e=>setIndex(e.target.value)}/></label><label>Ranking<input maxLength={300} value={ranking} onChange={e=>setRanking(e.target.value)}/></label></>}
   {monthly&&<><fieldset><legend>Đã thực hiện</legend><label className="editor-check"><input type="checkbox" checked={doneNull} onChange={e=>setDoneNull(e.target.checked)}/>Không có mục Đã</label><textarea aria-label="Công việc đã thực hiện" rows={6} disabled={doneNull} value={done} onChange={e=>setDone(e.target.value)}/></fieldset><fieldset><legend>Dự kiến</legend><label className="editor-check"><input type="checkbox" checked={plannedNull} onChange={e=>setPlannedNull(e.target.checked)}/>Không có mục Sẽ</label><textarea aria-label="Công việc dự kiến" rows={6} disabled={plannedNull} value={planned} onChange={e=>setPlanned(e.target.value)}/></fieldset></>}
   {error&&<p className="login-error" role="alert">{error}</p>}
   <div className="editor-actions"><Button type="button" variant="outline" disabled={busy} onClick={onClose}>Hủy</Button><Button disabled={busy}>{busy?'Đang lưu…':'Lưu thay đổi'}</Button></div>
  </form>
 </SheetContent></Sheet>;
}
