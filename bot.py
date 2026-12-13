"""
Monagon Games — Discord Bot
----------------------------
Features:
  1. Ticket system — a button opens a private channel visible only to the
     ticket's creator + configured support roles (and staff/admins).
  2. DM image forwarding — images DMed to the bot are relayed to a chosen
     server channel.
  3. Moderation panel — buttons for Mute / Kick / Ban, usable only by
     members holding one of the configured mod roles.
  4. Hidden command "#mine" — not a slash command, not in any help menu.
     Typing it anywhere the bot can see (including DMs) quietly grants the
     configured role and deletes the triggering message where possible.

Setup is entirely through environment variables — see README.md.
"""

import os
import json
import logging
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

# ============================== CONFIGURATION ==============================

BOT_NAME = "Monagon Games"

TOKEN = os.getenv("DISCORD_TOKEN")
GUILD_ID = int(os.getenv("GUILD_ID", "0") or 0)

# Category new ticket channels are created under (0 = top level, no category)
TICKET_CATEGORY_ID = int(os.getenv("TICKET_CATEGORY_ID", "0") or 0)

# Roles that can see EVERY ticket (support staff) — comma-separated IDs
SUPPORT_ROLE_IDS = [int(r) for r in os.getenv("SUPPORT_ROLE_IDS", "").split(",") if r.strip()]

# Roles allowed to use the Mute / Kick / Ban panel — comma-separated IDs
MOD_ROLE_IDS = [int(r) for r in os.getenv("MOD_ROLE_IDS", "").split(",") if r.strip()]

# Channel DMed images get forwarded to
DM_IMAGE_CHANNEL_ID = int(os.getenv("DM_IMAGE_CHANNEL_ID", "0") or 0)

# Default role the hidden "#mine" command grants (can be changed at runtime
# with /set-mine-role, which is restricted to server admins)
DEFAULT_MINE_ROLE_ID = int(os.getenv("MINE_ROLE_ID", "0") or 0)

DATA_FILE = "data.json"

# ============================================================================

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("monagon-games")

intents = discord.Intents.default()
intents.members = True
intents.message_content = True  # required to read "#mine" and DM content

bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)


# ------------------------------- tiny storage -------------------------------

def load_data() -> dict:
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r") as f:
            return json.load(f)
    return {"mine_role_id": DEFAULT_MINE_ROLE_ID, "ticket_count": 0}


def save_data(data: dict) -> None:
    with open(DATA_FILE, "w") as f:
        json.dump(data, f)


data_store = load_data()


# -------------------------------- role checks --------------------------------

def member_has_any_role(member: discord.Member, role_ids: list[int]) -> bool:
    if member.guild_permissions.administrator:
        return True
    member_role_ids = {r.id for r in member.roles}
    return any(rid in member_role_ids for rid in role_ids)


def is_support(member: discord.Member) -> bool:
    return member_has_any_role(member, SUPPORT_ROLE_IDS)


def is_mod(member: discord.Member) -> bool:
    return member_has_any_role(member, MOD_ROLE_IDS)


# ================================ TICKETS ===================================

class TicketPanelView(discord.ui.View):
    """Posted once in a channel; the button stays live forever (persistent)."""

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Open Ticket", style=discord.ButtonStyle.green, emoji="🎫", custom_id="monagon:open_ticket")
    async def open_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        author = interaction.user

        # Avoid duplicate open tickets for the same person
        existing = discord.utils.get(guild.text_channels, name=f"ticket-{author.name}".lower()[:90])
        if existing:
            await interaction.response.send_message(
                f"You already have an open ticket: {existing.mention}", ephemeral=True
            )
            return

        data_store["ticket_count"] += 1
        save_data(data_store)

        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True),
            author: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
        }
        for rid in SUPPORT_ROLE_IDS:
            role = guild.get_role(rid)
            if role:
                overwrites[role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)

        category = guild.get_channel(TICKET_CATEGORY_ID) if TICKET_CATEGORY_ID else None

        channel = await guild.create_text_channel(
            name=f"ticket-{author.name}"[:90],
            category=category if isinstance(category, discord.CategoryChannel) else None,
            overwrites=overwrites,
            reason=f"Ticket opened by {author}",
        )

        embed = discord.Embed(
            title="🎫 Ticket Opened",
            description=f"Hey {author.mention}, support will be with you shortly.\nExplain your issue here.",
            color=discord.Color.green(),
        )
        await channel.send(embed=embed, view=TicketCloseView())
        await interaction.response.send_message(f"Your ticket has been created: {channel.mention}", ephemeral=True)


