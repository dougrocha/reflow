import { afterEach, expect, test } from 'bun:test';
import { GET } from '../src/app/api/builds/route';
import { makeBuilds, setBuildsForTests } from '../src/lib/builds/system';
import { parseBehind } from '../src/lib/builds/view';
const saved = {...process.env};
afterEach(() => {setBuildsForTests(undefined); process.env = {...saved};});
test('forged generations do not become remembered publications, unknown tags are dropped, and a burst renews once per process', async () => {
  process.env.REFLOW_BUILDS='1';
  let at=1000000;
  let published=7;
  const marks:string[]=[];
  const b=makeBuilds({
    store:{publications:async()=>({fw9:{generation:published}}),snapshot:async()=>({active:[],recent:[]})} as never,
    runner:{pump:async()=>{},concurrency:1} as never,
    docsRoot:'/tmp/reflow-r9-sol/nonexistent',slugs:()=>['fw9','resnet'],
    now:()=>at,revalidate:async s=>void marks.push(s),
  });
  setBuildsForTests(b);
  const req=(behind:string)=>GET(new Request('http://127.0.0.1:3461/api/builds?behind='+encodeURIComponent(behind)));
  expect((await (await req('')).json()).published).toEqual({fw9:7});
  at+=3000;
  for (const v of ['fw9:7','fw9:9007199254740991','fw9:99999999999999999999','fw9:-1','fw9:1e0','fw9:1.1','../fw9:0','unknown:0','__proto__:0','constructor:0','resnet:0']) {
    expect((await req(v)).status).toBe(200);
  }
  expect(marks).toEqual(['fw9']);
  expect(parseBehind(Array(100).fill('unknown:0').join(',')+',fw9:0',s=>s==='fw9')).toEqual({});
  await Promise.all(Array.from({length:40},(_,i)=>req('fw9:'+ (i%7))));
  expect(marks).toEqual(['fw9','fw9']);
  expect((await (await req('fw9:0')).json()).published).toEqual({fw9:7});
  expect(marks).toHaveLength(2);
  at+=2999; await req('fw9:0'); expect(marks).toHaveLength(2);
  at++; await req('fw9:0'); expect(marks).toHaveLength(3);
  published=8; await req('fw9:9007199254740991');
  expect(marks).toHaveLength(4);
  expect((await (await req('')).json()).published).toEqual({fw9:8});
  const cross=await GET(new Request('http://127.0.0.1:3461/api/builds?behind=fw9:0',{headers:{'sec-fetch-site':'cross-site'}}));
  expect(cross.status).toBe(403);
  process.env.REFLOW_BUILDS='0';
  expect((await req('fw9:0')).status).toBe(404);
});
