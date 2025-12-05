import discord
from discord.ext import commands
import os
import aiohttp
import asyncio
from dotenv import load_dotenv
import logging
from datetime import datetime

# Configurar logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Cargar variables de entorno desde la carpeta del bot
import pathlib
env_path = pathlib.Path(__file__).parent / '.env'
load_dotenv(dotenv_path=env_path)

# Configuración
DISCORD_TOKEN = os.getenv("DISCORD_BOT_TOKEN")
GITHUB_USERNAME = os.getenv("GITHUB_USERNAME")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "")  # Opcional, para más rate limit
CHANNEL_ID = int(os.getenv("CHANNEL_ID", "1444861866332520526"))

# Configurar intents
intents = discord.Intents.default()
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents)

async def get_github_repos(username, token=""):
    """Obtiene todos los repositorios públicos de un usuario de GitHub"""
    repos = []
    page = 1
    per_page = 100
    
    headers = {}
    if token:
        headers["Authorization"] = f"token {token}"
    
    async with aiohttp.ClientSession() as session:
        while True:
            url = f"https://api.github.com/users/{username}/repos?page={page}&per_page={per_page}&sort=updated"
            
            async with session.get(url, headers=headers) as response:
                if response.status == 404:
                    logger.error(f"Usuario de GitHub no encontrado: {username}")
                    break
                elif response.status != 200:
                    error_text = await response.text()
                    logger.error(f"Error al obtener repos: {response.status} - {error_text}")
                    break
                
                data = await response.json()
                
                if not data:  # No hay más repos
                    break
                
                repos.extend(data)
                
                if len(data) < per_page:  # Última página
                    break
                
                page += 1
    
    return repos

def format_repo_embed(repo):
    """Formatea un repositorio en un embed de Discord"""
    embed = discord.Embed(
        title=repo["name"],
        url=repo["html_url"],
        description=repo.get("description", "Sin descripción") or "Sin descripción",
        color=0x2ea44f,  # Color verde de GitHub
        timestamp=datetime.fromisoformat(repo["updated_at"].replace("Z", "+00:00"))
    )
    
    # Información del repositorio
    embed.add_field(
        name="⭐ Stars",
        value=f"`{repo['stargazers_count']}`",
        inline=True
    )
    
    embed.add_field(
        name="🍴 Forks",
        value=f"`{repo['forks_count']}`",
        inline=True
    )
    
    embed.add_field(
        name="👁️ Watchers",
        value=f"`{repo['watchers_count']}`",
        inline=True
    )
    
    # Lenguaje principal
    if repo.get("language"):
        embed.add_field(
            name="💻 Lenguaje",
            value=f"`{repo['language']}`",
            inline=True
        )
    
    # Tamaño del repositorio
    size_kb = repo.get("size", 0)
    if size_kb > 1024:
        size_mb = size_kb / 1024
        size_str = f"{size_mb:.2f} MB"
    else:
        size_str = f"{size_kb} KB"
    
    embed.add_field(
        name="📦 Tamaño",
        value=f"`{size_str}`",
        inline=True
    )
    
    # Estado
    status = "🔓 Público" if not repo.get("private", False) else "🔒 Privado"
    embed.add_field(
        name="🔐 Estado",
        value=status,
        inline=True
    )
    
    # Fechas
    created_at = datetime.fromisoformat(repo["created_at"].replace("Z", "+00:00"))
    embed.add_field(
        name="📅 Creado",
        value=f"<t:{int(created_at.timestamp())}:R>",
        inline=False
    )
    
    embed.set_footer(
        text=f"GitHub • {repo['full_name']}",
        icon_url="https://github.githubassets.com/images/modules/logos_page/GitHub-Mark.png"
    )
    
    return embed