class TicketCloseView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Close Ticket", style=discord.ButtonStyle.red, emoji="🔒", custom_id="monagon:close_ticket")
    async def close_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        member = interaction.user
        if not (is_support(member) or interaction.channel.permissions_for(member).manage_channels):
            await interaction.response.send_message("You can't close this ticket.", ephemeral=True)
            return
        await interaction.response.send_message("Closing ticket in 5 seconds...")
        await discord.utils.sleep_until(discord.utils.utcnow() + __import__("datetime").timedelta(seconds=5))
        await interaction.channel.delete(reason=f"Ticket closed by {member}")


# ============================== MODERATION PANEL ==============================

class ReasonModal(discord.ui.Modal):
    user_id: discord.ui.TextInput
    reason: discord.ui.TextInput
    duration: Optional[discord.ui.TextInput]

    def __init__(self, action: str):
        super().__init__(title=f"{action} a member")
        self.action = action
        self.user_id = discord.ui.TextInput(label="User ID", placeholder="e.g. 123456789012345678")
        self.reason = discord.ui.TextInput(label="Reason", required=False, style=discord.TextStyle.paragraph)
        self.add_item(self.user_id)
        self.add_item(self.reason)
        if action == "Mute":
            self.duration = discord.ui.TextInput(label="Duration in minutes", default="10")
            self.add_item(self.duration)
        else:
            self.duration = None

    async def on_submit(self, interaction: discord.Interaction):
        guild = interaction.guild
        if not is_mod(interaction.user):
            await interaction.response.send_message("You don't have permission to do that.", ephemeral=True)
            return

        try:
            target = await guild.fetch_member(int(self.user_id.value.strip()))
        except Exception:
            await interaction.response.send_message("Couldn't find that member.", ephemeral=True)
            return

        reason = self.reason.value or "No reason given"

        try:
            if self.action == "Mute":
                minutes = int(self.duration.value) if self.duration and self.duration.value.isdigit() else 10
                await target.timeout(discord.utils.utcnow() + __import__("datetime").timedelta(minutes=minutes), reason=reason)
                msg = f"🔇 Muted {target.mention} for {minutes} minute(s). Reason: {reason}"
            elif self.action == "Kick":
                await target.kick(reason=reason)
                msg = f"👢 Kicked {target.mention}. Reason: {reason}"
            elif self.action == "Ban":
                await target.ban(reason=reason)
                msg = f"🔨 Banned {target.mention}. Reason: {reason}"
            else:
                msg = "Unknown action."
        except discord.Forbidden:
            msg = "I don't have permission to do that to this member."
        except Exception as e:
            msg = f"Something went wrong: {e}"

        await interaction.response.send_message(msg, ephemeral=False)


class ModPanelView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    async def _check(self, interaction: discord.Interaction) -> bool:
        if not is_mod(interaction.user):
            await interaction.response.send_message("You don't have permission to use this panel.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Mute", style=discord.ButtonStyle.gray, emoji="🔇", custom_id="monagon:mute")
    async def mute(self, interaction: discord.Interaction, button: discord.ui.Button):
        if await self._check(interaction):
            await interaction.response.send_modal(ReasonModal("Mute"))

    @discord.ui.button(label="Kick", style=discord.ButtonStyle.blurple, emoji="👢", custom_id="monagon:kick")
    async def kick(self, interaction: discord.Interaction, button: discord.ui.Button):
        if await self._check(interaction):
            await interaction.response.send_modal(ReasonModal("Kick"))

    @discord.ui.button(label="Ban", style=discord.ButtonStyle.red, emoji="🔨", custom_id="monagon:ban")
    async def ban(self, interaction: discord.Interaction, button: discord.ui.Button):
        if await self._check(interaction):
            await interaction.response.send_modal(ReasonModal("Ban"))


# ================================ SLASH COMMANDS ================================

