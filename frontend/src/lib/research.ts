export type Member = { id: number; name: string; alias: string[]; email: string; initials: string };
export const members: Member[] = [
  {id:1,name:'Nguyễn Vinh Tiệp',alias:['Vinh-Tiep Nguyen'],email:'tiepnv@uit.edu.vn',initials:'VT'},
  {id:2,name:'Đặng Văn Thìn',alias:['Thin Dang','Dang Van Thin','Dang Thin','Thìn Đặng Văn'],email:'thindv@uit.edu.vn',initials:'VT'},
  {id:3,name:'Nguyễn Đức Vũ',alias:['Duc-Vu Nguyen'],email:'vund@uit.edu.vn',initials:'DV'},
  {id:4,name:'Nguyễn Ngọc Thừa',alias:['Ngoc-Thua Nguyen','Thua Nguyen'],email:'thuann@uit.edu.vn',initials:'NT'},
  {id:5,name:'Lưu Đức Tuấn',alias:['Duc-Tuan Luu'],email:'tuanld@uit.edu.vn',initials:'DT'},
  {id:6,name:'Nguyễn Thành Danh',alias:['Thanh-Danh Nguyen'],email:'danhnt@uit.edu.vn',initials:'TD'},
  {id:7,name:'Chế Quang Huy',alias:['Quang-Huy Che','Huy Che'],email:'huycq@uit.edu.vn',initials:'QH'},
  {id:8,name:'Trương Quốc Trường',alias:['Quoc-Truong Truong'],email:'truongtq@uit.edu.vn',initials:'QT'},
  {id:9,name:'Trần Gia Nghĩa',alias:['Gia-Nghia Tran'],email:'nghiatg@uit.edu.vn',initials:'GN'},
  {id:10,name:'Đàm Vũ Trọng Tài',alias:['Trong-Tai Dam Vu'],email:'taidvt@uit.edu.vn',initials:'TT'},
  {id:11,name:'Phạm Thị Bích Nga',alias:['Bich-Nga Pham'],email:'ngaptb@uit.edu.vn',initials:'BN'},
  {id:12,name:'Nguyễn Duy Tâm Anh',alias:['Tam-Anh Nguyen Duy'],email:'anhndt@uit.edu.vn',initials:'TA'},
];

/** Two letters for an avatar: the first letters of the last two words of the name. */
export const initialsOf=(name:string)=>name.trim().split(/\s+/).slice(-2).map(w=>w[0]?.toUpperCase()??'').join('');
/** Puts the server's roster into `members` in place: every module keeps the same array, so it sees members root added. */
export function setMembers(list:{id:number;name:string;email:string;aliases?:string[]}[]){
  members.splice(0,members.length,...list.map(m=>({id:m.id,name:m.name,email:m.email,alias:m.aliases??[],initials:initialsOf(m.name)})));
}

export const categories = ['Paper','Đề tài','NCS','Seminar','Giải thưởng','Báo cáo tháng'] as const;
export const viDate = (date: string) => { const [y, m, d] = date.split('-'); return `${d}/${m}/${y}`; };
/** The name of whoever deleted a report: members sign in with the first part of their mail. */
export const deleter = (username?: string) => members.find(m => m.email.split('@')[0] === username)?.name || username || '—';
export const categoryLabel = (value: string) => (value === 'Báo cáo tháng' ? 'Khác' : value);
export const creditedIds = (r: Report) => r.kpiMemberIds ?? r.memberIds;
export const kpiReports = (rows: Report[]) => rows.filter(r => r.kpiEligible ?? creditedIds(r).length > 0);

