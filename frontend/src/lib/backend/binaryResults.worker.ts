import { decodeResultPage } from './binaryResults';

const scope=self as unknown as {
  onmessage:((event:MessageEvent<ArrayBuffer>)=>void)|null;
  postMessage:(message:unknown)=>void;
};
scope.onmessage=event=>{
  try{scope.postMessage({ok:true,value:decodeResultPage(event.data)});}
  catch{scope.postMessage({ok:false});}
};
