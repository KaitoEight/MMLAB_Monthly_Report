import {useCallback,useEffect,useRef,useState} from 'react';
import {DndContext,PointerSensor,closestCenter,useSensor,useSensors,type DragEndEvent} from '@dnd-kit/core';
import {SortableContext,arrayMove,horizontalListSortingStrategy,useSortable} from '@dnd-kit/sortable';
import {CSS} from '@dnd-kit/utilities';
import {Check,Plus,X} from 'lucide-react';
import {DropdownMenu,Popover} from 'radix-ui';
import {apiFetch} from '@/lib/urls';
import {readApiResponse} from '@/lib/api';

type Step={id:string;label:string};
type StepState='doing'|'done';
type PipelineStep={id:string;label:string};
type Counts={journal:Record<string,number>;conference:Record<string,number>;journalUnranked:number;conferenceUnranked:number;unknown:number;total:number};
type Row={memberId:number;name:string;email:string;editable:boolean;mine?:boolean;pipeline:PipelineStep[];publications:Counts;startedOn:string|null;steps:Record<string,StepState>;revision:number;updatedBy:string|null;updatedAt:string|null;finished:number;total:number;percent:number};
type Shown=StepState|'pending';
const WORDS:Record<Shown,string>={doing:'đang thực hiện',done:'hoàn thành',pending:'chưa hoàn thành'};
const CHOICES:{state:Shown;label:string}[]=[{state:'doing',label:'Đang thực hiện'},{state:'done',label:'Hoàn thành'},{state:'pending',label:'Chưa hoàn thành'}];
const viDate=(iso:string)=>{const [y,m,d]=iso.split('-');return `${d}/${m}/${y}`};
/** "đã 3 năm 1 tháng" since the start date; nothing for a date still to come. */
function elapsed(iso:string){
 const [y,m,d]=iso.split('-').map(Number),now=new Date();
 let months=(now.getFullYear()-y)*12+now.getMonth()+1-m;if(now.getDate()<d)months--;
 if(months<0)return 'chưa tới';
 const years=Math.floor(months/12),rest=months%12;
 return months<1?'chưa đủ một tháng':`đã ${years?`${years} năm `:''}${rest?`${rest} tháng`:''}`.trim();
}

/** "Bài báo (3): Tạp chí Q1 1 · Hội nghị B 1 · C-Unranked 1". Only the ranks that have papers. */
function Publications({counts}:{counts:Counts}){
 const ranks=(entries:[string,number][])=>entries.filter(([,n])=>n>0);
 const journal=ranks([...Object.entries(counts.journal),['Chưa xếp hạng',counts.journalUnranked]]);
 const conference=ranks([...Object.entries(counts.conference),['C-Unranked',counts.conferenceUnranked]]);
 const badge=([rank,n]:[string,number])=><span key={rank} className="mm-ncs-rank">{rank} <b>{n}</b></span>;
 return <p className="mm-ncs-pubs"><span className="mm-ncs-pubs-title">Bài báo ({counts.total})</span>
  {journal.length>0&&<span>Tạp chí {journal.map(badge)}</span>}
  {conference.length>0&&<span>Hội nghị {conference.map(badge)}</span>}
  {counts.unknown>0&&<span>{badge(['Chưa rõ hạng',counts.unknown])}</span>}
 </p>;
}

type Draft={id:string;label:string};
type Change={pipeline:Draft[];steps:Record<string,StepState>;text:string};
const newId=()=>('custom-'+Math.random().toString(36).slice(2)+Date.now().toString(36)).replace(/[^a-z0-9-]/g,'').slice(0,30);
const plain=(pipeline:PipelineStep[]):Draft[]=>pipeline.map(({id,label})=>({id,label}));

