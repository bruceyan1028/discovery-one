import type { Article } from "../articles";
import type { DeliveryLog, DeliveryState } from "../push";
import { deliver, destination } from "./pages";

const logKey = "d1:pages:push-log-v2";
let endpoint = "";
let bearer = "";
let enabled = false;
let logs: DeliveryLog[] = [];
try {
  const saved = JSON.parse(localStorage.getItem(logKey) ?? "[]");
  if (Array.isArray(saved)) logs = saved.filter(l=>l?.channel==="webhook" && typeof l.created_at==="number").slice(0,20);
} catch { /* memory only */ }

export function deliveryPanel() {
  const config: Record<string,string> = {};
  if (endpoint) config.endpoint="••••••";
  if (bearer) config.token="••••••";
  const channels:DeliveryState[] = [{id:"webhook",enabled,config,last:logs[0] ?? null}];
  return {channels,logs};
}

export function editDelivery(channel:string, changes:{enabled?:boolean;config?:Record<string,string|null>}) {
  if (channel!=="webhook") throw Error("邮件服务未连接");
  const config=changes.config;
  if (config?.endpoint===null) {
    endpoint=bearer="";
    enabled=false;
  } else if (config?.endpoint?.trim()) {
    const url=destination(config.endpoint.trim()).href;
    if (url!==endpoint) {
      bearer="";
      enabled=false;
    }
    endpoint=url;
  }
  if (config?.token?.trim()) {
    if (!endpoint) throw Error("请先保存 Endpoint");
    bearer=config.token.trim();
  }
  if (changes.enabled && !endpoint) throw Error("请先保存 Endpoint");
  enabled=changes.enabled ?? enabled;
  return deliveryPanel();
}

export async function sendDelivery(rows?:Article[],test=false) {
  if (!endpoint || (!test && !enabled)) throw Error("请先配置并启用 Webhook");
  if (!test && !rows?.length) throw Error("暂无可发送的订阅内容");
  if (!confirm("确认向 "+new URL(endpoint).origin+" 发送"+(test?"测试消息":rows?.length+" 条订阅内容（含摘要和链接）")+"？")) return;
  const body=test ? {text:"Discovery One 推送测试",test:true} : {
    title:dailyTitle(),generated_at:new Date().toISOString(),text:digestText(rows ?? []),
    articles:rows?.map(({id,title,url,summary,source})=>({id,title,url,summary,source})),
  };
  const log:DeliveryLog={channel:"webhook",kind:test?"test":"manual",status:"failed",detail:"",
    created_at:Date.now(),log_id:crypto.randomUUID()};
  try {
    const response=await deliver(endpoint,body,AbortSignal.timeout(20000),bearer);
    const result=await response.json().catch(()=>null);
    if(result?.ok===false || Number(result?.code ?? result?.errcode ?? 0)!==0) throw Error("接收端报告失败");
    log.status="ok";
    return "接收端已响应 HTTP "+response.status+"，请确认送达";
  } finally {
    logs=[log,...logs].slice(0,20);
    try { localStorage.setItem(logKey,JSON.stringify(logs)); } catch { /* memory only */ }
  }
}

export const digestText=(rows:Article[])=>rows.map(a=>[a.title,a.url].filter(Boolean).join("\n")).join("\n\n");
export function dailyTitle(){
  try {return localStorage.getItem("d1:pages:title") || "Discovery One 订阅日报";}
  catch {return "Discovery One 订阅日报";}
}
