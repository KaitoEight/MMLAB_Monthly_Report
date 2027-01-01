import {apiFetch, apiUrl} from '@/lib/urls';
import {Fragment,useEffect,useRef,useState} from 'react';
import {readApiResponse} from '@/lib/api';
import {Button} from '@/components/ui/button';
import {Dialog} from 'radix-ui';
import {Eye, X} from 'lucide-react';
import ReportMailDialog from './ReportMailDialog';
import InlineText from './InlineText';
type Draft={schoolEdit?:Record<string,unknown>;_sourceBase?:Record<string,string>;autoSync?:boolean;syncNotes?:string[];legacyDraft?:{sections:Record<string,string>};scopusTarget?:number|null;paperScope?:'month'|'year';schoolSummary?:{a:string;b:string;notes:string[];metrics?:{paper:{journal:number;conference:number;unclassified:number}};planReview?:{text:string;category:string|null;counted:boolean;reason:string}[]};period:string;planPeriod:string;revision:number;strategyLabel:string;signatory:string;sections:Record<string,string>;records:number;counts:Record<string,number>;reviewNotes?:string[];assemblyVersion?:number;customized?:boolean};
type Preview={schoolEdit?:Record<string,{drift:boolean}>;recommendations?:string;period:string;planPeriod:string;strategyLabel:string;signatory:string;revision:number;paperScope:string;discussion:{id:number|null;name:string;done:string[];planned:string[]}[];school:Record<'a1'|'a2'|'b1'|'b2',string>};
const labels:Record<string,string>={a1:'Đã làm (Phần A)',b1:'Sẽ làm (Phần B)'};
/** formOpenedAt: when the school's form was last opened for this month (null: never; undefined: not known yet). */
export default function MonthlyReports({initialPeriod,readOnly=false,debug=false,onPeriodChange,formOpenedAt,onFormOpened}:{initialPeriod?:string;readOnly?:boolean;debug?:boolean;onPeriodChange?:(period:string)=>void;formOpenedAt?:string|null;onFormOpened?:()=>void}){
 const [period,setPeriod]=useState(initialPeriod||new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Ho_Chi_Minh',year:'numeric',month:'2-digit'}).format(new Date()));
 const [draft,setDraft]=useState<Draft|null>(null),[error,setError]=useState(''),[notice,setNotice]=useState(''),[busy,setBusy]=useState(false),[dirty,setDirty]=useState(false);
 const [mailKind,setMailKind]=useState<'reminder'|null>(null),[formBusy,setFormBusy]=useState(false),[schoolHistory,setSchoolHistory]=useState<{id:number;openedBy:string;openedAt:string;contentHash:string;omitted:string[];fields:{key:string;label:string;value:string}[]}[]|null>(null);
 const [adding,setAdding]=useState<string|null>(null);
 const [preview,setPreview]=useState<Preview|null>(null),[previewOpen,setPreviewOpen]=useState(false),[variant,setVariant]=useState<'discussion'|'school'>('discussion');
 // These guards change synchronously, before React renders, so a late GET
 // cannot overwrite the first keystroke or a save/period change.
 const guard=useRef({epoch:0,dirty:false,busy:false,editing:false,period,previewOpen:false});
 guard.current.period=period;
 guard.current.previewOpen=previewOpen;
 // The month chosen outside this panel (the folder list) is followed here; unsaved edits are not dropped without asking.
 useEffect(()=>{
  if(!initialPeriod||initialPeriod===period)return;
  if(guard.current.dirty&&!window.confirm('Bỏ thay đổi chưa lưu và đổi tháng?')){onPeriodChange?.(period);return}
  setPeriod(initialPeriod);
 },[initialPeriod]);
 function changePeriod(next:string){setPeriod(next);onPeriodChange?.(next)}
 function markDirty(){guard.current.dirty=true;guard.current.epoch++;setDirty(true)}
 function begin(){guard.current.busy=true;setBusy(true);return ++guard.current.epoch}
 function finish(epoch:number){if(guard.current.epoch===epoch){guard.current.busy=false;setBusy(false)}}
 async function snapshot(wantPreview:boolean){
  for(let attempt=0;attempt<2;attempt++){
   const current=await apiFetch('/api/monthly/'+period).then(readApiResponse) as Draft;
   const view=wantPreview?await apiFetch(`/api/monthly/${period}/preview`).then(readApiResponse) as Preview:null;
   if(!view||view.revision===current.revision)return {current,view};
  }
  throw new Error('Dữ liệu đang thay đổi. Hệ thống sẽ tự cập nhật ở lượt tiếp theo.');
 }
 useEffect(()=>{
  let alive=true,inFlight=false;
  guard.current.epoch++;guard.current.dirty=false;guard.current.busy=false;
  setMailKind(null);setFormBusy(false);setSchoolHistory(null);setDraft(null);setError('');setNotice('');setDirty(false);setBusy(false);setPreview(null);setPreviewOpen(false);setAdding(null);guard.current.editing=false;
  async function sync(){
   if(inFlight||guard.current.dirty||guard.current.busy||guard.current.editing||document.hidden)return;
   inFlight=true;const epoch=guard.current.epoch;
   try{
    const {current,view}=await snapshot(guard.current.previewOpen);
    if(alive&&guard.current.period===period&&guard.current.epoch===epoch&&!guard.current.dirty&&!guard.current.busy&&!guard.current.editing){
     setDraft(current);if(view)setPreview(view);setError('');
    }
   }catch(e){if(alive&&guard.current.epoch===epoch)setError(e instanceof Error?e.message:'Không cập nhật được báo cáo.');}
   finally{inFlight=false}
  }
  void sync();const timer=window.setInterval(()=>void sync(),15000);
  const wake=()=>void sync();window.addEventListener('focus',wake);document.addEventListener('visibilitychange',wake);
  return()=>{alive=false;window.clearInterval(timer);window.removeEventListener('focus',wake);document.removeEventListener('visibilitychange',wake)};
 },[period]);
 async function save(){
  if(!draft||guard.current.busy)return false;const epoch=begin();setError('');
  try{
   const d=await apiFetch('/api/monthly/'+period,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({revision:draft.revision,strategyLabel:draft.strategyLabel,signatory:draft.signatory,sections:{a1:draft.sections.a1,b1:draft.sections.b1},scopusTarget:draft.scopusTarget??null,paperScope:draft.paperScope||'month'})}).then(readApiResponse);
   if(guard.current.epoch===epoch&&guard.current.period===period){setDraft(d);guard.current.dirty=false;setDirty(false);setNotice('Đã lưu hai bản báo cáo.');}
   return true;
  }catch(e){if(guard.current.epoch===epoch)setError(e instanceof Error?e.message:'Không lưu được.');return false}
  finally{finish(epoch)}
 }
 /** Xem trước, tải và gửi luôn dùng nội dung mới nhất: lưu trước nếu còn thay đổi chưa lưu. */
 type FormInfo={prefillUrl:string|null;formUrl:string|null;tooLong:boolean;omitted?:string[]};
 const formReason=(info:FormInfo)=>!info.formUrl?'Chưa cấu hình link form (SCHOOL_FORM_URL).':info.tooLong?'Nội dung quá dài để điền sẵn vào form.':'Chưa cấu hình mã câu hỏi của form nên chưa điền sẵn được.';
 /** Opens the school's form already filled in; the server keeps a record of what it contained (root can read it).
  *  The tab is opened inside the click, because a browser blocks a window opened after waiting for the server, and is
  *  sent to the form once the answer is here. The admin presses Gửi in the form. */
 async function openSchoolForm(){
  if(formBusy)return;
  const tab=window.open('','_blank');
  tab?.document.write('<p style="font:18px system-ui,sans-serif;padding:24px">Đang mở form…</p>');
  setFormBusy(true);setError('');setNotice('');
  try{
   let saved=false;
   await saveThen(()=>{saved=true}); // unsaved edits are saved first, so the form carries what is on screen
   if(!saved)throw new Error('');
   const info=await apiFetch(`/api/monthly/${period}/school-form/open`,{method:'POST'}).then(readApiResponse) as FormInfo;
   if(!info.prefillUrl)throw new Error(formReason(info));
   const target=tab??window.open(info.prefillUrl,'_blank','noopener');
   if(!target)throw new Error('Trình duyệt chặn cửa sổ mới. Cho phép cửa sổ bật lên cho trang này rồi bấm lại.');
   if(tab){tab.opener=null;tab.location.href=info.prefillUrl}
   setNotice(`Đã mở form của trường và điền sẵn. Kiểm tra lại các ô rồi bấm Gửi trong form.${info.omitted?.length?` Ô ${info.omitted.join(', ')} quá dài nên chưa điền sẵn; lấy nội dung từ Xem trước Báo cáo tổng hợp.`:''}`);
   setSchoolHistory(null);onFormOpened?.();
  }catch(e){tab?.close();const text=e instanceof Error?e.message:'';if(text)setError(text)}
  finally{setFormBusy(false)}
 }
 type Opened={id:number;openedBy:string;openedAt:string;contentHash:string;omitted:string[];fields:{key:string;label:string;value:string}[]};
 async function loadSchoolHistory(){
  try{setSchoolHistory((await apiFetch(`/api/monthly/${period}/school-form/history`).then(readApiResponse)).history as Opened[])}
  catch(e){setError(e instanceof Error?e.message:'Không tải được lịch sử.')}
 }
 async function saveThen(next:()=>void){
  if(guard.current.busy)return;
  if(guard.current.dirty&&!(await save()))return;
  next();
 }
 async function refresh(){
  if(guard.current.busy)return;
  if((dirty||draft?.customized)&&!window.confirm('Bỏ các chỉnh sửa trong bản hiện tại và tổng hợp lại từ Gmail? Bản mới chỉ được áp dụng sau khi lưu.'))return;
  const epoch=begin();setError('');
  try{
   const d=await apiFetch('/api/monthly/'+period+'?fresh=true').then(readApiResponse);
   if(guard.current.epoch===epoch&&guard.current.period===period){setDraft(d);guard.current.dirty=true;setDirty(true);setNotice('Đã tổng hợp lại. Bấm Lưu để dùng bản này khi tải hoặc gửi.');}
  }catch(e){if(guard.current.epoch===epoch)setError(e instanceof Error?e.message:'Không tải được.');}
  finally{finish(epoch)}
 }
 async function showPreview(nextVariant:'discussion'|'school'){
  if(!draft||guard.current.dirty||guard.current.busy)return;
  const epoch=begin();setError('');setVariant(nextVariant);
  try{
   const {current,view}=await snapshot(true);
   if(guard.current.epoch===epoch&&guard.current.period===period){setDraft(current);setPreview(view);setPreviewOpen(true);}
  }catch(e){if(guard.current.epoch===epoch)setError(e instanceof Error?e.message:'Không xem trước được báo cáo.');}
  finally{finish(epoch)}
 }
 async function dismissLegacy(){
  if(guard.current.busy||!window.confirm('Bỏ bản cũ này? Bản đang dùng và các chỉnh sửa hiện tại giữ nguyên, nhưng bản cũ sẽ không xem lại được nữa.'))return;
  const epoch=begin();setError('');
  try{const d=await sendJson(`/api/monthly/${period}/dismiss-legacy`,'POST',{});if(guard.current.epoch===epoch&&guard.current.period===period){setDraft(d);setNotice('Đã bỏ bản cũ.')}}
  catch(e){if(guard.current.epoch===epoch)setError(e instanceof Error?e.message:'Không bỏ được bản cũ.')}
  finally{finish(epoch)}
 }
 function restoreLegacy(){
  if(!draft?.legacyDraft||dirty||busy)return;
  const old=draft.legacyDraft.sections;
  setDraft({...draft,sections:{...draft.sections,a1:old.a1||'',a2:old.a1||'',b1:old.b1||'',b2:old.b1||''}});
  markDirty();setNotice('Đã đưa nội dung cũ vào bản nháp. Mở Xem trước để kiểm tra, rồi lưu nếu muốn dùng.');
 }

 const sendJson=(path:string,method:string,body:unknown)=>apiFetch(path,{method,headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(readApiResponse);
 const setEditing=(on:boolean)=>{guard.current.editing=on};
 /** One edit made on the preview: save on the server, then reload both draft and preview. */
 async function applyEdit(send:()=>Promise<unknown>){
  if(guard.current.busy)return false;
  if(guard.current.dirty){setError('Lưu hoặc bỏ thay đổi chưa lưu ở trang báo cáo trước khi sửa trên bản xem trước.');return false}
  const epoch=begin();setError('');
  try{
   await send();
   const {current,view}=await snapshot(true);
   if(guard.current.epoch===epoch&&guard.current.period===period){setDraft(current);setPreview(view)}
   return true;
  }catch(e){if(guard.current.epoch===epoch)setError(e instanceof Error?e.message:'Không lưu được chỉnh sửa.');return false}
  finally{finish(epoch)}
 }
 const addButton=(key:string)=><button type="button" className="mm-add-line" onClick={()=>setAdding(key)}>+ Thêm dòng</button>;
 function discussionView(view:Preview,canEdit:boolean){
  return view.discussion.map(member=><section key={member.id??'common'}><h3>{member.id?`${member.id}. `:''}{member.name}</h3>
   {([['done','Đã làm'],['planned','Sẽ làm']] as const).map(([phase,label])=>{
    const key=`${member.id??'common'}:${phase}`,lines=member[phase];
    const send=(body:object)=>applyEdit(()=>sendJson(`/api/monthly/${period}/line`,'POST',{revision:view.revision,phase,memberId:member.id,...body}));
    return <Fragment key={phase}><h4>{label}</h4><ul>
     {lines.map((line,i)=><li key={i}>{canEdit?<InlineText text={line} onEditing={setEditing} onSave={next=>send({op:'replace',old:line,new:next})}/>:line}</li>)}
     {!lines.length&&adding!==key&&<li className="mm-empty">Chưa có nội dung được ghi nhận.</li>}
     {adding===key&&<li><InlineText startEditing text="" onEditing={setEditing} onCancel={()=>setAdding(null)} onSave={async next=>{await send({op:'add',new:next});setAdding(null)}}/></li>}
    </ul>{canEdit&&addButton(key)}</Fragment>})}
  </section>);
 }
 function schoolView(view:Preview,canEdit:boolean){
  const titles={a1:'Phần A. 1: Báo cáo tình hình thực hiện nhiệm vụ phục vụ KHCL Trường GD 2021-2025 trong tháng trước.',a2:'Phần A. 2: Báo cáo tình hình thực hiện nhiệm vụ thường xuyên và đột xuất trong tháng trước.',b1:'Phần B. 1: Kế hoạch công tác các nhiệm vụ phục vụ KHCL Trường GD 2021-2025 trong tháng này',b2:'Phần B. 2: Kế hoạch công tác các nhiệm vụ thường xuyên và đột xuất trong tháng này'};
  const save=(phase:string,lines:string[]|null)=>applyEdit(()=>sendJson(`/api/monthly/${period}/school-lines`,'PUT',{revision:view.revision,phase,lines}));
  return <>{Object.entries(view.schoolEdit||{}).map(([phase,info])=><p key={phase} className="mm-hand-edit" role="status">Phần {phase==='a'?'A (Đã)':'B (Sẽ)'} đang dùng nội dung đã được chỉnh tay.{info.drift&&' Số liệu tự tính đã thay đổi kể từ lần chỉnh, cần đối chiếu.'} {canEdit&&<button type="button" disabled={busy} onClick={()=>void save(phase,null)}>Khôi phục số liệu tự tính</button>}</p>)}
  {(['a1','a2','b1','b2'] as const).map(key=>{
   const phase=key[0],lines=view.school[key].split('\n').filter(Boolean);
   return <section key={key}><h3>{titles[key]}</h3>{key.startsWith('b')&&view.school[key]&&<p>Lưu ý đối chiếu với Kế hoạch Trường 2023 đã xây dựng tại https://link.uit.edu.vn/isucb</p>}
    <div>{lines.map((line,i)=><p key={i}>{canEdit?<InlineText text={line} onEditing={setEditing} onSave={next=>save(phase,lines.map((l,j)=>j===i?next:l))}/>:line}</p>)}
    {adding===key&&<p><InlineText startEditing text="" onEditing={setEditing} onCancel={()=>setAdding(null)} onSave={async next=>{await save(phase,[...lines,next]);setAdding(null)}}/></p>}</div>{canEdit&&addButton(key)}</section>})}
  {view.recommendations&&<section><h3>Phần 3: Các kiến nghị</h3><p style={{whiteSpace:'pre-wrap'}}>{view.recommendations}</p></section>}</>;
 }
 const canEdit=!readOnly,monthLabel=`${period.slice(5)}/${period.slice(0,4)}`;
 const previewDialog=<Dialog.Root open={previewOpen} onOpenChange={setPreviewOpen} modal={false}><Dialog.Portal><div className="monthly-preview-overlay" onClick={()=>{if(!guard.current.editing&&!guard.current.busy)setPreviewOpen(false)}}/><Dialog.Content className="monthly-preview-dialog" onInteractOutside={e=>e.preventDefault()} onEscapeKeyDown={e=>{if(guard.current.editing)e.preventDefault()}}><div className="monthly-preview-header"><div><span>XEM TRƯỚC BÁO CÁO THÁNG</span><Dialog.Title>{preview?.planPeriod?.slice(5)}/{preview?.planPeriod?.slice(0,4)}</Dialog.Title><Dialog.Description>Kết quả tháng {preview?.period?.slice(5)}/{preview?.period?.slice(0,4)} và kế hoạch tháng {preview?.planPeriod?.slice(5)}/{preview?.planPeriod?.slice(0,4)}</Dialog.Description></div><Dialog.Close aria-label="Đóng xem trước"><X size={20}/></Dialog.Close></div><div className="monthly-preview-tabs" role="tablist" aria-label="Loại báo cáo"><button role="tab" aria-selected={variant==='discussion'} onClick={()=>setVariant('discussion')}>Báo cáo chi tiết</button><button role="tab" aria-selected={variant==='school'} onClick={()=>setVariant('school')}>Báo cáo tổng hợp</button></div>{error&&<p className="login-error mm-preview-error" role="alert">{error}</p>}{preview&&<div className="monthly-preview-paper" role="tabpanel"><h2>BÁO CÁO CÔNG TÁC THÁNG {preview.planPeriod.slice(5)}/{preview.planPeriod.slice(0,4)}</h2>{variant==='discussion'&&<p className="monthly-preview-sub">Kết quả tháng {preview.period.slice(5)}/{preview.period.slice(0,4)} và kế hoạch tháng {preview.planPeriod.slice(5)}/{preview.planPeriod.slice(0,4)}</p>}{variant==='discussion'?discussionView(preview,canEdit):schoolView(preview,canEdit)}<p className="monthly-preview-sign">Trưởng đơn vị<br/>(Ký và ghi rõ họ tên)<br/><br/><strong>{preview.signatory}</strong></p></div>}<div className="monthly-preview-footer">{canEdit&&<button disabled={busy} onClick={()=>{setPreviewOpen(false);void openSchoolForm()}}>Điền form báo cáo</button>}<span>{canEdit?'Nhấp đúp vào chữ để sửa ngay trên bản (Enter lưu, Esc hủy). Nội dung tự cập nhật theo dữ liệu đã nhận. Định dạng Word có thể khác đôi chút.':'Chế độ xem: chỉ admin được sửa. Nội dung tự cập nhật theo dữ liệu đã nhận. Định dạng Word có thể khác đôi chút.'}</span><a href={preview?apiUrl(`/api/monthly/${preview.period}/${variant}.docx`):undefined}>Tải bản Word</a></div></Dialog.Content></Dialog.Portal></Dialog.Root>;
 if(readOnly)return <section className="monthly-workspace"><div className="monthly-toolbar"><label>Tháng tổng hợp <input aria-label="Tháng tổng hợp" type="month" disabled={busy} value={period} onChange={e=>changePeriod(e.target.value||period)}/></label><span>Chế độ xem</span></div>{error&&<p className="login-error" role="alert">{error}</p>}{draft&&<><div className="monthly-downloads"><div><h2>Báo cáo chi tiết</h2><div className="monthly-download-actions"><button type="button" onClick={()=>void showPreview('discussion')} disabled={busy}><Eye size={16}/> Xem trước</button><a href={apiUrl(`/api/monthly/${period}/discussion.docx`)}>Tải Word</a></div></div><div><h2>Báo cáo tổng hợp</h2><div className="monthly-download-actions"><button type="button" onClick={()=>void showPreview('school')} disabled={busy}><Eye size={16}/> Xem trước</button><a href={apiUrl(`/api/monthly/${period}/school.docx`)}>Tải Word</a></div></div></div>{Object.entries(labels).map(([key,label])=><section className="monthly-section" key={key}><h2>{label}</h2><p style={{whiteSpace:'pre-wrap'}}>{draft.sections[key]||'Chưa có nội dung.'}</p></section>)}</>}{previewDialog}</section>;

 const downloadLink=(variant:'discussion'|'school')=>{const url=apiUrl(`/api/monthly/${period}/${variant}.docx`);return <a href={url} onClick={e=>{if(dirty){e.preventDefault();void saveThen(()=>window.location.assign(url))}}}>Tải Word</a>};
 const exportCard=(variant:'discussion'|'school',title:string)=><div><h3>{title}</h3><div className="monthly-download-actions"><button type="button" onClick={()=>void saveThen(()=>void showPreview(variant))} disabled={busy}><Eye size={16}/> Xem trước</button>{downloadLink(variant)}</div></div>;
 return <section className="monthly-workspace"><div className="monthly-toolbar"><label>Tháng báo cáo <input aria-label="Tháng báo cáo" type="month" disabled={busy} value={period} onChange={e=>{if(e.target.value&&(!dirty||window.confirm('Bỏ thay đổi chưa lưu và đổi tháng?')))changePeriod(e.target.value)}}/></label>{dirty?<span className="monthly-state unsaved" role="status">Có thay đổi chưa lưu</span>:formOpenedAt?<span className="monthly-state saved" role="status">Đã mở form nộp trường ngày {new Date(formOpenedAt).toLocaleDateString('vi-VN',{timeZone:'Asia/Ho_Chi_Minh',day:'2-digit',month:'2-digit',year:'numeric'})}</span>:formOpenedAt===null?<span className="monthly-state todo" role="status">Chưa nộp trường</span>:null}<Button onClick={()=>void save()} disabled={!draft||busy||!dirty}>Lưu</Button></div>
 {error&&<p className="login-error" role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}
 {draft&&<>
 {draft.syncNotes?.map((note,i)=><p key={i} className="editor-hint" role="alert">{note}</p>)}
 {!!Object.keys(draft.schoolEdit||{}).length&&<p className="editor-hint">Báo cáo tổng hợp đang dùng nội dung đã chỉnh tay. Mở Xem trước Báo cáo tổng hợp để khôi phục số liệu tự tính.</p>}
  {!!draft.syncNotes?.length&&<details className="monthly-section"><summary>Nội dung mới từ nguồn để đối chiếu</summary>{Object.entries(labels).map(([key,label])=><section key={key}><h3>{label}</h3><p style={{whiteSpace:'pre-wrap'}}>{draft._sourceBase?.[key]||'Chưa có nội dung.'}</p></section>)}</details>}
 {draft.legacyDraft&&<details className="monthly-section"><summary>Bản đã lưu trước khi bật tự cập nhật</summary><p>Nội dung cũ được giữ ở đây để đối chiếu, bao gồm những chỉnh sửa trước đây.</p>{Object.entries(labels).map(([key,label])=><section key={key}><h3>{label}</h3><p style={{whiteSpace:'pre-wrap'}}>{draft.legacyDraft?.sections[key]||'Chưa có nội dung.'}</p></section>)}<Button variant="outline" disabled={dirty||busy} onClick={restoreLegacy}>Dùng lại bản cũ này</Button> <Button variant="outline" disabled={dirty||busy} onClick={()=>void dismissLegacy()}>Bỏ bản cũ</Button></details>}
 <section className="monthly-step" aria-labelledby="monthly-export"><h2 id="monthly-export">1. Xem trước và chỉnh sửa</h2><p className="monthly-step-hint">{dirty&&' Bạn có thay đổi chưa lưu; Xem trước và Tải Word sẽ tự lưu trước.'}</p><div className="monthly-downloads">{exportCard('discussion','Báo cáo chi tiết')}{exportCard('school','Báo cáo tổng hợp')}</div><p className="monthly-step-hint"><Button variant="outline" disabled={busy} onClick={()=>void refresh()}>Bỏ chỉnh sửa, lấy lại từ email</Button></p></section>
 <section className="monthly-step" aria-labelledby="monthly-school"><h2 id="monthly-school">2. Nộp báo cáo cho trường</h2><Button disabled={busy||formBusy} onClick={()=>void openSchoolForm()}>{formBusy?'Đang mở form…':'Điền form báo cáo'}</Button></section>
 <section className="monthly-step" aria-labelledby="monthly-send"><h2 id="monthly-send">3. Email cho thành viên</h2><div className="monthly-mail-actions"><Button variant="outline" disabled={busy} onClick={()=>void saveThen(()=>setMailKind('reminder'))}>Xem email nhắc báo cáo</Button></div></section>
 {debug&&<details className="monthly-section monthly-stats"><summary>Thống kê nộp trường (tùy chọn)</summary>{!dirty&&draft.schoolSummary?.metrics&&<div className="mm-paper-counts"><div><span>Bài tạp chí</span><strong>{draft.schoolSummary.metrics.paper.journal}</strong></div><div><span>Bài hội nghị</span><strong>{draft.schoolSummary.metrics.paper.conference}</strong></div><div><span>Chưa rõ loại</span><strong>{draft.schoolSummary.metrics.paper.unclassified}</strong></div></div>}
 <div className="monthly-meta"><label>Phạm vi bài báo<select disabled={busy} value={draft.paperScope||'month'} onChange={e=>{setDraft({...draft,paperScope:e.target.value as 'month'|'year'});markDirty()}}><option value="month">Trong tháng {monthLabel}</option><option value="year">Lũy kế năm {period.slice(0,4)} đến tháng {period.slice(5)}</option></select></label><label>Chỉ tiêu Scopus trong kỳ đã chọn (tùy chọn)<input disabled={busy} type="number" min="1" max="100000" step="1" placeholder="Chưa đặt chỉ tiêu" value={draft.scopusTarget??''} onChange={e=>{setDraft({...draft,scopusTarget:e.target.value===''?null:Number(e.target.value)});markDirty()}}/></label></div>
 <p>NCS và đề tài được thống kê theo tháng {monthLabel}. Báo cáo tổng hợp dùng kết quả của tháng, chỉ điền những chỉ tiêu có dữ liệu. Phạm vi và chỉ tiêu Scopus bên trên dùng cho thống kê tham khảo.</p>
 {dirty?<p>Lưu để cập nhật thống kê theo nội dung vừa sửa.</p>:draft.schoolSummary&&<><p style={{whiteSpace:'pre-wrap'}}>{draft.schoolSummary.a||'Chưa có số liệu định lượng cho phần này.'}</p><p style={{whiteSpace:'pre-wrap'}}>{draft.schoolSummary.b||'Chưa có số liệu định lượng cho phần này.'}</p>{draft.schoolSummary.notes.length>0&&<details><summary>Cơ sở thống kê</summary>{draft.schoolSummary.notes.map((note,i)=><p key={i}>{note}</p>)}</details>}</>}
 </details>}
 {debug&&<details key={period} className="monthly-section" onToggle={e=>{if((e.currentTarget as HTMLDetailsElement).open)void loadSchoolHistory()}}><summary>Lịch sử mở form nộp trường</summary><p className="monthly-step-hint">Mỗi lần admin bấm Điền form báo cáo, hệ thống tự ghi lại các ô đã điền, ai mở và lúc nào. Google không báo lại việc bấm Gửi, nên đây là lần mở form, không phải xác nhận đã gửi. Chỉ root thấy mục này.</p>
  {schoolHistory===null?<p role="status">Đang tải…</p>:schoolHistory.length===0?<p>Chưa có lần mở form nào cho tháng này.</p>:<ul className="mm-history">{schoolHistory.map(row=><li key={row.id}><p><strong>{new Date(row.openedAt).toLocaleString('vi-VN',{timeZone:'Asia/Ho_Chi_Minh'})}</strong> · {row.openedBy} · mã nội dung {row.contentHash}{row.omitted.length>0&&` · chưa điền sẵn: ${row.omitted.join(', ')}`}</p><details><summary>Xem nội dung đã điền</summary>{row.fields.map(f=><section key={f.key}><h3>{f.label}</h3><pre style={{whiteSpace:'pre-wrap'}}>{f.value||'(để trống)'}</pre></section>)}</details></li>)}</ul>}
  <Button variant="outline" onClick={()=>void loadSchoolHistory()}>Tải lại</Button></details>}
 {debug&&!dirty&&!!draft.schoolSummary?.planReview?.length&&<details className="monthly-section"><summary>Đối chiếu KPI trong phần Sẽ làm</summary><p>Giữ mọi nội dung trong Báo cáo chi tiết; chỉ cộng kế hoạch có số lượng hoặc mốc KPI rõ ràng vào Báo cáo tổng hợp.</p>{draft.schoolSummary.planReview.map((item,i)=><div className="mm-plan-check" key={i}><strong>{item.counted?'Được tổng hợp':item.category?'Cần làm rõ':'Báo cáo chi tiết'}</strong><p>{item.text}</p><small>{item.reason}</small></div>)}</details>}
 </>}
 {previewDialog}
 {mailKind&&draft&&<ReportMailDialog key={period} period={period} onClose={()=>setMailKind(null)} onQueued={setNotice}/>}
 </section>
}
