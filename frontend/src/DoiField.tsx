import {useState} from 'react';
import {apiFetch} from '@/lib/urls';

export type DoiFound={doi:string;title:string;venue:string;volume:string;publishedOn:string;kind:string;publisher:string};
/** The DOI box of a paper with a button that asks doi.org (any registry); the parent decides which empty fields the answer fills. */
export default function DoiField({value,onChange,onFound}:{value:string;onChange:(doi:string)=>void;onFound:(found:DoiFound)=>string[]}){
 const [busy,setBusy]=useState(false),[message,setMessage]=useState('');
 async function fill(){
  setBusy(true);setMessage('');
  try{
   const response=await apiFetch('/api/doi?doi='+encodeURIComponent(value.trim()));
   const data=await response.json().catch(()=>null);
   if(response.status===401)window.dispatchEvent(new Event('session-expired'));
   if(!response.ok)throw Error(typeof data?.error==='string'?data.error:'Không tra được DOI.');
   const found=data as DoiFound,filled=onFound(found);
   setMessage(`${found.title||found.doi}.${filled.length?` Đã điền ${filled.join(', ')}.`:''}`);
  }catch(e){setMessage(e instanceof Error?e.message:'Không tra được DOI.')}
  finally{setBusy(false)}
 }
 return <div className="doi-field"><div className="doi-row"><label>DOI<input type="text" maxLength={200} placeholder="10.1109/…" value={value} onChange={e=>onChange(e.target.value)}/></label><button type="button" disabled={busy||!value.trim()} onClick={()=>void fill()}>{busy?'Đang tra…':'Lấy thông tin từ DOI'}</button></div>{message&&<small>{message}</small>}</div>;
}
