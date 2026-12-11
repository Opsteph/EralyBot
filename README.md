# Eraly Discord Bot

Bot Discord in Python che registra i risultati Eraly in SQLite e pubblica classifiche.

## Requisiti

- Python 3.11 o superiore.
- Un bot creato nel [Discord Developer Portal](https://discord.com/developers/applications).

## Installazione

```bash
python -m venv .venv
```

Attiva l'ambiente virtuale:

Windows:
```powershell
.venv\Scripts\activate
```

Linux/macOS:
```bash
source .venv/bin/activate
```

Installa le dipendenze:

```bash
pip install -r requirements.txt
```

Copia `.env.example` in `.env` e inserisci:
- `DISCORD_TOKEN`: token del bot.
- `ERALY_CHANNEL_ID`: ID numerico del canale dove vengono pubblicati i risultati.

Avvio:

```bash
python bot.py
```

## Configurazione Discord

Nel Developer Portal, sezione **Bot**, abilita:
- Message Content Intent

Invita il bot nel server con questi permessi:
- View Channel
- Send Messages
- Embed Links
- Read Message History

Per usare `/classifica importa`, chi lo esegue deve avere il permesso Discord **Gestisci messaggi** e il bot deve poter leggere la cronologia.

## Comandi

- `/classifica giornaliera`
- `/classifica settimanale`
- `/classifica generale`
- `/classifica importa` — importa la cronologia disponibile.
- `/classifica importa limite:5000` — controlla al massimo 5.000 messaggi.
- `/classifica media` — media dei risultati generali.

L'importazione è idempotente: l'ID del messaggio è la chiave primaria, quindi ripeterla non duplica i risultati.

## Interpretazione del messaggio e punteggi

Il parser riconosce messaggi che iniziano con `Eraly #` e contengono un valore del tipo `260/700`.
Registra `260` come punteggio e `700` come massimo. Il giocatore è l'autore del messaggio Discord.
Il numero partita e l'anno AD vengono conservati nel database.

Le classifiche sommano i punteggi di tutti i risultati registrati nel periodo. La settimana va da lunedì 00:00 a lunedì successivo 00:00, nel fuso `Europe/Rome`.

## Pubblicazione automatica

Il bot controlla l'orario ogni minuto e pubblica la classifica giornaliera alle 21:00 o al primo controllo successivo. Registra la data dell'invio in SQLite per evitare doppie pubblicazioni in caso di riavvio.

Il database `eraly.sqlite3` viene creato automaticamente e va conservato per mantenere lo storico.
