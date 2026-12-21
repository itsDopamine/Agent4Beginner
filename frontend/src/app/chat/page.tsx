import {ChatShell} from "@/app/chat/components/ChatShell";
import {ChatWorkspace} from "@/app/chat/components/ChatWorkspace";

export const metadata = {
    title: "AI 工作台",
};

export default function ChatPage() {
    return (
        <ChatShell>
            <ChatWorkspace/>
        </ChatShell>
    );
}
