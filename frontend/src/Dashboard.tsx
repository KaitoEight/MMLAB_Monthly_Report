import {useCallback, useEffect, useMemo, useRef, useState} from 'react';
import {DndContext, KeyboardSensor, PointerSensor, closestCenter, useSensor, useSensors, type DragEndEvent} from '@dnd-kit/core';
import {SortableContext, arrayMove, sortableKeyboardCoordinates, useSortable, verticalListSortingStrategy} from '@dnd-kit/sortable';
import {CSS} from '@dnd-kit/utilities';
import {
  ArrowDownToLine, ArrowRight, BookOpen, BrainCircuit, CalendarDays, Check, CheckCircle2, ChevronDown, ChevronRight, CloudUpload, FileImage, FileText, Database, FileUp, Files, Folder, FolderCheck, GraduationCap, GripVertical, Clock, LogOut, SlidersHorizontal, Menu, RefreshCw, Search, Sparkles, UserCog, Users, X
} from 'lucide-react';
import {DropdownMenu} from 'radix-ui';
import {Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle} from '@/components/ui/sheet';
import AdminReportEditor from './AdminReportEditor';
import MemberReportEditor from './MemberReportEditor';
import MemberManager from './MemberManager';
import NcsProgress from './NcsProgress';
import ConfigPage from './ConfigPage';
import MonthlyReports from './MonthlyReports';
import Logo from './Logo';
import PaperActions from './PaperActions';
import PaperInsights from './PaperInsights';
import {readApiResponse} from '@/lib/api';
import {apiFetch, apiUrl, appBase} from '@/lib/urls';
import {pathForView, viewFromPath, type AppView} from '@/lib/navigation';
import DeletedMails from '@/DeletedMails';
import DuplicateMails,{type DuplicateChoice,type DuplicatePair} from '@/DuplicateMails';
import BulkImport from '@/BulkImport';
import AttendanceForm from '@/AttendanceForm';
import {displayVenue, workKey, reportGroups, publicationKind, categoryLabel, kpiReports, categories, deleter, inRange, members, monthLabel, normalize, participation, setMembers, uniqueWorks, viDate, type MonthRange, type Report} from '@/lib/research';
import type {UserSession} from './main';