export type Category = typeof categories[number];
export type Report = {
  kpiMemberIds?: number[];
  kpiEligible?: boolean;
  taskGroup?: 'strategic' | 'routine' | 'unassigned';
  reportVersion?: number;
  adminEditedAt?: string;
  adminEditedBy?: string;
  approvalStatus?: 'approved';
  approvalSource?: 'automatic';
  approvedAt?: string;
  confirmationSource?: 'admin' | 'sender';
  confirmedBy?: string;
  confirmedAt?: string;
  receiptIssue?: string;
  confirmationStatus?: 'pending' | 'confirmed';
  /** Sent to a member only: they sent it and no admin has checked it yet, so they may delete it. */
  canDelete?: boolean;
  /** Only in the admin's list of deleted reports. */
  deletedAt?: string;
  deletedBy?: string;
  /** The mail named no status, so it holds the default until a person saves the report. */
  statusAssumed?: boolean;
  /** What the school's paper workbook asks for beyond the mail; people add these when they have them. */
  doi?: string;
  /** auto: the daily Crossref lookup found it and nobody has looked yet; checked: a person saved the record since. */
  doiSource?: 'manual' | 'auto' | 'checked';
  doiFoundAt?: string;
  /** The paper's page when it has no DOI (CVF open access, arXiv...); the school takes it as the reference link. */
  refUrl?: string;
  refSource?: 'manual' | 'auto' | 'checked';
  /** Which service the daily lookup found it in: Crossref or OpenAlex. */
  foundBy?: string;
  publishedOn?: string;
  volume?: string;
  pdfUrl?: string;
  titleVi?: string;
  uitFunded?: boolean;
  note?: string;
  sender?: string;
  subject?: string;
  id: string;
  date: string;
  memberId: number | null;
  type: Category;
  title: string;
  status: string;
  role: string;
  authors: string;
  venue: string;
  ranking: string;
  index: string | null;
  memberIds: number[];
  source: 'gmail' | 'manual';
  forwarded: boolean | null;
  gmailId?: string;
  issues: string[];
  sourceId?: string;
  messageId?: string;
  isValid?: boolean;
  missingFields?: string[];
  warnings?: string[];
  reportPeriod?: string | null;
  monthlyTasks?: {
    done: { date: string; content: string }[] | null;
    planned: string[] | null;
  } | null;
};

export const normalize = (v: string) =>
  v.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[đĐ]/g, 'd').toLowerCase().replace(/[-‐‑–—\s]+/g, ' ').trim();

export function paperVenueKey(venue: string) {
  const value = normalize(venue).replace(/[^\p{L}\p{N}_]+/gu, '');
  const base = value.replace(/(?:19|20)\d{2}$/, '');
  // Explicit journal aliases, synchronized with backend/paper_identity.py.
  // Preserve years in conference editions and all unrecognized venue names.
  return new Set(['neurocomputing']).has(base) ? base : value;
}

export function displayVenue(report: Pick<Report, 'type' | 'venue'>) {
  return report.type === 'Paper' && paperVenueKey(report.venue) === 'neurocomputing'
    ? 'Neurocomputing' : report.venue;
}

export function workKey(r: Report) {
  return [
    r.type,
    r.type === 'Paper' ? normalize(r.title).replace(/[^\p{L}\p{N}_]+/gu, '') : normalize(r.title),
    r.type === 'Paper' ? paperVenueKey(r.venue) : normalize(r.venue).replace(/[^\p{L}\p{N}_]+/gu, ''),
    r.type === 'Báo cáo tháng' ? (r.memberId ?? r.id) : '',
  ].join('|');
}

export function uniqueWorks(reports: Report[]) {
  const grouped = new Map<string, Report>();
  for (const report of [...reports].sort((a, b) => b.date.localeCompare(a.date))) {
    const key = workKey(report);
    const old = grouped.get(key);
    grouped.set(
      key,
      old
        ? {
            ...old,
            memberIds: [...new Set([...old.memberIds, ...report.memberIds])],
            kpiMemberIds: [...new Set([...creditedIds(old), ...creditedIds(report)])],
          }
        : report
    );
  }
  return [...grouped.values()];
}

/** Group paper rows for display, retaining every source record and its owner. */
export function reportGroups(reports: Report[]): Report[][] {
  const groups = new Map<string, Report[]>();
  for (const report of reports) {
    const key = report.type === 'Paper' ? workKey(report) : `record:${report.id}`;
    const group = groups.get(key) ?? [];
    group.push(report);
    groups.set(key, group);
  }
  return [...groups.values()];
}

/** Both ends included, as YYYY-MM; null means all time. */
export type MonthRange = { from: string; to: string } | null;

