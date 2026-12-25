import { useState } from "react";
import type { Article } from "../articles";
import { configure, model, deliver, setWebhook, webhook } from "../lib/pages";
import { getMode, setMode, type Mode } from "../lib/theme";
import s from "./SettingsBoard.module.css";

type Props = { articles?: Article[]; loading?: boolean; personal?: boolean; changePersonal?:(value:boolean)=>void };
const providers = [
  ["自定义", ""],
  ["OpenAI", "https://api.openai.com/v1"],
  ["DeepSeek", "https://api.deepseek.com/v1"],
  ["Gemini", "https://generativelanguage.googleapis.com/v1beta/openai"],
];
let bearer = "";
let enabled = false;
const logKey = "d1:pages:push-log";
function history():string[] {
  try {
    const rows = JSON.parse(localStorage.getItem(logKey) || "[]");
    if(Array.isArray(rows)) return rows.filter(x=>typeof x==="string").slice(0,20);
  } catch { /* storage unavailable */ }
  return [];
}

export function PagesPersonal({articles, loading, personal, changePersonal}:Props) {
  const [base,setBase] = useState(model?.base ?? "");
  const [name,setName] = useState(model?.name ?? "");
  const [key,setKey] = useState("");
  const [hook,setHook] = useState(webhook);
  const [token,setToken] = useState(bearer);
  const [active,setActive] = useState(enabled);
  const [title,setTitle] = useState(()=>{
    try {return localStorage.getItem("d1:pages:title") || "Discovery One 订阅日报";} catch {return "Discovery One 订阅日报";}
  });
  const [logs,setLogs] = useState(history);
  const [notice,setNotice] = useState("");
  const [busy,setBusy] = useState(false);
  const rows = articles ?? [];
  const text = rows.map(a=>[a.title,a.url].filter(Boolean).join("\n")).join("\n\n");
  const changed = hook!==webhook || token!==bearer;
  async function run(action: () => string | Promise<string>) {
    setBusy(true);
    try { setNotice(await action()); }
    catch(e) { setNotice(e instanceof Error ? e.message : "操作失败"); }
    finally { setBusy(false); }
  }
  function record(message:string) {
    const next = [new Date().toLocaleString()+" · "+message,...logs].slice(0,20);
    setLogs(next);
    try { localStorage.setItem(logKey, JSON.stringify(next)); } catch { /* session only */ }
  }
  async function send(test:boolean) {
    const label = test?"测试":"日报";
    if(!confirm("确认发送"+label+"至 "+new URL(webhook).origin+"？")) return "已取消";
    try {
      const response = await deliver(webhook,test ? {text:"Discovery One 推送测试",test:true} : {
        title, text, generated_at:new Date().toISOString(),
        articles:rows.map(({id,title,url,summary,source})=>({id,title,url,summary,source})),
      },AbortSignal.timeout(20000),bearer);
      const result = await response.json().catch(()=>null);
      if(result?.ok===false || Number(result?.code ?? result?.errcode ?? 0)!==0) throw Error("接收端报告失败");
      record(label+" · HTTP "+response.status);
      return "接收端已响应，请在目标渠道确认送达";
    } catch(e) {record(label+" · 失败或未确认");throw e;}
  }
  const button = (label:string, action:()=>string | Promise<string>, disabled=false) =>
    <button type="button" className={s.defaultBtn} disabled={busy || disabled} onClick={()=>void run(action)}>{label}</button>;
  const field = (label:string,value:string,set:(next:string)=>void,secret=false) =>
    <label className={s.f}><span className={s.fLabel}>{label}</span>
      <input className={s.input} autoComplete="off" type={secret?"password":"text"} value={value}
        onChange={e=>set(e.target.value)} /></label>;
  const editBase = (value:string)=>{setBase(value);setKey("");};
  return <main className={s.board}>
    <header className={s.head}><div className={s.headLeft}>
      <span className={s.headTitle}>{articles?"Delivery":"Personal settings"}</span>
      <h1 className={s.h1}>{articles?"推送":"个人设置"}</h1>
    </div></header>
    <div className={s.scroll}>
      {notice && <div className={s.banner} role="status">{notice}</div>}
      <div className={s.personal}>
      {articles ? <>
        <section>
          <h3>订阅日报 · 最近 24 小时</h3>
          <details><summary>{loading?"正在读取信源…":"预览全部 "+rows.length+" 条"}</summary>
            <ol>{rows.map(a=><li key={a.id}>{a.title}</li>)}</ol>
          </details>
          {!loading && !rows.length && <p>当前没有匹配的文章，请检查频道和信源订阅。</p>}
          <footer>
            {button("复制摘要",async()=>{await navigator.clipboard.writeText(text);return "已复制";},!text || loading)}
            {button("浏览器通知",async()=>{
              if (!("Notification" in window) || await Notification.requestPermission() !== "granted") return "当前浏览器未允许通知";
              new Notification(title,{body:rows.length+" 条更新 · "+rows[0].title});
              record("已请求浏览器通知");
              return "已请求浏览器显示通知";
            },!text || loading)}
          </footer>
        </section>
        <section>
          <h3>通用 Webhook · {active?"已启用":"已关闭"}</h3>
          <p>地址和令牌仅在当前页面内存中保留。接收端需支持跨域 POST，日报包含标题、摘要和链接。定时任务与 SMTP 需自托管服务。</p>
          {field("日报标题",title,setTitle)}
          {field("HTTPS Endpoint",hook,v=>{setHook(v);setToken("");},true)}
          {field("Bearer Token（可选）",token,setToken,true)}
          <footer>
            {button("保存并启用",()=>{
              setWebhook(hook.trim());setHook(webhook);
              bearer=token.trim();setToken(bearer);enabled=true;setActive(true);
              try {localStorage.setItem("d1:pages:title",title);} catch {return "已启用，标题仅本页有效";}
              return "本页已启用 "+new URL(webhook).origin;
            },!hook.trim()||!title.trim())}
            {button("关闭",()=>{enabled=false;setActive(false);return "渠道已关闭";},!active)}
            {button("清除",()=>{
              setHook("");setToken("");setWebhook("");bearer="";enabled=false;setActive(false);
              setTitle("Discovery One 订阅日报");localStorage.removeItem("d1:pages:title");return "配置已清除";
            })}
            {button("发送测试",()=>send(true),!active||changed)}
            {button("立即推送",()=>send(false),!active||changed||!text||loading)}
          </footer>
        </section>
        <section><h3>推送记录</h3>
          {logs.length?<>{logs.map((line,i)=><p key={i}>{line}</p>)}
          {button("清空记录",()=>{localStorage.removeItem(logKey);setLogs([]);return "记录已清空";})}</>:<p>尚无发送记录</p>}
        </section>
      </> : <>
        <section><h3>偏好设置</h3>
          <label>主题 <select className={s.select} defaultValue={getMode()} onChange={e=>setMode(e.target.value as Mode)}>
            <option value="system">自动</option><option value="light">浅色</option><option value="dark">深色</option>
          </select></label>
          <label><input type="checkbox" checked={personal} onChange={e=>{
            const next=e.target.checked;
            void run(()=>{localStorage.setItem("d1:pages:personal",next?"on":"off");changePersonal?.(next);return "日报偏好已保存";});
          }}/> 日报精选和评分榜只显示订阅内容</label>
        </section>
        <section><h3>模型与链路</h3>
          <p>使用 OpenAI 兼容协议。仅本页有效，请使用可信、支持跨域的接口。对话会发送问题、最近六轮对话、引用和相关摘要。自动订阅会发送兴趣与目录。</p>
          <label>服务商 <select className={s.select} value={providers.find(p=>p[1]===base)?.[1] ?? ""} onChange={e=>editBase(e.target.value)}>
            {providers.map(([label,url])=><option key={label} value={url}>{label}</option>)}
          </select></label>
          {field("HTTPS 基础地址（含 /v1 等路径）",base,editBase)}
          {field("模型 ID",name,setName)}
          {field("API Key",key,setKey,true)}
          <footer>
            {button("启用模型",()=>{configure({base:base.trim(),name:name.trim(),key:key.trim()});setKey("");return "模型已启用";},!key.trim()||!name.trim()||!base.trim())}
            {button("测试当前模型",async()=>{
              if(!model) throw Error("请先启用模型");
              const response=await deliver(model.base.replace(/\/+$/,"")+"/chat/completions",
                {model:model.name,messages:[{role:"user",content:"Reply OK"}]},AbortSignal.timeout(30000),model.key);
              if(!(await response.json()).choices?.[0]?.message?.content) throw Error("模型回复无效");
              return "模型测试通过";
            },!model)}
            {button("清除模型",()=>{configure();editBase("");setName("");return "已切回本地检索";})}
          </footer>
          <p>{model ? "当前模型 · "+model.name+" · "+new URL(model.base).origin : "当前使用本地检索"}</p>
        </section>
      </>}
      </div>
    </div>
  </main>;
}
