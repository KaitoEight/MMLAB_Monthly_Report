import {apiFetch, apiUrl} from '@/lib/urls';
import {useEffect,useRef,useState} from 'react';
import {readApiResponse} from '@/lib/api';
import {Button} from '@/components/ui/button';
import {Dialog} from 'radix-ui';
import {Eye, X} from 'lucide-react';
type Draft={_sourceBase?:Record<string,string>;autoSync?:boolean;syncNotes?:string[];legacyDraft?:{sections:Record<string,string>};scopusTarget?:number|null;paperScope?:'month'|'year';schoolSummary?:{a:string;b:string;notes:string[]};period:string;planPeriod:string;revision:number;strategyLabel:string;signatory:string;sections:Record<string,string>;records:number;counts:Record<string,number>;reviewNotes?:string[];assemblyVersion?:number;customized?:boolean};
type Preview={recommendations?:string;period:string;planPeriod:string;strategyLabel:string;signatory:string;revision:number;paperScope:string;discussion:{id:number|null;name:string;done:string[];planned:string[]}[];school:Record<'a1'|'a2'|'b1'|'b2',string>};
const labels:Record<string,string>={a1:'Phần A · Toàn bộ công việc đã thực hiện',b1:'Phần B · Toàn bộ kế hoạch công việc'};
export default function MonthlyReports({initialPeriod,readOnly=false}:{initialPeriod?:string;readOnly?:boolean}){
 const [period,setPeriod]=useState(initialPeriod||new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Ho_Chi_Minh',year:'numeric',month:'2-digit'}).format(new Date()));
 const [draft,setDraft]=useState<Draft|null>(null),[error,setError]=useState(''),[notice,setNotice]=useState(''),[busy,setBusy]=useState(false),[dirty,setDirty]=useState(false);
 const [next,setNext]=useState('');
 const [preview,setPreview]=useState<Preview|null>(null),[previewOpen,setPreviewOpen]=useState(false),[variant,setVariant]=useState<'discussion'|'school'>('discussion');
 // These guards change synchronously, before React renders, so a late GET
 // cannot overwrite the first keystroke or a save/period change.
 const guard=useRef({epoch:0,dirty:false,busy:false,period,previewOpen:false});
 guard.current.period=period;
 guard.current.previewOpen=previewOpen;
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
  setDraft(null);setError('');setNotice('');setDirty(false);setBusy(false);setPreview(null);setPreviewOpen(false);
  async function sync(){
   if(inFlight||guard.current.dirty||guard.current.busy||document.hidden)return;
   inFlight=true;const epoch=guard.current.epoch;
   try{
    const {current,view}=await snapshot(guard.current.previewOpen);
    if(alive&&guard.current.period===period&&guard.current.epoch===epoch&&!guard.current.dirty&&!guard.current.busy){
     setDraft(current);if(view)setPreview(view);setError('');
    }
   }catch(e){if(alive&&guard.current.epoch===epoch)setError(e instanceof Error?e.message:'Không cập nhật được báo cáo.');}
   finally{inFlight=false}
  }
  void sync();const timer=window.setInterval(()=>void sync(),15000);
  const wake=()=>void sync();window.addEventListener('focus',wake);document.addEventListener('visibilitychange',wake);
  return()=>{alive=false;window.clearInterval(timer);window.removeEventListener('focus',wake);document.removeEventListener('visibilitychange',wake)};
 },[period]);
 useEffect(()=>{apiFetch('/api/monthly/schedule').then(readApiResponse).then(d=>setNext(d.enabled?new Date(d.nextRun).toLocaleString('vi-VN',{timeZone:'Asia/Ho_Chi_Minh'}):'Đã tắt')).catch(()=>{});},[]);
 async function save(){
  if(!draft||guard.current.busy)return;const epoch=begin();setError('');
  try{
   const d=await apiFetch('/api/monthly/'+period,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({revision:draft.revision,strategyLabel:draft.strategyLabel,signatory:draft.signatory,sections:{a1:draft.sections.a1,b1:draft.sections.b1},scopusTarget:draft.scopusTarget??null,paperScope:draft.paperScope||'month'})}).then(readApiResponse);
   if(guard.current.epoch===epoch&&guard.current.period===period){setDraft(d);guard.current.dirty=false;setDirty(false);setNotice('Đã lưu hai bản báo cáo.');}
  }catch(e){if(guard.current.epoch===epoch)setError(e instanceof Error?e.message:'Không lưu được.');}
  finally{finish(epoch)}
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
 function restoreLegacy(){
  if(!draft?.legacyDraft||dirty||busy)return;
  const old=draft.legacyDraft.sections;
  setDraft({...draft,sections:{...draft.sections,a1:old.a1||'',a2:old.a1||'',b1:old.b1||'',b2:old.b1||''}});
  markDirty();setNotice('Đã đưa nội dung cũ vào ô chỉnh sửa. Kiểm tra và lưu nếu muốn sử dụng.');
 }
 if(readOnly)return <section className="monthly-workspace"><div className="monthly-toolbar"><label>Tháng tổng hợp <input aria-label="Tháng tổng hợp" type="month" disabled={busy} value={period} onChange={e=>setPeriod(e.target.value||period)}/></label><span>Chế độ xem</span></div>{error&&<p className="login-error" role="alert">{error}</p>}{draft&&<><div className="monthly-downloads"><div><h2>Bản thảo luận</h2><p>Đã và Sẽ của các thành viên.</p><a href={apiUrl(`/api/monthly/${period}/discussion.docx`)}>Tải Word</a></div><div><h2>Bản nộp trường</h2><p>Mẫu A.1, A.2, B.1, B.2.</p><a href={apiUrl(`/api/monthly/${period}/school.docx`)}>Tải Word</a></div></div>{Object.entries(labels).map(([key,label])=><section className="monthly-section" key={key}><h2>{label}</h2><p style={{whiteSpace:'pre-wrap'}}>{draft.sections[key]||'Chưa có nội dung.'}</p></section>)}</>}</section>;
 return <section className="monthly-workspace"><div className="monthly-toolbar"><label>Tháng tổng hợp <input aria-label="Tháng tổng hợp" type="month" disabled={busy} value={period} onChange={e=>{if(e.target.value&&(!dirty||window.confirm('Bỏ thay đổi chưa lưu và đổi tháng?')))setPeriod(e.target.value)}}/></label><Button variant="outline" disabled={busy||!draft} onClick={()=>void refresh()}>Tổng hợp lại</Button><Button onClick={()=>void save()} disabled={!draft||busy||!dirty}>Lưu báo cáo</Button></div>
 <p className="monthly-schedule">Hai bản được gửi đến 12 thành viên lúc 09:00 thứ Hai cuối cùng mỗi tháng. Lịch tiếp theo: {next||'Đang tải…'}.</p>
 {error&&<p className="login-error" role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}
 {draft&&<><p className="editor-hint" role="status">{dirty?'Đang giữ thay đổi chưa lưu; tự cập nhật tạm dừng khi bạn chỉnh sửa.':'Báo cáo tự cập nhật từ dữ liệu đã nhận mỗi 15 giây. Popup và Word sử dụng dữ liệu mới nhất.'}</p>
 {draft.syncNotes?.map((note,i)=><p key={i} className="editor-hint" role="alert">{note}</p>)}
 {!!draft.syncNotes?.length&&<details className="monthly-section"><summary>Nội dung mới từ nguồn để đối chiếu</summary>{Object.entries(labels).map(([key,label])=><section key={key}><h3>{label}</h3><p style={{whiteSpace:'pre-wrap'}}>{draft._sourceBase?.[key]||'Chưa có nội dung.'}</p></section>)}</details>}
 {draft.legacyDraft&&<details className="monthly-section"><summary>Bản đã lưu trước khi bật tự cập nhật</summary><p>Nội dung cũ được giữ ở đây để đối chiếu, bao gồm những chỉnh sửa trước đây.</p>{Object.entries(labels).map(([key,label])=><section key={key}><h3>{label}</h3><p style={{whiteSpace:'pre-wrap'}}>{draft.legacyDraft?.sections[key]||'Chưa có nội dung.'}</p></section>)}<Button variant="outline" disabled={dirty||busy} onClick={restoreLegacy}>Đưa bản cũ vào ô chỉnh sửa</Button></details>}
<div className="monthly-downloads"><div><h2>Bản thảo luận · Đã và Sẽ</h2><p>Theo từng thành viên: Đã làm tháng {period}, Sẽ làm tháng {draft.planPeriod}. Gồm tất cả nhóm công việc.</p><div className="monthly-download-actions"><button type="button" onClick={()=>void showPreview('discussion')} disabled={dirty||busy}><Eye size={16}/> Xem trước</button><a aria-disabled={dirty} href={dirty?undefined:apiUrl(`/api/monthly/${period}/discussion.docx`)}>Tải Word</a></div></div><div><h2>Bản nộp trường · A và B</h2><p>Theo mẫu trường: A.1/A.2 là kết quả, B.1/B.2 là kế hoạch. Chỉ hiện chỉ tiêu có số liệu; bài báo đếm theo công trình duy nhất trong tháng.</p><div className="monthly-download-actions"><button type="button" onClick={()=>void showPreview('school')} disabled={dirty||busy}><Eye size={16}/> Xem trước</button><a aria-disabled={dirty} href={dirty?undefined:apiUrl(`/api/monthly/${period}/school.docx`)}>Tải Word</a></div></div></div>{dirty&&<p className="editor-hint">Lưu thay đổi trước khi xem trước hoặc tải Word.</p>}
 <p>Nhập đầy đủ Đã và Sẽ ở hai ô dưới. Bản thảo luận giữ toàn bộ nội dung. Bản nộp trường tự cộng số lượng bài báo, NCS, đề tài và chép A.1 sang A.2, B.1 sang B.2.</p>
 <section className="monthly-section" aria-label="Thống kê nộp trường"><h2>Thống kê nộp trường</h2>
 <div className="monthly-meta"><label>Phạm vi bài báo<select disabled={busy} value={draft.paperScope||'month'} onChange={e=>{setDraft({...draft,paperScope:e.target.value as 'month'|'year'});markDirty()}}><option value="month">Trong tháng {period}</option><option value="year">Lũy kế năm {period.slice(0,4)} đến tháng {period.slice(5)}</option></select></label><label>Chỉ tiêu Scopus trong kỳ đã chọn (tùy chọn)<input disabled={busy} type="number" min="1" max="100000" step="1" placeholder="Chưa đặt chỉ tiêu" value={draft.scopusTarget??''} onChange={e=>{setDraft({...draft,scopusTarget:e.target.value===''?null:Number(e.target.value)});markDirty()}}/></label></div>
 <p>NCS và đề tài được thống kê theo tháng {period}. Bản nộp trường dùng kết quả của tháng, chỉ điền những chỉ tiêu có dữ liệu. Phạm vi và chỉ tiêu Scopus bên trên dùng cho thống kê tham khảo.</p>
 {dirty?<p>Lưu báo cáo để cập nhật thống kê theo nội dung vừa sửa.</p>:draft.schoolSummary&&<><h3>A.1 = A.2 · Kết quả</h3><p style={{whiteSpace:'pre-wrap'}}>{draft.schoolSummary.a||'Chưa có số liệu định lượng cho phần này.'}</p><h3>B.1 = B.2 · Kế hoạch</h3><p style={{whiteSpace:'pre-wrap'}}>{draft.schoolSummary.b||'Chưa có số liệu định lượng cho phần này.'}</p>{draft.schoolSummary.notes.length>0&&<details><summary>Cơ sở thống kê</summary>{draft.schoolSummary.notes.map((note,i)=><p key={i}>{note}</p>)}</details>}</>}
 </section>
 {Object.entries(labels).map(([key,label])=><label className="monthly-section" key={key}><strong>{label}</strong><textarea disabled={busy} rows={Math.min(12,Math.max(3,(draft.sections[key]||'').split('\n').length+1))} value={draft.sections[key]||''} onChange={e=>{setDraft({...draft,sections:{...draft.sections,[key]:e.target.value,[key==='a1'?'a2':'b2']:e.target.value}});markDirty()}}/></label>)}
 </>}
 <Dialog.Root open={previewOpen} onOpenChange={setPreviewOpen}><Dialog.Portal><Dialog.Overlay className="monthly-preview-overlay"/><Dialog.Content className="monthly-preview-dialog"><header className="monthly-preview-header"><div><span>XEM TRƯỚC BÁO CÁO THÁNG</span><Dialog.Title>{preview?.planPeriod?.slice(5)}/{preview?.planPeriod?.slice(0,4)}</Dialog.Title><Dialog.Description>Kết quả tháng {preview?.period?.slice(5)}/{preview?.period?.slice(0,4)} và kế hoạch tháng {preview?.planPeriod?.slice(5)}/{preview?.planPeriod?.slice(0,4)}</Dialog.Description></div><Dialog.Close aria-label="Đóng xem trước"><X size={20}/></Dialog.Close></header><div className="monthly-preview-tabs" role="tablist" aria-label="Loại báo cáo"><button role="tab" aria-selected={variant==='discussion'} onClick={()=>setVariant('discussion')}>Bản thảo luận</button><button role="tab" aria-selected={variant==='school'} onClick={()=>setVariant('school')}>Bản nộp trường</button></div>{preview&&<div className="monthly-preview-paper" role="tabpanel"><p className="monthly-preview-org">TRƯỜNG ĐẠI HỌC CÔNG NGHỆ THÔNG TIN<br/>ĐƠN VỊ: PHÒNG THÍ NGHIỆM TRUYỀN THÔNG ĐA PHƯƠNG TIỆN</p><h2>BÁO CÁO CÔNG TÁC THÁNG {preview.planPeriod.slice(5)}/{preview.planPeriod.slice(0,4)}</h2>{variant==='discussion'&&<p className="monthly-preview-sub">Kết quả tháng {preview.period.slice(5)}/{preview.period.slice(0,4)} và kế hoạch tháng {preview.planPeriod.slice(5)}/{preview.planPeriod.slice(0,4)}</p>}{variant==='discussion'?preview.discussion.map(member=><section key={member.id??'common'}><h3>{member.id?`${member.id}. `:''}{member.name}</h3><h4>Đã làm</h4><ul>{(member.done.length?member.done:['Chưa có nội dung được ghi nhận.']).map((line,i)=><li key={i}>{line}</li>)}</ul><h4>Sẽ làm</h4><ul>{(member.planned.length?member.planned:['Chưa có nội dung được ghi nhận.']).map((line,i)=><li key={i}>{line}</li>)}</ul></section>):<>{(['a1','a2','b1','b2'] as const).map(key=><section key={key}><h3>{key==='a1'?`Phần A. 1: Báo cáo tình hình thực hiện nhiệm vụ phục vụ KHCL Trường GD 2021-2025 trong tháng trước.`:key==='a2'?'Phần A. 2: Báo cáo tình hình thực hiện nhiệm vụ thường xuyên và đột xuất trong tháng trước.':key==='b1'?`Phần B. 1: Kế hoạch công tác các nhiệm vụ phục vụ KHCL Trường GD 2021-2025 trong tháng này`:'Phần B. 2: Kế hoạch công tác các nhiệm vụ thường xuyên và đột xuất trong tháng này'}</h3>{key.startsWith('b')&&preview.school[key]&&<p>Lưu ý đối chiếu với Kế hoạch Trường 2023 đã xây dựng tại https://link.uit.edu.vn/isucb</p>}<div>{preview.school[key].split('\n').filter(Boolean).map((line,i)=><p key={i}>{line}</p>)}</div></section>)}{preview.recommendations&&<section><h3>Phần 3: Các kiến nghị</h3><p style={{whiteSpace:'pre-wrap'}}>{preview.recommendations}</p></section>}</>}<p className="monthly-preview-sign">Trưởng đơn vị<br/>(Ký và ghi rõ họ tên)<br/><br/><strong>{preview.signatory}</strong></p></div>}<footer className="monthly-preview-footer"><span>Nội dung tự cập nhật theo dữ liệu đã nhận. Định dạng Word có thể khác đôi chút.</span><a href={preview?apiUrl(`/api/monthly/${preview.period}/${variant}.docx`):undefined}>Tải bản Word</a></footer></Dialog.Content></Dialog.Portal></Dialog.Root>
 </section>
}
