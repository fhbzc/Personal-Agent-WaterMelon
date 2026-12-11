"""THE ACTIVITY SIGNALS - what the user is doing, read from what the listener recorded, on a clock of their own.

Moved out of the Monitor when it was deleted (the user, 2026-11-23: "monitor删掉，但是现在你已经有新的每60s check一下，这个已经
可以做recommendation了吧" - the judgment system's look each minute does the heads-up, the recommendation and the scam
warning; the Monitor's Activators, its tools, co-play and the missed chances went with it). What is left is what the
rest still reads:

  clock.py       ActivityClock: every `monitor_tick_seconds` the windows written and the signals read (`latest`), the
                 quiet named (`blocker`, the delivery's), and what looks on the same clock (`after_look`)
  signals.py     the signals and the habits (Signals), from the activity windows
  windows.py, state.py, types.py, store.py, operations.py, projects.py, screen_now.py, seen_pages.py - their parts
  where.py       where a window is - a page, a mail, a chat, a terminal - for the scam words and the screen watcher

The settings and the keys they keep are still named "monitor_..." and "monitor.*" (the user's data and settings as they
were).
"""
