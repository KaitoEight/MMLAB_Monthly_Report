import {useEffect,useRef,useState} from 'react';
import {Pencil} from 'lucide-react';

/** Text of an e-mail that becomes editable where it stands on double-click (or the pencil), like a line in Word.
 *  Enter saves (Ctrl+Enter in a long text), leaving the text saves, Esc cancels. onSave returns true when the new
 *  text was accepted; otherwise the text stays open so it can be corrected. */
export default function EditableField({value,label,multiline=false,disabled=false,className='',onSave}:{
  value:string;label?:string;multiline?:boolean;disabled?:boolean;className?:string;onSave:(next:string)=>Promise<boolean>}){
  const [editing,setEditing]=useState(false),[draft,setDraft]=useState(value),[saving,setSaving]=useState(false);
  const wrap=useRef<HTMLDivElement>(null),box=useRef<HTMLTextAreaElement>(null),opener=useRef<HTMLButtonElement>(null),returnFocus=useRef(false);
  const fit=()=>{const el=box.current;if(el){el.style.height='auto';el.style.height=el.scrollHeight+'px'}};
  useEffect(()=>{if(editing){box.current?.focus();fit()}},[editing]);
  useEffect(()=>{if(editing)fit()},[draft,editing]);
  useEffect(()=>{if(!editing&&returnFocus.current){returnFocus.current=false;opener.current?.focus()}},[editing]);
  function open(){if(disabled||editing)return;setDraft(value);setEditing(true)}
  function close(){returnFocus.current=true;setEditing(false)}
  async function save(){
    if(saving)return;
    if(draft.trim()===value.trim()){close();return}
    setSaving(true);
    try{if(await onSave(draft))close()}finally{setSaving(false)}
  }
  const keys=(e:React.KeyboardEvent)=>{
    if(e.key==='Escape'){e.preventDefault();e.stopPropagation();close()}
    else if(e.key==='Enter'&&(multiline?(e.ctrlKey||e.metaKey):!e.shiftKey)){e.preventDefault();void save()}
  };
  const shown=<div className="mm-edit-value">{value}</div>;
  if(editing)return <div ref={wrap} className={`mm-edit-field editing ${className}`} onBlur={e=>{if(!wrap.current?.contains(e.relatedTarget as Node|null))void save()}}>
    {label&&<span className="mm-edit-label">{label}</span>}
    <div className="mm-edit-body">
      <textarea ref={box} rows={1} aria-label={`Đang sửa ${label?label.replace(/:$/,'').toLowerCase():'nội dung'}. ${multiline?'Ctrl và Enter để lưu':'Enter để lưu'}, Esc để hủy.`}
        className="mm-edit-input" value={draft} disabled={saving} onKeyDown={keys}
        onChange={e=>setDraft(multiline?e.target.value:e.target.value.replace(/\s*\n\s*/g,' '))}/>
      <div className="mm-edit-actions" onMouseDown={e=>e.preventDefault()}>
        <button type="button" disabled={saving} onClick={()=>void save()}>{saving?'Đang lưu…':'Lưu'}</button>
        <button type="button" disabled={saving} onClick={close}>Hủy</button>
        <span>{multiline?'Ctrl + Enter để lưu · Esc để hủy':'Enter để lưu · Esc để hủy'}</span>
      </div>
    </div>
  </div>;
  return <div className={`mm-edit-field ${className}`} onDoubleClick={open} title={disabled?undefined:'Nhấp đúp để sửa'}>
    {label&&<span className="mm-edit-label">{label}</span>}
    <div className="mm-edit-body">{shown}</div>
    {!disabled&&<button ref={opener} type="button" className="mm-edit-open" aria-label={`Sửa ${label?label.replace(/:$/,'').toLowerCase():'nội dung email'}`} title="Sửa" onClick={open}><Pencil size={14} aria-hidden="true"/></button>}
  </div>;
}