/** The "+" on a connector: put a usual step back, or a step of the person's own, at this place. */
function Insert({missing,at,last,busy,onInsert}:{missing:Step[];at:number;last:boolean;busy:boolean;onInsert:(step:Draft,at:number)=>void}){
 const [open,setOpen]=useState(false),[name,setName]=useState('');
 const add=(step:Draft)=>{onInsert(step,at);setOpen(false);setName('')};
 return <Popover.Root open={open} onOpenChange={setOpen}>
  <Popover.Trigger asChild><button type="button" className={`mm-ncs-insert${last?' last':''}`} disabled={busy} aria-label={last?'Thêm bước vào cuối':`Chèn bước vào vị trí ${at+1}`}><Plus size={14} aria-hidden="true"/></button></Popover.Trigger>
  <Popover.Portal><Popover.Content className="mm-ncs-pop" sideOffset={6} align="center">
   <p className="mm-ncs-pop-title">{last?'Thêm bước vào cuối':`Chèn bước vào vị trí ${at+1}`}</p>
   {missing.map(step=><button key={step.id} type="button" className="mm-ncs-pop-item" onClick={()=>add({id:step.id,label:step.label})}>{step.label}</button>)}
   <form className="mm-ncs-pop-own" onSubmit={e=>{e.preventDefault();if(name.trim())add({id:newId(),label:name.trim()})}}>
    <label>Bước khác<input value={name} maxLength={60} placeholder="Ví dụ: Báo cáo tiến độ giữa kỳ" onChange={e=>setName(e.target.value)}/></label>
    <button type="submit" disabled={!name.trim()}>Thêm</button>
   </form>
  </Popover.Content></Popover.Portal>
 </Popover.Root>;
}

/** One step on the canvas: drag it to move it, click it for its state, × or Delete to remove it, Alt + ←/→ to move it by keyboard. */
function CanvasStep({step,index,count,state,busy,draggedAt,missing,onState,onMove,onRemove,onRename,onInsert}:{
  step:PipelineStep;index:number;count:number;state:Shown;busy:boolean;draggedAt:React.MutableRefObject<number>;missing:Step[];
  onState:(state:Shown)=>void;onMove:(delta:number)=>void;onRemove:()=>void;onRename:(label:string)=>void;onInsert:(step:Draft,at:number)=>void}){
 const custom=step.id.startsWith('custom-');
 const {attributes,listeners,setNodeRef,transform,transition,isDragging}=useSortable({id:step.id,disabled:busy,attributes:{roleDescription:'bước, kéo để đổi chỗ'}});
 const [open,setOpen]=useState(false),[renaming,setRenaming]=useState(false),[name,setName]=useState(step.label);
 const label=`${step.label}: ${WORDS[state]}`;
 const finishRename=(save:boolean)=>{setRenaming(false);if(save&&name.trim()&&name.trim()!==step.label)onRename(name.trim());else setName(step.label)};
 return <li ref={setNodeRef} style={{transform:CSS.Transform.toString(transform),transition}} className={`mm-ncs-step ${state}${isDragging?' dragging':''}`}>
  {index>0&&<Insert missing={missing} at={index} last={false} busy={busy} onInsert={onInsert}/>}
  {renaming
   ?<input className="mm-ncs-rename" aria-label="Tên bước" autoFocus value={name} maxLength={60} onChange={e=>setName(e.target.value)}
     onBlur={()=>finishRename(true)} onKeyDown={e=>{if(e.key==='Enter'){e.preventDefault();finishRename(true)}else if(e.key==='Escape'){e.preventDefault();finishRename(false)}}}/>
   :<DropdownMenu.Root open={open} onOpenChange={setOpen}>
    <DropdownMenu.Trigger asChild>
     <button type="button" className="mm-ncs-chip" disabled={busy} {...attributes} aria-label={`${label}. Bấm để đổi trạng thái, kéo để đổi chỗ`} aria-keyshortcuts="Alt+ArrowLeft Alt+ArrowRight Delete"
      onPointerDown={e=>{listeners?.onPointerDown?.(e);e.preventDefault()}}       // the press may start a drag; the menu opens on click
      onClick={()=>{if(Date.now()-draggedAt.current>250)setOpen(true)}}
      onDoubleClick={()=>{if(custom){setOpen(false);setRenaming(true)}}}
      onKeyDown={e=>{
       if(e.altKey&&(e.key==='ArrowLeft'||e.key==='ArrowRight')){e.preventDefault();onMove(e.key==='ArrowLeft'?-1:1)}
       else if(e.key==='Delete'||e.key==='Backspace'){e.preventDefault();onRemove()}
      }}>
      <span className="mm-ncs-name">{step.label}</span>{state==='done'&&<Check className="mm-ncs-tick" size={16} aria-hidden="true"/>}
     </button>
    </DropdownMenu.Trigger>
    <DropdownMenu.Portal><DropdownMenu.Content className="mm-menu" align="start" sideOffset={6}>
     {CHOICES.filter(c=>c.state!==state).map(c=><DropdownMenu.Item key={c.state} className="mm-menu-item" onSelect={()=>onState(c.state)}>{c.label}</DropdownMenu.Item>)}
     <DropdownMenu.Separator className="mm-menu-sep"/>
     {index>0&&<DropdownMenu.Item className="mm-menu-item" onSelect={()=>onMove(-1)}>Chuyển sang trái</DropdownMenu.Item>}
     {index<count-1&&<DropdownMenu.Item className="mm-menu-item" onSelect={()=>onMove(1)}>Chuyển sang phải</DropdownMenu.Item>}
     {custom&&<DropdownMenu.Item className="mm-menu-item" onSelect={()=>setRenaming(true)}>Đổi tên bước</DropdownMenu.Item>}
     <DropdownMenu.Item className="mm-menu-item danger" onSelect={onRemove}>Xóa bước này</DropdownMenu.Item>
    </DropdownMenu.Content></DropdownMenu.Portal>
   </DropdownMenu.Root>}
  {!renaming&&<button type="button" className="mm-ncs-del" disabled={busy} aria-label={`Xóa bước ${step.label}`} onClick={onRemove}><X size={14} aria-hidden="true"/></button>}
  {state==='doing'&&<span className="mm-ncs-tag">Đang thực hiện</span>}
 </li>;
}

