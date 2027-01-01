import {useEffect,useState} from 'react';
import {CheckCircle2} from 'lucide-react';
import {apiFetch} from '@/lib/urls';
import {readApiResponse} from '@/lib/api';
import Logo from './Logo';
import DuplicateCompare from './DuplicateCompare';
import type {DuplicateChoice,DuplicatePair} from './DuplicateMails';

type Question=DuplicatePair&{decision:string};
const DONE:Record<string,string>={dropped:'Đã bỏ mail mới, bản đã có giữ nguyên.',kept:'Đã giữ cả hai bản.',replaced:'Mail mới đã thay cho bản cũ.'};

/** The page a sender reaches from the mail asking about a duplicate; no sign-in, the link is theirs. */
export default function DuplicateConfirm({token}:{token:string}){
 const [question,setQuestion]=useState<Question|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const auth={Authorization:'Bearer '+token};
 useEffect(()=>{let alive=true;apiFetch('/api/duplicate-confirm',{headers:auth}).then(readApiResponse).then(data=>{if(alive)setQuestion(data)}).catch(e=>{if(alive)setError(e.message)});return()=>{alive=false}},[token]);
 async function choose(choice:DuplicateChoice){
  setBusy(true);setError('');
  try{const data=await apiFetch('/api/duplicate-confirm',{method:'POST',headers:{...auth,'Content-Type':'application/json'},body:JSON.stringify({choice})}).then(readApiResponse);setQuestion(old=>old&&{...old,decision:data.decision})}
  catch(e){setError(e instanceof Error?e.message:'Không lưu được lựa chọn.')}finally{setBusy(false)}
 }
 const answered=question&&question.decision!=='pending';
 return <main className="confirmation-page"><div className="confirmation-card"><div className="confirm-brand"><div className="brand-mark"><Logo size={26}/></div><span>MMLAB / UIT</span></div><h1>{answered?'Đã xử lý':'Xác nhận mail trùng'}</h1>
  {error&&<p role="alert" className="login-error">{error}</p>}
  {!question&&!error&&<p>Đang tải…</p>}
  {question&&answered&&<section role="status" className="confirmation-success"><CheckCircle2 size={32}/><p>{DONE[question.decision]||'Mail này đã được xử lý.'} Bạn có thể đóng trang này.</p></section>}
  {question&&!answered&&<><p>Mail mới có cùng tên với một báo cáo đã có, nên chưa được tính. Bạn chọn cách xử lý:</p><DuplicateCompare report={question.report} twin={question.twin}/>
   <div className="mm-duplicate-choices">
    {question.twin&&<button disabled={busy} onClick={()=>void choose('drop')}>Cùng một bài, bỏ mail mới</button>}
    {question.canReplace&&<button disabled={busy} onClick={()=>void choose('replace')}>Cùng một bài, dùng mail mới thay bản đã có</button>}
    <button disabled={busy} onClick={()=>void choose('keep')}>{question.twin?'Giữ cả hai (bài khác nhau, hoặc mỗi người một vai trò)':'Giữ mail mới'}</button>
   </div></>}
 </div></main>;
}
