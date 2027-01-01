import {useState} from 'react';
import {Search} from 'lucide-react';
import {categoryLabel, deleter, members, normalize, viDate, type Report} from '@/lib/research';

const senderOf=(r:Report)=>members.find(m=>m.id===r.memberId)?.name||r.memberIds.map(id=>members.find(m=>m.id===id)?.name).filter(Boolean).join(', ')||r.sender||'Chưa gắn thành viên';

/** Admins only. One row per mail, last deleted first, so two copies of the same paper can be restored one by one. */
export default function DeletedMails({reports,open,restore,busy}:{reports:Report[]|null;open:(r:Report)=>void;restore:(r:Report)=>void;busy:boolean}){
 const [search,setSearch]=useState('');
 const rows=(reports||[]).filter(r=>normalize(`${r.title} ${r.subject||''} ${r.authors} ${r.venue} ${senderOf(r)}`).includes(normalize(search)));
 return <section className="mm-glass mm-table-panel"><div className="mm-table-head"><p className="sr-only" role="status">{rows.length.toLocaleString('vi-VN')} mail đã xóa</p><div className="mm-search"><Search size={17}/><input aria-label="Tìm mail đã xóa" placeholder="Tìm tiêu đề, người gửi…" value={search} onChange={e=>setSearch(e.target.value)}/></div></div>
  <div className="mm-table-scroll" role="region" aria-label="Bảng mail đã xóa" tabIndex={0}><table className="mm-table"><thead><tr><th>Người gửi</th><th>Mail</th><th>Loại</th><th>Ngày nhận</th><th>Người xóa</th><th>Thao tác</th></tr></thead><tbody>{rows.map(r=><tr key={r.id} className="mm-report-row" onClick={event=>{if(!(event.target as HTMLElement).closest('button'))open(r)}}>
   <td>{senderOf(r)}</td>
   <td><button className="mm-title-button" onClick={()=>open(r)}>{r.title}</button>{r.subject&&r.subject!==r.title&&<span className="mm-table-sub">{r.subject}</span>}</td>
   <td className="mm-nowrap">{categoryLabel(r.type)}</td>
   <td className="mm-nowrap"><span className="mm-mono">{viDate(r.date)}</span></td>
   <td className="mm-nowrap">{deleter(r.deletedBy)}<small className="mm-table-sub">{r.deletedAt&&viDate(r.deletedAt.slice(0,10))}</small></td>
   <td><div className="mm-row-buttons"><button aria-label={`Khôi phục ${r.title}`} disabled={busy} onClick={()=>restore(r)}>Khôi phục</button></div></td>
  </tr>)}</tbody></table></div>
  {reports&&!rows.length&&<div className="mm-empty"><Search size={28}/><p>{reports.length?'Không tìm thấy mail nào.':'Chưa có mail nào bị xóa.'}</p></div>}
 </section>;
}