const iconMap: Record<string, typeof BookOpen> = {
  Paper: BookOpen,
  'Đề tài': Sparkles,
  NCS: Users,
  Seminar: BrainCircuit,
  'Giải thưởng': CheckCircle2,
  'Báo cáo tháng': CalendarDays,
  Khác: CalendarDays,
};
const labels={reports:'Quản lý KPI',members:'Thành viên',monthly:'Nộp báo cáo',ncs:'Nghiên cứu sinh',data:'Quản lý dữ liệu nhập',attendance:'Giải trình chấm công',config:'Cấu hình'} as const;
// The heading says what the page is; the menu entry beside it stays short.
const titles:Partial<Record<keyof typeof labels,string>>={monthly:'Nộp báo cáo tháng'};
type View=AppView;
type SortKey='date'|'title'|'type'|'member'|'manual'|'authors'|'venue'|'ranking'|'index'|'role'|'status';
type Connection={memberPolicies?:{id:number;paused:boolean;pause:{from:string;until:string|null}|null}[];configured:boolean; reports:Report[]; mailbox:string; error?:string; duplicatesPending?:number};
type Uploaded={id:string;name:string;period:string;mediaType:string;size?:number;createdAt?:string;done?:string;planned?:string;duplicate?:boolean;added?:boolean};
const currentPeriod=()=>new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Ho_Chi_Minh',year:'numeric',month:'2-digit'}).format(new Date());
const memberOf=(id:number|null)=>members.find(m=>m.id===id);
const isPending=(r:Report)=>r.approvalStatus!=='approved'&&r.confirmationStatus==='pending';
function statusOf(r:Report){if(r.type==='Báo cáo tháng')return 'Đã ghi nhận';if(r.issues.length||r.isValid===false)return 'Cần bổ sung';return isPending(r)?'Đang xử lý':'Đã ghi nhận'}
function Count({value,suffix=''}:{value:number;suffix?:string}){return <>{value.toLocaleString('vi-VN')}{suffix}</>}
/** Many authors: the first one and a count, the full list on demand. A list that does not look like "First Last, First Last" stays whole. */
function Authors({text}:{text:string}){
 const [open,setOpen]=useState(false);
 const names=text.split(/\s*[,;]\s*/).map(n=>n.replace(/\.$/,'').trim()).filter(Boolean);
 if(!text.trim())return <>—</>;
 if(names.length<3||!names.every(n=>n.split(/\s+/).length>=2))return <span className="mm-authors-text" title={text}>{text}</span>;
 return <>{open?text:names[0]}{' '}<button type="button" className="mm-more" aria-expanded={open} onClick={()=>setOpen(!open)}>{open?'Thu gọn':`và ${names.length-1} người khác`}</button></>;
}
function ReportRow({report,open,edit,remove,move,canEdit,canDelete,expanded,number,groupCount=1}:{report:Report;groupCount?:number;open:(r:Report)=>void;edit:(r:Report)=>void;remove:(r:Report)=>void;move:(id:string,delta:number)=>void;canEdit:boolean;canDelete:boolean;expanded:boolean;number:number}){
 const {attributes,listeners,setNodeRef,transform,transition,isDragging}=useSortable({id:report.id});
 const Status=statusOf(report),Icon=iconMap[report.type];
 const kind=publicationKind(report)==='journal'?'Tạp chí':publicationKind(report)==='conference'?'Hội nghị':'Chưa rõ loại';
 const person=memberOf(report.memberId);
 return <tr ref={setNodeRef} onClick={event=>{if(!(event.target as HTMLElement).closest('button,a,input,select,textarea'))open(report)}} className={`mm-report-row ${isDragging?'mm-row-ghost':''}`} style={{transform:CSS.Transform.toString(transform),transition}}>
  <td><div className="mm-member-cell"><small className="mm-row-number">{number}</small><button className="mm-drag-handle" aria-label={`Kéo sắp xếp ${report.title}`} aria-keyshortcuts="Alt+ArrowUp Alt+ArrowDown" title="Kéo hoặc dùng Alt + ↑/↓ để sắp xếp" {...attributes} {...listeners} onKeyUp={e=>{if(e.altKey&&(e.key==='ArrowUp'||e.key==='ArrowDown')){e.preventDefault();move(report.id,e.key==='ArrowUp'?-1:1)}}}><GripVertical size={18}/></button><span title={person?.email||undefined}>{person?.name||report.memberIds.map(id=>memberOf(id)?.name).filter(Boolean).join(', ')||'Chưa gắn thành viên'}</span></div></td>
  <td><button className="mm-title-button" onClick={()=>open(report)}>{report.title}</button>{groupCount>1&&<button className="mm-group-count" onClick={()=>open(report)}>{groupCount} bản ghi · xem người phụ trách</button>}{!expanded&&<span className="mm-table-sub">{displayVenue(report)||'MMLab'}</span>}</td>
  {!expanded&&<td className="mm-nowrap"><span className="mm-type"><Icon size={14}/>{report.type!=='Paper'?categoryLabel(report.type):`Paper · ${kind}`}</span></td>}
  <td className="mm-nowrap"><span className="mm-mono" title={report.source==='manual'?'Nhập thủ công, ngày là ngày có kết quả':undefined}>{viDate(report.date)}</span></td>
  {expanded&&<><td className="mm-nowrap">{report.role||'—'}</td><td className="mm-authors-cell"><Authors text={report.authors||''}/></td><td className="mm-venue-cell">{displayVenue(report)||'—'}<small className="mm-table-sub">{kind}</small></td><td className="mm-nowrap">{report.index||'—'}</td><td className="mm-nowrap">{report.ranking||'—'}</td></>}
  <td className="mm-nowrap"><span className={`mm-status ${Status==='Đang xử lý'?'pending':Status==='Cần bổ sung'?'attention':'ready'}`}><i/>{report.type==='Paper'?report.status||'Chưa khai báo':Status}</span>{report.type==='Paper'&&Status==='Cần bổ sung'&&<small className="mm-table-sub">Cần bổ sung thông tin</small>}</td>
  <td><div className="mm-row-buttons">{canEdit&&<button aria-label={`Sửa ${report.title}`} onClick={()=>edit(report)}>Sửa</button>}{canDelete&&<button aria-label={`Xóa ${report.title}`} onClick={()=>remove(report)}>Xóa</button>}{!canEdit&&!canDelete&&<span>{groupCount>1?'Chọn bản ghi để sửa':'Chỉ xem'}</span>}</div></td>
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
 // root is an admin who also sees the debug tools; admin manages reports, members' e-mail and the school form; member only reads.
 const isAdmin=user.role==='admin'||user.role==='root',isRoot=user.role==='root';
 const roleLabel=isRoot?'Root':isAdmin?'Admin':'Thành viên';
 const canDelete=(r:Report)=>!r.deletedAt&&(isAdmin||r.canDelete===true);
 const canEdit=(r:Report)=>!r.deletedAt&&(isAdmin||r.memberId===user.memberId||(r.type==='Báo cáo tháng'?r.memberId==null&&r.memberIds.length===1&&r.memberIds[0]===user.memberId:r.memberIds.includes(user.memberId||0)));
 const pageAt=()=>{const page=viewFromPath(window.location.pathname);return (page==='data'||page==='attendance')&&!isAdmin?'reports':page};
 // Quản lý dữ liệu nhập holds two lists; an old link to /deleted opens the deleted mails.
 const [dataPart,setDataPart]=useState<'duplicates'|'deleted'>(()=>/\/deleted\/?$/.test(window.location.pathname)?'deleted':'duplicates');
 const [view,setView]=useState<View>(pageAt),[mobileMenu,setMobileMenu]=useState(false);
 const [lightsOff,setLightsOff]=useState(false),[switchImage,setSwitchImage]=useState(`${appBase}images/cong-tac.jpeg`);
 const switchButton=useRef<HTMLButtonElement>(null),restoreButton=useRef<HTMLButtonElement>(null);
 const [sheet,setSheet]=useState<{enabled:boolean;webhook:boolean;sheetUrl:string|null}|null>(null);
 const [connection,setConnection]=useState<Connection>({configured:false,reports:[],mailbox:'mmlab@uit.edu.vn'});
 // Months as YYYY-MM; an empty end is open, so new reports outside the years listed today still show.
 const [from,setFrom]=useState(''),[to,setTo]=useState('');
 const [category,setCategory]=useState('Paper'),[member,setMember]=useState('all'),[status,setStatus]=useState('all');
 const [search,setSearch]=useState(''),[debounced,setDebounced]=useState('');
 const [sortKey,setSortKey]=useState<SortKey>('date'),[sortAsc,setSortAsc]=useState(false);
 const [order,setOrder]=useState<string[]>(()=>{try{return JSON.parse(localStorage.getItem('mmlab-row-order')||'[]')}catch{return []}});
 const [selected,setSelected]=useState<Report|null>(null),[editing,setEditing]=useState<Report|null>(null),[deleted,setDeleted]=useState<Report[]|null>(null),[pairs,setPairs]=useState<DuplicatePair[]|null>(null),[bulkOpen,setBulkOpen]=useState(false);
 const [files,setFiles]=useState<Uploaded[]>([]),[filePreview,setFilePreview]=useState<Uploaded|null>(null),[objectUrl,setObjectUrl]=useState('');
 const [selectedPeriod,setSelectedPeriod]=useState(currentPeriod());
 const [error,setError]=useState(''),[notice,setNotice]=useState(''),[busy,setBusy]=useState(false);
 const [dropFolder,setDropFolder]=useState(''),[justAdded,setJustAdded]=useState('');
 const monthlyPanel=useRef<HTMLElement>(null),[manageOpen,setManageOpen]=useState(false);
 const jsonInput=useRef<HTMLInputElement>(null),fileInput=useRef<HTMLInputElement>(null),dropPeriod=useRef(selectedPeriod);
 
 const sensors=useSensors(useSensor(PointerSensor,{activationConstraint:{distance:6}}),useSensor(KeyboardSensor,{coordinateGetter:sortableKeyboardCoordinates}));
 const refresh=useCallback(async()=>{try{const r=await apiFetch('/api/reports');if(r.status===401){window.dispatchEvent(new Event('session-expired'));return}const data=await readApiResponse(r) as Connection&{directory?:{id:number;name:string;email:string;aliases:string[]}[]};if(data.directory)setMembers(data.directory);setConnection(data)}catch(e){setError(e instanceof Error?e.message:'Không tải được dữ liệu.')}},[]);
 const refreshFiles=useCallback(async()=>{try{const r=await apiFetch('/api/monthly/uploads');if(r.ok)setFiles(await r.json() as Uploaded[])}catch{/* Keep the dashboard usable if file storage is not available. */}},[]);
 useEffect(()=>{void refresh();void refreshFiles();const timer=window.setInterval(refresh,10000);return()=>clearInterval(timer)},[refresh,refreshFiles]);
 // When the school's form was last opened for each month: a month already sent is marked in the folder list and the page.
 const [formOpened,setFormOpened]=useState<Record<string,string>|null>(null);
 const refreshFormOpened=useCallback(()=>{apiFetch('/api/monthly/school-forms').then(readApiResponse).then(d=>setFormOpened(d.opened)).catch(()=>{})},[]);
 useEffect(()=>{if(isAdmin)refreshFormOpened()},[isAdmin,refreshFormOpened]);
 useEffect(()=>{if(isAdmin)apiFetch('/api/sheet-sync').then(r=>r.ok?r.json():null).then(setSheet).catch(()=>{})},[isAdmin]);
 useEffect(()=>{const timer=window.setTimeout(()=>setDebounced(search),230);return()=>clearTimeout(timer)},[search]);
 useEffect(()=>{localStorage.setItem('mmlab-row-order',JSON.stringify(order))},[order]);
 useEffect(()=>{
  if(!lightsOff)return;
  restoreButton.current?.focus();
  const restore=(event:KeyboardEvent)=>{if(event.key==='Escape'){setLightsOff(false);switchButton.current?.focus()}};
  window.addEventListener('keydown',restore);
  return()=>window.removeEventListener('keydown',restore);
 },[lightsOff]);
 useEffect(()=>{
  const onPopState=()=>{setView(pageAt());setMobileMenu(false)};
  window.addEventListener('popstate',onPopState);
  if(window.location.pathname===import.meta.env.BASE_URL || window.location.pathname===import.meta.env.BASE_URL.replace(/\/$/,'') || /\/(dashboard|documents|deleted|duplicates)\/?$/.test(window.location.pathname))
   window.history.replaceState(null,'',pathForView(viewFromPath(window.location.pathname))+window.location.search+window.location.hash);
  return()=>window.removeEventListener('popstate',onPopState);
 },[]);
 useEffect(()=>{if(!filePreview||(!filePreview.mediaType.startsWith('image/')&&filePreview.mediaType!=='application/pdf'))return;
  let active=true,url='';apiFetch(`/api/monthly/uploads/${filePreview.id}`).then(readFileResponse).then(b=>{url=URL.createObjectURL(b);if(active)setObjectUrl(url);else URL.revokeObjectURL(url)}).catch(e=>setError(e.message));
  return()=>{active=false;if(url)URL.revokeObjectURL(url);setObjectUrl('')};
 },[filePreview]);
 // Read each time the tab opens, so a report deleted a moment ago is there.
 useEffect(()=>{if(view!=='data')return;let alive=true;
  apiFetch('/api/reports/deleted').then(readApiResponse).then(d=>{if(alive)setDeleted(d.reports)}).catch(e=>setError(e instanceof Error?e.message:'Không tải được báo cáo đã xóa.'));
  return()=>{alive=false}},[view]);
 const waiting=connection.duplicatesPending??0;
 useEffect(()=>{if(view!=='data')return;let alive=true;
  apiFetch('/api/reports/duplicates').then(readApiResponse).then(d=>{if(alive)setPairs(d.pairs)}).catch(e=>setError(e instanceof Error?e.message:'Không tải được mail trùng.'));
  return()=>{alive=false}},[view,waiting]);
 const all=connection.reports;
 const years=useMemo(()=>[...new Set([currentPeriod(),from,to,...all.map(r=>r.date)].filter(Boolean).map(date=>date.slice(0,4)))].sort().reverse(),[all,from,to]);
 const firstMonth=`${years[years.length-1]}-01`,lastMonth=`${years[0]}-12`,fromMonth=from||firstMonth,toMonth=to||lastMonth;
 const range=useMemo<MonthRange>(()=>from||to?{from:fromMonth,to:toMonth}:null,[from,to,fromMonth,toMonth]);
 // Picking an end past the other one moves the other along, so the range is never empty.
 function chooseFrom(key:string){setFrom(key===firstMonth?'':key);if(key>toMonth)setTo(key===lastMonth?'':key)}
 function chooseTo(key:string){setTo(key===lastMonth?'':key);if(key<fromMonth)setFrom(key===firstMonth?'':key)}
 const monthSelect=(label:string,value:string,choose:(key:string)=>void)=><select aria-label={label} value={value} onChange={e=>choose(e.target.value)}>{years.map(y=><optgroup key={y} label={`Năm ${y}`}>{Array.from({length:12},(_,i)=>`${y}-${String(i+1).padStart(2,'0')}`).map(key=><option key={key} value={key}>{monthLabel(key)}</option>)}</optgroup>)}</select>;
 const visible=useMemo(()=>all.filter(r=>inRange(r.date,range)&&(category==='all'||r.type===category)&&(member==='all'||r.memberIds.includes(Number(member)))&&(status==='all'||(status==='needs'?(r.issues.length>0||r.isValid===false):status==='pending'?isPending(r):statusOf(r)==='Đã ghi nhận'))&&normalize(`${r.title} ${r.venue} ${r.authors} ${r.memberIds.map(id=>memberOf(id)?.name).join(' ')}`).includes(normalize(debounced))),[all,range,category,member,status,debounced]);
 const groups=useMemo(()=>reportGroups(visible),[visible]);
 const groupSize=new Map(groups.map(group=>[workKey(group[0]),group.length]));
 const tableRows=useMemo(()=>groups.map(group=>group[0]),[groups]);
 const selectedCopies=selected?.type==='Paper'&&!selected.deletedAt?all.filter(r=>r.type==='Paper'&&workKey(r)===workKey(selected)):[];
 const sorted=useMemo(()=>[...tableRows].sort((a,b)=>{
  if(sortKey==='manual'){const ia=order.indexOf(a.id),ib=order.indexOf(b.id);return (ia<0?1e9:ia)-(ib<0?1e9:ib)||b.date.localeCompare(a.date)}
  const values={date:[a.date,b.date],title:[a.title,b.title],type:[a.type,b.type],member:[memberOf(a.memberId)?.name||'',memberOf(b.memberId)?.name||''],authors:[a.authors,b.authors],venue:[displayVenue(a),displayVenue(b)],ranking:[a.ranking,b.ranking],index:[a.index||'',b.index||''],role:[a.role,b.role],status:[a.status,b.status]}[sortKey];
  return (sortAsc?1:-1)*values[0].localeCompare(values[1],'vi')||a.id.localeCompare(b.id)
 }),[tableRows,sortKey,sortAsc,order]);
 const eligible=kpiReports(visible),contributors=participation(visible),paperTotal=uniqueWorks(visible.filter(r=>r.type==='Paper')).length;
 const periodLabel=!range?'Tất cả thời gian':fromMonth===toMonth?`Tháng ${monthLabel(fromMonth)}`:`Từ ${monthLabel(fromMonth)} đến ${monthLabel(toMonth)}`;
 const monthFolders=Array.from({length:12},(_,i)=>`${selectedPeriod.slice(0,4)}-${String(i+1).padStart(2,'0')}`);
 // Where the folder list sits above the report (narrow window), bring the report into view after choosing a month.
 function showMonthlyPanel(){window.requestAnimationFrame(()=>{const panel=monthlyPanel.current;if(panel&&panel.getBoundingClientRect().top>window.innerHeight*.5)panel.scrollIntoView({block:'start'})})}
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
  if(tab==='reports'&&view!=='reports')setCategory('Paper');
  const path=pathForView(tab);
  if(window.location.pathname!==path)window.history.pushState(null,'',path);
  setView(tab);setMobileMenu(false);
 }
 function clearFilters(){setFrom('');setTo('');setCategory('all');setMember('all');setStatus('all');setSearch('')}
 function changeSort(key:SortKey){setSortKey(key);setSortAsc(sortKey===key?!sortAsc:key==='title'||key==='type'||key==='member')}
 function applyOrder(ids:string[],from:number,to:number){if(from<0||to<0||from===to)return;const moved=arrayMove(ids,from,to);setOrder(previous=>[...moved,...previous.filter(id=>!ids.includes(id))]);setSortKey('manual');setNotice('Đã lưu thứ tự hiển thị trên trình duyệt này.')}
 function rowDragEnd(e:DragEndEvent){if(!e.over)return;const ids=sorted.map(r=>r.id);applyOrder(ids,ids.indexOf(String(e.active.id)),ids.indexOf(String(e.over.id)))}
 function moveRow(id:string,delta:number){const ids=sorted.map(r=>r.id),index=ids.indexOf(id);applyOrder(ids,index,index+delta)}
 async function remove(r:Report){if(!window.confirm(isAdmin?`Xóa “${r.title}” khỏi dashboard?`:`Xóa “${r.title}”? Báo cáo này sẽ không còn được tính. Nếu cần, gửi lại email đúng.`))return;setBusy(true);try{const response=await apiFetch(`/api/reports/${r.id}${isAdmin?'':'/mine'}`,{method:'DELETE',headers:{'Content-Type':'application/json'},body:JSON.stringify({revision:r.reportVersion||0})});const result=await readApiResponse(response);if(result.deleted!==true)throw Error('Server chưa xác nhận đã xóa.');setConnection(c=>({...c,reports:c.reports.filter(x=>x.id!==r.id)}));setSelected(null);setNotice('Đã xóa kết quả.')}catch(e){setError(e instanceof Error?e.message:'Không xóa được.')}finally{setBusy(false)}}
 async function restore(r:Report){setBusy(true);setError('');try{const result=await readApiResponse(await apiFetch(`/api/reports/${r.id}/restore`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({revision:r.reportVersion||0})}));setDeleted(d=>d&&d.filter(x=>x.id!==r.id));setConnection(c=>({...c,reports:[...c.reports.filter(x=>x.id!==r.id),result.report]}));setSelected(null);setNotice(`Đã khôi phục “${r.title}”.`)}catch(e){setError(e instanceof Error?e.message:'Không khôi phục được.')}finally{setBusy(false)}}
 async function decideDuplicate(id:string,choice:DuplicateChoice){setBusy(true);setError('');try{await readApiResponse(await apiFetch(`/api/reports/${id}/duplicate`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({choice})}));setPairs(p=>p&&p.filter(x=>x.id!==id));await refresh();setNotice(choice==='drop'?'Đã bỏ mail mới.':choice==='replace'?'Mail mới đã thay bản cũ.':'Đã giữ cả hai bản.')}catch(e){setError(e instanceof Error?e.message:'Không xử lý được mail trùng.')}finally{setBusy(false)}}
 function saved(r:Report){setConnection(c=>({...c,reports:c.reports.map(old=>old.id===r.id?r:old)}));setEditing(null);setSelected(null);setNotice('Đã lưu thay đổi.')}
 async function syncSheet(){
  setBusy(true);setError('');
  try{
   const r=await readApiResponse(await apiFetch('/api/sheet-sync',{method:'POST'})) as {updated:string[];same:string[];skipped:{name:string}[]};
   setNotice(`Đã đồng bộ Google Sheet: ghi ${r.updated.length} tab, không đổi ${r.same.length}.${r.skipped.length?` Giữ nguyên ${r.skipped.map(x=>x.name).join(', ')} vì đã có dữ liệu sửa tay; muốn thay, dùng menu MMLab → Ghi đè tất cả trong sheet.`:''}`);
  }catch(e){setError(e instanceof Error?e.message:'Không đồng bộ được Google Sheet.')}finally{setBusy(false)}
 }
 async function sync(){setBusy(true);try{await readApiResponse(await apiFetch('/api/gmail/sync',{method:'POST'}));await refresh();setNotice('Đang lấy thư mới từ Gmail, bảng sẽ tự cập nhật.')}catch(e){setError(e instanceof Error?e.message:'Không cập nhật được.')}finally{setBusy(false)}}
 async function importJson(file:File){setBusy(true);try{if(file.size>15*1024*1024)throw Error('File JSON quá lớn.');const response=await apiFetch('/api/reports/import',{method:'POST',headers:{'Content-Type':'application/json'},body:await file.text()});const result=await readApiResponse(response);await refresh();setNotice(result.duplicate?'File đã được nhập trước đó.':`Đã nhập ${result.imported} bản ghi.`)}catch(e){setError(e instanceof Error?e.message:'Không nhập được.')}finally{setBusy(false);if(jsonInput.current)jsonInput.current.value=''}}
 const exportLabel=!range?'tat-ca':(fromMonth===toMonth?`thang-${monthLabel(fromMonth)}`:`${monthLabel(fromMonth)}-den-${monthLabel(toMonth)}`).replaceAll('/','-');
 const paperIds=sorted.filter(r=>r.type==='Paper').map(r=>r.id);
 async function downloadExcel(){setBusy(true);setError('');try{
  const response=await apiFetch('/api/papers/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ids:paperIds,label:exportLabel})});
  if(!response.ok)await readApiResponse(response);
  const blob=await response.blob(),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=`bai-bao-${exportLabel}.xlsx`;a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);
  const missing=decodeURIComponent(response.headers.get('X-Missing-Codes')||'');
  setNotice(`Đã xuất ${response.headers.get('X-Row-Count')||paperIds.length} bài báo.${missing?` Chưa có mã GV/MSSV: ${missing}. ${isAdmin?'Thêm trong Quản lý thành viên rồi xuất lại.':'Nhờ admin thêm rồi xuất lại.'}`:''}`);
 }catch(e){setError(e instanceof Error?e.message:'Không xuất được file.')}finally{setBusy(false)}}
 function downloadCsv(){const escape=(v:string)=>`"${(/^[=+@\-\t\r]/.test(v)?"'":"")+v.replaceAll('"','""')}"`;const rows=[['STT','Date','Person in Charge','Type of Report','Title of Work','Status','Role','All authors','Venue','Index','Ranking'],...sorted.map((r,i)=>[String(i+1),r.date,memberOf(r.memberId)?.email||'',r.type,r.title,r.status,r.role,r.authors,displayVenue(r),r.index||'',r.ranking])];const blob=new Blob(['\ufeff'+rows.map(row=>row.map(escape).join(',')).join('\r\n')],{type:'text/csv'}),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=`mmlab-${periodLabel.replaceAll('/','-')}.csv`;a.click();setTimeout(()=>URL.revokeObjectURL(url),30000)}
 async function upload(file:File,periodKey=selectedPeriod){setBusy(true);setError('');try{
  if(file.size>10*1024*1024)throw Error('Mỗi file tối đa 10 MB.');
  if(!/\.(docx|pdf|png|jpe?g|gif|webp)$/i.test(file.name))throw Error('Hỗ trợ DOCX, PDF và ảnh PNG/JPG/GIF/WebP.');
  const result=await readApiResponse(await apiFetch(`/api/monthly/${periodKey}/upload`,{method:'POST',headers:{'X-File-Name':encodeURIComponent(file.name)},body:file})) as Uploaded;
  await refreshFiles();setSelectedPeriod(periodKey);setFilePreview(result);setJustAdded(periodKey);window.setTimeout(()=>setJustAdded(''),1600);
  setNotice(result.duplicate?'Tệp này đã có trong tháng.':result.added?`Đã thêm Đã/Sẽ vào báo cáo tháng ${Number(periodKey.slice(5))}/${periodKey.slice(0,4)}.`:'Đã lưu tài liệu vào thư mục tháng.');
 }catch(e){setError(e instanceof Error?e.message:'Không tải được tài liệu.')}finally{setBusy(false);if(fileInput.current)fileInput.current.value=''}}
 async function openStored(f:Uploaded){try{setFilePreview(await readApiResponse(await apiFetch(`/api/monthly/uploads/${f.id}/preview`)) as Uploaded)}catch(e){setError(e instanceof Error?e.message:'Không xem trước được tài liệu.')}}
 function chooseFile(periodKey:string){dropPeriod.current=periodKey;fileInput.current?.click()}
 function handleDrop(e:React.DragEvent,periodKey:string){e.preventDefault();setDropFolder('');const file=e.dataTransfer.files[0];if(file)void upload(file,periodKey)}
 const filterPanel=<div className="mm-filters"><div className="mm-range" role="group" aria-label="Khoảng thời gian">
   <label>Từ {monthSelect('Từ tháng',fromMonth,chooseFrom)}</label><label>đến {monthSelect('Đến tháng',toMonth,chooseTo)}</label>
   {range&&<button type="button" className="mm-more" onClick={()=>{setFrom('');setTo('')}}>Tất cả thời gian</button>}</div>
  <span className="mm-filter-spacer"/><select aria-label="Lọc loại báo cáo" value={category} onChange={e=>setCategory(e.target.value)}><option value="all">Tất cả loại</option>{categories.map(c=><option key={c} value={c}>{categoryLabel(c)}</option>)}</select>
  <select aria-label="Lọc thành viên" value={member} onChange={e=>setMember(e.target.value)}><option value="all">Tất cả thành viên</option>{members.map(m=><option value={m.id} key={m.id}>{m.name}</option>)}</select>
  {view==='reports'&&<select aria-label="Lọc trạng thái" value={status} onChange={e=>setStatus(e.target.value)}><option value="all">Tất cả trạng thái</option><option value="ready">Đã ghi nhận</option><option value="needs">Cần bổ sung</option><option value="pending">Đang xử lý</option></select>}</div>;
 const reportTable=<section className="mm-glass mm-table-panel"><div className="mm-table-head"><p className="sr-only" role="status">{sorted.length.toLocaleString('vi-VN')} {category==='Paper'?'bài báo':'công trình / hoạt động'} · {periodLabel}</p><div className="mm-search"><Search size={17}/><input aria-label="Tìm báo cáo" placeholder="Tìm công trình, tác giả, nơi công bố…" value={search} onChange={e=>setSearch(e.target.value)}/></div></div>
  <div className="mm-table-scroll" role="region" aria-label="Bảng công trình và hoạt động" tabIndex={0}><DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={rowDragEnd}><table className="mm-table"><thead><tr>{([['member','Thành viên'],['title','Công trình / hoạt động'],...(category==='Paper'?[]:[['type','Loại'] as const]),['date','Ngày nhận']] as const).map(([key,label])=><th key={key} aria-sort={sortKey===key?(sortAsc?'ascending':'descending'):'none'}><button onClick={()=>changeSort(key)}>{label}<ChevronDown size={13}/></button></th>)}{category==='Paper'&&([['role','Vai trò'],['authors','Tất cả tác giả'],['venue','Venue'],['index','Index'],['ranking','Ranking']] as const).map(([key,label])=><th key={key} aria-sort={sortKey===key?(sortAsc?'ascending':'descending'):'none'}><button onClick={()=>changeSort(key)}>{label}<ChevronDown size={13}/></button></th>)}<th><button onClick={()=>changeSort('status')}>Trạng thái<ChevronDown size={13}/></button></th><th>Thao tác</th></tr></thead><SortableContext items={sorted.map(r=>r.id)} strategy={verticalListSortingStrategy}><tbody>{sorted.map((r,i)=><ReportRow expanded={category==='Paper'} number={i+1} key={r.id} report={r} groupCount={groupSize.get(workKey(r))||1} open={setSelected} edit={setEditing} remove={(r: Report) => void remove(r)} move={moveRow} canEdit={canEdit(r)&&(groupSize.get(workKey(r))||1)===1} canDelete={canDelete(r)&&(groupSize.get(workKey(r))||1)===1}/>)}</tbody></SortableContext></table></DndContext></div>
  {!sorted.length&&<div className="mm-empty"><Search size={28}/><p>Chưa có báo cáo nào trong bộ lọc hiện tại.</p>{(range||category!=='all'||member!=='all'||status!=='all'||search!=='')&&<button onClick={clearFilters}>Xem tất cả loại và mọi thời gian</button>}</div>}
 </section>;
 const folderTree=<div className="mm-folders"><div className="mm-folder-heading"><strong>Năm {selectedPeriod.slice(0,4)}</strong></div>
  <div className="mm-folder-list">{monthFolders.map(key=><button key={key} className={`mm-month-folder ${selectedPeriod===key?'selected':''} ${dropFolder===key?'dragover':''} ${justAdded===key?'received':''}`} onClick={()=>{setSelectedPeriod(key);navigate('monthly');showMonthlyPanel()}} onDragOver={e=>{if(isAdmin){e.preventDefault();setDropFolder(key)}}} onDragLeave={()=>setDropFolder('')} onDrop={e=>{if(isAdmin)handleDrop(e,key)}} aria-label={`Báo cáo tháng ${key.slice(5)}/${key.slice(0,4)}${formOpened?.[key]?', đã mở form nộp trường':''}. Kéo file vào hoặc nhấn để xem`}>
   {justAdded===key?<CheckCircle2 size={18}/>:formOpened?.[key]?<FolderCheck size={18} className="mm-folder-sent"/>:<Folder size={18}/>}<span>Tháng {key.slice(5)}</span><small>{files.filter(f=>f.period===key).length}</small></button>)}</div>
 </div>;
 const dropZone=<button type="button" className={`mm-upload ${dropFolder==='library'?'dragover':''}`} onClick={()=>chooseFile(selectedPeriod)} onDragOver={e=>{e.preventDefault();setDropFolder('library')}} onDragLeave={()=>setDropFolder('')} onDrop={e=>handleDrop(e,selectedPeriod)}>
  <span className="mm-upload-icon"><CloudUpload size={32}/></span><strong>Kéo tài liệu vào đây</strong><small>DOCX tạo nội dung Đã/Sẽ · PDF và ảnh lưu làm tài liệu tháng {selectedPeriod.slice(5)}/{selectedPeriod.slice(0,4)}</small><span className="mm-upload-button">Chọn tệp <ArrowRight size={14}/></span></button>;
 const manageMembers=isAdmin&&<button className="mm-outline" onClick={()=>setManageOpen(true)}><UserCog size={16}/> Quản lý thành viên</button>;
 const enterWork=<button className="mm-outline" onClick={()=>setManualOpen(true)}><FileText size={16}/> Nhập công trình</button>;
 const importCsv=isAdmin&&<button className="mm-outline" onClick={()=>setBulkOpen(true)}><FileUp size={16}/> Nhập CSV</button>;
 const exportMenu=<DropdownMenu.Root><DropdownMenu.Trigger asChild><button className="mm-outline" disabled={busy||!sorted.length}><ArrowDownToLine size={16}/> Xuất <ChevronDown size={15}/></button></DropdownMenu.Trigger>
  <DropdownMenu.Portal><DropdownMenu.Content className="mm-menu" align="end" sideOffset={6}>
   <DropdownMenu.Item className="mm-menu-item" onSelect={downloadCsv}>File CSV</DropdownMenu.Item>
   <DropdownMenu.Item className="mm-menu-item" disabled={!paperIds.length} onSelect={()=>void downloadExcel()}>File bài báo nộp trường (Excel)</DropdownMenu.Item>
  </DropdownMenu.Content></DropdownMenu.Portal></DropdownMenu.Root>;
 const syncMenu=isAdmin&&<DropdownMenu.Root><DropdownMenu.Trigger asChild><button className="mm-outline" disabled={busy}><RefreshCw size={16}/> Đồng bộ <ChevronDown size={15}/></button></DropdownMenu.Trigger>
  <DropdownMenu.Portal><DropdownMenu.Content className="mm-menu" align="end" sideOffset={6}>
   <DropdownMenu.Item className="mm-menu-item" disabled={!connection.configured} onSelect={()=>void sync()}>Lấy thư mới từ Gmail</DropdownMenu.Item>
   {sheet?.webhook&&<DropdownMenu.Item className="mm-menu-item" onSelect={()=>void syncSheet()}>Cập nhật Google Sheet</DropdownMenu.Item>}
   {sheet?.sheetUrl&&<DropdownMenu.Item asChild><a className="mm-menu-item" href={sheet.sheetUrl} target="_blank" rel="noopener noreferrer">Mở Google Sheet</a></DropdownMenu.Item>}
   {isRoot&&<><DropdownMenu.Separator className="mm-menu-sep"/>
   <DropdownMenu.Item className="mm-menu-item" onSelect={()=>jsonInput.current?.click()}>Nhập từ file JSON…</DropdownMenu.Item></>}
  </DropdownMenu.Content></DropdownMenu.Portal></DropdownMenu.Root>;
 return <div className="mm-shell mm-white">
  <aside className={`mm-sidebar ${mobileMenu?'open':''}`}><div className="mm-logo"><div className="mm-logo-mark"><Logo size={34}/></div><div><strong>MMLab<span>.</span></strong></div><button className="mm-close-menu" aria-label="Đóng menu" onClick={()=>setMobileMenu(false)}><X size={20}/></button></div>
   <nav aria-label="Điều hướng chính">{([{id:'reports',icon:BookOpen},{id:'members',icon:Users},{id:'monthly',icon:CalendarDays},{id:'ncs',icon:GraduationCap},...(isAdmin?[{id:'attendance',icon:Clock},{id:'data',icon:Database},{id:'config',icon:SlidersHorizontal}] as const:[])] as const).map(({id,icon:Icon})=><button key={id} className={`mm-nav-link ${view===id?'active':''}`} aria-current={view===id?'page':undefined} onClick={()=>navigate(id)}><Icon size={18}/>{labels[id]}{id==='data'&&waiting>0&&<span className="mm-nav-count" aria-label={`${waiting} mail đang chờ`}>{waiting}</span>}</button>)}</nav>
   
  </aside>
  {mobileMenu&&<button className="mm-mobile-scrim" aria-label="Đóng menu" onClick={()=>setMobileMenu(false)}/>}
  <div className="mm-main"><header className="mm-topbar"><button className="mm-hamburger" aria-label="Mở menu" onClick={()=>setMobileMenu(true)}><Menu size={22}/></button><div className="mm-crumb">MMLab <ChevronRight size={14}/> <span>{labels[view]}</span></div><div className="mm-top-actions"><button ref={switchButton} className="mm-light-switch" type="button" aria-label="Chế độ tối" title="Chế độ tối  " onClick={turnOffLights}><img src={switchImage} alt="" onError={()=>setSwitchImage(`${appBase}images/cong-tac.svg`)}/></button><button title="Đăng xuất" aria-label="Đăng xuất" onClick={onLogout}><LogOut size={18}/></button><span className="mm-role-label">{roleLabel}</span><span className="mm-admin-avatar" title={`${user.name||user.username} · ${roleLabel}`}>{isRoot?'RT':isAdmin?'AD':user.username.slice(0,2).toUpperCase()}</span></div></header>
   <main className="mm-content"><div key={view}>
    <div className="mm-page-heading"><div><h1>{titles[view]??labels[view]}</h1></div><div className="mm-heading-actions">{view==='reports'?<>{syncMenu}{enterWork}{importCsv}{exportMenu}</>:view==='members'?<>{manageMembers}{enterWork}</>:view==='monthly'?syncMenu:null}</div></div>
    {error&&<div className="mm-alert error" role="alert">{error}<button aria-label="Đóng lỗi" onClick={()=>setError('')}><X size={16}/></button></div>}
    {notice&&<div className="mm-alert" role="status"><Check size={17}/>{notice}<button aria-label="Đóng thông báo" onClick={()=>setNotice('')}><X size={16}/></button></div>}
    {view==='reports'&&<>{filterPanel}<PaperInsights reports={eligible} paperTotal={paperTotal} range={range}/>{reportTable}</>}
    {view==='members'&&<>{filterPanel}<div className="mm-member-grid">{contributors.map(m=><button key={m.id} className="mm-glass mm-member" onClick={()=>{setMember(String(m.id));navigate('reports')}}><span className="mm-member-avatar">{m.initials}</span><span><strong>{m.name}</strong><small>{m.email}</small>{m.journal+m.conference>0&&<small className="mm-member-works">{m.journal} tạp chí · {m.conference} hội nghị</small>}{m.ranks.length>0&&<small className="mm-member-works">{m.ranks.map(([rank,n])=>`${rank}: ${n}`).join(' · ')}</small>}{connection.memberPolicies?.find(p=>p.id===m.id)?.paused&&<small className="mm-paused">Tạm vắng · tạm dừng KPI và email</small>}</span><span className="mm-member-count"><Count value={m.count}/><small>công trình</small></span></button>)}</div></>}
    {view==='ncs'&&<NcsProgress/>}
    {view==='data'&&<><div className="mm-periods mm-data-switch" role="group" aria-label="Loại dữ liệu">{([['duplicates','Mail trùng'],['deleted','Mail đã xóa']] as const).map(([part,label])=><button key={part} type="button" className={dataPart===part?'active':''} aria-pressed={dataPart===part} onClick={()=>setDataPart(part)}>{label}{part==='duplicates'&&waiting>0&&<span className="mm-nav-count" aria-label={`${waiting} mail đang chờ`}>{waiting}</span>}</button>)}</div>
     {dataPart==='duplicates'?<DuplicateMails pairs={pairs} decide={(id,choice)=>void decideDuplicate(id,choice)} busy={busy}/>:<DeletedMails reports={deleted} open={setSelected} restore={r=>void restore(r)} busy={busy}/>}</>}
    {view==='attendance'&&<AttendanceForm/>}
    {view==='config'&&<ConfigPage/>}
    {view==='monthly'&&<div className="mm-document-layout"><section className="mm-glass mm-folder-panel">{folderTree}</section><section ref={monthlyPanel} className="mm-glass mm-monthly-wrap"><MonthlyReports initialPeriod={selectedPeriod} onPeriodChange={setSelectedPeriod} readOnly={!isAdmin} debug={isRoot} formOpenedAt={formOpened?formOpened[selectedPeriod]??null:undefined} onFormOpened={refreshFormOpened}/></section></div>}
        </div></main></div>
   {isAdmin&&<MemberManager open={manageOpen} onOpenChange={setManageOpen} onChanged={()=>void refresh()}/>}
   {isAdmin&&<BulkImport open={bulkOpen} onOpenChange={setBulkOpen} onAdded={added=>{void refresh();setCategory('all');setNotice(`Đã thêm ${added} công trình.`)}}/>}
   {isRoot&&<input ref={jsonInput} type="file" accept=".json,application/json" hidden onChange={e=>{const f=e.target.files?.[0];if(f)void importJson(f)}}/>}
   {isAdmin&&<input ref={fileInput} type="file" accept=".docx,.pdf,.png,.jpg,.jpeg,.gif,.webp" hidden onChange={e=>{const f=e.target.files?.[0];if(f)void upload(f,dropPeriod.current)}}/>}
   <Sheet open={manualOpen} onOpenChange={setManualOpen}><SheetContent className="mm-sheet"><SheetHeader><SheetTitle>Nhập công trình không có email</SheetTitle><SheetDescription>Tạo link riêng dùng được 30 ngày. Người nhận mở link và nhập từng công trình: bài báo, đề tài, nghiên cứu sinh, seminar, giải thưởng. Không cần đăng nhập.</SheetDescription></SheetHeader><div className="mm-sheet-body manual-link-form"><label>Thành viên<select aria-label="Thành viên nhận link" value={manualMember} disabled={!isAdmin||manualBusy} onChange={e=>{setManualMember(e.target.value);setManualLink('')}}><option value="">Chọn thành viên</option>{members.filter(m=>!connection.memberPolicies?.find(p=>p.id===m.id)?.paused&&(isAdmin||m.id===user.memberId)).map(m=><option key={m.id} value={m.id}>{m.name}</option>)}</select></label><button className="mm-primary" disabled={!manualMember||manualBusy} onClick={()=>void createManualLink()}>{manualBusy?'Đang tạo…':'Tạo link nhập công trình'}</button>{manualLink&&<><label>Link cá nhân<input aria-label="Link nhập công trình" readOnly value={manualLink} onFocus={e=>e.currentTarget.select()}/></label><div className="mm-sheet-actions"><button onClick={()=>void navigator.clipboard.writeText(manualLink).then(()=>setNotice('Đã sao chép link.')).catch(()=>setError('Hãy chọn và sao chép link trong ô bên trên.'))}>Sao chép link</button><a href={manualLink} target="_blank" rel="noopener noreferrer">Mở form</a></div><p>Gửi riêng link này cho đúng thành viên. Link chỉ cho phép thêm công trình do thành viên đó tham gia.</p></>}{error&&<p role="alert">{error}</p>}</div></SheetContent></Sheet>
   <Sheet open={!!selected} onOpenChange={open=>!open&&setSelected(null)}><SheetContent className="mm-sheet"><SheetHeader><SheetTitle>{selected?.title}</SheetTitle><SheetDescription>{selected&&`${categoryLabel(selected.type)} · ${viDate(selected.date)}`}</SheetDescription></SheetHeader>{selected&&<div className="mm-sheet-body mm-inspect-body" onDoubleClick={event=>{if(canEdit(selected)&&!(event.target as HTMLElement).closest('button,a,input,textarea,select')){setEditing(selected);setSelected(null)}}}>{selectedCopies.length>1&&<section className="mm-source-records" aria-label="Các bản ghi cùng công trình"><strong>Một công trình · {selectedCopies.length} bản ghi nguồn</strong><p>Chọn bản ghi để xem vai trò và sửa thông tin của đúng người phụ trách.</p>{selectedCopies.map(copy=><button key={copy.id} className={copy.id===selected.id?'active':''} aria-pressed={copy.id===selected.id} onClick={()=>setSelected(copy)}>{memberOf(copy.memberId)?.name||'Chưa xác định'} · {copy.role||'Chưa rõ vai trò'}<small>{displayVenue(copy)} · {viDate(copy.date)}</small></button>)}</section>}<p><strong>Người phụ trách:</strong> {memberOf(selected.memberId)?.name||'Chưa xác định'}</p>{canEdit(selected)&&<p className="editor-hint">Nhấp đúp vào nội dung để sửa, hoặc dùng nút Sửa bên dưới.</p>}{selected.type!=='Seminar'&&selected.type!=='Giải thưởng'&&selected.type!=='Báo cáo tháng'&&<p><strong>Trạng thái:</strong> {selected.status||'—'}{selected.statusAssumed&&' (mặc định vì mail không ghi trạng thái)'}</p>}{selected.source==='manual'&&<p><strong>Nguồn:</strong> Nhập thủ công</p>}{selected.type!=='Báo cáo tháng'&&<p><strong>{selected.type==='Paper'?'Tất cả tác giả':'Người tham gia'}:</strong> {selected.authors||'—'}</p>}{(selected.type==='Paper'||selected.type==='Đề tài')&&<><p><strong>Index:</strong> {selected.index||'—'}</p><p><strong>Venue:</strong> {displayVenue(selected)||'—'}</p>{displayVenue(selected)!==selected.venue&&<p className="editor-hint">Venue trong bản ghi nguồn: {selected.venue}</p>}<p><strong>Role / Ranking:</strong> {selected.role||'—'} / {selected.ranking||'—'}</p></>}{selected.type==='Paper'&&<><p><strong>DOI:</strong> {selected.doi?<a href={`https://doi.org/${selected.doi}`} target="_blank" rel="noopener noreferrer">{selected.doi}</a>:'—'}{selected.doiSource==='auto'}</p>{selected.refUrl&&!selected.doi&&<p><strong>Link tham chiếu:</strong> <a href={selected.refUrl} target="_blank" rel="noopener noreferrer">{selected.refUrl}</a></p>}{(selected.publishedOn||selected.volume)&&<p><strong>Xuất bản:</strong> {[selected.publishedOn&&viDate(selected.publishedOn),selected.volume].filter(Boolean).join(' · ')}</p>}{selected.pdfUrl&&<p><strong>PDF:</strong> <a href={selected.pdfUrl} target="_blank" rel="noopener noreferrer">{selected.pdfUrl}</a></p>}{selected.titleVi&&<p><strong>Tên tiếng Việt:</strong> {selected.titleVi}</p>}{selected.uitFunded&&<p><strong>UIT tài trợ:</strong> có</p>}{selected.note&&<p><strong>Thông tin khác:</strong> {selected.note}</p>}</>}{selected.type==='Báo cáo tháng'&&<><h3>Công việc ĐÃ thực hiện</h3>{selected.monthlyTasks?.done?.map((t,i)=><p key={i}>{t.content}</p>)}<h3>Công việc SẼ thực hiện</h3>{selected.monthlyTasks?.planned?.map((t,i)=><p key={i}>{t}</p>)}</>}{isAdmin&&selected.type==='Paper'&&!selected.deletedAt&&<PaperActions report={selected} onChanged={r=>{setSelected(r);setConnection(c=>({...c,reports:c.reports.map(x=>x.id===r.id?r:x)}))}}/>}{selected.deletedAt&&<p><strong>Đã xóa:</strong> {deleter(selected.deletedBy)} · {viDate(selected.deletedAt.slice(0,10))}</p>}{(canEdit(selected)||canDelete(selected)||(isAdmin&&selected.deletedAt))&&<div className="mm-sheet-actions">{isAdmin&&selected.deletedAt&&<button onClick={()=>void restore(selected)}>Khôi phục</button>}{canEdit(selected)&&<button onClick={()=>{setEditing(selected);setSelected(null)}}>Sửa</button>}{canDelete(selected)&&<button onClick={()=>void remove(selected)}>Xóa</button>}</div>}{selected.issues.length>0&&<div className="mm-alert error">{selected.issues.join('; ')}</div>}</div>}</SheetContent></Sheet>
   {editing&&(isAdmin?<AdminReportEditor key={editing.id} report={editing} onClose={()=>setEditing(null)} onSaved={saved}/>:<MemberReportEditor key={editing.id} report={editing} onClose={()=>setEditing(null)} onSaved={saved}/>)}
   {lightsOff&&<div className="mm-blackout" role="dialog" aria-modal="true" aria-label="Chế độ tối" onClick={()=>{setLightsOff(false);switchButton.current?.focus()}}><button ref={restoreButton} type="button" aria-label="Bật đèn" onClick={event=>{event.stopPropagation();setLightsOff(false);switchButton.current?.focus()}}>Bật đèn · Esc</button></div>}
   <Sheet open={!!filePreview} onOpenChange={open=>!open&&setFilePreview(null)}><SheetContent className="mm-sheet mm-file-preview"><SheetHeader><SheetTitle className="mm-preview-title"><FileIcon mediaType={filePreview?.mediaType||''}/>{filePreview?.name||'Tài liệu'}</SheetTitle><SheetDescription>Thư mục tháng {filePreview?.period?.slice(5)}/{filePreview?.period?.slice(0,4)}</SheetDescription></SheetHeader>{filePreview&&<div className="mm-sheet-body"><div className="mm-preview-state"><CheckCircle2 size={22}/>{filePreview.duplicate?'Tệp đã có trong tháng.':filePreview.added?'Đã cập nhật bản nháp tháng.':'Đã lưu tài liệu.'}</div>{filePreview.mediaType.includes('wordprocessingml')?<><h3>Đã thực hiện</h3><pre>{filePreview.done||'Không có mục Đã trong tài liệu.'}</pre><h3>Sẽ thực hiện</h3><pre>{filePreview.planned||'Không có mục Sẽ trong tài liệu.'}</pre>{isAdmin&&<p>Nội dung được bổ sung vào báo cáo tháng khi kéo file vào. Bạn có thể sửa ở trang Báo cáo tháng.</p>}</>:objectUrl&&(filePreview.mediaType.startsWith('image/')?<img className="mm-image-preview" src={objectUrl} alt={`Xem trước ${filePreview.name}`}/>:<iframe className="mm-pdf-preview" src={objectUrl} title={`Xem trước ${filePreview.name}`}/>)}<div className="mm-sheet-actions"><button onClick={()=>{setSelectedPeriod(filePreview.period);setFilePreview(null);navigate('monthly')}}>Mở báo cáo tháng</button><a href={apiUrl(`/api/monthly/uploads/${filePreview.id}`)} download>Tải tệp gốc</a></div></div>}</SheetContent></Sheet>
  </div>;
}
async function readFileResponse(r:Response){if(!r.ok)throw Error('Không thể xem trước tài liệu.');return r.blob()}