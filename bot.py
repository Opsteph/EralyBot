import os
import re
import logging
from datetime import datetime, date, time, timedelta, timezone
from zoneinfo import ZoneInfo

import discord
from discord import app_commands
from discord.ext import commands, tasks
from dotenv import load_dotenv

from database import Database

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

TOKEN = os.getenv("DISCORD_TOKEN")
CHANNEL_ID = int(os.getenv("ERALY_CHANNEL_ID", "0").replace("\u200b", ""))
TIMEZONE = ZoneInfo("Europe/Rome")
DB_PATH = os.getenv("DATABASE_PATH", "eraly.sqlite3")

# Esempio: Eraly #54 · I travelled to 1507 AD ▰... 260/700 [emoji/link]
RESULT_RE = re.compile(
    r"^\s*Eraly\s+#(?P<game>\d+).*?"
    r"(?:(?P<year>\d{1,4})\s*AD.*?)?"
    r"(?P<score>\d+)\s*/\s*(?P<maximum>\d+)",
    re.IGNORECASE | re.DOTALL,
)


def parse_result(content: str):
    """Restituisce i campi del risultato oppure None se il messaggio non è Eraly."""
    match = RESULT_RE.search(content or "")
    if not match:
        return None

    year = match.group("year")
    return {
        "game_number": int(match.group("game")),
        "year": int(year) if year else None,
        "score": int(match.group("score")),
        "max_score": int(match.group("maximum")),
    }


def local_day(dt: datetime) -> date:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(TIMEZONE).date()


class EralyBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = True
        intents.messages = True
        super().__init__(command_prefix="!", intents=intents)
        self.db = Database(DB_PATH)

    async def setup_hook(self):
        await self.db.initialize()
        if not self.daily_publisher.is_running():
            self.daily_publisher.start()
        await self.tree.sync()
        logging.info("Comandi slash sincronizzati.")

    async def on_ready(self):
        logging.info("Connesso come %s (ID %s)", self.user, self.user.id)

    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return
        if CHANNEL_ID and message.channel.id != CHANNEL_ID:
            return
        await self.save_message(message)

    async def save_message(self, message: discord.Message):
        parsed = parse_result(message.content)
        if not parsed:
            return False

        created_at = message.created_at
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)

        await self.db.insert_result(
            message_id=message.id,
            user_id=message.author.id,
            username=message.author.display_name,
            channel_id=message.channel.id,
            game_number=parsed["game_number"],
            year=parsed["year"],
            score=parsed["score"],
            max_score=parsed["max_score"],
            created_at=created_at.astimezone(timezone.utc).isoformat(),
        )
        return True

    async def build_leaderboard(self, period: str):
        if period == "media":
            rows = await self.db.leaderboard()
            rows = sorted(
                rows,
                key=lambda row: (
                    row["total"] / row["submissions"] if row["submissions"] else 0,
                    row["total"],
                ),
                reverse=True,
            )

            embed = discord.Embed(
                title="Classifica media generale",
                color=discord.Color.blurple(),
            )
            if not rows:
                embed.description = "Nessun risultato registrato."
                return embed

            lines = []
            medals = ["🥇", "🥈", "🥉"]
            for index, row in enumerate(rows[:25], start=1):
                medal = medals[index - 1] if index <= 3 else f"`{index}.`"
                average = row["total"] / row["submissions"]
                lines.append(
                    f"{medal} **{discord.utils.escape_markdown(row['username'])}**"
                    f" — **{average:.2f}** punti di media "
                    f"({row['total']} punti / {row['submissions']} partite)"
                )

            embed.description = "\\n".join(lines)
            embed.set_footer(text="Media calcolata dividendo i punti totali per le partite registrate")
            return embed

        now_local = datetime.now(TIMEZONE)
        if period == "giornaliera":
            start = datetime.combine(now_local.date(), time.min, TIMEZONE)
            end = start + timedelta(days=1)
            title = f"Classifica giornaliera — {now_local:%d/%m/%Y}"
            rows = await self.db.leaderboard(start.astimezone(timezone.utc), end.astimezone(timezone.utc))
        elif period == "settimanale":
            monday = now_local.date() - timedelta(days=now_local.weekday())
            start = datetime.combine(monday, time.min, TIMEZONE)
            end = start + timedelta(days=7)
            sunday = monday + timedelta(days=6)
            title = f"Classifica settimanale — {monday:%d/%m}–{sunday:%d/%m/%Y}"
            rows = await self.db.leaderboard(start.astimezone(timezone.utc), end.astimezone(timezone.utc))
        else:
            title = "Classifica generale"
            rows = await self.db.leaderboard()

        embed = discord.Embed(title=title, color=discord.Color.blurple())
        if not rows:
            embed.description = "Nessun risultato registrato per questo periodo."
            return embed

        lines = []
        medals = ["🥇", "🥈", "🥉"]
        for index, row in enumerate(rows[:25], start=1):
            medal = medals[index - 1] if index <= 3 else f"`{index}.`"
            lines.append(f"{medal} **{discord.utils.escape_markdown(row['username'])}** — **{row['total']}** punti")
        embed.description = "\n".join(lines)
        embed.set_footer(text="Punteggi sommati dai risultati Eraly registrati")
        return embed

    @tasks.loop(minutes=1)
    async def daily_publisher(self):
        now = datetime.now(TIMEZONE)
        if now.hour < 21:
            return

        today = now.date().isoformat()
        last_sent = await self.db.get_setting("last_daily_post")
        if last_sent == today:
            return

        channel = self.get_channel(CHANNEL_ID) if CHANNEL_ID else None
        if channel is None:
            try:
                channel = await self.fetch_channel(CHANNEL_ID)
            except Exception:
                logging.exception("Impossibile trovare il canale configurato.")
                return

        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            logging.error("Il canale configurato non è un canale testuale.")
            return

        # La pubblicazione delle 21 mostra la classifica del giorno appena concluso?
        # Per impostazione predefinita mostra la giornata corrente fino alle 21:00.
        embed = await self.build_leaderboard("giornaliera")
        await channel.send(embed=embed)
        await self.db.set_setting("last_daily_post", today)

    @daily_publisher.before_loop
    async def before_daily_publisher(self):
        await self.wait_until_ready()


