import type {Choice} from '@/lib/choices';

const EMPTY=new Set(['','Chưa rõ','-']);

/** A list with a "not known yet" entry. A stored value outside the list is kept and marked, never silently replaced.
 *  blank={null}: the field has a default, so "not known" is not a choice; it only shows for a report that holds no value. */
export default function ChoiceSelect({value,onChange,options,blank='Chưa rõ',...rest}:{value:string;onChange:(value:string)=>void;options:Choice[];blank?:string|null}&Omit<React.SelectHTMLAttributes<HTMLSelectElement>,'value'|'onChange'>){
  // "Chưa rõ" and "-" are how an unknown value was stored so far; they show as the empty entry instead of a second "Chưa rõ".
  const shown=EMPTY.has(value.trim())?'':value;
  const known=options.some(([v])=>v===shown);
  return <select {...rest} value={shown} onChange={e=>onChange(e.target.value)}>
    {(blank!==null||!shown)&&<option value="">{blank??'Chưa rõ'}</option>}
    {options.map(([v,label])=><option key={v} value={v}>{label}</option>)}
    {shown&&!known&&<option value={value}>{value} — cần kiểm tra</option>}
  </select>;
}
