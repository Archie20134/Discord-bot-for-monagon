# Monagon Games — Discord Bot

## 1. Create the application
1. Go to https://discord.com/developers/applications → **New Application** → name it `Monagon Games`.
2. **Bot** tab → Reset Token, copy it (this is your `DISCORD_TOKEN`).
3. Under **Privileged Gateway Intents**, enable:
   - `SERVER MEMBERS INTENT`
   - `MESSAGE CONTENT INTENT`
4. **OAuth2 → URL Generator**: scopes `bot` + `applications.commands`. Permissions:
   `Manage Channels`, `Manage Roles`, `Kick Members`, `Ban Members`, `Moderate Members`,
   `Send Messages`, `Attach Files`, `Embed Links`, `Read Message History`.
   Open the generated URL and invite the bot to your server.

## 2. Install & configure
```bash
pip install -r requirements.txt --break-system-packages
```

Set these environment variables (a `.env` file + `python-dotenv`, or your host's secrets panel):

| Variable | Required | What it's for |
|---|---|---|
| `DISCORD_TOKEN` | yes | your bot token |
| `GUILD_ID` | recommended | server ID — makes slash commands appear instantly |
| `TICKET_CATEGORY_ID` | no | category ticket channels are created under |
| `SUPPORT_ROLE_IDS` | yes | comma-separated role IDs that can see every ticket |
| `MOD_ROLE_IDS` | yes | comma-separated role IDs allowed to use the mod panel |
| `DM_IMAGE_CHANNEL_ID` | no* | channel DMed images get forwarded to (*or set later with `/set-dm-image-channel`) |
| `MINE_ROLE_ID` | no* | role the hidden command grants (*or set later with `/set-mine-role`) |

To get an ID: enable Developer Mode (User Settings → Advanced), then right-click
a role/channel/server → **Copy ID**.

## 3. Run it
```bash
python bot.py
```

## 4. Put the panels up
In the server, an **administrator** runs:
- `/ticket-panel` — posts the "Open Ticket" button in the current channel.
- `/mod-panel` — posts the Mute / Kick / Ban panel in the current channel.
- `/set-mine-role role:<role>` — choose/change the role the hidden command grants.
- `/set-dm-image-channel channel:<channel>` — choose/change where DMed images land.

## How each feature behaves
- **Tickets**: clicking "Open Ticket" makes a private channel visible only to the
  person who opened it, your support roles, and admins. A "Close Ticket" button
  inside the channel deletes it (usable by support/admins).
- **DM images**: DM the bot an image and it's relayed into your configured channel,
  with your name attached. Non-image attachments are ignored.
- **Mod panel**: Mute/Kick/Ban buttons open a small form (user ID + reason, and
  duration for mutes). Only members with a configured mod role (or admins) can use
  them — "Mute" uses Discord's native timeout, so no mute role/permission setup needed.
- **Hidden `#mine`**: not a slash command and not listed anywhere. Anyone who types
  `#mine` in a channel the bot can read gets the configured role, the triggering
  message is deleted, and they get a DM confirmation — nothing shows up publicly.

## Notes
- Renaming the bot's username in code (`on_ready`) is rate-limited by Discord
  (roughly twice per hour) — if it fails on startup that's expected; just rename it
  once manually in the Developer Portal and the check will quietly skip thereafter.
- Data (the chosen "mine" role and DM-forward channel) is stored in a local
  `data.json` file next to the bot — back it up if you redeploy elsewhere.
