# The user manual (for the Instruction panel)

One file per feature, `NN-slug.md`, read by the Instruction chat (agent/instruction/). Written by the developer in the
same commit as any change the user can see; tests/test_instruction_manual.py checks each file's head and that every
place it points to is still on the page.

Each file:

    ---
    id: work-panel                  # unique, kebab-case; the "?" buttons name it
    title: The Work panel
    summary: Two or three plain sentences - what it is and what it is for. Shown by its "?" (zh in api/web/lang/zh.json).
    places:                         # where it is on screen - each "side|<css selector>" or "main:<tab>|<css selector>"
      - side|#side-chat-log
    settings: [setting_key, ...]    # settings the user can change for it (read-only to the chat), may be empty
    ---
    Body: plain English, for the user - what it does, where, how to use it step by step, what each button does,
    what to expect (when it runs, what it costs where that matters), what it does NOT do. Examples fictional only.
