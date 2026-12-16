"""Session checkpoints are separate from preferences shared across sessions."""
from hashlib import sha256
from channels.base import InboundMessage
from channels.session import thread_id_for
from agent.dispatcher import run_issue


async def handle_message(msg: InboundMessage, checkpointer, store, tenant_id="default"):
    namespace = ("preferences", sha256(tenant_id.encode()).hexdigest(),
                 sha256(msg.user_id.encode()).hexdigest())
    if msg.text.startswith("/prefer "):
        value = msg.text[8:].strip()
        if not value or len(value) > 500:
            return "偏好需为 1 到 500 个字符"
        await store.aput(namespace, "style", {"text": value})
        return "已更新开发偏好"
    if msg.text.strip() == "/forget":
        await store.adelete(namespace, "style")
        return "已删除开发偏好"
    preference = await store.aget(namespace, "style")
    return await run_issue(msg, thread_id_for(msg, tenant_id), checkpointer, store,
                           preference.value["text"] if preference else "")
