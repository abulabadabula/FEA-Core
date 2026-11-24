import { pause } from './events.ts';

/** No extra requests: only pace the writes/reads already required by a user run. */
export class AnalysisPacing {
  private readAt=0;
  private writeAt=0;
  async wait(cloud:boolean,write:boolean,signal:AbortSignal) {
    signal.throwIfAborted();
    if(!cloud)return;
    const now=Date.now(),start=Math.max(now,write?this.writeAt:this.readAt);
    if(write)this.writeAt=start+11000;else this.readAt=start+3000;
    await pause(start-now,signal);signal.throwIfAborted();
  }
}
