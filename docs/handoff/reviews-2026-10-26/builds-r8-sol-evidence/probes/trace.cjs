const promises = require('node:fs/promises');
const realRead = promises.readFile;
let held = false;
promises.readFile = async function(path, ...args) {
 const contents = await realRead.call(this,path,...args);
 const gate = '/tmp/reflow-r8-sol/read-gate.fifo';
 if (!held && String(path) === '/tmp/reflow-r8-sol/builds/web/public/docs/fw9/manifest.json' && require('fs').existsSync(gate)) {
   held=true;
   require('fs').writeFileSync(gate+'.ready', JSON.stringify({time:Date.now()}));
   await realRead.call(this,gate);
 }
 return contents;
};
for (const method of ['log','debug','error']) {
 const original=console[method];
 console[method]=(...args)=>original.call(console,Date.now(),...args);
}
const Module = require('module');
const original = Module._load;
const patched = new WeakSet();
const fs = require('fs');
function log(...args) { fs.appendFileSync('/tmp/reflow-r8-sol/cache-trace.jsonl', JSON.stringify({ time: Date.now(), ...Object.assign({}, ...args) })+'\n'); }
Module._load = function(request,parent,isMain) {
  const result = original.apply(this,arguments);
  if (request.includes('response-cache') && result?.default?.prototype?.handleGet && !patched.has(result.default.prototype)) {
    const proto=result.default.prototype; patched.add(proto);
    const get=proto.handleGet;
    proto.handleGet = function(key,generator,ctx,resolve) {
      log({event:'handleGet', key, context:{prefetch:ctx.isPrefetch, fallback:ctx.isFallback, ppr:ctx.isRoutePPREnabled}});
      return get.call(this,key,async (...args)=>{
        log({event:'generate-start',key,args});
        const r=await generator(...args); log({event:'generate-end',key,kind:r?.value?.kind,postponed:!!r?.value?.postponed,control:r?.cacheControl}); return r;
      },ctx,(value)=>{log({event:'resolve',key,stale:value?.isStale,modified:value?.lastModified}); return resolve(value)});
    };
  }
  if (request.includes('incremental-cache') && result?.IncrementalCache?.prototype?.get && !patched.has(result.IncrementalCache.prototype)) {
    const proto=result.IncrementalCache.prototype; patched.add(proto);
    const get=proto.get;
    proto.get=async function(key,ctx) { const r=await get.call(this,key,ctx); log({event:'incremental-get',key,stale:r?.isStale,modified:r?.lastModified}); return r; };
  }
  if (result?.routeModule?.getResponseCache && !patched.has(result.routeModule)) {
    const route = result.routeModule; patched.add(route);
    const cacheFactory=route.getResponseCache;
    route.getResponseCache=function(req) {
      const cache=cacheFactory.call(this,req);
      if (!patched.has(cache)) {
        patched.add(cache);
        for (const method of ['handleGet','handleRevalidate']) {
          const fn=cache[method];
          cache[method]=async function(...args) {
            const key=args[0];
            log({event:method+'-start',key,url:req.url});
            const result=await fn.apply(this,args);
            const data=result?.value?.rscData?.toString();
            log({event:method+'-end',key,url:req.url,stale:result?.isStale,stamps:data?.match(/"generations":(\{[^}]*\})/)?.[1]});
            return result;
          };
        }
      }
      return cache;
    };
  }
  if (request === 'http' || request === 'node:http') {
    if (!patched.has(result.Server.prototype)) {
      patched.add(result.Server.prototype);
      const emit=result.Server.prototype.emit;
      result.Server.prototype.emit=function(name,...args) {
        if(name==='request') { const [req,res]=args; log({event:'http-start',url:req.url,headers:req.headers}); res.once('finish',()=>log({event:'http-finish',url:req.url,status:res.statusCode,cache:res.getHeader('x-nextjs-cache')})); }
        return emit.call(this,name,...args);
      };
    }
  }
  return result;
}
