import {useState} from 'react';
import {apiFetch} from '@/lib/urls';
import {readApiResponse} from '@/lib/api';
import {Sheet, SheetContent, SheetHeader, SheetTitle, SheetDescription} from '@/components/ui/sheet';
import {Button} from '@/components/ui/button';
import ChoiceSelect from './ChoiceSelect';
import DoiField from './DoiField';
import {ROLE,INDEX,statusChoices,rankingChoices} from '@/lib/choices';
import type {Report} from '@/lib/research';

type Props={report:Report;onClose:()=>void;onSaved:(report:Report)=>void};

export default function MemberReportEditor({report,onClose,onSaved}:Props){
 const [title,setTitle]=useState(report.title),[status,setStatus]=useState(report.status||'');
 const [venue,setVenue]=useState(report.venue||''),[role,setRole]=useState(report.role||'');
 const [ranking,setRanking]=useState(report.ranking||''),[index,setIndex]=useState(report.index||'');
 const [extras,setExtras]=useState({doi:report.doi||'',refUrl:report.refUrl||'',publishedOn:report.publishedOn||'',volume:report.volume||'',pdfUrl:report.pdfUrl||'',titleVi:report.titleVi||'',uitFunded:!!report.uitFunded,note:report.note||''});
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
   work?{title,status,venue,role,ranking,index,...(report.type==='Paper'?extras:{})}:{title};
   const result=await readApiResponse(await apiFetch(`/api/reports/${report.id}/mine`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({revision:report.reportVersion||0,...changes})}));
   onSaved(result.report);
  }catch(e){setError(e instanceof Error?e.message:'Không lưu được báo cáo.')}finally{setBusy(false)}
 }
 return <Sheet open onOpenChange={open=>{if(!open&&!busy)onClose()}}><SheetContent className="report-sheet admin-editor"><SheetHeader><SheetTitle>Sửa báo cáo của tôi</SheetTitle><SheetDescription>Chỉ nội dung thuộc bản ghi của bạn được cập nhật. Tác giả và thành viên ghi nhận do admin quản lý.</SheetDescription></SheetHeader>
  <form onSubmit={save} className="admin-edit-form">
   <label>Tiêu đề<textarea required maxLength={10000} rows={3} value={title} onChange={e=>setTitle(e.target.value)}/></label>
   {work&&<><label>Trạng thái<ChoiceSelect blank={null} value={status} onChange={setStatus} options={statusChoices(report.type)}/></label><label>Venue<input maxLength={3000} value={venue} onChange={e=>setVenue(e.target.value)}/></label><label>Role<ChoiceSelect value={role} onChange={setRole} options={ROLE}/></label><label>Index<ChoiceSelect value={index} onChange={setIndex} options={INDEX}/></label><label>Ranking<ChoiceSelect value={ranking} onChange={setRanking} options={rankingChoices(report.type)}/></label>
    {report.type==='Paper'&&<>
     <DoiField value={extras.doi} onChange={doi=>setExtras({...extras,doi})} onFound={found=>{const next={...extras,doi:found.doi||extras.doi},filled:string[]=[];
      if(!venue.trim()&&found.venue){setVenue(found.venue);filled.push('venue')}
      if(!extras.volume.trim()&&found.volume){next.volume=found.volume;filled.push('Vol/No/pp')}
      if(!extras.publishedOn&&found.publishedOn){next.publishedOn=found.publishedOn;filled.push('ngày xuất bản')}
      setExtras(next);return filled}}/>
     <div className="editor-pair"><label>Ngày xuất bản<input type="date" value={extras.publishedOn} onChange={e=>setExtras({...extras,publishedOn:e.target.value})}/></label>
     <label>Vol/No/pp<input type="text" maxLength={300} placeholder="Vol. 35, No. 2, pp. 100-110" value={extras.volume} onChange={e=>setExtras({...extras,volume:e.target.value})}/></label></div>
     <label>Link tham chiếu (khi chưa có DOI)<input type="url" maxLength={1000} value={extras.refUrl} onChange={e=>setExtras({...extras,refUrl:e.target.value})}/></label>
    <label>Link PDF<input type="url" maxLength={1000} value={extras.pdfUrl} onChange={e=>setExtras({...extras,pdfUrl:e.target.value})}/></label>
     <label>Tên tiếng Việt<textarea rows={2} maxLength={10000} value={extras.titleVi} onChange={e=>setExtras({...extras,titleVi:e.target.value})}/></label>
     <label className="editor-check"><input type="checkbox" checked={extras.uitFunded} onChange={e=>setExtras({...extras,uitFunded:e.target.checked})}/>UIT tài trợ</label>
     <label>Thông tin khác<textarea rows={2} maxLength={3000} value={extras.note} onChange={e=>setExtras({...extras,note:e.target.value})}/></label>
    </>}</>}
   {monthly&&<><fieldset><legend>Đã làm</legend><label className="editor-check"><input type="checkbox" checked={doneNull} onChange={e=>setDoneNull(e.target.checked)}/>Báo cáo không có mục Đã làm</label><textarea aria-label="Việc đã làm" rows={6} disabled={doneNull} value={done} onChange={e=>setDone(e.target.value)}/></fieldset><fieldset><legend>Sẽ làm</legend><label className="editor-check"><input type="checkbox" checked={plannedNull} onChange={e=>setPlannedNull(e.target.checked)}/>Báo cáo không có mục Sẽ làm</label><textarea aria-label="Việc sẽ làm" rows={6} disabled={plannedNull} value={planned} onChange={e=>setPlanned(e.target.value)}/></fieldset></>}
   {error&&<p className="login-error" role="alert">{error}</p>}
   <div className="editor-actions"><Button type="button" variant="outline" disabled={busy} onClick={onClose}>Hủy</Button><Button disabled={busy}>{busy?'Đang lưu…':'Lưu thay đổi'}</Button></div>
  </form>
 </SheetContent></Sheet>;
}
