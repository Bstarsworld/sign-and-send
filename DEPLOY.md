# Running DocuSeal for Sign and Send

DocuSeal is a separate server. Run it anywhere your app can reach, with a public address so signers can open their links
(for Content 101 this is a small always-on machine behind a Cloudflare tunnel, for example `https://sign.example.com`).

## 1. Start DocuSeal

```
mkdir docuseal && cd docuseal
cat > docker-compose.yml <<'EOF'
services:
  docuseal:
    image: docuseal/docuseal:latest
    restart: unless-stopped
    ports: ["3000:3000"]
    volumes: ["./data:/data"]
    environment:
      - FORCE_SSL=false          # the tunnel or proxy in front already does https
EOF
docker compose up -d
```

DocuSeal keeps its data in `./data` (SQLite by default; this app only holds each document until it is signed and saved, so that is plenty).
Point your public address (Cloudflare tunnel, reverse proxy) at port 3000. Open it, create the admin account, and set the
site address in DocuSeal's settings to the public address so the links it makes are right.

## 2. Make an API key

In DocuSeal: Settings, API, copy the key. Put it in Content 101's settings file. Never commit it.

```
C101_DOCUSEAL_URL=https://sign.example.com
C101_DOCUSEAL_KEY=...
```

The tab stays hidden until both are set.

## 3. Email

DocuSeal is told not to send email. Sign and Send emails the signing links through the host app's own SMTP settings
(`C101_SMTP_HOST`, `C101_SMTP_USER`, `C101_SMTP_PASS`, `C101_SMTP_FROM` in Content 101).

## 4. Lock DocuSeal down

The signing pages (`/s/...`) must be public. Everything else (admin, API) is better kept private. If you use a Cloudflare
tunnel, allow only `/s/*`, `/d/*`, `/submitters/*`, `/file/*`, `/assets/*` and `/api/*` from the app's address, or protect the
admin pages with Cloudflare Access. DocuSeal only offers its sign-up page (`/setup`) until the first account exists; after that new people can join only if you invite them under Users, so don't invite anyone.

## 5. Check it end to end

Send yourself a model release from the tab, sign it from the email link, and then look in the tab: the signed PDF should show
with "Kept for 30 more days". If a call fails, `service.ds` raises messages that say which step.

Note: this client was written against DocuSeal's published API (`POST /api/templates/pdf`, `POST /api/submissions`,
`GET /api/submissions/{id}`). Test it against your DocuSeal version after each upgrade.
