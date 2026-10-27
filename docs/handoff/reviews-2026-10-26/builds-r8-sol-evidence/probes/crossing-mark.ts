import { execFileSync } from 'node:child_process';
import { constants, existsSync, openSync, writeSync, closeSync, renameSync, rmSync, readFileSync } from 'node:fs';
import { chromium } from 'playwright';
import { B1, CHROMIUM, cliBuild, domContent, generation, load, plan, poll, same, settle, sleep, truth, watch } from './lib';
const gate='/tmp/reflow-r8-sol/read-gate.fifo';
let browser: Awaited<ReturnType<typeof chromium.launch>> | undefined;
function release() {
  if(!existsSync(gate)) return;
  renameSync(gate,gate+'.released');
  const fd=openSync(gate+'.released',constants.O_RDWR|constants.O_NONBLOCK);
  writeSync(fd,'x'); closeSync(fd); rmSync(gate+'.released');
}
try {
  plan();
  await settle(B1,'/docs/fw9');
  console.log('initial',JSON.stringify(await load(B1,'fw9')));
  cliBuild('fw9');
  const first=generation('fw9'), firstTruth=truth('fw9');
  await poll(B1); await sleep(100);
  rmSync(gate,{force:true}); rmSync(gate+'.ready',{force:true});
  execFileSync('mkfifo',[gate]);
  console.log('trigger',JSON.stringify(await load(B1,'fw9')));
  for(let i=0;i<100&&!existsSync(gate+'.ready');i++) await sleep(50);
  if(!existsSync(gate+'.ready')) throw new Error('read did not reach gate');
  console.log('readHeld',JSON.stringify({first,firstTruth}));
  cliBuild('fw9');
  const final=generation('fw9'), want=truth('fw9');
  console.log('secondDone',JSON.stringify({final,want,publication:await poll(B1)}));
  await sleep(100);
  release(); await sleep(250);
  const rows=[];
  for(let i=0;i<8;i++) { rows.push({published:await poll(B1),...await load(B1,'fw9')}); await sleep(500); }
  console.log('loadsAfterRelease',JSON.stringify(rows));
  browser=await chromium.launch({executablePath:CHROMIUM});
  const page=await (await browser.newContext()).newPage(); const w=watch(page);
  await page.goto(B1+'/docs/fw9'); await sleep(18000);
  console.log('browserAfter18s',JSON.stringify({want,shown:await domContent(page),refreshes:w.refreshes,polls:w.polls.map(p=>p.fw9),reloads:w.reloads}));
  console.log('finalJob',JSON.stringify((await (await fetch(B1+'/api/builds')).json()).recent[0]));
} finally { release(); await browser?.close(); }
