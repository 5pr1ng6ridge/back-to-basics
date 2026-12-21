import type { MathKey } from './mathkeys';
import type { CourseTeaching } from './teaching';
export interface Bookmark { unit: string; anchor?: string; at?: string; note?:string; step?:string }
export interface Unit { id: string; title: string; chapter: string; state: 'done'|'active'|'ready'|'locked'; has_lesson: boolean; mode?:string; pages?: {sid:string; printed:[string|number,string|number]} }
// Where a 支线 (track) started: a fragment, or a unit of a course or of another track. Titles are null when the target is gone.
export type OriginRef={type:'fragment';id:string;title:string|null;quote?:string}|{type:'unit';course:string;unit:string;title:string|null;course_title:string|null;quote?:string};
export type TrackStatus='active'|'paused'|'done';
export interface TrackInfo {goal?:string;status?:TrackStatus;origin?:OriginRef|null}
export interface CourseData { course: { id:string; title:string; kind?:'course'|'track'; materials:{id:string; title:string; short?:string; page_count:number}[]; teaching?:CourseTeaching; math_keys?:MathKey[]|null }&TrackInfo; units:Unit[]; bookmark:Bookmark|null }
export interface Lesson { notes?:{id:string;title:string}[]; unit:string; title:string; md:string; mtime:number|string }
export interface Verdict { verdict:'correct'|'incorrect'|'partial'|'pending'; detail:string|null }
interface Base { v:1; id:string }
export interface Lincomb extends Base { title?:string; vectors:{name:string; value:[number,number]}[]; coeffs?:{name?:string; min?:number; max?:number; step?:number; value?:number}[]; target?:[number,number]; showSpan?:boolean; range?:number; submit?:boolean }
export interface Rowreduce extends Base { title?:string; A:(string|number)[][]; b?:(string|number)[]; goal?:'upper'|'rref'; allow?:('eliminate'|'swap'|'scale')[]; showMultipliers?:boolean; submit?:boolean }
export interface Choice { id:string; text:string }
export interface Predict extends Base { prompt:string; kind:'mcq'|'numeric'|'text'; choices?:Choice[]; reveal:string }
export interface Quiz extends Base { prompt:string; kind:'numeric'|'vector'|'matrix'|'expr'|'mcq'|'text'; choices?:Choice[]; multi?:boolean; placeholder?:string }
// widget:figure (schemas/widgets/figure.schema.json). Coordinates are numbers or expression strings (lib/expr.ts).
export type FigExpr=number|string;
export type FigPair=[FigExpr,FigExpr];
export type FigColor='blue'|'red'|'green'|'orange'|'ink'|'accent'|'muted';
interface FigStroke { color?:FigColor; style?:'solid'|'dashed'; label?:string }
export type FigureItem=
  |({type:'function'; y:string; domain?:FigPair; labelAt?:FigExpr}&FigStroke)
  |({type:'parametric'; x:string; y:string; t:FigPair}&FigStroke)
  |{type:'area'; top:string; bottom?:string; x:FigPair; color?:FigColor; label?:string}
  |{type:'bars'; data:FigPair[]; width?:number; color?:FigColor; label?:string}
  |{type:'point'; at:FigPair; id?:string; movable?:boolean; color?:FigColor; label?:string}
  |({type:'vector'; from?:FigPair; to:FigPair}&FigStroke)
  |({type:'segment'; from:FigPair; to:FigPair}&FigStroke)
  |({type:'line'; through:[FigPair,FigPair]}&FigStroke)
  |({type:'circle'; center:FigPair; r:FigExpr; fill?:boolean}&FigStroke)
  |({type:'polygon'; points:FigPair[]; fill?:boolean}&FigStroke)
  |{type:'text'; at:FigPair; tex:string; color?:FigColor};
export interface FigParam { name:string; label?:string; min:number; max:number; step?:number; value:number }
export interface Figure extends Base { title?:string; caption?:string; x:[number,number]; y:[number,number]; equal?:boolean; axes?:boolean; grid?:boolean; height?:number; params?:FigParam[]; readouts?:{label:string; value:FigExpr; digits?:number}[]; items:FigureItem[] }
export interface WidgetMap { lincomb2d:Lincomb; rowreduce:Rowreduce; predict:Predict; quiz:Quiz; figure:Figure }
export type WidgetType = keyof WidgetMap;

// from_chat: the answer shown came from the tutor chat (recorded with attempt_record), not from this page.
export interface AttemptEntry extends Verdict { answer:unknown; at:string; count:number; reviewed:boolean; from_chat?:boolean }
export interface Attempts {items:Record<string,AttemptEntry>}
export interface Material {id:string;title:string;short?:string;page_count?:number}
export interface MaterialPages {sid:string;title:string;short?:string;page_count:number;printed:(string|number|null)[];sizes:[number,number][]}
export interface CourseSummary extends TrackInfo {id:string;title:string;kind:'course'|'track';units_total:number;units_done:number;bookmark:Bookmark|null;next_ready:{id:string;title:string}|null;pending:number;created?:string}
export interface Courses {last:string|null;due:number;courses:CourseSummary[]}
export type NodeStatus='seed'|'placed'|'sprout';
export interface FragmentRow {id:string;title:string;status:NodeStatus;domain:string|null;captured:string|null;preview:string}
export interface Fragments {fragments:FragmentRow[];pending:number}
export interface NodeLink {id?:string;title:string;kind?:string;why?:string;missing?:boolean}
export interface NodeDetail {vault?:string;lessons?:{course:string;unit:string;title:string}[];id:string;kind:string;title:string;aliases:string[];path:string;status:NodeStatus|null;domain:string|null;captured:string|null;fragment:{raw:string;draft:string;question:string}|null;md:string;links_out:NodeLink[];links_in:NodeLink[];from?:{course:string;unit?:string|null;course_title:string|null;title:string|null}|null;branches?:{id:string;title:string;status:TrackStatus;units_done:number;units_total:number}[]}
export interface CaptureResult {id:string;status:NodeStatus;hints:{id:string;title:string}[]}
