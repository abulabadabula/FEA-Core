import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';

type PendingEdit = { apply:()=>boolean; discard:()=>void };
const NavigationContext = createContext({
  navigate: (action:()=>void) => action(),
  register: (_edit:PendingEdit|null) => {},
});
export const useInspectionNavigation = () => useContext(NavigationContext);

export function InspectionNavigation({children}:{children:ReactNode}) {
  const editor=useRef<PendingEdit|null>(null);
  const [pending,setPending]=useState<(()=>void)|null>(null);
  const register=useCallback((edit:PendingEdit|null)=>{editor.current=edit;},[]);
  useEffect(()=>{
    const warn=(event:BeforeUnloadEvent)=>{if(editor.current){event.preventDefault();event.returnValue='';}};
    window.addEventListener('beforeunload',warn);
    return()=>window.removeEventListener('beforeunload',warn);
  },[]);
  const navigate=useCallback((action:()=>void)=>{
    if(editor.current)setPending(()=>action);
    else action();
  },[]);
  function proceed(apply:boolean) {
    if(apply&&editor.current&&!editor.current.apply()){setPending(null);return;}
    if(!apply)editor.current?.discard();
    editor.current=null;
    const action=pending;
    setPending(null);
    setTimeout(()=>action?.(),0);
  }
  return <NavigationContext.Provider value={{navigate,register}}>
    {children}
    <Dialog open={!!pending} onOpenChange={open=>{if(!open)setPending(null);}}>
      <DialogContent><DialogHeader><DialogTitle>Unapplied object changes</DialogTitle></DialogHeader>
        <p className="text-sm">Apply or discard the current changes before continuing.</p>
        <div className="flex flex-wrap gap-2">
          <Button onClick={()=>proceed(true)}>Apply and continue</Button>
          <Button variant="outline" onClick={()=>proceed(false)}>Discard and continue</Button>
          <Button variant="outline" onClick={()=>setPending(null)}>Stay here</Button>
        </div>
      </DialogContent>
    </Dialog>
  </NavigationContext.Provider>;
}
