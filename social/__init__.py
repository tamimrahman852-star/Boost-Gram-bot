"""Connected social accounts: read-only OAuth links to YouTube / Facebook Pages / Instagram so owners can see their own growth.

Rules this package follows (Telegram Bot Developer ToS 4.x, Google / Meta API policies):
  * only official OAuth APIs, only read-only scopes, only data the owner of the account authorised;
  * tokens are encrypted at rest and never sent to the Mini App;
  * the owner can disconnect at any time (tokens are revoked where the provider supports it and every stored row is deleted);
  * nothing here creates, buys or rewards followers, subscribers, likes or views.
"""