/** The person's steps, edited where they stand, like boxes on a drawing: every change is saved at once and can be undone. */
function StepCanvas({row,catalog,busy,onChange}:{row:Row;catalog:Step[];busy:boolean;onChange:(change:Change)=>void}){
 const sensors=useSensors(useSensor(PointerSensor,{activationConstraint:{distance:6}}));
 const draggedAt=useRef(0);
 const pipeline=plain(row.pipeline),missing=catalog.filter(s=>!pipeline.some(p=>p.id===s.id));
 const labelOf=(id:string|number)=>pipeline.find(p=>p.id===id)?.label||'bước';
 const without=(id:string)=>Object.fromEntries(Object.entries(row.steps).filter(([key])=>key!==id)) as Record<string,StepState>;
 const move=(from:number,to:number)=>{if(to<0||to>=pipeline.length||from===to)return;onChange({pipeline:arrayMove(pipeline,from,to),steps:row.steps,text:`Đã chuyển bước ${pipeline[from].label}`})};
 function onDragEnd(e:DragEndEvent){
  draggedAt.current=Date.now();
  if(!e.over||e.active.id===e.over.id)return;
  move(pipeline.findIndex(p=>p.id===e.active.id),pipeline.findIndex(p=>p.id===e.over!.id));
 }
 const insert=(step:Draft,at:number)=>onChange({pipeline:[...pipeline.slice(0,at),step,...pipeline.slice(at)],steps:row.steps,text:`Đã thêm bước ${step.label}`});
 const remove=(index:number)=>{
  if(pipeline.length===1)return;
  const step=pipeline[index];onChange({pipeline:pipeline.filter((_,i)=>i!==index),steps:without(step.id),text:`Đã xóa bước ${step.label}`});
 };
 const setState=(step:PipelineStep,state:Shown)=>{const next={...row.steps};if(state==='pending')delete next[step.id];else next[step.id]=state;onChange({pipeline,steps:next,text:''})};
 return <DndContext sensors={sensors} collisionDetection={closestCenter} onDragStart={()=>{draggedAt.current=Date.now()}} onDragEnd={onDragEnd} onDragCancel={()=>{draggedAt.current=Date.now()}}
  accessibility={{screenReaderInstructions:{draggable:'Bấm để đổi trạng thái. Kéo bằng chuột để đổi chỗ, hoặc dùng Alt và mũi tên trái phải. Phím Delete để xóa bước.'},
   announcements:{onDragStart:({active})=>`Đã cầm bước ${labelOf(active.id)}.`,onDragOver:({active,over})=>over?`Bước ${labelOf(active.id)} ở vị trí ${pipeline.findIndex(p=>p.id===over.id)+1}.`:'',
    onDragEnd:({active,over})=>over?`Đã đặt bước ${labelOf(active.id)} vào vị trí ${pipeline.findIndex(p=>p.id===over.id)+1}.`:'Đã thả.',onDragCancel:({active})=>`Bước ${labelOf(active.id)} giữ chỗ cũ.`}}}>
  <SortableContext items={pipeline.map(p=>p.id)} strategy={horizontalListSortingStrategy}>
   <ol className="mm-ncs-steps editable" aria-label={`Các bước của ${row.name}`}>
    {row.pipeline.map((step,index)=><CanvasStep key={step.id} step={step} index={index} count={row.pipeline.length} state={row.steps[step.id]??'pending'} busy={busy}
      draggedAt={draggedAt} missing={missing} onState={state=>setState(step,state)} onMove={delta=>move(index,index+delta)} onRemove={()=>remove(index)}
      onRename={label=>onChange({pipeline:pipeline.map((p,i)=>i===index?{...p,label}:p),steps:row.steps,text:`Đã đổi tên bước thành ${label}`})} onInsert={insert}/>)}
    <li className="mm-ncs-step-end"><Insert missing={missing} at={pipeline.length} last busy={busy} onInsert={insert}/></li>
   </ol>
  </SortableContext>
 </DndContext>;
}

