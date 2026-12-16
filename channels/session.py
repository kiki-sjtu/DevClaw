import hashlib
import json
from channels.base import InboundMessage


def thread_id_for(msg: InboundMessage, tenant_id: str = "default") -> str:
    """Length-safe tuple encoding keeps identifiers containing colons distinct."""
    raw = json.dumps([tenant_id, msg.channel, msg.conversation_id], ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()[:32]
