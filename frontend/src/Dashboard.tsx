import {useCallback, useEffect, useMemo, useRef, useState} from 'react';
import {AnimatePresence, animate, motion, useReducedMotion} from 'framer-motion';
import {DndContext, KeyboardSensor, PointerSensor, closestCenter, useSensor, useSensors, type DragEndEvent} from '@dnd-kit/core';
import {SortableContext, arrayMove, sortableKeyboardCoordinates, useSortable, verticalListSortingStrategy} from '@dnd-kit/sortable';
import {CSS} from '@dnd-kit/utilities';
import {
  Activity, ArrowDownToLine, ArrowRight, Bell, BookOpen, BrainCircuit, CalendarDays, Check,
  CheckCircle2, ChevronDown, ChevronRight, CloudUpload, FileImage, FileText, FileUp, Folder,
  GripVertical, LayoutDashboard, LogOut, Menu, MoreHorizontal, PanelLeftClose, PieChart as PieIcon,
  RefreshCw, Search, SlidersHorizontal, Sparkles, Users, X,
} from 'lucide-react';
import {Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis} from 'recharts';
import {Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle} from '@/components/ui/sheet';
import AdminReportEditor from './AdminReportEditor';
import MemberReportEditor from './MemberReportEditor';
import MonthlyReports from './MonthlyReports';
import PaperActions from './PaperActions';
import {readApiResponse} from '@/lib/api';
import {apiFetch, apiUrl, appBase} from '@/lib/urls';
import {pathForView, viewFromPath, type AppView} from '@/lib/navigation';
import {categoryLabel, kpiReports, categories, inPeriod, members, normalize, participation, sampleReports, trend, uniqueWorks, type Period, type Report} from '@/lib/research';
import type {UserSession} from './main';

const PALETTE=['#00d4ff','#8b6cff','#c583f5','#35bcbc','#ffb86b','#7588fa'];
const iconMap: Record<string, typeof BookOpen> = {
  Paper: BookOpen,
  'Đề tài': Sparkles,
  NCS: Users,
  Seminar: BrainCircuit,
  'Giải thưởng': CheckCircle2,
  'Báo cáo tháng': CalendarDays,
  Khác: CalendarDays,
};
const labels={overview:'Tổng quan',reports:'Công trình',members:'Thành viên',monthly:'Khác',documents:'Tài liệu'} as const;
type View=AppView;
type SortKey='date'|'title'|'type'|'member'|'manual';
type Connection={memberPolicies?:{id:number;paused:boolean;pause:{from:string;until:string|null}|null}[];configured:boolean; reports:Report[]; mailbox:string; error?:string};
type Uploaded={id:string;name:string;period:string;mediaType:string;size?:number;createdAt?:string;done?:string;planned?:string;duplicate?:boolean;added?:boolean};
const currentPeriod=()=>new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Ho_Chi_Minh',year:'numeric',month:'2-digit'}).format(new Date());
const viDate=(date:string)=>{const [y,m,d]=date.split('-');return `${d}/${m}/${y}`};
const memberOf=(id:number|null)=>members.find(m=>m.id===id);
const isPending=(r:Report)=>r.approvalStatus!=='approved'&&r.confirmationStatus==='pending';
function statusOf(r:Report){if(r.type==='Báo cáo tháng')return 'Đã ghi nhận';if(r.issues.length||r.isValid===false)return 'Cần bổ sung';return isPending(r)?'Đang xử lý':'Đã ghi nhận'}
function Count({value,suffix=''}:{value:number;suffix?:string}){
 const [display,setDisplay]=useState(value),reduced=useReducedMotion();
 useEffect(()=>{if(reduced){setDisplay(value);return}const control=animate(0,value,{duration:.75,ease:'easeOut',onUpdate:v=>setDisplay(Math.round(v))});return()=>control.stop()},[value,reduced]);
 return <>{display.toLocaleString('vi-VN')}{suffix}</>;
}
function NeuralHero({goReports}:{goReports:()=>void}){
 const reduced=useReducedMotion();
 const nodes=[[10,60],[27,25],[32,72],[45,46],[57,18],[65,69],[82,34],[91,65]];
 const edges=[[0,1],[0,2],[1,3],[2,3],[3,4],[3,5],[4,6],[5,6],[5,7],[6,7]];
 return <section className="mm-hero" aria-label="Không gian nghiên cứu MMLab">
  <div className="mm-hero-copy"><span className="mm-hero-tag"><Sparkles size={14}/> MMLAB RESEARCH INTELLIGENCE</span>
   <h2>Nghiên cứu rõ ràng.<br/><span>Kết nối mọi kết quả.</span></h2>
   <p>Từ email chuyển tiếp đến công trình, thành viên và báo cáo tháng trong một không gian làm việc.</p>
   <button className="mm-hero-cta mm-ripple" onClick={goReports}>Xem báo cáo <ArrowRight size={17}/></button>
  </div>
  <div className="mm-neural" aria-hidden="true"><svg viewBox="0 0 100 100" preserveAspectRatio="none">
   {edges.map(([a,b],i)=><motion.line key={i} x1={nodes[a][0]} y1={nodes[a][1]} x2={nodes[b][0]} y2={nodes[b][1]} stroke="url(#nerve)" strokeWidth=".28" initial={{pathLength:0,opacity:0}} animate={{pathLength:1,opacity:.6}} transition={{delay:i*.09,duration:1.3}}/>)}
   <defs><linearGradient id="nerve"><stop stopColor="#00d4ff"/><stop offset="1" stopColor="#aa88ff"/></linearGradient></defs>
   {nodes.map(([x,y],i)=><motion.circle key={i} cx={x} cy={y} r={i===3?1.1:.7} fill="#59dfff" animate={reduced?{}:{opacity:[.4,1,.4]}} transition={{duration:2.2+i*.2,repeat:Infinity,delay:i*.17}}/>)}
   </svg><div className="mm-brain-holder"><motion.div className="mm-brain" animate={reduced?{}:{y:[0,-9,0],scale:[1,1.03,1]}} transition={{duration:4.5,repeat:Infinity,ease:'easeInOut'}}><BrainCircuit size={86} strokeWidth={1.05}/><span>AI · CV · NLP</span></motion.div></div></div>
  <div className="mm-glyphs" aria-hidden="true">{['A','I','N','L','P','C','V','0','1'].map((c,i)=><span key={i} style={{left:`${12+i*10}%`,animationDelay:`${i*.46}s`}}>{c}</span>)}</div>
 </section>;
}
function SketchAccent({reduced}:{reduced:boolean}){
 const draw={initial:{pathLength:0,opacity:0},animate:{pathLength:1,opacity:1}};
 return <svg className="mm-sketch-accent" viewBox="0 0 860 116" fill="none" aria-hidden="true" preserveAspectRatio="none">
  <motion.path d="M8 84 C130 75 220 94 353 78 S630 80 848 67" stroke="currentColor" strokeWidth="2" strokeLinecap="round" {...draw} transition={{duration:reduced?0:1.6,ease:'easeInOut'}}/>
  <motion.path d="M665 29 C687 5 733 5 758 30 C782 58 752 89 719 81 C678 74 677 49 704 39 C720 30 734 43 729 57 M718 11 L710 0 M763 24 L780 14 M769 66 L790 75" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" {...draw} transition={{duration:reduced?0:2.1,delay:reduced?0:.2}}/>
  <motion.path d="M48 33 C64 12 90 9 109 28 L120 41 M110 29 L119 17 M48 33 L37 23 M56 51 L41 64" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" {...draw} transition={{duration:reduced?0:1.7,delay:reduced?0:.4}}/>
 </svg>;
}
function ReportRow({report,open,edit,remove,move,canEdit,canDelete}:{report:Report;open:(r:Report)=>void;edit:(r:Report)=>void;remove:(r:Report)=>void;move:(id:string,delta:number)=>void;canEdit:boolean;canDelete:boolean}){
 const {attributes,listeners,setNodeRef,transform,transition,isDragging}=useSortable({id:report.id});
 const Status=statusOf(report),Icon=iconMap[report.type];
 return <tr ref={setNodeRef} className={`mm-report-row ${isDragging?'mm-row-ghost':''}`} style={{transform:CSS.Transform.toString(transform),transition}}>
  <td><div className="mm-member-cell"><button className="mm-drag-handle" aria-label={`Kéo sắp xếp ${report.title}`} aria-keyshortcuts="Alt+ArrowUp Alt+ArrowDown" title="Kéo hoặc dùng Alt + ↑/↓ để sắp xếp" {...attributes} {...listeners} onKeyUp={e=>{if(e.altKey&&(e.key==='ArrowUp'||e.key==='ArrowDown')){e.preventDefault();move(report.id,e.key==='ArrowUp'?-1:1)}}}><GripVertical size={18}/></button><span>{memberOf(report.memberId)?.name||report.memberIds.map(id=>memberOf(id)?.name).filter(Boolean).join(', ')||'Chưa gắn thành viên'}</span></div></td>
  <td><button className="mm-title-button" onClick={()=>open(report)}>{report.title}</button><span className="mm-table-sub">{report.venue||'MMLab'}</span></td>
  <td><span className="mm-type"><Icon size={14}/>{categoryLabel(report.type)}</span></td>
  <td><span className="mm-mono">{viDate(report.date)}</span>{report.source==='manual'&&<small className="mm-table-sub">Nhập thủ công · ngày kết quả</small>}</td>
  <td><span className={`mm-status ${Status==='Đang xử lý'?'pending':Status==='Cần bổ sung'?'attention':'ready'}`}><i/>{Status}</span></td>
  <td><div className="mm-row-buttons">{canEdit&&<button aria-label={`Sửa ${report.title}`} onClick={()=>edit(report)}>Sửa</button>}{canDelete&&<button aria-label={`Xóa ${report.title}`} onClick={()=>remove(report)}>Xóa</button>}{!canEdit&&!canDelete&&<span>Chỉ xem</span>}</div></td>
 </tr>;
}
function FileIcon({mediaType}:{mediaType:string}){return mediaType.startsWith('image/')?<FileImage size={21}/>:<FileText size={21}/>}

