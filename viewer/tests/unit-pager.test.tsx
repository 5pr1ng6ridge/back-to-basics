// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { UnitPager } from '../src/App';
import type { Unit } from '../src/lib/types';
const unit=(id:string,title:string,has_lesson=true):Unit=>({id,title,chapter:'第1章',state:'ready',has_lesson});
const units=[unit('u1','向量'),unit('u2','长度'),unit('u3','矩阵（未写）',false),unit('u4','消元')];
afterEach(cleanup);
describe('end of a lesson',()=>{
  it('points to the neighbouring readable units, skipping ones without a lesson',()=>{
    render(<UnitPager units={units} unit="u2"/>);
    expect(screen.getByRole('link',{name:/上一节\s*向量/}).getAttribute('href')).toBe('#/lesson/u1');
    expect(screen.getByRole('link',{name:/下一节\s*消元/}).getAttribute('href')).toBe('#/lesson/u4');
  });
  it('sends the reader back to the outline after the last unit',()=>{
    render(<UnitPager units={units} unit="u4"/>);
    expect(screen.getByRole('link',{name:/回到目录/}).getAttribute('href')).toBe('#/outline');
    expect(screen.queryByRole('link',{name:/下一节/})).toBeNull();
  });
  it('does not call a course finished while later units are unwritten',()=>{
    const {rerender}=render(<UnitPager units={units} unit="u4"/>);
    expect(screen.getByRole('link',{name:/这门课读完了/})).toBeTruthy();
    rerender(<UnitPager units={[...units,unit('u5','转置',false)]} unit="u4"/>);
    expect(screen.getByRole('link',{name:/讲义写到这里/})).toBeTruthy();expect(screen.queryByRole('link',{name:/这门课读完了/})).toBeNull();
  });
});