@bot.event
async def on_ready():
    logger.info(f"✅ Bot conectado: {bot.user} ({bot.user.id})")
    
    # Obtener canal
    channel = bot.get_channel(CHANNEL_ID)
    if not channel:
        logger.error(f"❌ Canal no encontrado: {CHANNEL_ID}")
        return
    
    logger.info(f"✅ Canal encontrado: {channel.name} ({channel.id})")
    
    if not GITHUB_USERNAME:
        logger.error("❌ GITHUB_USERNAME no configurado en .env")
        await channel.send("❌ Error: GITHUB_USERNAME no está configurado en el archivo .env")
        return
    
    logger.info(f"🔍 Obteniendo repositorios de GitHub para: {GITHUB_USERNAME}")
    
    try:
        # Obtener todos los repositorios
        repos = await get_github_repos(GITHUB_USERNAME, GITHUB_TOKEN)
        
        if not repos:
            await channel.send(f"❌ No se encontraron repositorios para el usuario: {GITHUB_USERNAME}")
            return
        
        logger.info(f"✅ Se encontraron {len(repos)} repositorios")
        
        # Enviar mensaje inicial
        await channel.send(f"📦 **Repositorios de GitHub: {GITHUB_USERNAME}**\n"
                          f"Total: `{len(repos)}` repositorios\n"
                          f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        
        # Enviar repositorios (Discord limita a 10 embeds por mensaje)
        batch_size = 10
        for i in range(0, len(repos), batch_size):
            batch = repos[i:i+batch_size]
            embeds = [format_repo_embed(repo) for repo in batch]
            
            try:
                await channel.send(embeds=embeds)
                logger.info(f"✅ Enviados repositorios {i+1}-{min(i+batch_size, len(repos))} de {len(repos)}")
                
                # Esperar un poco para evitar rate limits
                await asyncio.sleep(1)
            except Exception as e:
                logger.error(f"❌ Error enviando batch: {e}")
        
        logger.info(f"✅ Todos los repositorios han sido enviados al canal")
        
    except Exception as e:
        logger.error(f"❌ Error obteniendo repositorios: {e}", exc_info=True)
        await channel.send(f"❌ Error al obtener repositorios: {str(e)}")

@bot.command(name="refresh", aliases=["actualizar", "repos"])
@commands.has_permissions(administrator=True)
async def refresh_repos(ctx):
    """Comando para actualizar/refrescar la lista de repositorios"""
    channel = ctx.channel
    
    if not GITHUB_USERNAME:
        await ctx.send("❌ Error: GITHUB_USERNAME no está configurado en el archivo .env")
        return
    
    await ctx.send(f"🔄 Obteniendo repositorios de GitHub para: {GITHUB_USERNAME}...")
    
    try:
        repos = await get_github_repos(GITHUB_USERNAME, GITHUB_TOKEN)
        
        if not repos:
            await ctx.send(f"❌ No se encontraron repositorios para el usuario: {GITHUB_USERNAME}")
            return
        
        # Enviar mensaje inicial
        await channel.send(f"📦 **Repositorios de GitHub: {GITHUB_USERNAME}**\n"
                          f"Total: `{len(repos)}` repositorios\n"
                          f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        
        # Enviar repositorios
        batch_size = 10
        for i in range(0, len(repos), batch_size):
            batch = repos[i:i+batch_size]
            embeds = [format_repo_embed(repo) for repo in batch]
            
            try:
                await channel.send(embeds=embeds)
                await asyncio.sleep(1)
            except Exception as e:
                logger.error(f"❌ Error enviando batch: {e}")
        
        await ctx.send(f"✅ Se han enviado {len(repos)} repositorios al canal")
        
    except Exception as e:
        logger.error(f"❌ Error obteniendo repositorios: {e}", exc_info=True)
        await ctx.send(f"❌ Error al obtener repositorios: {str(e)}")

if __name__ == "__main__":
    if not DISCORD_TOKEN:
        logger.error("❌ DISCORD_BOT_TOKEN no encontrado en .env")
        exit(1)
    
    if not GITHUB_USERNAME:
        logger.error("❌ GITHUB_USERNAME no encontrado en .env")
        exit(1)
    
    try:
        bot.run(DISCORD_TOKEN)
    except Exception as e:
        logger.error(f"❌ Error iniciando bot: {e}")

