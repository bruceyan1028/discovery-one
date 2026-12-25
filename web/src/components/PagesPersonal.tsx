import { useState } from "react";
import type { Article } from "../articles";
import { configure, model, deliver, setWebhook, webhook } from "../lib/pages";
import { getMode, setMode, type Mode } from "../lib/theme";
import s from "./SettingsBoard.module.css";

export function PagesPersonal({ articles }: { articles?: Article[] }) {
  const [base,setBase] = useState(model?.base ?? "");
  const [name,setName] = useState(model?.name ?? "");
  const [key,setKey] = useState("");
  const [hook,setHook] = useState(webhook);
  const [notice,setNotice] = useState("");
  const [busy,setBusy] = useState(false);
  const rows = articles ?? [];
  const text = rows.map(a => a.title + "\n" + a.url).join("\n\n");
  async function run(action: () => string | Promise<string>) {
    setBusy(true);
    try { setNotice(await action()); }
    catch(e) { setNotice(e instanceof Error ? e.message : "操作失败"); }
    finally { setBusy(false); }
  }
  const button = (label:string, action:()=>string | Promise<string>, disabled=false) =>
    <button type="button" className={s.defaultBtn} disabled={busy || disabled} onClick={()=>void run(action)}>{label}</button>;
  const field = (label:string,value:string,set:(next:string)=>void,secret=false) =>
    <label className={s.f}><span className={s.fLabel}>{label}</span>
      <input className={s.input} autoComplete="off" type={secret?"password":"text"} value={value}
        onChange={e=>set(e.target.value)} /></label>;
  return <main className={s.board}>
    <header className={s.head}><div className={s.headLeft}>
      <span className={s.headTitle}>{articles?"Delivery":"Personal settings"}</span>
      <h1 className={s.h1}>{articles?"推送":"个人设置"}</h1>
    </div></header>
    <div className={s.scroll}>
      {notice && <div className={s.banner} role="status">{notice}</div>}
      <section className={s.section} style={{maxWidth:760,color:"var(--reader-ink)",lineHeight:1.65}}>
        {articles ? <>
          <h3>订阅摘要 · {rows.length} 条</h3>
          {!rows.length && <p>当前没有匹配的文章，请检查频道和信源订阅。</p>}
          <ol>{rows.map(a=><li key={a.id}>{a.title}</li>)}</ol>
          <p className={s.baseHint}>手动发送以上标题和原文链接。定时推送、邮件和无需跨域支持的机器人需使用自托管服务。</p>
          <div className={s.cFoot}>
            {button("复制摘要",async()=>{await navigator.clipboard.writeText(text);return "已复制";},!text)}
            {button("浏览器通知",async()=>{
              if (!("Notification" in window) || await Notification.requestPermission() !== "granted") return "当前浏览器未允许通知";
              new Notification("Discovery One",{body:rows.map(a=>a.title).join("\n")});
              return "已请求浏览器显示通知";
            },!text)}
          </div>
          <h3>Webhook</h3>
          <p className={s.baseHint}>仅本页有效。接收端需支持浏览器跨域 POST 和 JSON 的 text 字段。</p>
          {field("HTTPS 接收地址",hook,setHook,true)}
          <div className={s.cFoot}>
            {button("清除",()=>{setHook("");setWebhook("");return "地址已清除";})}
            {button("立即推送",async()=>{
              setWebhook(hook.trim());
              if (!confirm("确认将上述标题和原文链接发送至 " + new URL(webhook).origin + "？")) return "已取消";
              const response=await deliver(webhook,{text},AbortSignal.timeout(15000));
              const result=await response.json().catch(()=>null);
              if(result?.ok===false || Number(result?.code ?? result?.errcode ?? 0)!==0) return "接收端报告失败";
              return "接收端已响应 HTTP " + response.status + "，请在目标渠道确认送达";
            },!text || !hook.trim())}
          </div>
        </> : <>
          <h3>外观</h3>
          <select className={s.select} aria-label="主题" defaultValue={getMode()} onChange={e=>setMode(e.target.value as Mode)}>
            <option value="system">自动</option><option value="light">浅色</option><option value="dark">深色</option>
          </select>
          <h3>个人模型 · OpenAI 兼容接口</h3>
          <p className={s.baseHint}>仅在当前页面内存中保留，刷新即清除。请使用可信、支持跨域的服务和限额密钥。发送时浏览器将问题、最近六轮对话、引用及相关摘要直发给所选服务。历史记录保存在此浏览器。</p>
          <div className={s.fields}>
            {field("HTTPS 基础地址（含 /v1 等路径）",base,v=>{setBase(v);setKey("");})}
            {field("模型 ID",name,setName)}
            {field("API Key",key,setKey,true)}
          </div>
          <div className={s.cFoot}>
            {button("清除模型",()=>{configure();setBase("");setName("");setKey("");return "已切回本地检索";})}
            {button("启用模型",()=>{configure({base:base.trim(),name:name.trim(),key:key.trim()});setKey("");return "已启用，可前往 AI 对话";},!key.trim()||!name.trim()||!base.trim())}
          </div>
          <p>{model ? "当前模型 · "+model.name+" · "+new URL(model.base).origin : "当前使用本地检索，未调用模型"}</p>
        </>}
      </section>
    </div>
  </main>;
}
