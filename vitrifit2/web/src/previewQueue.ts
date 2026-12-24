// Drawings of a figure that is being edited. The server draws one figure at a time and finishes what it has begun, so
// only one request is open. Changes made meanwhile wait for it, and only the newest of them is drawn next.
export type Drawn<O>={key:string;result:O};
type Options<I,O>={
  run:(input:I,signal:AbortSignal)=>Promise<O>;
  done:(d:Drawn<O>)=>void; failed:(key:string,error:unknown)=>void;
  drop:(result:O)=>void; // an outdated drawing is never shown
  wait?:number; // pause in typing before a drawing starts
  patience?:number; // a newer change waits this long for a drawing that hangs
};
export function previewQueue<I,O>({run,done,failed,drop,wait=250,patience=15000}:Options<I,O>) {
  let wanted:{key:string;input:I}|null=null, open:{key:string;stop:AbortController}|null=null;
  let timer:ReturnType<typeof setTimeout>|undefined, hang:ReturnType<typeof setTimeout>|undefined, ready=false;
  const next=()=>{
    if(!wanted||!ready||open)return;
    const {key,input}=wanted, mine={key,stop:new AbortController()};
    open=mine;
    const finish=(act:()=>void,otherwise?:()=>void)=>{
      if(open===mine){open=null;clearTimeout(hang);}
      if(wanted?.key===key&&!mine.stop.signal.aborted){wanted=null;act();}else otherwise?.();
      next();
    };
    run(input,mine.stop.signal).then(result=>finish(()=>done({key,result}),()=>drop(result)),error=>finish(()=>failed(key,error)));
  };
  return {
    /** Ask for the drawing of `key`. It replaces every earlier wish. */
    want(key:string,input:I) {
      if(wanted?.key===key)return;
      wanted={key,input};ready=false;clearTimeout(timer);clearTimeout(hang);
      timer=setTimeout(()=>{ready=true;next();},wait);
      if(open&&open.key!==key){const old=open;hang=setTimeout(()=>{if(open===old){open=null;old.stop.abort();next();}},patience);}
    },
    /** Nothing is wanted any more, for example because the draft went back to what is shown. */
    clear() {wanted=null;ready=false;clearTimeout(timer);clearTimeout(hang);},
    close() {this.clear();open?.stop.abort();open=null;},
  };
}
