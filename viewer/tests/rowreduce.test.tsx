// @vitest-environment jsdom
import { StrictMode } from 'react';
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { Widget } from '../src/widgets/Widget';

const initialMatrix=[['1','2','5'],['3','4','6']];
const scaledMatrix=[['1','2','5'],['6','8','12']];
function matrix() {
  return within(screen.getByRole('table',{name:'增广矩阵'})).getAllByRole('row').map(row=>within(row).getAllByRole('cell').map(cell=>cell.textContent));
}
function operation(op:string,i:string,j:string,l:string) {
  fireEvent.change(screen.getByLabelText('操作'),{target:{value:op}});
  fireEvent.change(screen.getByLabelText('行 i'),{target:{value:i}});
  if(op!=='scale')fireEvent.change(screen.getByLabelText('行 j'),{target:{value:j}});
  if(op!=='swap')fireEvent.change(screen.getByLabelText('行变换因子'),{target:{value:l}});
  fireEvent.click(screen.getByRole('button',{name:'应用'}));
}
function renderWidget() {
  return render(<StrictMode><Widget type="rowreduce" source={JSON.stringify({v:1,id:'recovery',A:[[1,2],[3,4]],b:[5,6],allow:['eliminate','swap','scale']})}/></StrictMode>);
}

afterEach(cleanup);

describe('Rowreduce invalid operation recovery',()=>{
  it.each([
    {op:'eliminate',i:'2',j:'2',l:'3',error:'请选择两个不同的行'},
    {op:'swap',i:'2',j:'2',l:'',error:'请选择两个不同的行'},
    {op:'scale',i:'2',j:'',l:'0',error:'缩放因子不能为 0'},
  ])('keeps matrix and history after invalid $op, then allows apply and undo',invalid=>{
    const {container}=renderWidget();
    operation('scale','2','','2');
    expect(matrix()).toEqual(scaledMatrix);
    expect(container.querySelectorAll('.row-history li')).toHaveLength(1);

    operation(invalid.op,invalid.i,invalid.j,invalid.l);
    expect(screen.getByRole('alert').textContent).toBe(invalid.error);
    expect(screen.queryByText('组件暂时无法显示')).toBeNull();
    expect(matrix()).toEqual(scaledMatrix);
    expect(container.querySelectorAll('.row-history li')).toHaveLength(1);
    expect((screen.getByRole('button',{name:'撤销'}) as HTMLButtonElement).disabled).toBe(false);

    operation('eliminate','2','1','6');
    expect(screen.queryByRole('alert')).toBeNull();
    expect(matrix()).toEqual([['1','2','5'],['0','-4','-18']]);
    expect(screen.getByRole('status').textContent).toContain('完成');
    expect(container.querySelectorAll('.row-history li')).toHaveLength(2);

    fireEvent.click(screen.getByRole('button',{name:'撤销'}));
    expect(matrix()).toEqual(scaledMatrix);
    expect(container.querySelectorAll('.row-history li')).toHaveLength(1);
    expect(screen.queryByRole('status')).toBeNull();
    fireEvent.click(screen.getByRole('button',{name:'撤销'}));
    expect(matrix()).toEqual(initialMatrix);
    expect(container.querySelectorAll('.row-history li')).toHaveLength(0);
    expect((screen.getByRole('button',{name:'撤销'}) as HTMLButtonElement).disabled).toBe(true);
  });

  it('recovers when the first operation is invalid',()=>{
    const {container}=renderWidget();
    operation('scale','2','','0');
    expect(screen.getByRole('alert').textContent).toBe('缩放因子不能为 0');
    expect(matrix()).toEqual(initialMatrix);
    expect(container.querySelectorAll('.row-history li')).toHaveLength(0);
    expect((screen.getByRole('button',{name:'撤销'}) as HTMLButtonElement).disabled).toBe(true);

    operation('scale','2','','2');
    expect(screen.queryByRole('alert')).toBeNull();
    expect(matrix()).toEqual(scaledMatrix);
    fireEvent.click(screen.getByRole('button',{name:'撤销'}));
    expect(matrix()).toEqual(initialMatrix);
  });
});
