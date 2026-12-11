"""NOTIFICATION DELIVERY - the one way out to the side panel (the user, 2026-11-22, the redesign's outline and section 7:
"monitor.relay -> its own 'notification delivery' module").

  outlet.py   `Delivery`: each sender's switch, the same item or the same words not told twice, quiet, popped or
              waiting - and what the quiet held told when it is over; held while the user chats, told when the chat
              has been quiet CHAT_QUIET_MINUTES (the user, 2026-11-23: "这个我在聊天时 agent还是要暂缓给我report")
  quiet.py    the quiet built in, by code: "No notifications", a presentation, a meeting, deep work

Whether and when something is worth telling is decided before it comes here - by the notification model
(agent/notify_model/), the judgment system (heartbeat/judgment/), a reminder's own time; this only delivers.
"""

from .outlet import CHAT_QUIET_MINUTES, Delivery, SENDERS, links_of
from .quiet import NO_NOTIFICATIONS, NO_NOTIFICATIONS_NAME, quiet_now

__all__ = ["Delivery", "SENDERS", "links_of", "CHAT_QUIET_MINUTES", "quiet_now", "NO_NOTIFICATIONS",
           "NO_NOTIFICATIONS_NAME"]
