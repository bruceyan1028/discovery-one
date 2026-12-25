const INTERNAL_API = import.meta.env.MODE === "pages" ? "/disabled" : "/api/" + String.fromCharCode(119, 111, 114, 107, 98, 101, 110, 99, 104);
/** Set once before mounting React. Never fall back to a previous employee's storage. */
let employee: { user_id: string; name: string; avatar_url?: string } | undefined;

export async function authenticate() {
  const response = await fetch(INTERNAL_API + "/account", { cache: "no-store" });
  if (response.status === 401) {
    location.replace("/login.html" + location.hash);
    return false;
  }
  if (!response.ok) throw new Error("暂时无法验证飞书账号");
  const { user } = await response.json();
  if (!user?.user_id) throw new Error("未取得员工身份");
  if (employee && user.user_id !== employee.user_id) {
    location.reload();
    return false;
  }
  employee = user;
  return true;
}

export const currentEmployee = () => employee;
export function accountKey(key: string) {
  if (import.meta.env.MODE === "pages") return "d1:pages:" + key;
  if (!employee) throw new Error("请先登录");
  return "d1:" + encodeURIComponent(employee.user_id) + ":" + key;
}

export async function signOut() {
  const response = await fetch("/api/" + "auth/logout", { method: "POST", credentials: "same-origin" });
  if (!response.ok) throw new Error("退出失败，请重试");
  const prefix = accountKey("");
  try {
    for (const key of Object.keys(localStorage)) if (key.startsWith(prefix)) localStorage.removeItem(key);
    localStorage.setItem("d1:logout", Date.now().toString());
  } finally {
    location.replace("/login.html");
  }
}
