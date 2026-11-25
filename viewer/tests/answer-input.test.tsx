// @vitest-environment jsdom
import { useState } from 'react';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { AnswerInput } from '../src/widgets/MathInput';
import { Card } from '../src/widgets/Shared';
function Harness({kind,initial=''}:{kind:string;initial?:string}) {
  const [text,setText]=useState(initial);
  return <AnswerInput kind={kind} text={text} setText={setText} selected={[]} setSelected={()=>{}}/>;
}
afterEach(cleanup);
describe('answer entry',()=>{
  it('inserts toolbar snippets at the selection and previews free-text math',()=>{
    const {container}=render(<Harness kind="text" initial="长度 v"/>);
    const field=screen.getByLabelText('你的答案') as HTMLTextAreaElement;
    field.setSelectionRange(3,4);fireEvent.click(screen.getByRole('button',{name:'长度（范数）'}));
    expect(field.value).toBe('长度 $\\|v\\|$');
    expect(container.querySelector('.answer-preview .katex')).toBeTruthy();
    field.setSelectionRange(0,2);fireEvent.keyDown(field,{key:'m',ctrlKey:true});
    expect(field.value).toBe('$长度$ $\\|v\\|$');
  });
  it('shows the parsed shape for vectors and hides previews that add nothing',()=>{
    const view=render(<Harness kind="vector" initial="1, 1/2"/>);
    expect(view.container.querySelector('.answer-preview annotation')?.textContent).toBe('\\begin{bmatrix}1\\\\\\frac{1}{2}\\end{bmatrix}');
    expect(screen.queryByRole('toolbar')).toBeNull();
    cleanup();render(<Harness kind="numeric" initial="8"/>);
    expect(document.querySelector('.answer-preview')).toBeNull();
  });
  it('renders math in widget titles without a paragraph wrapper',()=>{
    const {container}=render(<Card label="消元" title="化简 $A\boldsymbol{x}=\boldsymbol{b}$">x</Card>);
    expect(container.querySelector('.widget-heading strong .katex')).toBeTruthy();
    expect(container.querySelector('.widget-heading p')).toBeNull();
  });
});
