import { Icon } from './Icon';
import { Fragment, type ReactNode, type Ref } from 'react';
// One header for every desk page: where you are on the left (desk / course / unit), what you can do here on the right.
export function DeskHeader({trail=[],actions,ref,home=false}:{trail?:ReactNode[];actions?:ReactNode;ref?:Ref<HTMLElement>;home?:boolean}) {
  return <header className="app-header" ref={ref}>
    <nav className="crumbs" aria-label="位置">
      <a className="brand" href="/" title="主页" aria-label="主页" aria-current={home?'page':undefined}><Icon name="home" size={22}/></a>
      {trail.map((item,i)=><Fragment key={i}><span className="crumb-sep" aria-hidden="true">/</span>{item}</Fragment>)}
    </nav>
    {actions&&<div className="header-actions">{actions}</div>}
  </header>;
}
