import { pause } from './events.ts';

export type RequestOperation = 'read' | 'write' | 'heavy';
/** One authenticated API client. Server admission remains authoritative across tabs. */
export class AnalysisPacing {
  private reads:number[]=[];
  private writes:number[]=[];
  private heavy:number[]=[];
  async wait(operation:RequestOperation,signal:AbortSignal) {
    while(true){
      signal.throwIfAborted();
      const now=Date.now(),cutoff=now-61000;
      this.reads=this.reads.filter(t=>t>cutoff);this.writes=this.writes.filter(t=>t>cutoff);this.heavy=this.heavy.filter(t=>t>cutoff);
      const primary=operation==='write'?this.writes:this.reads, limit=operation==='write'?6:30;
      const until=Math.max(primary.length>=limit?primary[0]+61000:now,operation==='heavy'&&this.heavy.length>=6?this.heavy[0]+61000:now);
      if(until<=now){primary.push(now);if(operation==='heavy')this.heavy.push(now);return;}
      await pause(until-now,signal);
    }
  }
}
