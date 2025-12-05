# Ghost Verify Bot

Discord verification bot with OAuth2 authentication and web panel.

## Features
- Discord OAuth2 verification
- IP tracking and duplicate detection
- VPN detection
- Admin panel for management
- User migration tools

## Setup

1. Install dependencies:
```bash
pip install -r requirements.txt
```

2. Create `.env` file with your credentials:
```env
DISCORD_BOT_TOKEN=your_token
DISCORD_CLIENT_ID=your_client_id
DISCORD_CLIENT_SECRET=your_client_secret
GUILD_ID=your_guild_id
REDIRECT_URI=https://your-domain.com/callback
WEBHOOK_URL=your_webhook_url
PORT=8000
ADMIN_USER=admin
ADMIN_PASS=password
```

3. Run the bot:
```bash
python bot.py
```

## Deployment

### Discloud
- Use the included `discloud.config` file
- Set environment variables in Discloud dashboard
- Update OAuth2 redirect URI in Discord Developer Portal

## Configuration

Edit `settings.json` or use the admin panel to configure:
- Allow duplicate IPs
- Allow VPN connections
