import assert from "node:assert/strict";
import test from "node:test";
import { runnerImport } from "vite";
import { fileURLToPath } from "node:url";

const { module: pages } = await runnerImport(fileURLToPath(new URL("../src/lib/pages.ts", import.meta.url)), { configFile: false });

test("public sources survive a partial index and do not mute the same name on another platform", t => {
  const store = new Map();
  globalThis.localStorage = { getItem:k=>store.get(k), setItem:(k,v)=>store.set(k,v) };
  t.after(()=>delete globalThis.localStorage);
  const snap = {channels:[{id:"news"}], articles:[{cat:"article",source:"A"},{cat:"article",source:"A"}]};
  const first = pages.subscriptionList(snap).groups[0].items[0];
  assert.equal(first.count,2);
  pages.saveSubscriptions([[first.id,false],["channel:news",false]]);
  snap.articles.push({cat:"video",source:"A"});
  const next = pages.subscriptionList(snap);
  assert.equal(next.intros[0].on,false);
  assert.deepEqual(next.groups.flatMap(g=>g.items.map(i=>i.on)),[false,true]);
});

test("personal model uses the selected HTTPS endpoint and webhook never inherits its key", async t => {
  globalThis.window = new EventTarget();
  t.after(()=>{pages.configure(); delete globalThis.window;});
  for (const url of ["http://example.org", "https://user@example.org", "https://example.org/#a"])
    assert.throws(()=>pages.destination(url));
  const requests = [];
  t.mock.method(globalThis,"fetch",async (url,init)=>{
    requests.push([url.href,init]);
    return Response.json({choices:[{message:{content:"answer"}}]});
  });
  pages.configure({base:"https://model.example.org/v1/",name:"example",key:"fixture"});
  const signal = new AbortController().signal;
  const result = await pages.chat([],{question:"hello",quote:"",mentions:[],mode:"chat"},[],signal);
  assert.equal(result.answer,"answer");
  assert.equal(requests[0][0],"https://model.example.org/v1/chat/completions");
  assert.equal(requests[0][1].headers.Authorization,"Bearer fixture");
  await pages.deliver("https://push.example.org",{text:"hello"},signal);
  assert.equal(requests[1][1].headers.Authorization,undefined);
  assert.equal(requests[1][1].redirect,"error");
  assert.equal(requests[1][1].credentials,"omit");
});

test("subscription model cannot add unknown IDs or silently clear the selection", async t => {
  globalThis.window = new EventTarget();
  t.after(()=>{pages.configure(); delete globalThis.window;});
  pages.configure({base:"https://model.example.org/v1",name:"example",key:"fixture"});
  let plan = {channels:["news","unknown"],sources:["a","a","unknown"]};
  t.mock.method(globalThis,"fetch",async ()=>Response.json({choices:[{message:{content:JSON.stringify(plan)}}]}));
  const suggest = ()=>pages.recommend("news",[{id:"news",label:"News"}],[{id:"a",name:"A"}]);
  assert.deepEqual(await suggest(),{channels:["news"],sources:["a"]});
  plan = {channels:[],sources:[]};
  await assert.rejects(suggest(),/有效频道/);
});

test("Pages model cards route tasks, keep secrets private and clean up deleted profiles",async t=>{
  const seen=[];
  t.mock.method(globalThis,"fetch",async (url,init)=>{
    seen.push([url.href,init.headers]);
    if(url.pathname.endsWith("/messages"))return Response.json({content:[{text:"summary"}]});
    if(url.pathname.endsWith("/responses"))return Response.json({output:[{content:[{text:"translated"}]}]});
    return Response.json({candidates:[{content:{parts:[{text:"answer"}]}}]});
  });
  for(const protocol of ["anthropic","responses","gemini"]){
    const panel=await pages.changeModel("model",{protocol,provider:protocol,model:"sample",base_url:"https://example.org/v1",api_key:"fixture"});
    assert.ok(!JSON.stringify(panel).includes("fixture"));
  }
  await pages.changeModel("routes",{task:"translate",profile:"responses"});
  const article={title:"title",summary:"description"};
  assert.equal(await pages.readerTask("summary",article),"summary");
  assert.equal(await pages.readerTask("translate",article),"translated");
  await pages.changeModel("model/test",{profile:"gemini"});
  assert.equal(seen[0][1]["x-api-key"],"fixture");
  assert.equal(seen[1][1].Authorization,"Bearer fixture");
  assert.equal(seen[2][1]["x-goog-api-key"],"fixture");
  assert.equal(seen[2][0],"https://example.org/v1beta/models/sample:generateContent");
  await assert.rejects(pages.changeModel("model",{provider:"gemini",base_url:"https://other.example.org",model:"sample"}));
  for(const provider of ["anthropic","responses","gemini"]) await pages.changeModel("model",{action:"delete",provider});
  assert.deepEqual(pages.modelPanel(),{default_profile:"",profiles:[],routes:{}});
});

test("changing Webhook endpoint clears credentials and disables delivery",async t=>{
  const {module:d}=await runnerImport(fileURLToPath(new URL("../src/lib/pagesDelivery.ts",import.meta.url)),{configFile:false});
  const edit=changes=>d.editDelivery("webhook",changes).channels[0];
  assert.throws(()=>d.editDelivery("email",{enabled:true}));
  assert.throws(()=>edit({enabled:true}));
  edit({config:{endpoint:"https://example.org/a"}});
  const state=edit({config:{token:"fixture"},enabled:true});
  assert.ok(!JSON.stringify(state).includes("fixture"));
  const changed=edit({config:{endpoint:"https://example.org/b"}});
  assert.equal(changed.enabled,false);
  assert.equal(changed.config.token,undefined);
  t.mock.method(globalThis,"fetch",async (url,init)=>{
    assert.equal(init.headers.Authorization,undefined);
    return Response.json({ok:false});
  });
  globalThis.confirm=()=>true;
  t.after(()=>delete globalThis.confirm);
  await assert.rejects(d.sendDelivery([],true),/失败/);
  assert.equal(d.deliveryPanel().logs[0].status,"failed");
});
