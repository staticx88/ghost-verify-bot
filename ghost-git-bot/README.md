# Ghost Git Bot

Bot de Discord que se conecta a GitHub y publica todos tus repositorios en un canal de Discord.

## Configuración

1. Instala las dependencias:
```bash
pip install -r requirements.txt
```

2. Agrega estas variables a tu archivo `.env` en la raíz del proyecto:
```env
DISCORD_BOT_TOKEN=tu_token_del_bot
GITHUB_USERNAME=tu_usuario_de_github
GITHUB_TOKEN=tu_token_de_github_opcional
CHANNEL_ID=1444861866332520526
```

## Variables de Entorno

- `DISCORD_BOT_TOKEN`: Token del bot de Discord (obligatorio)
- `GITHUB_USERNAME`: Tu nombre de usuario de GitHub (obligatorio)
- `GITHUB_TOKEN`: Token de GitHub (opcional, pero recomendado para más rate limit)
- `CHANNEL_ID`: ID del canal donde se publicarán los repos (por defecto: 1444861866332520526)

## Uso

1. Ejecuta el bot:
```bash
cd /root/ghost-verify/ghost-git-bot
python3 bot.py
```

2. El bot automáticamente publicará todos tus repositorios cuando se conecte.

3. Usa el comando `!refresh` para actualizar la lista de repositorios.

## Comandos

- `!refresh` - Actualiza y publica todos los repositorios en el canal actual

