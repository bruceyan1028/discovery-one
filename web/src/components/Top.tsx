import { useEffect, useState } from "react";
import { currentEmployee } from "../lib/account";
import { ThemeSwitch } from "./ThemeSwitch";
import s from "./Top.module.css";

/** the host clock's greeting: morning 7–12, afternoon 13–18, evening 19–06 */
const greetingNow = () => {
  const h = new Date().getHours();
  if (h >= 7 && h < 13) return "Good morning";
  if (h >= 13 && h < 19) return "Good afternoon";
  return "Good evening";
};

/** The top: three window lights, the avatar with its presence dot, the greeting and the collapse toggle */
export function Top() {
  const [greeting, setGreeting] = useState(greetingNow);

  useEffect(() => {
    const id = setInterval(() => setGreeting(greetingNow()), 60_000);
    return () => clearInterval(id);
  }, []);

  return (
    <>
      <ThemeSwitch />
      <div className={s.avatar} data-part="avatar">
        <img src={currentEmployee()?.avatar_url || "logo.png"} referrerPolicy="no-referrer" alt="" />
        <i />
      </div>
      <div className={s.hello} data-part="hello">
        <span>{greeting}</span>
        <b>{currentEmployee()?.name || "Discovery One"}</b>
      </div>
      <div className={s.toggle} data-part="toggle">
        <svg
          width="14"
          height="14"
          viewBox="0 0 14 14"
          fill="none"
          style={{ stroke: "var(--ink-link)" }}
          strokeWidth="1.5"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <path d="M8.5 3.5L5 7l3.5 3.5" data-part="chev" />
        </svg>
      </div>
    </>
  );
}