export function inRange(date: string, range: MonthRange) {
  const month = date.slice(0, 7);
  return !range || (range.from <= month && month <= range.to);
}
export const monthLabel = (key: string) => `${key.slice(5)}/${key.slice(0, 4)}`;

export function participation(reports: Report[]) {
  const works = uniqueWorks(reports);
  return members
    .map(m => {
      const own = works.filter(r => creditedIds(r).includes(m.id)), papers = own.filter(r => r.type === 'Paper');
      return {
        ...m,
        count: own.length,
        reported: reports.filter(r => r.memberId === m.id && creditedIds(r).includes(m.id)).length,
        journal: papers.filter(r => publicationKind(r) === 'journal').length,
        conference: papers.filter(r => publicationKind(r) === 'conference').length,
        ranks: [...rankCounts(papers)],
      };
    })
    .sort((a, b) => b.count - a.count || a.id - b.id);
}

/** Every month between two YYYY-MM keys, both included. */
function monthsBetween(first: string, last: string) {
  let [y, m] = first.split('-').map(Number);
  const keys: string[] = [];
  for (let key = first; key <= last; key = `${y}-${String(m).padStart(2, '0')}`) {
    keys.push(key);
    if (++m > 12) { m = 1; y++; }
  }
  return keys;
}
/** Chart buckets: the days of a single chosen month, else months, else years once the span passes two years.
 *  A key is the start of the dates it holds (2026, 2026-10 or 2026-10-05). */
export function trend(reports: Report[], range: MonthRange) {
  const dated = reports.map(r => r.date.slice(0, 7)).sort();
  const months = range ? monthsBetween(range.from, range.to) : dated.length ? monthsBetween(dated[0], dated[dated.length - 1]) : [];
  const oneYear = new Set(months.map(key => key.slice(0, 4))).size === 1;
  let keys = months;
  if (range && months.length === 1) {
    const [y, m] = months[0].split('-').map(Number);
    keys = Array.from({ length: new Date(y, m, 0).getDate() }, (_, i) => `${months[0]}-${String(i + 1).padStart(2, '0')}`);
  } else if (months.length > 24) keys = [...new Set(months.map(key => key.slice(0, 4)))];
  const works = uniqueWorks(reports);
  return keys.map(key => {
    const [y, m, d] = key.split('-');
    const label = d ?? (!m ? y : oneYear ? `T${Number(m)}` : `${Number(m)}/${y.slice(2)}`);
    const title = d ? `Ngày ${d}/${m}/${y}` : m ? `Tháng ${Number(m)}/${y}` : `Năm ${y}`;
    const items = works.filter(r => r.date.startsWith(key));
    return { label, title, reports: reports.filter(r => r.date.startsWith(key)).length, works: items.length, items };
  });
}
export const JOURNAL_RANKS = ['Q1', 'Q2', 'Q3', 'Q4', 'Q-Unranked'] as const;
export const CONFERENCE_RANKS = ['A*', 'A', 'B', 'C', 'C-Unranked'] as const;
export const NO_RANK = 'Chưa rõ hạng';
const RANKS: readonly string[] = [...JOURNAL_RANKS, ...CONFERENCE_RANKS];
/** The ranking as the lists above write it, or NO_RANK. */
export function rankOf(r: Pick<Report, 'ranking'>) {
  const key = normalize(r.ranking).toUpperCase().replace(/ /g, '-');
  return RANKS.find(rank => rank.toUpperCase() === key) ?? NO_RANK;
}
/** How many papers hold each rank, in the order of the lists; ranks nobody holds are left out. */
export function rankCounts(papers: Report[]) {
  const counts = new Map<string, number>();
  for (const rank of [...RANKS, NO_RANK]) {
    const count = papers.filter(r => rankOf(r) === rank).length;
    if (count) counts.set(rank, count);
  }
  return counts;
}
export function publicationKind(r: Pick<Report, 'ranking'>): 'journal' | 'conference' | 'unknown' {
  const rank = rankOf(r);
  return (JOURNAL_RANKS as readonly string[]).includes(rank) ? 'journal' : (CONFERENCE_RANKS as readonly string[]).includes(rank) ? 'conference' : 'unknown';
}
