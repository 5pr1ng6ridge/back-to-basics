// The same small set of controls appears in the header, reader and sidebar.
const paths={
  home:'M3 10.5 12 3l9 7.5M5 9v12h5v-7h4v7h5V9',
  graph:'M7 7l9 2M6 9l3 8m3 0 5-5M8 6a2.7 2.7 0 1 1-5.4 0A2.7 2.7 0 1 1 8 6ZM21 10a2.7 2.7 0 1 1-5.4 0A2.7 2.7 0 1 1 21 10ZM13 19a2.7 2.7 0 1 1-5.4 0A2.7 2.7 0 1 1 13 19Z',
  settings:'M3 6h8m4 0h6M3 12h2m4 0h12M3 18h11m4 0h3M15 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0ZM9 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0Zm9 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0Z',
  book:'M12 6Q8 3 2 5v14q6-2 10 1 4-3 10-1V5Q16 3 12 6v14',
  list:'M3 6h1m4 0h13M3 12h1m4 0h13M3 18h1m4 0h13',
  follow:'M5 3h14v18l-7-5-7 5ZM9 9l2 2 4-4',
  chat:'M3 4h18v13H9l-6 4V4Zm5 5h8m-8 4h5',
  compose:'M12 4H4v16h16v-8M9 15l1-4 9-9 3 3-9 9Z',
  close:'M5 5l14 14M19 5 5 19',
  next:'M4 12h16m-7-7 7 7-7 7',
  add:'M4 12h16M12 4v16',
  send:'M12 20V4m-7 7 7-7 7 7',
  save:'M4 12l5 5L20 6',
  sigma:'M18 5H6l6 7-6 7h12',
  expand:'M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6',
  shrink:'M9 3v6H3m12-6v6h6m0 6h-6v6M3 15h6v6',
};
export function Icon({name,size=19}:{name:keyof typeof paths;size?:number}) {
  return <svg aria-hidden="true" className="desk-icon" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d={paths[name]}/></svg>;
}
