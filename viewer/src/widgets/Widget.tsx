import { Component, type ReactNode } from 'react';
import { parseWidget } from '../lib/widgets';
import { Question } from './Questions';
import { Lincomb2d } from './Lincomb2d';
import { Rowreduce } from './Rowreduce';
import { Figure } from './Figure';
function ErrorCard({message}:{message:string}) {return <section className="widget-error" role="alert"><strong>组件暂时无法显示</strong><p>{message}</p></section>;}
class WidgetBoundary extends Component<{children:ReactNode},{error:string|null}> {
  state:{error:string|null}={error:null};
  static getDerivedStateFromError(error:Error){return {error:error.message};}
  render(){return this.state.error?<ErrorCard message={this.state.error}/>:this.props.children;}
}
function Content({type,source}:{type:string;source:string}) {
  switch(type) {
    case 'quiz': return <Question data={parseWidget(type,source)}/>;
    case 'predict': return <Question data={parseWidget(type,source)} predict/>;
    case 'rowreduce': return <Rowreduce data={parseWidget(type,source)}/>;
    case 'lincomb2d': return <Lincomb2d data={parseWidget(type,source)}/>;
    case 'figure': return <Figure data={parseWidget(type,source)}/>;
    default: return <ErrorCard message={`未知组件：${type}`}/>;
  }
}
export function Widget({type,source}:{type:string;source:string}) {return <WidgetBoundary key={`${type}:${source}`}><Content type={type} source={source}/></WidgetBoundary>;}