@bot.tree.command(name="ticket-panel", description="Post the ticket-opening panel in this channel (admin only).")
@app_commands.checks.has_permissions(administrator=True)
async def ticket_panel_cmd(interaction: discord.Interaction):
    embed = discord.Embed(
        title="Need help?",
        description="Click the button below to open a private support ticket.",
        color=discord.Color.blurple(),
    )
    await interaction.channel.send(embed=embed, view=TicketPanelView())
    await interaction.response.send_message("Ticket panel posted.", ephemeral=True)


@bot.tree.command(name="mod-panel", description="Post the moderation panel in this channel (admin only).")
@app_commands.checks.has_permissions(administrator=True)
async def mod_panel_cmd(interaction: discord.Interaction):
    embed = discord.Embed(
        title="Moderation Panel",
        description="Mute, kick, or ban a member. Restricted to staff roles.",
        color=discord.Color.red(),
    )
    await interaction.channel.send(embed=embed, view=ModPanelView())
    await interaction.response.send_message("Mod panel posted.", ephemeral=True)


@bot.tree.command(name="set-mine-role", description="Choose which role the hidden command grants (admin only).")
@app_commands.checks.has_permissions(administrator=True)
async def set_mine_role_cmd(interaction: discord.Interaction, role: discord.Role):
    data_store["mine_role_id"] = role.id
    save_data(data_store)
    await interaction.response.send_message(f"Done — the hidden command now grants {role.mention}.", ephemeral=True)


@bot.tree.command(name="set-dm-image-channel", description="Choose where DMed images get forwarded (admin only).")
@app_commands.checks.has_permissions(administrator=True)
async def set_dm_channel_cmd(interaction: discord.Interaction, channel: discord.TextChannel):
    data_store["dm_image_channel_id"] = channel.id
    save_data(data_store)
    await interaction.response.send_message(f"DMed images will now be forwarded to {channel.mention}.", ephemeral=True)


# ================================ EVENTS ================================

@bot.event
async def on_ready():
    bot.add_view(TicketPanelView())
    bot.add_view(TicketCloseView())
    bot.add_view(ModPanelView())

    try:
        if bot.user.name != BOT_NAME:
            await bot.user.edit(username=BOT_NAME)
    except Exception as e:
        log.warning(f"Could not rename bot to '{BOT_NAME}': {e}")

    if GUILD_ID:
        await bot.tree.sync(guild=discord.Object(id=GUILD_ID))
    else:
        await bot.tree.sync()

    log.info(f"Logged in as {bot.user} ({bot.user.id})")


@bot.event
async def on_message(message: discord.Message):
    if message.author.bot:
        return

    # ---- Hidden command: #mine ----
    # No slash command, no help entry — just a plain message trigger.
    if message.content.strip().lower() == "#mine":
        role_id = data_store.get("mine_role_id") or DEFAULT_MINE_ROLE_ID
        if message.guild and role_id:
            role = message.guild.get_role(role_id)
            member = message.guild.get_member(message.author.id)
            if role and member:
                try:
                    await member.add_roles(role, reason="Hidden #mine command")
                    try:
                        await message.author.send(f"✅ You've been given the **{role.name}** role.")
                    except discord.Forbidden:
                        pass
                except discord.Forbidden:
                    pass
        try:
            await message.delete()
        except (discord.Forbidden, discord.NotFound):
            pass
        return  # don't fall through to process_commands

    # ---- DM image forwarding ----
    if message.guild is None and message.attachments:
        channel_id = data_store.get("dm_image_channel_id") or DM_IMAGE_CHANNEL_ID
        channel = bot.get_channel(channel_id) if channel_id else None
        if channel:
            images = [a for a in message.attachments if (a.content_type or "").startswith("image/")]
            if images:
                files = [await a.to_file() for a in images]
                embed = discord.Embed(
                    description=message.content or None,
                    color=discord.Color.blurple(),
                )
                embed.set_author(name=str(message.author), icon_url=message.author.display_avatar.url)
                await channel.send(embed=embed, files=files)
                try:
                    await message.channel.send("✅ Sent to the server!")
                except discord.Forbidden:
                    pass
        else:
            try:
                await message.channel.send("Thanks, but no forwarding channel is set up yet — let an admin know.")
            except discord.Forbidden:
                pass

    await bot.process_commands(message)


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("Set the DISCORD_TOKEN environment variable before running the bot.")
    bot.run(TOKEN)
