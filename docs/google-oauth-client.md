# The app's own Google sign-in (OAuth client)

The user, 2026-11-29: "不是就登陆我的google 账号就好了吗" - a Chrome Web Store account
is added by signing in to Google and pressing Allow, nothing more. Google
shows that page only for a program it knows: an **OAuth client**, made once by
the developer and built into the app (`personalized_agent/common/google_client.py`).

The client is **who asks**, not what is allowed. What is allowed - a scope,
here only the Chrome Web Store's - is asked at each sign-in, by each user, for
their own account alone. Another scope later (a calendar, say) is asked again
on its own consent page, and the user may say no.

## Making it (about 10 minutes, once)

1. **A project.** <https://console.cloud.google.com/> > the project picker >
   **New project** - name it e.g. `Personal Agent WaterMelon` > Create, and
   select it.
2. **The API.** APIs & Services > **Library** > search **Chrome Web Store
   API** > **Enable**.
3. **The consent screen.** **Google Auth Platform** (APIs & Services > OAuth
   consent screen) > **Get started**:
   - App name: `Personal Agent WaterMelon`; user support email: yours.
   - Audience: **External**.
   - Contact email: yours. Agree, **Create**.
4. **The scope.** Google Auth Platform > **Data access** > **Add or remove
   scopes** > under "Manually add scopes" paste
   `https://www.googleapis.com/auth/chromewebstore` > Add to table > Update >
   **Save**. Nothing else.
5. **In production.** Google Auth Platform > **Audience** > **Publish app** >
   Confirm. Left in *Testing*, a sign-in lasts 7 days only. Unverified, Google
   shows "Google hasn't verified this app" - press *Advanced* > *Go to
   Personal Agent WaterMelon*. (Verification removes it; until then at most
   100 users may sign in.)
6. **The client.** Google Auth Platform > **Clients** > **Create client** >
   Application type **Desktop app**, name `WaterMelon desktop` > **Create**.
   Copy its **Client ID** and **Client secret**.
7. **Into the app.** Put them in `personalized_agent/common/google_client.py`
   (`CLIENT_ID`, `CLIENT_SECRET`) - or hand them to Claude Code to put there.

A Desktop app client's secret is not secret to Google: it ships in every copy
of the app, and the sign-in is held by PKCE (`account_web.cws_authorize`).

## Then

- Settings > Accounts > Chrome Web Store: only the item id and the button -
  the OAuth client's boxes are hidden.
- A card asking for a Chrome Web Store account (the side panel's Approvals):
  **Add it here** > **Sign in with Google and add** - Google's page opens in
  the browser; sign in, Allow; the account is kept, its token in the keychain.
- Each upload or publish with it still waits for the user's click.
