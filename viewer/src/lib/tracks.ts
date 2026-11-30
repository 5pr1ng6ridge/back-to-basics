import type { CourseSummary, OriginRef, TrackStatus } from './types';
import { nodeHref } from './markdown';

export const trackStatusLabel:Record<TrackStatus,string>={active:'进行中',paused:'已搁置',done:'已走完'};
const order:Record<TrackStatus,number>={active:0,paused:1,done:2};
// Active tracks first, then paused, then finished; most recently touched first within each group.
export function sortTracks(tracks:CourseSummary[]):CourseSummary[] {
  const touched=(t:CourseSummary)=>t.bookmark?.at??t.created??'';
  return [...tracks].sort((a,b)=>order[a.status??'active']-order[b.status??'active']||touched(b).localeCompare(touched(a)));
}
export function originHref(origin:OriginRef):string {
  return origin.type==='fragment'?nodeHref(origin.id):`/c/${encodeURIComponent(origin.course)}/#/lesson/${encodeURIComponent(origin.unit)}`;
}
export function originLabel(origin:OriginRef):string {
  if(origin.type==='fragment')return origin.title?`碎片「${origin.title}」`:'一条已删除的碎片';
  if(!origin.title)return origin.course_title??origin.course;
  return origin.course_title?`${origin.course_title} · ${origin.title}`:origin.title;
}