function StartDate({row,onSave}:{row:Row;onSave:(value:string|null)=>Promise<boolean>}){
 const [draft,setDraft]=useState(row.startedOn??'');
 useEffect(()=>{setDraft(row.startedOn??'')},[row.startedOn]);
 const commit=async()=>{if(draft===(row.startedOn??''))return;if(!(await onSave(draft||null)))setDraft(row.startedOn??'')};
 return <label className="mm-ncs-date"><span>Bắt đầu NCS</span>
  <input type="date" value={draft} min="1990-01-01" onChange={e=>setDraft(e.target.value)} onBlur={()=>void commit()} onKeyDown={e=>{if(e.key==='Enter'){e.preventDefault();void commit()}}}/></label>;
}

/** The viewer's own row on top, then by start date, earliest first; people without a date last, in the lab's order. */
function ordered(rows:Row[]){
 const lab=new Map(rows.map((r,i)=>[r.memberId,i]));
 const byStart=(a:Row,b:Row)=>(a.startedOn??'9999').localeCompare(b.startedOn??'9999')||lab.get(a.memberId)!-lab.get(b.memberId)!;
 return [...rows.filter(r=>r.mine),...rows.filter(r=>!r.mine).sort(byStart)];
}

/** Each NCS keeps their own start date, their own steps and the state of each step (done, in progress, not done); admins can edit everyone's. */
export default function NcsProgress(){
 const [steps,setSteps]=useState<Step[]>([]),[rows,setRows]=useState<Row[]|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 const [undo,setUndo]=useState<{memberId:number;text:string;pipeline:Draft[];steps:Record<string,StepState>}|null>(null);
 const load=useCallback(async(keepMessage=false)=>{
  try{const d=await apiFetch('/api/ncs').then(readApiResponse);setSteps(d.steps);setRows(d.rows);if(!keepMessage)setError('')}
  catch(e){setError(e instanceof Error?e.message:'Không tải được dữ liệu nghiên cứu sinh.')}
 },[]);
 useEffect(()=>{void load()},[load]);
 useEffect(()=>{if(!undo)return;const timer=window.setTimeout(()=>setUndo(null),20000);return()=>window.clearTimeout(timer)},[undo]);
 /** Sends the whole record with the change applied; returns true when it was saved. */
 async function save(row:Row,change:Partial<Pick<Row,'startedOn'|'steps'>>&{pipeline?:Draft[]}){
  setBusy(true);setError('');
  try{
   const body={revision:row.revision,startedOn:row.startedOn,steps:row.steps,pipeline:plain(row.pipeline),...change};
   const next=await apiFetch(`/api/ncs/${row.memberId}`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(readApiResponse) as Row;
   setRows(list=>list&&list.map(r=>r.memberId===next.memberId?next:r));
   return true;
  }catch(e){
   const text=e instanceof Error?e.message:'Không lưu được.';setError(text);
   if(/Tải lại/.test(text))void load(true);   // the fresh data replaces the page, the message stays
   return false;
  }finally{setBusy(false)}
 }
 /** A change made on the canvas: saved at once, and the previous steps are kept so that it can be undone. */
 async function change(row:Row,{pipeline,steps:states,text}:Change){
  const before={pipeline:plain(row.pipeline),steps:row.steps};
  if(await save(row,{pipeline,steps:states}))setUndo(text?{memberId:row.memberId,text,...before}:null);
 }
 const isDefault=(row:Row)=>row.pipeline.map(s=>s.id).join()===steps.map(s=>s.id).join();
 return <section className="mm-ncs" aria-label="Nghiên cứu sinh">
  {error&&<p className="login-error" role="alert">{error}</p>}
  {rows===null&&!error&&<p role="status">Đang tải…</p>}
  {rows&&rows.length===0&&<p className="mm-empty">Chưa có dữ liệu.</p>}
  {rows&&rows.length>0&&<>
   <ul className="mm-ncs-list">{ordered(rows).map(row=>{
    return <li key={row.memberId} className={`mm-glass mm-ncs-row${row.mine?' mine':''}`} aria-current={row.mine?'true':undefined}>
     <div className="mm-ncs-who">
      <h2>{row.name}</h2>
      {row.editable?<StartDate row={row} onSave={value=>save(row,{startedOn:value})}/>
       :<small>{row.startedOn?`Bắt đầu ${viDate(row.startedOn)}`:'Chưa nhập ngày bắt đầu'}</small>}
      {row.startedOn&&<small>{elapsed(row.startedOn)}</small>}
      <div className="mm-ncs-bar" role="progressbar" aria-label={`Tiến độ của ${row.name}`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={row.percent}><span style={{width:`${row.percent}%`}}/></div>
      <span className="mm-ncs-count">{row.finished}/{row.total} bước · {row.percent}%</span>
      {row.editable&&!isDefault(row)&&<button type="button" className="mm-ncs-reset" disabled={busy} onClick={()=>void change(row,{pipeline:steps.map(({id,label})=>({id,label})),steps:row.steps,text:'Đã khôi phục 10 bước mặc định'})}>Khôi phục 10 bước mặc định</button>}
     </div>
     {row.editable
      ?<StepCanvas row={row} catalog={steps} busy={busy} onChange={c=>void change(row,c)}/>
      :<ol className="mm-ncs-steps" aria-label={`Các bước của ${row.name}`}>{row.pipeline.map(step=>{
        const state:Shown=row.steps[step.id]??'pending';
        return <li key={step.id} className={`mm-ncs-step ${state}`}>
         <span className="mm-ncs-chip" role="img" aria-label={`${step.label}: ${WORDS[state]}`}><span className="mm-ncs-name">{step.label}</span>{state==='done'&&<Check className="mm-ncs-tick" size={16} aria-hidden="true"/>}</span>
         {state==='doing'&&<span className="mm-ncs-tag">Đang thực hiện</span>}
        </li>;
       })}</ol>}
     {undo?.memberId===row.memberId&&<p className="mm-ncs-undo" role="status">{undo.text}. <button type="button" disabled={busy} onClick={()=>{const u=undo;setUndo(null);void save(row,{pipeline:u.pipeline,steps:u.steps})}}>Hoàn tác</button></p>}
     <Publications counts={row.publications}/>
    </li>;
   })}</ul>
  </>}
 </section>;
}
