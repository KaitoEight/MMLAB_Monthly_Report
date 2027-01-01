import {Files} from 'lucide-react';
import DuplicateCompare,{type DuplicateCard} from './DuplicateCompare';

export type DuplicatePair={id:string;report:DuplicateCard;twin:DuplicateCard|null;canReplace:boolean};
export type DuplicateChoice='drop'|'keep'|'replace';

/** Admins only: mails set aside because their title is taken. The sender is asked by mail; an admin can answer for them. */
export default function DuplicateMails({pairs,decide,busy}:{pairs:DuplicatePair[]|null;decide:(id:string,choice:DuplicateChoice)=>void;busy:boolean}){
 return <section className="mm-glass mm-duplicates"><p className="sr-only" role="status">{pairs?.length??0} mail trùng đang chờ xác nhận</p>
  {pairs&&!pairs.length&&<div className="mm-empty"><Files size={28}/><p>Không có mail trùng nào đang chờ xác nhận.</p></div>}
  {pairs?.map(pair=><article key={pair.id}><DuplicateCompare report={pair.report} twin={pair.twin}/>
   <div className="mm-row-buttons"><button disabled={busy} onClick={()=>decide(pair.id,'drop')}>Bỏ mail mới</button>{pair.canReplace&&<button disabled={busy} onClick={()=>decide(pair.id,'replace')}>Thay bản đã có</button>}<button disabled={busy} onClick={()=>decide(pair.id,'keep')}>Giữ cả hai</button></div>
  </article>)}
 </section>;
}
