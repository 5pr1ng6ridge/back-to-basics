import type { Unit } from '../lib/types';
const states={done:'✓ 已完成',active:'▶ 学习中',ready:'待学习',locked:'🔒 未解锁'};
export function OutlineView({units}:{units:Unit[]}) {
  const chapters=new Map<string,Unit[]>();
  for(const unit of units){const chapter=unit.chapter||'课程';chapters.set(chapter,[...chapters.get(chapter)??[],unit]);}
  return <article className="outline"><h1>课程目录</h1><p className="muted">从一个单元开始，循序理解每一步。</p>{[...chapters].map(([chapter,items])=><section key={chapter}><h2>{chapter}</h2><ul>{items.map(unit=><li key={unit.id} className={`unit-${unit.state}`}>{unit.has_lesson?<a href={`#/lesson/${encodeURIComponent(unit.id)}`}><span>{unit.title}</span><small>{states[unit.state]}</small></a>:<div aria-disabled="true"><span>{unit.title}<small className="no-lesson">课文尚未写入</small></span><small>{states[unit.state]}</small></div>}</li>)}</ul></section>)}</article>;
}
