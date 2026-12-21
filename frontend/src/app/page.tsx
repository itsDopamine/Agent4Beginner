import {redirect} from "next/navigation";

// 默认入口：对话工作台在 /chat，首页直接重定向过去。
export default function Home() {
    redirect("/chat");
}
