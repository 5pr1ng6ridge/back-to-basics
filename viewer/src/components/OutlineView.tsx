import type { Unit } from '../lib/types';
const states={done:'已完成',active:'学习中',ready:'待学习',locked:'未解锁'};
const marks={done:'✓',active:'●',ready:'',locked:''};
export function OutlineView({units}:{units:Unit[]}) {
  const chapters=new Map<string,Unit[]>();
  for(const unit of units){const chapter=unit.chapter||'课程';chapters.set(chapter,[...chapters.get(chapter)??[],unit]);}
  return <article className="outline"><h1>课程目录</h1>{[...chapters].map(([chapter,items])=><section key={chapter}><h2>{chapter}</h2><ul>{items.map(unit=><li key={unit.id} className={`unit-${unit.state}`}>{unit.has_lesson?<a href={`#/lesson/${encodeURIComponent(unit.id)}`}><span>{unit.title}</span>{unit.state==='active'?<span className="status-chip status-placed">继续</span>:<i className="unit-mark" role="img" aria-label={states[unit.state]}>{marks[unit.state]}</i>}</a>:<div aria-disabled="true"><span>{unit.title}</span><i className="unit-mark" role="img" aria-label={`${states[unit.state]}，还没有课文`}/></div>}</li>)}</ul></section>)}</article>;
}
