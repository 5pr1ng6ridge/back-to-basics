import { createContext, useContext } from 'react';
import type { AttemptEntry } from './types';

export const AttemptsContext=createContext<{items:Record<string,AttemptEntry>;ready:boolean}>({items:{},ready:true});
export function useSavedAttempt(id:string) {
  const {items,ready}=useContext(AttemptsContext);
  return {saved:items[id],ready};
}
