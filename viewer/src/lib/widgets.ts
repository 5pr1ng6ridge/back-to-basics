import Ajv2020 from 'ajv/dist/2020';
import lincomb2d from '@schemas/widgets/lincomb2d.schema.json';
import rowreduce from '@schemas/widgets/rowreduce.schema.json';
import predict from '@schemas/widgets/predict.schema.json';
import quiz from '@schemas/widgets/quiz.schema.json';
import figure from '@schemas/widgets/figure.schema.json';
import type { WidgetMap, WidgetType } from './types';
const ajv = new Ajv2020({allErrors:true, strict:false});
const validators = {lincomb2d:ajv.compile(lincomb2d),rowreduce:ajv.compile(rowreduce),predict:ajv.compile(predict),quiz:ajv.compile(quiz),figure:ajv.compile(figure)};
export function parseWidget<T extends WidgetType>(type:T, source:string):WidgetMap[T] {
  if (!Object.hasOwn(validators, type)) throw new Error(`未知组件：${type}`);
  let value:unknown;
  try {value = JSON.parse(source);} catch (error) {throw new Error(`JSON 无法解析：${error instanceof Error ? error.message : String(error)}`);}
  const validate = validators[type];
  if (!validate(value)) throw new Error(ajv.errorsText(validate.errors, {separator:'；', dataVar:'组件'}));
  return value as unknown as WidgetMap[T];
}
