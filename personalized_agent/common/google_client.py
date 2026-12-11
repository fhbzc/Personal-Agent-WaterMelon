"""THE APP'S OWN GOOGLE OAUTH CLIENT (the user, 2026-11-29: "不是就登陆我的google 账号就好了吗"; option b, "1. 2. 都做").

Google lets a program ask for a person's consent only under a client it knows: the client is who asks, not what is
allowed - what is allowed (a scope, e.g. the Chrome Web Store's) is asked at each sign-in, by each user, for their own
account alone. With the app's own client here, a user adds a Chrome Web Store account by signing in to Google and
pressing Allow (common/account_web.py cws_authorize, with PKCE) - no Google Cloud project of their own.

A client of the "Desktop app" kind: Google treats its secret as not secret (it ships inside every copy of the app), so
it may be kept in the source. Made once by the developer in Google Cloud (docs/google-oauth-client.md); empty until
then - Settings > Accounts then asks for the user's own client, as before.
"""

#: The client's id and secret, from Google Cloud > APIs & Services > Credentials (a Desktop app client).
CLIENT_ID = ""
CLIENT_SECRET = ""

__all__ = ["CLIENT_ID", "CLIENT_SECRET"]
