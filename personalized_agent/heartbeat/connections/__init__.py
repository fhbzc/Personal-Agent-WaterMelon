"""The user's connections: the people around them, what they are doing, and
what of it the user needs to know (heartbeat/connections/).

  store.py   the people, their accounts and dated activity, the user's own
             changes to them (the connection lessons), the public profiles
             the user gave
  people.py  step 2 of the agent heartbeat: the people in a window of
             activity - who they are, what they are doing - matched to the
             ones known, the user's lessons in front of it
  round.py   the contacts - and the user - looked up on the public web, their
             public profiles filled in and their pictures found
  schedule.py  the round's own clock: the times of day the user chose
"""

from .store import ConnectionsStore, RELATIONSHIPS  # noqa: F401
