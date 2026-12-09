import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';

type PendingEdit = { apply:()=>boolean; discard:()=>void };
const NavigationContext = createContext({
  navigate: (action:()=>void, _onDismiss?:()=>void) => action(),
  register: (_edit:PendingEdit|null) => {},
});
export const useInspectionNavigation = () => useContext(NavigationContext);

export function InspectionNavigation({children}:{children:ReactNode}) {
  const editor=useRef<PendingEdit|null>(null);
  const [pending,setPending]=useState<{action:()=>void;onDismiss?:()=>void}|null>(null);
  const register=useCallback((edit:PendingEdit|null)=>{editor.current=edit;},[]);
  useEffect(()=>{
    const warn=(event:BeforeUnloadEvent)=>{if(editor.current){event.preventDefault();event.returnValue='';}};
    window.addEventListener('beforeunload',warn);
    return()=>window.removeEventListener('beforeunload',warn);
  },[]);
  const navigate=useCallback((action:()=>void,onDismiss?:()=>void)=>{
    if(editor.current)setPending({action,onDismiss});
    else action();
  },[]);
  function dismiss() {
    pending?.onDismiss?.();
    setPending(null);
  }
  function proceed(apply:boolean) {
    if(apply&&editor.current&&!editor.current.apply()){dismiss();return;}
    if(!apply)editor.current?.discard();
    editor.current=null;
    const action=pending?.action;
    setPending(null);
    setTimeout(()=>action?.(),0);
  }
  return <NavigationContext.Provider value={{navigate,register}}>
    {children}
    <Dialog open={!!pending} onOpenChange={open=>{if(!open)dismiss();}}>
      <DialogContent><DialogHeader><DialogTitle>Unapplied object changes</DialogTitle></DialogHeader>
        <p className="text-sm">Apply or discard the current changes before continuing.</p>
        <div className="flex flex-wrap gap-2">
          <Button onClick={()=>proceed(true)}>Apply and continue</Button>
          <Button variant="outline" onClick={()=>proceed(false)}>Discard and continue</Button>
          <Button variant="outline" onClick={dismiss}>Stay here</Button>
        </div>
      </DialogContent>
    </Dialog>
  </NavigationContext.Provider>;
}
