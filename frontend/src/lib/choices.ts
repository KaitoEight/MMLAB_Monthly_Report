/** The values a report field can take, so they are picked from a list instead of typed (typos such as "A-ranked" or "C-unrank"). */
export type Choice = readonly [value: string, label: string];

export const STATUS_PAPER: Choice[] = [['Accepted', 'Accepted · Đã được chấp nhận'], ['Submitted', 'Submitted · Đã nộp'], ['Published', 'Published · Đã xuất bản'], ['Revision', 'Revision · Đang chỉnh sửa theo phản biện']];
export const STATUS_PROJECT: Choice[] = [['Completed', 'Completed · Đã hoàn thành'], ['Accepted', 'Accepted · Đã được chấp nhận'], ['Submitted', 'Submitted · Đã nộp']];
export const ROLE: Choice[] = [['First author', 'First author'], ['Co-author', 'Co-author']];
export const INDEX: Choice[] = [['Scopus', 'Scopus'], ['ISI', 'ISI'], ['Scopus; ISI', 'Scopus; ISI']];
// Same sets as the backend validator (mmlab_pipeline/validator.py): papers and projects rank differently.
export const RANKING_PAPER: Choice[] = ['A*', 'A', 'B', 'C', 'C-Unranked', 'Q1', 'Q2', 'Q3', 'Q4', 'Q-Unranked'].map(v => [v, v] as const);
export const RANKING_PROJECT: Choice[] = ['C', 'CS1', 'B', 'A', 'NAFOSTED', 'Bộ', 'ĐHQG'].map(v => [v, v] as const);

export const statusChoices = (type: string): Choice[] => (type === 'Đề tài' || type === 'NCS' ? STATUS_PROJECT : STATUS_PAPER);
export const rankingChoices = (type: string): Choice[] => (type === 'Đề tài' ? RANKING_PROJECT : RANKING_PAPER);
