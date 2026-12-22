# Supplier API keys

LCSC/JLC needs no key. DigiKey and Mouser keys add their stock, prices, datasheets and part numbers to
**Find & fill** and the R/C pickers. Both are free.

## DigiKey (Product Information API v4)

1. Sign in at [developer.digikey.com](https://developer.digikey.com) with a DigiKey account.
2. Create an **organization**, then **Create Production App** in it. Don't use a sandbox app: those return dummy data.
3. Tick **Product Information v4** for the app. No callback URL is needed.
4. Copy the app's **Client ID** and **Client Secret**.

## Mouser (Search API)

1. Sign in to, or create, a My Mouser account at [mouser.com](https://www.mouser.com).
2. Request a **Search API** key at [mouser.com/api-search](https://www.mouser.com/api-search/). It arrives by email once approved.
3. Use the **Search API** key. Mouser's Order API key is a different key and won't work for part lookups.

## Adding them to KiLO

Paste them in **KiCad & Settings → Supplier APIs → set up**. KiLO tests each key straight away and shows
green when it works. The portals rename their menus now and then; the steps stay the same.

## Keeping keys safe

- Keys pasted in the app go into **Windows Credential Manager** (macOS: Keychain; Linux: the Secret Service keyring), stored under the name `KiLO`. That's encrypted to your login and outside the app and library folders, so they can't be committed by accident. KiLO never displays a saved key again.
- The keys are **yours**: don't put them in the library repo, a shared drive, a ticket or chat. Everyone on the team gets their own.
- If a key leaks, revoke it at the supplier (DigiKey: reset the app's secret; Mouser: request a new key) and paste the new one.
- To remove one: **Settings → remove saved key**, or delete the `KiLO` entries in Credential Manager.
- Already have the keys as Windows environment variables? **Settings → move to KiLO** copies them into
  Credential Manager, checks they read back, then deletes the variables.

## Scripts and CI

Environment variables work too, and take priority over a saved key:

```
DIGIKEY_CLIENT_ID=...
DIGIKEY_CLIENT_SECRET=...
MOUSER_API_KEY=...        # Mouser *Search* API key (not the Order API key)
```

(A `.env` file in the app folder is no longer read: it kept keys in plain text inside the app's folder.)

In GitHub Actions, store them as repository secrets and pass them to the step's `env:`. They're optional:
the Library rules check doesn't need them.
