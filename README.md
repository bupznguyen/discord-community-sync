# discord-community-sync

[![CI](https://github.com/bupznguyen/discord-community-sync/actions/workflows/ci.yml/badge.svg)](https://github.com/bupznguyen/discord-community-sync/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/License-MIT-blue?style=flat-square)](./LICENSE)

Automated Discord community toolkit powering **AI - Biết Gì Chỉ Nấy**:

1. **`run_discord_level_bot.py`**: XP & leveling bot (chat XP, voice XP, interactive role-picker buttons, slash commands & tips lookup backed by SQLite).
2. **`sync_thienmenh_discord.py`**: Zero-dependency web-to-Discord synchronizer that scrapes published AI tips & news articles from `thienmenh.top`, routes them cleanly to Forum threads (with category tags & cross-posting for AI Jobs), and enforces slug/title/prefix deduplication.

## Setup

```bash
pip install -r requirements.txt
cp config.example.json config.json
# Edit config.json or set DISCORD_BOT_TOKEN in your environment
```

## Usage

### Dry-Run Web-to-Discord Article Sync
```bash
python sync_thienmenh_discord.py --since-date 2026-11-21
```

### Publish New Articles
```bash
python sync_thienmenh_discord.py --publish --since-date 2026-11-21
```

### Run Community Level Bot
```bash
python run_discord_level_bot.py
```
