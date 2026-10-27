import { chromium } from 'playwright';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { CHROMIUM, settle, sleep, watch } from './lib';
const base='http://127.0.0.1:3464', root='/tmp/reflow-r8-sol/data-http';
const file=root+'/.builds/publications.json';
mkdirSync(root+'/.builds',{recursive:true});
const current=()=>{try{return JSON.parse(readFileSync(file,'utf8')).fw9.generation;}catch{return 0;}};
const bump=()=>{const g=current()+1; writeFileSync(file,JSON.stringify({fw9:{generation:g,publishedAt:Date.now(),publishing:null}}));return g;};
const browser=await chromium.launch({executablePath:CHROMIUM});
try {
 if(!current()) bump();
 for(const disable of [false,true]) {
  await settle(base,'/docs/fw9');
  const context=await browser.newContext(); const page=await context.newPage();
  const cdp=await context.newCDPSession(page); await cdp.send('Network.enable');
  if(disable) await cdp.send('Network.setCacheDisabled',{cacheDisabled:true});
  const network:unknown[]=[];
  cdp.on('Network.responseReceived',r=>{
   if(r.response.url.includes('/docs/fw9?')) network.push({url:r.response.url,fromDiskCache:r.response.fromDiskCache,fromPrefetchCache:r.response.fromPrefetchCache,cache:r.response.headers['x-nextjs-cache'],status:r.response.status});
  });
  const w=watch(page); await page.goto(base+'/docs/fw9');
  for(let i=0;i<100&&w.polls.length<2;i++) await sleep(100);
  const n=w.refreshes.length; const g=bump();
  await sleep(9000);
  console.log(JSON.stringify({disableHttpCache:disable,published:g,refreshes:w.refreshes.slice(n),network}));
  await context.close();
 }
} finally {await browser.close();}
