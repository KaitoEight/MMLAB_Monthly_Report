import {useEffect,useRef,useState} from 'react';
import {Pencil} from 'lucide-react';

/** Text that becomes editable in place on double-click, like a paragraph in Word.
 *  Enter or leaving the text saves, Escape cancels; saving an unchanged text is a no-op. */
export default function InlineText({text,onSave,onEditing,onCancel,startEditing=false}:{
  text:string;onSave:(next:string)=>Promise<unknown>|void;onEditing?:(on:boolean)=>void;onCancel?:()=>void;startEditing?:boolean}){
  const [editing,setEditing]=useState(startEditing),[pending,setPending]=useState<string|null>(null),[generation,setGeneration]=useState(0);
  const ref=useRef<HTMLSpanElement>(null),editButton=useRef<HTMLButtonElement>(null),finished=useRef(false),restoreFocus=useRef(false);
  function toggle(on:boolean){setEditing(on);onEditing?.(on)}
  useEffect(()=>{
    if(!editing||!ref.current)return;
    finished.current=false;onEditing?.(true);
    const el=ref.current,range=document.createRange(),selection=window.getSelection();
    el.focus();range.selectNodeContents(el);range.collapse(false);selection?.removeAllRanges();selection?.addRange(range);
    return ()=>onEditing?.(false);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  },[editing]);
  // After saving or cancelling, keyboard users land back on the line's edit button instead of on the page.
  useEffect(()=>{if(!editing&&pending===null&&restoreFocus.current){restoreFocus.current=false;editButton.current?.focus()}},[editing,pending]);
  async function finish(save:boolean){
    if(finished.current||!ref.current)return;finished.current=true;restoreFocus.current=!startEditing;
    const next=(ref.current.textContent||'').replace(/\s+/g,' ').trim();
    setGeneration(g=>g+1);toggle(false); // a fresh element drops the DOM the user typed into, which React does not track
    if(!save||next===text){onCancel?.();return}
    setPending(next);
    try{await onSave(next)}finally{setPending(null)}
  }
  const shown=pending??text;
  return <span className={'mm-inline-wrap'+(editing?' is-editing':'')}>
    <span key={generation} ref={ref} className={'mm-inline'+(editing?' editing':'')} contentEditable={editing} suppressContentEditableWarning spellCheck={editing}
      role={editing?'textbox':undefined} aria-label={editing?'Đang sửa dòng. Enter để lưu, Esc để hủy.':undefined}
      title={editing?'Enter để lưu · Esc để hủy':'Nhấp đúp hoặc bấm biểu tượng bút để sửa'}
      onDoubleClick={()=>{if(!editing&&pending===null)toggle(true)}}
      onKeyDown={e=>{if(!editing)return;if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();void finish(true)}else if(e.key==='Escape'){e.preventDefault();void finish(false)}}}
      onBlur={()=>{if(editing)void finish(true)}}
      onPaste={e=>{e.preventDefault();document.execCommand('insertText',false,e.clipboardData.getData('text/plain').replace(/\s*\n\s*/g,' '))}}>{shown}</span>
    {!editing&&pending===null&&<button ref={editButton} type="button" className="mm-inline-edit" aria-label={`Sửa dòng: ${shown.slice(0,80)||'trống'}`} title="Sửa" onClick={()=>toggle(true)}><Pencil size={14} aria-hidden="true"/></button>}
  </span>;
}