bot = EralyBot()
classifica = app_commands.Group(name="classifica", description="Visualizza e gestisci le classifiche Eraly")


@classifica.command(name="giornaliera", description="Mostra la classifica di oggi")
async def giornaliera(interaction: discord.Interaction):
    await interaction.response.send_message(embed=await bot.build_leaderboard("giornaliera"))


@classifica.command(name="settimanale", description="Mostra la classifica da lunedì a domenica")
async def settimanale(interaction: discord.Interaction):
    await interaction.response.send_message(embed=await bot.build_leaderboard("settimanale"))


@classifica.command(name="generale", description="Mostra la classifica di tutti i risultati")
async def generale(interaction: discord.Interaction):
    await interaction.response.send_message(embed=await bot.build_leaderboard("generale"))


@classifica.command(name="media", description="Mostra la classifica ordinata per media punti a partita")
async def media(interaction: discord.Interaction):
    await interaction.response.send_message(embed=await bot.build_leaderboard("media"))


@classifica.command(name="importa", description="Importa i risultati già presenti nel canale Eraly")
@app_commands.describe(limite="Numero massimo di messaggi da controllare (0 = tutta la cronologia)")
async def importa(interaction: discord.Interaction, limite: app_commands.Range[int, 0, 100000] = 0):
    if not interaction.user.guild_permissions.manage_messages:
        await interaction.response.send_message(
            "Non hai i permessi **Gestisci messaggi** per eseguire l'importazione.",
            ephemeral=True,
        )
        return
    if not CHANNEL_ID:
        await interaction.response.send_message("ERALY_CHANNEL_ID non è configurato.", ephemeral=True)
        return

    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        channel = bot.get_channel(CHANNEL_ID) or await bot.fetch_channel(CHANNEL_ID)
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            await interaction.followup.send("Il canale configurato non è testuale.", ephemeral=True)
            return

        scanned = imported = 0
        async for message in channel.history(limit=limite or None, oldest_first=True):
            scanned += 1
            if message.author.bot:
                continue
            if await bot.save_message(message):
                imported += 1

        await interaction.followup.send(
            f"Importazione completata.\nMessaggi controllati: **{scanned}**\n"
            f"Risultati Eraly riconosciuti: **{imported}**\n"
            "I messaggi già importati non vengono duplicati.",
            ephemeral=True,
        )
    except discord.Forbidden:
        await interaction.followup.send(
            "Non ho accesso alla cronologia del canale. Abilita **Leggi cronologia messaggi**.",
            ephemeral=True,
        )
    except Exception:
        logging.exception("Errore durante l'importazione")
        await interaction.followup.send("Si è verificato un errore durante l'importazione. Controlla i log.", ephemeral=True)


bot.tree.add_command(classifica)

if __name__ == "__main__":
    if not TOKEN:
        raise RuntimeError("Imposta DISCORD_TOKEN nel file .env")
    if not CHANNEL_ID:
        raise RuntimeError("Imposta ERALY_CHANNEL_ID nel file .env")
    bot.run(TOKEN)
