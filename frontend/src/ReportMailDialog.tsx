import {useEffect,useState} from 'react';
import {Dialog} from 'radix-ui';
import {X,Send,Eye} from 'lucide-react';
import {apiFetch} from '@/lib/urls';
import {readApiResponse} from '@/lib/api';
import EditableField from './EditableField';
type MailPreview={token:string;from:string;recipients:string[];subject:string;body:string;edited:boolean};
/** What the admin just typed; the server keeps it (reset forgets it), so it is never sent again with each preview. */
type Change={subject?:string;body?:string;reset?:boolean};
const addressList=(text:string)=>text.split(/[,;\s]+/).filter(Boolean);
/** The reminder to the members. The school gets the Google Form, never a mail. */
export default function ReportMailDialog({period,onClose,onQueued}:{period:string;onClose:()=>void;onQueued:(text:string)=>void}){
 // `to` is undefined until the admin edits it: the reminder then goes to every member who receives mail.
 const [to,setTo]=useState<string[]|undefined>(undefined);
 const [preview,setPreview]=useState<MailPreview|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
 /** Asks the server for the mail with the kept wording (and what the admin just typed); what is shown is exactly what gets signed and sent. */
 async function requestPreview(next:{to?:string[];change?:Change}={}){
  const list=next.to??to;
  setBusy(true);setError('');
  try{
   const result=await apiFetch(`/api/monthly/${period}/mail-preview`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({kind:'reminder',...(list?{recipients:list}:{}),...next.change})}).then(readApiResponse) as MailPreview;
   setPreview(result);if(next.to)setTo(next.to);
   return true;
  }catch(e){setError(e instanceof Error?e.message:'Không tạo được bản xem trước.');return false}
  finally{setBusy(false)}
 }
 // The mail is shown straight away.
 useEffect(()=>{void requestPreview()},[]);// eslint-disable-line react-hooks/exhaustive-deps
 async function send(){if(!preview||busy)return;setBusy(true);setError('');try{
  const result=await apiFetch(`/api/monthly/${period}/mail-send`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token:preview.token})}).then(readApiResponse);
  onQueued(result.duplicate?'Email này đã có trong hàng gửi, không tạo thêm.':`Đã xếp lịch gửi một email đến ${preview.recipients.length} người nhận.`);onClose();
 }catch(e){setError(e instanceof Error?e.message:'Không gửi được email.')}finally{setBusy(false)}}
 // Esc or a click outside while a field is open must not close the dialog and throw the typed text away.
 const keepWhileTyping=(e:Event)=>{if(document.querySelector('.mm-edit-field.editing'))e.preventDefault()};
 return <Dialog.Root open onOpenChange={open=>{if(!open&&!busy)onClose()}}><Dialog.Portal><Dialog.Overlay className="monthly-preview-overlay"/><Dialog.Content className="monthly-preview-dialog mm-mail-dialog" onEscapeKeyDown={keepWhileTyping} onInteractOutside={keepWhileTyping}><header className="monthly-preview-header"><div><Dialog.Title>Email nhắc báo cáo</Dialog.Title><Dialog.Description>Nhấp đúp vào chữ để sửa. Chữ đã sửa được lưu lại, và cũng là email hệ thống tự gửi vào thứ Sáu trước thứ Hai cuối tháng.</Dialog.Description></div><button aria-label="Đóng" disabled={busy&&!preview} onClick={onClose}><X/></button></header>
 <div className="mm-mail-content">
 {error&&<p className="login-error" role="alert">{error}</p>}
 {!preview&&busy&&<p role="status">Đang tạo email…</p>}
 {!preview&&!busy&&<button className="mm-outline" onClick={()=>void requestPreview()}><Eye size={16}/>Thử lại</button>}
 {preview&&<article className="mm-gmail" aria-label="Email chuẩn bị gửi">
  <EditableField className="mm-gmail-subject" value={preview.subject} disabled={busy} onSave={next=>requestPreview({change:{subject:next}})}/>
  <div className="mm-gmail-from"><span className="mm-edit-label">Từ:</span><span>{preview.from}</span></div>
  <EditableField className="mm-gmail-to" label="Đến:" value={preview.recipients.join(', ')} disabled={busy} onSave={next=>requestPreview({to:addressList(next)})}/>
  <hr/>
  <EditableField className="mm-gmail-text" multiline value={preview.body} disabled={busy} onSave={next=>requestPreview({change:{body:next}})}/>
  {preview.edited&&<p className="mm-edit-hint">Đây là nội dung đã sửa. <button type="button" className="mm-link" disabled={busy} onClick={()=>void requestPreview({change:{reset:true}})}>Dùng lại nội dung mẫu</button></p>}
  <div className="mm-gmail-send"><span role="status">Gửi đến {preview.recipients.length} người</span><button className="mm-primary" disabled={busy} onClick={()=>void send()}><Send size={16}/>{busy?'Đang xử lý…':'Gửi email'}</button></div>
 </article>}
 </div></Dialog.Content></Dialog.Portal></Dialog.Root>;
}
