import type { ResultField,ResultSlice } from './contracts';

export const RESULT_BINARY_MEDIA='application/vnd.fea.result-slice.v1+binary';
export const MAX_RESULT_BYTES=524288;
export class ResultDecodeError extends Error {
  readonly code:string;
  constructor(code='RESULT_BINARY_INVALID'){super(code);this.code=code;}
}

// Narrow NPY2 subset: little-endian float64, C order, bounded rows and exactly six slots.
export function decodeResultBlock(buffer:ArrayBuffer):{rows:ResultField[];page:Record<string,unknown>|null}{
  try{
    if(buffer.byteLength<16||buffer.byteLength>MAX_RESULT_BYTES)throw new ResultDecodeError();
    const bytes=new Uint8Array(buffer),view=new DataView(buffer);
    const metadataLength=view.getUint32(0,true),npy=4+metadataLength;
    if(metadataLength<1||npy+12>=bytes.length)throw new ResultDecodeError();
    const decode=new TextDecoder('utf-8',{fatal:true});
    const metadata=JSON.parse(decode.decode(bytes.subarray(4,npy)));
    if(metadata?.version!=='fea-result-block/1'||!Array.isArray(metadata.rows)||metadata.rows.length>1000||(metadata.page!==null&&(typeof metadata.page!=='object'||Array.isArray(metadata.page))))throw new ResultDecodeError();
    if(![147,78,85,77,80,89,2,0].every((value,index)=>bytes[npy+index]===value))throw new ResultDecodeError();
    const headerLength=view.getUint32(npy+8,true),start=npy+12+headerLength;
    if(headerLength<1||headerLength>512||start>bytes.length)throw new ResultDecodeError();
    const header=decode.decode(bytes.subarray(npy+12,start));
    const match=/^\{'descr': '<f8', 'fortran_order': False, 'shape': \((\d+), 6\), \}\s+$/.exec(header);
    if(!match||Number(match[1])!==metadata.rows.length||bytes.length-start!==metadata.rows.length*48)throw new ResultDecodeError();
    const rows=metadata.rows.map((item:Record<string,unknown>,index:number)=>{
      if(!item||typeof item!=='object'||Array.isArray(item))throw new ResultDecodeError();
      const count=item._component_count;
      if(typeof count!=='number'||!Number.isInteger(count)||count<0||count>6||typeof item.entity_id!=='string'||typeof item.case_id!=='string'||typeof item.field!=='string')throw new ResultDecodeError();
      const availability=item.availability;
      const names=item.component_names;
      if(availability!==undefined&&(!Array.isArray(availability)||availability.length!==count||availability.some(v=>typeof v!=='boolean')))throw new ResultDecodeError();
      if(names!==undefined&&(!Array.isArray(names)||names.length!==count||names.some(v=>typeof v!=='string')))throw new ResultDecodeError();
      const components:Array<number|null>=[];
      for(let column=0;column<6;column++){
        const value=view.getFloat64(start+(index*6+column)*8,true);
        if(!Number.isFinite(value))throw new ResultDecodeError();
        if(column>=count){if(value!==0)throw new ResultDecodeError();continue;}
        if(Array.isArray(availability)&&!availability[column]){if(value!==0)throw new ResultDecodeError();components.push(null);}else components.push(value);
      }
      const {_component_count:unused,...fields}=item;void unused;
      return {...fields,components} as unknown as ResultField;
    });
    return {page:metadata.page,rows};
  }catch(error){if(error instanceof ResultDecodeError)throw error;throw new ResultDecodeError();}
}

export function decodeResultPage(buffer:ArrayBuffer):ResultSlice{
  const {rows,page}=decodeResultBlock(buffer);
  if(!page||typeof page.result_id!=='string'||!['passed','warning'].includes(String(page.quality))||!page.provenance||!Number.isInteger(page.scanned_rows)||Number(page.scanned_rows)<0||(page.next_cursor!==null&&typeof page.next_cursor!=='string'))throw new ResultDecodeError();
  return {...page,rows} as ResultSlice;
}

export async function decodeResultPageAsync(buffer:ArrayBuffer,signal:AbortSignal):Promise<ResultSlice>{
  signal.throwIfAborted();
  if(buffer.byteLength<65536||typeof Worker==='undefined'){
    const value=decodeResultPage(buffer);signal.throwIfAborted();return value;
  }
  return new Promise((resolve,reject)=>{
    const worker=new Worker(new URL('./binaryResults.worker.ts',import.meta.url),{type:'module'});
    const finish=()=>{signal.removeEventListener('abort',abort);worker.terminate();};
    const abort=()=>{finish();reject(signal.reason??new DOMException('Aborted','AbortError'));};
    signal.addEventListener('abort',abort,{once:true});
    worker.onmessage=event=>{finish();if(signal.aborted){reject(signal.reason);return;}if(event.data?.ok)resolve(event.data.value);else reject(new ResultDecodeError());};
    worker.onerror=()=>{finish();reject(new ResultDecodeError());};
    if(signal.aborted){abort();return;}
    worker.postMessage(buffer,[buffer]);
  });
}