export default function Dashboard({onLogout,user}:{onLogout:()=>void;user:UserSession}){
 const [manualOpen,setManualOpen]=useState(false),[manualMember,setManualMember]=useState(user.memberId?String(user.memberId):''),[manualLink,setManualLink]=useState(''),[manualBusy,setManualBusy]=useState(false);
 async function createManualLink(){
  if(!manualMember||manualBusy)return;setManualBusy(true);setError('');
  try{const data=await apiFetch('/api/manual-links',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({memberId:Number(manualMember)})}).then(readApiResponse);setManualLink(data.link)}
  catch(e){setError(e instanceof Error?e.message:'Không tạo được link.')}finally{setManualBusy(false)}
 }
 const isAdmin=user.role==='admin';
 const canEdit=(r:Report)=>r.source!=='sample'&&(isAdmin||r.memberId===user.memberId||(r.type==='Báo cáo tháng'?r.memberId==null&&r.memberIds.length===1&&r.memberIds[0]===user.memberId:r.memberIds.includes(user.memberId||0)));
 const [view,setView]=useState<View>(()=>viewFromPath(window.location.pathname)),[mobileMenu,setMobileMenu]=useState(false);
 const [simpleMode,setSimpleMode]=useState(()=>{try{return localStorage.getItem('mmlab-display-mode')==='simple'}catch{return false}});
 const [lightsOff,setLightsOff]=useState(false),[switchImage,setSwitchImage]=useState(`${appBase}images/cong-tac.jpeg`);
 const switchButton=useRef<HTMLButtonElement>(null),restoreButton=useRef<HTMLButtonElement>(null);
 const [connection,setConnection]=useState<Connection>({configured:false,reports:[],mailbox:'mmlab@uit.edu.vn'});
 const [source,setSource]=useState<'gmail'|'sample'>('gmail');
 const [period,setPeriod]=useState<Period>('all'),[year,setYear]=useState(new Date().getFullYear()),[month,setMonth]=useState(new Date().getMonth()+1),[quarter,setQuarter]=useState(Math.ceil((new Date().getMonth()+1)/3));
 const [category,setCategory]=useState('all'),[member,setMember]=useState('all'),[status,setStatus]=useState('all');
 const [search,setSearch]=useState(''),[debounced,setDebounced]=useState('');
 const [sortKey,setSortKey]=useState<SortKey>('date'),[sortAsc,setSortAsc]=useState(false);
 const [order,setOrder]=useState<string[]>(()=>{try{return JSON.parse(localStorage.getItem('mmlab-row-order')||'[]')}catch{return []}});
 const [selected,setSelected]=useState<Report|null>(null),[editing,setEditing]=useState<Report|null>(null);
 const [files,setFiles]=useState<Uploaded[]>([]),[filePreview,setFilePreview]=useState<Uploaded|null>(null),[objectUrl,setObjectUrl]=useState('');
 const [selectedPeriod,setSelectedPeriod]=useState(currentPeriod());
 const [error,setError]=useState(''),[notice,setNotice]=useState(''),[busy,setBusy]=useState(false);
 const [dropFolder,setDropFolder]=useState(''),[justAdded,setJustAdded]=useState('');
 const [monthExpand,setMonthExpand]=useState(true),[showSettings,setShowSettings]=useState(false);
 const jsonInput=useRef<HTMLInputElement>(null),fileInput=useRef<HTMLInputElement>(null),dropPeriod=useRef(selectedPeriod);
 const background=useRef<HTMLDivElement>(null),reduced=useReducedMotion();
 const sensors=useSensors(useSensor(PointerSensor,{activationConstraint:{distance:6}}),useSensor(KeyboardSensor,{coordinateGetter:sortableKeyboardCoordinates}));
 const refresh=useCallback(async()=>{try{const r=await apiFetch('/api/reports');if(r.status===401){window.dispatchEvent(new Event('session-expired'));return}setConnection(await readApiResponse(r) as Connection)}catch(e){setError(e instanceof Error?e.message:'Không tải được dữ liệu.')}},[]);
 const refreshFiles=useCallback(async()=>{try{const r=await apiFetch('/api/monthly/uploads');if(r.ok)setFiles(await r.json() as Uploaded[])}catch{/* Keep the dashboard usable if file storage is not available. */}},[]);
 useEffect(()=>{void refresh();void refreshFiles();const timer=window.setInterval(refresh,10000);return()=>clearInterval(timer)},[refresh,refreshFiles]);
 useEffect(()=>{const timer=window.setTimeout(()=>setDebounced(search),230);return()=>clearTimeout(timer)},[search]);
 useEffect(()=>{localStorage.setItem('mmlab-row-order',JSON.stringify(order))},[order]);
 useEffect(()=>{try{localStorage.setItem('mmlab-display-mode',simpleMode?'simple':'default')}catch{/* Private browsing can disable storage. */}},[simpleMode]);
 useEffect(()=>{
  document.documentElement.dataset.mmMode=simpleMode?'simple':'default';
  return()=>{delete document.documentElement.dataset.mmMode};
 },[simpleMode]);
 useEffect(()=>{
  if(!lightsOff)return;
  restoreButton.current?.focus();
  const restore=(event:KeyboardEvent)=>{if(event.key==='Escape'){setLightsOff(false);switchButton.current?.focus()}};
  window.addEventListener('keydown',restore);
  return()=>window.removeEventListener('keydown',restore);
 },[lightsOff]);
 useEffect(()=>{
  const onPopState=()=>{setView(viewFromPath(window.location.pathname));setMobileMenu(false)};
  window.addEventListener('popstate',onPopState);
  if(window.location.pathname===import.meta.env.BASE_URL || window.location.pathname===import.meta.env.BASE_URL.replace(/\/$/,''))
   window.history.replaceState(null,'',pathForView('overview')+window.location.search+window.location.hash);
  return()=>window.removeEventListener('popstate',onPopState);
 },[]);
 useEffect(()=>{if(!filePreview||(!filePreview.mediaType.startsWith('image/')&&filePreview.mediaType!=='application/pdf'))return;
  let active=true,url='';apiFetch(`/api/monthly/uploads/${filePreview.id}`).then(readFileResponse).then(b=>{url=URL.createObjectURL(b);if(active)setObjectUrl(url);else URL.revokeObjectURL(url)}).catch(e=>setError(e.message));
  return()=>{active=false;if(url)URL.revokeObjectURL(url);setObjectUrl('')};
 },[filePreview]);
 const all=source==='sample'?sampleReports:connection.reports;
 const visible=useMemo(()=>all.filter(r=>inPeriod(r.date,period,year,month,quarter)&&(category==='all'||r.type===category)&&(member==='all'||r.memberIds.includes(Number(member)))&&(status==='all'||(status==='needs'?(r.issues.length>0||r.isValid===false):status==='pending'?isPending(r):statusOf(r)==='Đã ghi nhận'))&&normalize(`${r.title} ${r.venue} ${r.authors} ${r.memberIds.map(id=>memberOf(id)?.name).join(' ')}`).includes(normalize(debounced))),[all,period,year,month,quarter,category,member,status,debounced]);
 const sorted=useMemo(()=>[...visible].sort((a,b)=>{
  if(sortKey==='manual'){const ia=order.indexOf(a.id),ib=order.indexOf(b.id);return (ia<0?1e9:ia)-(ib<0?1e9:ib)||b.date.localeCompare(a.date)}
  const values={date:[a.date,b.date],title:[a.title,b.title],type:[a.type,b.type],member:[memberOf(a.memberId)?.name||'',memberOf(a.memberId)?.name||'']}[sortKey];
  return (sortAsc?1:-1)*values[0].localeCompare(values[1],'vi')||a.id.localeCompare(b.id)
 }),[visible,sortKey,sortAsc,order]);
 const eligible=kpiReports(visible),works=uniqueWorks(eligible),contributors=participation(visible),active=contributors.filter(m=>m.count>0);
 const paperCount=works.filter(r=>r.type==='Paper').length,projectCount=works.filter(r=>r.type==='Đề tài').length,monthlyCount=eligible.filter(r=>r.type==='Báo cáo tháng').length;
 const periodLabel=period==='all'?'Tất cả thời gian':period==='year'?`Năm ${year}`:period==='quarter'?`Quý ${quarter}/${year}`:`Tháng ${String(month).padStart(2,'0')}/${year}`;
 const chart=trend(eligible,period,year,month,quarter);
 const typeData=categories.map((name,i)=>({name,label:categoryLabel(name),value:works.filter(r=>r.type===name).length,fill:PALETTE[i]})).filter(x=>x.value);
 const recent=[...all].sort((a,b)=>b.date.localeCompare(a.date)).slice(0,5);
 const monthFolders=Array.from({length:12},(_,i)=>`${selectedPeriod.slice(0,4)}-${String(i+1).padStart(2,'0')}`);
 function clickSound(){
  try{
   const context=new AudioContext(),oscillator=context.createOscillator(),gain=context.createGain();
   oscillator.type='triangle';oscillator.frequency.setValueAtTime(180,context.currentTime);
   oscillator.frequency.exponentialRampToValueAtTime(65,context.currentTime+.13);
   gain.gain.setValueAtTime(.11,context.currentTime);gain.gain.exponentialRampToValueAtTime(.001,context.currentTime+.14);
   oscillator.connect(gain);gain.connect(context.destination);oscillator.start();oscillator.stop(context.currentTime+.15);
   oscillator.onended=()=>{void context.close()};
  }catch{/* The blackout works when the browser has no audio device. */}
 }
 function turnOffLights(){
  setLightsOff(true);
  const audio=new Audio(`${appBase}audio/tat-den.mp3`);
  audio.play().catch(clickSound);
 }
 function navigate(tab:View){
  const path=pathForView(tab);
  if(window.location.pathname!==path)window.history.pushState(null,'',path);
  setView(tab);setMobileMenu(false);
 }
 function changeSort(key:SortKey){setSortKey(key);setSortAsc(sortKey===key?!sortAsc:key==='title'||key==='type'||key==='member')}
 function applyOrder(ids:string[],from:number,to:number){if(from<0||to<0||from===to)return;const moved=arrayMove(ids,from,to);setOrder(previous=>[...moved,...previous.filter(id=>!ids.includes(id))]);setSortKey('manual');setNotice('Đã lưu thứ tự hiển thị trên trình duyệt này.')}
 function rowDragEnd(e:DragEndEvent){if(!e.over)return;const ids=sorted.map(r=>r.id);applyOrder(ids,ids.indexOf(String(e.active.id)),ids.indexOf(String(e.over.id)))}
 function moveRow(id:string,delta:number){const ids=sorted.map(r=>r.id),index=ids.indexOf(id);applyOrder(ids,index,index+delta)}
 async function remove(r:Report){if(r.source==='sample'||!window.confirm(`Xóa “${r.title}” khỏi dashboard?`))return;setBusy(true);try{const response=await apiFetch(`/api/reports/${r.id}`,{method:'DELETE',headers:{'Content-Type':'application/json'},body:JSON.stringify({revision:r.reportVersion||0})});const result=await readApiResponse(response);if(result.deleted!==true)throw Error('Server chưa xác nhận đã xóa.');setConnection(c=>({...c,reports:c.reports.filter(x=>x.id!==r.id)}));setSelected(null);setNotice('Đã xóa kết quả.')}catch(e){setError(e instanceof Error?e.message:'Không xóa được.')}finally{setBusy(false)}}
 function saved(r:Report){setConnection(c=>({...c,reports:c.reports.map(old=>old.id===r.id?r:old)}));setEditing(null);setSelected(null);setNotice('Đã lưu thay đổi.')}
 async function sync(){setBusy(true);try{await readApiResponse(await apiFetch('/api/gmail/sync',{method:'POST'}));setNotice('Đã yêu cầu cập nhật từ Gmail.')}catch(e){setError(e instanceof Error?e.message:'Không cập nhật được.')}finally{setBusy(false)}}
 async function importJson(file:File){setBusy(true);try{if(file.size>15*1024*1024)throw Error('File JSON quá lớn.');const response=await apiFetch('/api/reports/import',{method:'POST',headers:{'Content-Type':'application/json'},body:await file.text()});const result=await readApiResponse(response);await refresh();setSource('gmail');setNotice(result.duplicate?'File đã được nhập trước đó.':`Đã nhập ${result.imported} bản ghi.`)}catch(e){setError(e instanceof Error?e.message:'Không nhập được.')}finally{setBusy(false);if(jsonInput.current)jsonInput.current.value=''}}
 function downloadCsv(){const escape=(v:string)=>`"${(/^[=+@\-\t\r]/.test(v)?"'":"")+v.replaceAll('"','""')}"`;const rows=[['Date','Type','Title','Person','Authors','Venue','Ranking','Index'],...sorted.map(r=>[r.date,r.type,r.title,memberOf(r.memberId)?.name||'',r.authors,r.venue,r.ranking,r.index||''])];const blob=new Blob(['\ufeff'+rows.map(row=>row.map(escape).join(',')).join('\r\n')],{type:'text/csv'}),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=`mmlab-${periodLabel.replaceAll('/','-')}.csv`;a.click();setTimeout(()=>URL.revokeObjectURL(url),30000)}
 async function upload(file:File,periodKey=selectedPeriod){setBusy(true);setError('');try{
  if(file.size>10*1024*1024)throw Error('Mỗi file tối đa 10 MB.');
  if(!/\.(docx|pdf|png|jpe?g|gif|webp)$/i.test(file.name))throw Error('Hỗ trợ DOCX, PDF và ảnh PNG/JPG/GIF/WebP.');
  const result=await readApiResponse(await apiFetch(`/api/monthly/${periodKey}/upload`,{method:'POST',headers:{'X-File-Name':encodeURIComponent(file.name)},body:file})) as Uploaded;
  await refreshFiles();setSelectedPeriod(periodKey);setFilePreview(result);setJustAdded(periodKey);window.setTimeout(()=>setJustAdded(''),1600);
  setNotice(result.duplicate?'Tệp này đã có trong tháng.':result.added?`Đã thêm Đã/Sẽ vào báo cáo tháng ${periodKey}.`:'Đã lưu tài liệu vào thư mục tháng.');
 }catch(e){setError(e instanceof Error?e.message:'Không tải được tài liệu.')}finally{setBusy(false);if(fileInput.current)fileInput.current.value=''}}
 async function openStored(f:Uploaded){try{setFilePreview(await readApiResponse(await apiFetch(`/api/monthly/uploads/${f.id}/preview`)) as Uploaded)}catch(e){setError(e instanceof Error?e.message:'Không xem trước được tài liệu.')}}
 function chooseFile(periodKey:string){dropPeriod.current=periodKey;fileInput.current?.click()}
 function handleDrop(e:React.DragEvent,periodKey:string){e.preventDefault();setDropFolder('');const file=e.dataTransfer.files[0];if(file)void upload(file,periodKey)}
 function onParallax(e:React.PointerEvent){if(reduced||!background.current)return;const x=e.clientX/window.innerWidth-.5,y=e.clientY/window.innerHeight-.5;background.current.style.setProperty('--px',`${x*18}px`);background.current.style.setProperty('--py',`${y*18}px`)}
 const filterPanel=<div className="mm-filters"><div className="mm-periods" role="group" aria-label="Kỳ báo cáo">{([['month','Tháng'],['quarter','Quý'],['year','Năm'],['all','Tất cả']] as const).map(([k,label])=><button key={k} className={period===k?'active':''} aria-pressed={period===k} onClick={()=>setPeriod(k)}>{label}</button>)}</div>
  {period!=='all'&&<select aria-label="Năm" value={year} onChange={e=>setYear(+e.target.value)}>{[...new Set([new Date().getFullYear(),2026,...all.map(r=>+r.date.slice(0,4))])].sort((a,b)=>b-a).map(y=><option key={y}>{y}</option>)}</select>}
  {period==='month'&&<select aria-label="Tháng" value={month} onChange={e=>setMonth(+e.target.value)}>{Array.from({length:12},(_,i)=><option key={i} value={i+1}>Tháng {i+1}</option>)}</select>}
  {period==='quarter'&&<select aria-label="Quý" value={quarter} onChange={e=>setQuarter(+e.target.value)}>{[1,2,3,4].map(q=><option key={q} value={q}>Quý {q}</option>)}</select>}
  <span className="mm-filter-spacer"/><select aria-label="Lọc loại báo cáo" value={category} onChange={e=>setCategory(e.target.value)}><option value="all">Tất cả loại</option>{categories.map(c=><option key={c} value={c}>{categoryLabel(c)}</option>)}</select>
  <select aria-label="Lọc thành viên" value={member} onChange={e=>setMember(e.target.value)}><option value="all">Tất cả thành viên</option>{members.map(m=><option value={m.id} key={m.id}>{m.name}</option>)}</select>
  {view==='reports'&&<select aria-label="Lọc trạng thái" value={status} onChange={e=>setStatus(e.target.value)}><option value="all">Tất cả trạng thái</option><option value="ready">Đã ghi nhận</option><option value="needs">Cần bổ sung</option><option value="pending">Đang xử lý</option></select>}</div>;
 const reportTable=<section className="mm-glass mm-table-panel"><div className="mm-panel-title"><div><h2>Danh sách công trình <span>{sorted.length}</span></h2><p>Kéo biểu tượng ở mỗi hàng để sắp xếp. Nhấn tiêu đề cột để sắp xếp tự động.</p></div><div className="mm-search"><Search size={17}/><input aria-label="Tìm báo cáo" placeholder="Tìm công trình, tác giả, nơi công bố…" value={search} onChange={e=>setSearch(e.target.value)}/></div></div>
  <div className="mm-table-scroll"><DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={rowDragEnd}><table className="mm-table"><thead><tr>{([['member','Thành viên'],['title','Công trình / hoạt động'],['type','Loại'],['date','Ngày nhận']] as const).map(([key,label])=><th key={key} aria-sort={sortKey===key?(sortAsc?'ascending':'descending'):'none'}><button onClick={()=>changeSort(key)}>{label}<ChevronDown size={13}/></button></th>)}<th>Trạng thái</th><th>Thao tác</th></tr></thead><SortableContext items={sorted.map(r=>r.id)} strategy={verticalListSortingStrategy}><tbody>{sorted.map(r=><ReportRow key={r.id} report={r} open={setSelected} edit={setEditing} remove={(r: Report) => void remove(r)} move={moveRow} canEdit={canEdit(r)} canDelete={isAdmin&&r.source!=='sample'}/>)}</tbody></SortableContext></table></DndContext></div>
  {!sorted.length&&<div className="mm-empty"><Search size={28}/><p>Chưa có báo cáo phù hợp. Thử đổi bộ lọc hoặc kỳ thống kê.</p>{source==='gmail'&&<button onClick={()=>setSource('sample')}>Xem dữ liệu mẫu</button>}</div>}
 </section>;
 const folderTree=<div className="mm-folders"><div className="mm-folder-heading"><button aria-expanded={monthExpand} onClick={()=>setMonthExpand(!monthExpand)}><ChevronRight className={monthExpand?'expanded':''} size={17}/> Báo cáo tháng {selectedPeriod.slice(0,4)}</button><span>{files.filter(f=>f.period.startsWith(selectedPeriod.slice(0,4))).length} tệp</span></div>
  {monthExpand&&<div className="mm-folder-list">{monthFolders.map(key=><button key={key} className={`mm-month-folder ${selectedPeriod===key?'selected':''} ${dropFolder===key?'dragover':''} ${justAdded===key?'received':''}`} onClick={()=>{setSelectedPeriod(key);navigate('monthly')}} onDragOver={e=>{if(isAdmin){e.preventDefault();setDropFolder(key)}}} onDragLeave={()=>setDropFolder('')} onDrop={e=>{if(isAdmin)handleDrop(e,key)}} aria-label={`Báo cáo tháng ${key.slice(5)}/${key.slice(0,4)}. Kéo file vào hoặc nhấn để xem`}>
   {justAdded===key?<CheckCircle2 size={18}/>:<Folder size={18}/>}<span>Báo cáo tháng {key.slice(5)}</span><small>{files.filter(f=>f.period===key).length}</small></button>)}</div>}
 </div>;
 const dropZone=<button type="button" className={`mm-upload ${dropFolder==='library'?'dragover':''}`} onClick={()=>chooseFile(selectedPeriod)} onDragOver={e=>{e.preventDefault();setDropFolder('library')}} onDragLeave={()=>setDropFolder('')} onDrop={e=>handleDrop(e,selectedPeriod)}>
  <span className="mm-upload-icon"><CloudUpload size={32}/></span><strong>Kéo tài liệu vào đây</strong><small>DOCX tạo nội dung Đã/Sẽ · PDF và ảnh lưu làm tài liệu tháng {selectedPeriod.slice(5)}/{selectedPeriod.slice(0,4)}</small><span className="mm-upload-button">Chọn tệp <ArrowRight size={14}/></span></button>;
 return <div className={`mm-shell ${simpleMode?'mm-simple':''}`} onPointerMove={simpleMode?undefined:onParallax}>{!simpleMode&&<div ref={background} className="mm-atmosphere" aria-hidden="true"><i/><i/><i/><i/><i/><span/><span/><span/></div>}
  <aside className={`mm-sidebar ${mobileMenu?'open':''}`}><div className="mm-logo"><div className="mm-logo-mark"><BrainCircuit size={24}/></div><div><strong>MMLab<span>.</span></strong><small>REPORT MANAGEMENT</small></div><button className="mm-close-menu" aria-label="Đóng menu" onClick={()=>setMobileMenu(false)}><X size={20}/></button></div>
   <p className="mm-nav-label">KHÔNG GIAN LÀM VIỆC</p><nav aria-label="Điều hướng chính">{([{id:'overview',icon:LayoutDashboard},{id:'reports',icon:BookOpen},{id:'members',icon:Users},{id:'monthly',icon:CalendarDays},{id:'documents',icon:Folder}] as const).map(({id,icon:Icon})=><button key={id} className={`mm-nav-link ${view===id?'active':''}`} aria-current={view===id?'page':undefined} onClick={()=>navigate(id)}><Icon size={18}/>{labels[id]}{id==='reports'&&<span>{all.length}</span>}</button>)}</nav>
   <div className="mm-sidebar-bottom"><div className="mm-small-orbit"><span/><span/><span/><BrainCircuit size={24}/></div><strong>Khám phá từ dữ liệu</strong><p>Kết nối nghiên cứu, con người và kế hoạch của MMLab.</p><div className="mm-sidebar-foot">UIT · MULTIMEDIA COMMUNICATIONS LAB</div></div>
  </aside>
  {mobileMenu&&<button className="mm-mobile-scrim" aria-label="Đóng menu" onClick={()=>setMobileMenu(false)}/>}
  <div className="mm-main"><header className="mm-topbar"><button className="mm-hamburger" aria-label="Mở menu" onClick={()=>setMobileMenu(true)}><Menu size={22}/></button><div className="mm-crumb">MMLab <ChevronRight size={14}/> <span>{labels[view]}</span></div><div className="mm-top-actions"><button ref={switchButton} className="mm-light-switch" type="button" aria-label="Chế độ tối" title="Chế độ tối  " onClick={turnOffLights}><img src={switchImage} alt="" onError={()=>setSwitchImage(`${appBase}images/cong-tac.svg`)}/></button><button className="mm-mode-switch" type="button" role="switch" aria-checked={simpleMode} aria-label="Simple mode" onClick={()=>setSimpleMode(value=>!value)}><span className="mm-mode-track"><i/></span><span>{simpleMode?'Simple mode':'Default mode'}</span></button><span className="mm-live"><i/> MMLAB LIVE</span><button title="Tải dữ liệu" aria-label="Tải dữ liệu" onClick={()=>void refresh()}><RefreshCw size={18}/></button><button title="Đăng xuất" aria-label="Đăng xuất" onClick={onLogout}><LogOut size={18}/></button><span className="mm-admin-avatar" title={user.name||user.username}>{isAdmin?"AD":user.username.slice(0,2).toUpperCase()}</span></div></header>
   <main className="mm-content"><AnimatePresence mode="wait"><motion.div key={view} initial={{opacity:0,x:20}} animate={{opacity:1,x:0}} exit={{opacity:0,x:-16}} transition={{duration:reduced?0:.26}}>
    <div className="mm-page-heading">{simpleMode&&<SketchAccent key={view} reduced={!!reduced}/>} <div><span className="mm-eyebrow"><Sparkles size={14}/> MULTIMEDIA COMMUNICATIONS LAB</span><h1>{labels[view]}<span className="mm-gradient-dot">.</span></h1><p>{view==='overview'?'Tổng hợp nghiên cứu và hoạt động của phòng lab.':view==='reports'?'Tra cứu, sắp xếp và quản lý các kết quả đã ghi nhận.':view==='members'?'12 thành viên chính thức và các công trình tham gia.':view==='monthly'?'Đã và Sẽ trong một bản nháp, xuất hai bản Word theo mẫu.':'Kéo thả tài liệu theo tháng để xây dựng báo cáo.'}</p></div><div className="mm-heading-actions"><button className="mm-outline" onClick={()=>setManualOpen(true)}><FileText size={16}/> Nhập công trình</button><button className="mm-outline mm-ripple" onClick={downloadCsv} disabled={!sorted.length}><ArrowDownToLine size={16}/> Xuất CSV</button>{isAdmin&&<button className="mm-primary mm-ripple" onClick={()=>navigate('monthly')}><FileText size={16}/> Tạo báo cáo</button>}</div></div>
    {error&&<div className="mm-alert error" role="alert">{error}<button aria-label="Đóng lỗi" onClick={()=>setError('')}><X size={16}/></button></div>}
    {notice&&<div className="mm-alert" role="status"><Check size={17}/>{notice}<button aria-label="Đóng thông báo" onClick={()=>setNotice('')}><X size={16}/></button></div>}
    {view==='overview'&&<>
     {!simpleMode&&<NeuralHero goReports={()=>navigate('reports')}/>}
     {filterPanel}
     <motion.section className="mm-stats" initial="hidden" animate="show" variants={{show:{transition:{staggerChildren:reduced?0:.1}}}} aria-label="Thống kê tổng quan">
      {[[BookOpen,'Bài báo',paperCount,'Công trình duy nhất'],[Sparkles,'Đề tài',projectCount,'Nghiên cứu và nghiệm thu'],[Users,'Thành viên',active.length,'Trong 12 thành viên'],[CalendarDays,'Khác',monthlyCount,'Theo ngày nhận Gmail']].map(([Icon,label,count,caption],i)=>{const I=Icon as typeof BookOpen;return <motion.button variants={{hidden:{opacity:0,x:-18},show:{opacity:1,x:0}}} transition={{duration:.35}} className="mm-glass mm-stat" key={String(label)} onClick={()=>{if(i===2)navigate('members');else {setCategory(i===0?'Paper':i===1?'Đề tài':i===3?'Báo cáo tháng':'all');navigate('reports')}}}><span className="mm-stat-icon"><I size={20}/></span><small>{String(label)}</small><strong><Count value={Number(count)}/></strong><span className="mm-stat-caption">{String(caption)}</span><span className="mm-stat-trend"><ArrowRight size={15}/></span></motion.button>})}
     </motion.section>
     <div className="mm-chart-grid"><section className="mm-glass mm-chart-card"><div className="mm-panel-title"><div><span className="mm-kicker">PHÂN TÍCH</span><h2>Xu hướng hoạt động</h2></div><span className="mm-muted">{periodLabel}</span></div><div className="mm-chart" role="img" aria-label={`Biểu đồ: ${visible.length} bản ghi, ${works.length} công trình`}><ResponsiveContainer width="100%" height="100%" minWidth={1} minHeight={1}><BarChart data={chart} margin={{top:12,right:8,bottom:5,left:-25}}><CartesianGrid stroke="#ffffff12" strokeDasharray="3 6" vertical={false}/><XAxis dataKey="label" stroke="#93a7c4" tickLine={false} axisLine={false} fontSize={11} interval={period==='month'?4:0}/><YAxis stroke="#93a7c4" tickLine={false} axisLine={false} allowDecimals={false} fontSize={11}/><Tooltip contentStyle={{background:'#232544',border:'1px solid #ffffff25',borderRadius:12,color:'#fff'}}/><Bar dataKey="reports" name="Bản ghi" fill="#667eea" radius={[5,5,0,0]} animationDuration={800}/><Bar dataKey="works" name="Công trình" fill="#00d4ff" radius={[5,5,0,0]} animationDuration={1000}/></BarChart></ResponsiveContainer></div><div className="mm-chart-legend"><span><i style={{background:'#667eea'}}/> Bản ghi</span><span><i style={{background:'#00d4ff'}}/> Công trình</span></div></section>
      <section className="mm-glass mm-chart-card"><div className="mm-panel-title"><div><span className="mm-kicker">TỔNG QUAN</span><h2>Loại báo cáo</h2></div><PieIcon size={19}/></div><div className="mm-donut"><ResponsiveContainer width="100%" height="100%" minWidth={1} minHeight={1}><PieChart><Pie data={typeData.length?typeData:[{name:'Chưa có',value:1,fill:'#3b4161'}]} dataKey="value" nameKey="label" cx="50%" cy="50%" innerRadius="61%" outerRadius="81%" stroke="none" paddingAngle={typeData.length?3:0} animationDuration={900}>{(typeData.length?typeData:[{fill:'#3b4161'}]).map((v,i)=><Cell key={i} fill={v.fill}/>)}</Pie><Tooltip contentStyle={{background:'#232544',border:'1px solid #ffffff25',borderRadius:12,color:'#fff'}}/></PieChart></ResponsiveContainer><div className="mm-donut-center"><strong><Count value={works.length}/></strong><span>kết quả</span></div></div><div className="mm-type-legend">{typeData.map(x=><button key={x.name} onClick={()=>{setCategory(x.name);navigate('reports')}}><i style={{background:x.fill}}/>{x.label}<b>{x.value}</b></button>)}</div></section></div>
     <div className="mm-bottom-grid"><section className="mm-glass mm-activity"><div className="mm-panel-title"><div><span className="mm-kicker">MỚI NHẤT</span><h2>Hoạt động gần đây</h2></div><button onClick={()=>navigate('reports')}>Xem tất cả <ArrowRight size={15}/></button></div>{recent.length?recent.map((r,i)=>{const I=iconMap[r.type];return <motion.button key={r.id} className="mm-activity-row" initial={{opacity:0,x:-14}} animate={{opacity:1,x:0}} transition={{delay:i*.09}} onClick={()=>setSelected(r)}><span className="mm-activity-icon"><I size={17}/></span><span><strong>{r.title}</strong><small>{categoryLabel(r.type)} · {viDate(r.date)}</small></span><ChevronRight size={16}/></motion.button>}):<div className="mm-empty">Chưa có hoạt động. Xem dữ liệu mẫu hoặc đồng bộ Gmail.</div>}</section>
      <section className="mm-glass mm-quick"><span className="mm-kicker">THAO TÁC NHANH</span><h2>Tiếp tục công việc</h2><button className="mm-ripple" onClick={()=>navigate('monthly')}><span><FileText size={19}/></span><div><strong>{isAdmin?'Chuẩn bị báo cáo tháng':'Xem báo cáo tháng'}</strong><small>Bản thảo luận và nộp trường</small></div><ArrowRight size={18}/></button><button className="mm-ripple" onClick={()=>navigate('documents')}><span><FileUp size={19}/></span><div><strong>{isAdmin?'Thêm tài liệu':'Xem tài liệu'}</strong><small>{isAdmin?'Kéo Word vào thư mục tháng':'Tài liệu của phòng lab'}</small></div><ArrowRight size={18}/></button>{isAdmin&&<button className="mm-ripple" onClick={()=>jsonInput.current?.click()}><span><CloudUpload size={19}/></span><div><strong>Nhập dữ liệu</strong><small>File JSON xuất từ hệ thống</small></div><ArrowRight size={18}/></button>}</section></div>
    </>}
    {view==='reports'&&<>{filterPanel}<div className="mm-results"><span>{periodLabel} · {visible.length} bản ghi</span><div className="mm-view-switch"><button className={source==='gmail'?'active':''} onClick={()=>setSource('gmail')}>Dữ liệu lab</button><button className={source==='sample'?'active':''} onClick={()=>setSource('sample')}>Dữ liệu mẫu</button></div></div>{reportTable}</>}
    {view==='members'&&<>{filterPanel}<div className="mm-member-grid">{contributors.map((m,i)=><motion.button key={m.id} className="mm-glass mm-member" initial={{opacity:0,x:-14}} animate={{opacity:1,x:0}} transition={{delay:reduced?0:i*.045}} onClick={()=>{setMember(String(m.id));navigate('reports')}}><span className="mm-member-avatar">{m.initials}</span><span><strong>{m.name}</strong><small>{m.email}</small>{connection.memberPolicies?.find(p=>p.id===m.id)?.paused&&<small className="mm-paused">Tạm vắng · tạm dừng KPI và email</small>}</span><span className="mm-member-count"><Count value={m.count}/><small>kết quả</small></span></motion.button>)}</div></>}
    {view==='monthly'&&<div className="mm-document-layout"><section className="mm-glass mm-folder-panel"><div className="mm-panel-title"><div><span className="mm-kicker">THƯ MỤC</span><h2>Báo cáo theo tháng</h2></div></div>{folderTree}<p className="mm-folder-hint">{isAdmin?'Kéo DOCX vào tháng tương ứng để thêm nội dung Đã/Sẽ.':'Chọn tháng để xem báo cáo đã tổng hợp.'}</p>{isAdmin&&<button className="mm-outline mm-choose" onClick={()=>chooseFile(selectedPeriod)}><FileUp size={16}/> Thêm vào tháng {selectedPeriod.slice(5)}</button>}</section><section className="mm-glass mm-monthly-wrap"><MonthlyReports key={selectedPeriod} initialPeriod={selectedPeriod} readOnly={!isAdmin}/></section></div>}
    {view==='documents'&&<><div className="mm-doc-top"><label>Năm thư mục <select value={selectedPeriod.slice(0,4)} onChange={e=>setSelectedPeriod(`${e.target.value}-${selectedPeriod.slice(5)}`)}>{[...new Set([2026,new Date().getFullYear(),...files.map(f=>+f.period.slice(0,4))])].sort((a,b)=>b-a).map(y=><option key={y}>{y}</option>)}</select></label><label>Tháng đang chọn <input type="month" value={selectedPeriod} onChange={e=>setSelectedPeriod(e.target.value||selectedPeriod)}/></label></div><div className="mm-document-layout"><section className="mm-glass mm-folder-panel">{folderTree}</section><div>{isAdmin&&dropZone}<div className="mm-file-grid">{files.filter(f=>f.period===selectedPeriod).map(f=><button key={f.id} className="mm-glass mm-file-card" onClick={()=>void openStored(f)}><span className="mm-file-icon"><FileIcon mediaType={f.mediaType}/></span><strong>{f.name}</strong><small>{f.mediaType.includes('wordprocessingml')?'Word':f.mediaType==='application/pdf'?'PDF':'Ảnh'} · {f.size?`${(f.size/1024).toFixed(0)} KB`:'Đã lưu'}</small><span>Xem trước <ArrowRight size={14}/></span></button>)}</div>{!files.some(f=>f.period===selectedPeriod)&&<div className="mm-no-files">Chưa có tài liệu trong tháng này.</div>}</div></div></>}
    {isAdmin&&<details className="mm-settings" open={showSettings} onToggle={e=>setShowSettings((e.target as HTMLDetailsElement).open)}><summary><SlidersHorizontal size={16}/> Dữ liệu & cập nhật</summary><div><p>Dữ liệu Gmail được tải tự động khi trang mở. Bạn có thể cập nhật thủ công hoặc nhập bản JSON.</p><button className="mm-outline" onClick={()=>void sync()} disabled={busy||!connection.configured}><RefreshCw size={15}/> Cập nhật Gmail</button><button className="mm-outline" onClick={()=>jsonInput.current?.click()} disabled={busy}><CloudUpload size={15}/> Nhập JSON</button></div></details>}
    <footer className="mm-footer">MMLab · Trường Đại học Công nghệ Thông tin <span>Research Management System</span></footer>
   </motion.div></AnimatePresence></main></div>
   {isAdmin&&<input ref={jsonInput} type="file" accept=".json,application/json" hidden onChange={e=>{const f=e.target.files?.[0];if(f)void importJson(f)}}/>}
   {isAdmin&&<input ref={fileInput} type="file" accept=".docx,.pdf,.png,.jpg,.jpeg,.gif,.webp" hidden onChange={e=>{const f=e.target.files?.[0];if(f)void upload(f,dropPeriod.current)}}/>}
   <Sheet open={manualOpen} onOpenChange={setManualOpen}><SheetContent className="mm-sheet"><SheetHeader><SheetTitle>Nhập công trình không có email</SheetTitle><SheetDescription>Tạo link riêng có hiệu lực 30 ngày. Người nhận mở link và nhập từng bài, không cần đăng nhập.</SheetDescription></SheetHeader><div className="mm-sheet-body manual-link-form"><label>Thành viên<select aria-label="Thành viên nhận link" value={manualMember} disabled={!isAdmin||manualBusy} onChange={e=>{setManualMember(e.target.value);setManualLink('')}}><option value="">Chọn thành viên</option>{members.filter(m=>!connection.memberPolicies?.find(p=>p.id===m.id)?.paused&&(isAdmin||m.id===user.memberId)).map(m=><option key={m.id} value={m.id}>{m.name}</option>)}</select></label><button className="mm-primary" disabled={!manualMember||manualBusy} onClick={()=>void createManualLink()}>{manualBusy?'Đang tạo…':'Tạo link nhập công trình'}</button>{manualLink&&<><label>Link cá nhân<input aria-label="Link nhập công trình" readOnly value={manualLink} onFocus={e=>e.currentTarget.select()}/></label><div className="mm-sheet-actions"><button onClick={()=>void navigator.clipboard.writeText(manualLink).then(()=>setNotice('Đã sao chép link.')).catch(()=>setError('Hãy chọn và sao chép link trong ô bên trên.'))}>Sao chép link</button><a href={manualLink} target="_blank" rel="noopener noreferrer">Mở form</a></div><p>Gửi riêng link này cho đúng thành viên. Link chỉ cho phép thêm công trình do thành viên đó tham gia.</p></>}{error&&<p role="alert">{error}</p>}</div></SheetContent></Sheet>
   <Sheet open={!!selected} onOpenChange={open=>!open&&setSelected(null)}><SheetContent className="mm-sheet"><SheetHeader><SheetTitle>{selected?.title}</SheetTitle><SheetDescription>{selected&&`${categoryLabel(selected.type)} · ${viDate(selected.date)}`}</SheetDescription></SheetHeader>{selected&&<div className="mm-sheet-body"><p><strong>Người phụ trách:</strong> {memberOf(selected.memberId)?.name||'Chưa xác định'}</p><p><strong>Venue:</strong> {selected.venue||'—'}</p><p><strong>Role / Ranking:</strong> {selected.role||'—'} / {selected.ranking||'—'}</p>{selected.type==='Báo cáo tháng'&&<><h3>Công việc ĐÃ thực hiện</h3>{selected.monthlyTasks?.done?.map((t,i)=><p key={i}>{t.content}</p>)}<h3>Công việc SẼ thực hiện</h3>{selected.monthlyTasks?.planned?.map((t,i)=><p key={i}>{t}</p>)}</>}{isAdmin&&selected.type==='Paper'&&<PaperActions report={selected} onChanged={r=>{setSelected(r);setConnection(c=>({...c,reports:c.reports.map(x=>x.id===r.id?r:x)}))}}/>}{canEdit(selected)&&<div className="mm-sheet-actions"><button onClick={()=>{setEditing(selected);setSelected(null)}}>Sửa</button>{isAdmin&&<button onClick={()=>void remove(selected)}>Xóa</button>}</div>}{selected.issues.length>0&&<div className="mm-alert error">{selected.issues.join('; ')}</div>}</div>}</SheetContent></Sheet>
   {editing&&(isAdmin?<AdminReportEditor key={editing.id} report={editing} onClose={()=>setEditing(null)} onSaved={saved}/>:<MemberReportEditor key={editing.id} report={editing} onClose={()=>setEditing(null)} onSaved={saved}/>)}
   {lightsOff&&<div className="mm-blackout" role="dialog" aria-modal="true" aria-label="Chế độ tối" onClick={()=>{setLightsOff(false);switchButton.current?.focus()}}><button ref={restoreButton} type="button" aria-label="Bật đèn" onClick={event=>{event.stopPropagation();setLightsOff(false);switchButton.current?.focus()}}>Bật đèn · Esc</button></div>}
   <Sheet open={!!filePreview} onOpenChange={open=>!open&&setFilePreview(null)}><SheetContent className="mm-sheet mm-file-preview"><SheetHeader><SheetTitle className="mm-preview-title"><FileIcon mediaType={filePreview?.mediaType||''}/>{filePreview?.name||'Tài liệu'}</SheetTitle><SheetDescription>Thư mục tháng {filePreview?.period?.slice(5)}/{filePreview?.period?.slice(0,4)}</SheetDescription></SheetHeader>{filePreview&&<div className="mm-sheet-body"><div className="mm-preview-state"><CheckCircle2 size={22}/>{filePreview.duplicate?'Tệp đã có trong tháng.':filePreview.added?'Đã cập nhật bản nháp tháng.':'Đã lưu tài liệu.'}</div>{filePreview.mediaType.includes('wordprocessingml')?<><h3>Đã thực hiện</h3><pre>{filePreview.done||'Không có mục Đã trong tài liệu.'}</pre><h3>Sẽ thực hiện</h3><pre>{filePreview.planned||'Không có mục Sẽ trong tài liệu.'}</pre>{isAdmin&&<p>Nội dung được bổ sung vào báo cáo tháng khi kéo file vào. Bạn có thể sửa ở trang Báo cáo tháng.</p>}</>:objectUrl&&(filePreview.mediaType.startsWith('image/')?<img className="mm-image-preview" src={objectUrl} alt={`Xem trước ${filePreview.name}`}/>:<iframe className="mm-pdf-preview" src={objectUrl} title={`Xem trước ${filePreview.name}`}/>)}<div className="mm-sheet-actions"><button onClick={()=>{setSelectedPeriod(filePreview.period);setFilePreview(null);navigate('monthly')}}>Mở báo cáo tháng</button><a href={apiUrl(`/api/monthly/uploads/${filePreview.id}`)} download>Tải tệp gốc</a></div></div>}</SheetContent></Sheet>
  </div>;
}
async function readFileResponse(r:Response){if(!r.ok)throw Error('Không thể xem trước tài liệu.');return r.blob()}