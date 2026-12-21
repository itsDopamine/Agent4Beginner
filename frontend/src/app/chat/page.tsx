import {ChatShell} from "@/app/chat/components/ChatShell";
import {ChatWorkspace} from "@/app/chat/components/ChatWorkspace";

export const metadata = {
    title: "对话工作台 · AI 助手",
};

export default function ChatPage() {
    return (
        <ChatShell>
            <ChatWorkspace/>
        </ChatShell>
    );
}
