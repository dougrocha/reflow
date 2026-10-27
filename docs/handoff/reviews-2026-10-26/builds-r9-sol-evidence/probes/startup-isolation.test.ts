import { afterEach, beforeEach, expect, test } from 'bun:test';
import { register } from '../src/instrumentation';
import { globalSupervisorState, realSupervisorIo } from '../src/lib/ask/ollama-supervisor';
import { setBuildsForTests } from '../src/lib/builds/system';
const env={...process.env};
const io={...realSupervisorIo};
const error=console.error;
let probes:number, starts:number, messages:string[];
beforeEach(()=>{
  process.env.NEXT_RUNTIME='nodejs';
  process.env.NODE_ENV='production';
  process.env.REFLOW_ASK_OLLAMA='auto';
  process.env.REFLOW_ASK_PROVIDER='ollama';
  process.env.OLLAMA_HOST='';
  process.env.REFLOW_BUILDS='1';
  probes=0;starts=0;messages=[];
  console.error=(...args)=>void messages.push(args.map(String).join(' '));
  // No network, process spawn, or Ollama server. Exercise the real startup error path.
  realSupervisorIo.fetch=async()=>{probes++;throw new Error('controlled network unavailable');};
  realSupervisorIo.onPath=()=>false;
  realSupervisorIo.spawn=()=>{throw new Error('unexpected process spawn');};
  setBuildsForTests({runner:{start:async()=>{starts++;}}} as never);
});
afterEach(async()=>{
  await Bun.sleep(10);
  Object.assign(realSupervisorIo,io);
  const state=globalSupervisorState();
  for(const key of Object.keys(state)) delete (state as any)[key];
  state.active=0;
  setBuildsForTests(undefined);
  console.error=error;
  process.env={...env};
});
test('Ollama startup failure does not prevent build runner startup',async()=>{
  await register();await Bun.sleep(10);
  expect(probes).toBe(1);expect(starts).toBe(1);
  expect(messages.some(s=>s.includes('could not start Ollama'))).toBe(true);
});
test('build runner startup failure is contained after Ollama has begun',async()=>{
  setBuildsForTests({runner:{start:async()=>{starts++;throw new Error('controlled build store failure');}}} as never);
  await register();await Bun.sleep(10);
  expect(probes).toBe(1);expect(starts).toBe(1);
  expect(messages.some(s=>s.includes("runner's first pass failed"))).toBe(true);
  expect(messages.some(s=>s.includes('could not start Ollama'))).toBe(true);
});
test('builds off still starts Ollama independently',async()=>{
  process.env.REFLOW_BUILDS='0';
  await register();await Bun.sleep(10);
  expect(probes).toBe(1);expect(starts).toBe(0);
});
