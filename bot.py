import sys
import asyncio

# En Windows, usa el SelectorEventLoop para evitar el ProactorBasePipeTransport._call_connection_lost
if sys.platform.startswith("win"):
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

import os
import base64
import datetime
import json
import discord
import aiosqlite
import ipaddress  # para normalizar IPv4/IPv6
import logging

from discord.ext import commands
from discord.utils import snowflake_time, get as discord_get
from aiohttp import web, ClientSession, TCPConnector
from dotenv import load_dotenv
from user_agents import parse as parse_ua
from datetime import timezone
from urllib.parse import quote_plus

# Configurar logging para suprimir errores comunes de aiohttp
aiohttp_logger = logging.getLogger('aiohttp.access')
aiohttp_logger.setLevel(logging.WARNING)  # Solo mostrar warnings y errores críticos

# — Configuración —
load_dotenv()

# Helper function to safely convert env vars to int
def get_int_env(key, default=0):
    """Safely convert environment variable to integer."""
    value = os.getenv(key, str(default))
    try:
        return int(value)
    except (ValueError, TypeError):
        if value == str(default) or value is None:
            return default
        print(f'WARNING: Invalid value for {key}: "{value}". Using default: {default}')
        return default

BOT_TOKEN     = os.getenv("DISCORD_BOT_TOKEN")
CLIENT_ID     = os.getenv("DISCORD_CLIENT_ID")
CLIENT_SECRET = os.getenv("DISCORD_CLIENT_SECRET")
GUILD_ID      = get_int_env("GUILD_ID", 0)
ROLE_ID       = get_int_env("ROLE_ID", 0)
REDIRECT_URI  = os.getenv("REDIRECT_URI")
WEBHOOK_URL   = os.getenv("WEBHOOK_URL")
OAUTH_SCOPE   = "identify email guilds.join"
DB_PATH       = os.getenv("DB_PATH", "verifications.db")
SETTINGS_PATH = os.getenv("SETTINGS_PATH", "settings.json")
PORT          = get_int_env("PORT", 8000)
ADMIN_USER    = os.getenv("ADMIN_USER")
ADMIN_PASS    = os.getenv("ADMIN_PASS")
LOGO_URL      = os.getenv("LOGO_URL", "https://r2.fivemanage.com/rNuxARYnz7C0keGsVTuqt/logo.png")

# Extraer la URL base del servidor desde REDIRECT_URI
if REDIRECT_URI:
    from urllib.parse import urlparse
    parsed = urlparse(REDIRECT_URI)
    SERVER_URL = f"{parsed.scheme}://{parsed.netloc}"
else:
    SERVER_URL = "http://localhost:8000"  # Fallback

ENC_REDIRECT = quote_plus(REDIRECT_URI)
ENC_SCOPE    = quote_plus(OAUTH_SCOPE)

# — Helper de ajustes —
def load_settings():
    try:
        with open(SETTINGS_PATH, "r") as f:
            return json.load(f)
    except:
        return {"allow_duplicate_ip": False, "allow_vpn": False}

def save_settings(s):
    with open(SETTINGS_PATH, "w") as f:
        json.dump(s, f)

# — Carga plantillas —
TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), "templates")
def tmpl(name):
    with open(os.path.join(TEMPLATES_DIR, name), encoding="utf8") as f:
        return f.read()

BASE_HTML    = tmpl("base.html")
INDEX_HTML   = (tmpl("index.html")
                .replace("__CLIENT_ID__", CLIENT_ID)
                .replace("__ENCODED_REDIRECT__", ENC_REDIRECT)
                .replace("__ENCODED_SCOPE__", ENC_SCOPE))
PANEL_HTML   = tmpl("panel.html")
MIGRATE_HTML = tmpl("migrate.html")

def check_basic_auth(headers):
    auth = headers.get("Authorization", "")
    if not auth.startswith("Basic "):
        return False
    try:
        user, pwd = base64.b64decode(auth.split(" ",1)[1]).decode().split(":",1)
    except:
        return False
    return user == ADMIN_USER and pwd == ADMIN_PASS

# — Funciones para IP —
def normalize_ip(raw_ip: str) -> str:
    """
    - IPv4-mapeada (::ffff:x.x.x.x) → devuelve la parte IPv4
    - IPv4 normal → igual
    - IPv6 pura → comprimida
    """
    try:
        obj = ipaddress.ip_address(raw_ip)
        if isinstance(obj, ipaddress.IPv6Address) and obj.ipv4_mapped:
            return obj.ipv4_mapped.compressed
        return obj.compressed
    except ValueError:
        return raw_ip

def reduce_to_prefix(ip: str, prefix_len: int = 64) -> str:
    """
    - IPv6 → red /{prefix_len}
    - IPv4 → igual
    """
    try:
        obj = ipaddress.ip_address(ip)
        if isinstance(obj, ipaddress.IPv6Address):
            net = ipaddress.ip_network(f"{ip}/{prefix_len}", strict=False)
            return f"{net.network_address.compressed}/{prefix_len}"
        return ip
    except ValueError:
        return ip

def ipv6_to_ipv4(ip: str) -> str:
    """
    Toma los últimos 32 bits de una IPv6 pura y los muestra como 4 octetos.
    Si es IPv4, la devuelve igual.
    """
    try:
        obj = ipaddress.ip_address(ip)
        if isinstance(obj, ipaddress.IPv6Address) and not obj.ipv4_mapped:
            last4 = obj.packed[-4:]
            return ".".join(str(b) for b in last4)
        return ip
    except ValueError:
        return ip

intents = discord.Intents.default()
intents.message_content = True  # Necesario para que los comandos funcionen
intents.members = True  # Necesario para on_member_join
bot = commands.Bot(command_prefix="!", intents=intents)
http_session: ClientSession = None

async def init_server():
    global http_session
    http_session = ClientSession(connector=TCPConnector(force_close=True))

    # Crear o actualizar tabla
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS verifications (
                ip TEXT PRIMARY KEY,
                user_id INTEGER,
                username TEXT,
                email TEXT,
                email_verified INTEGER,
                mfa_enabled INTEGER,
                country TEXT,
                region TEXT,
                city TEXT,
                isp TEXT,
                proxy INTEGER,
                hosting INTEGER,
                mobile INTEGER,
                browser TEXT,
                os TEXT,
                created_at TEXT,
                verified_at TEXT,
                access_token TEXT,
                refresh_token TEXT
            )
        """)
        # Crear índice en user_id para búsquedas rápidas
        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_user_id ON verifications(user_id)
        """)
        await db.commit()

    app = web.Application()
    app.add_routes([
        web.get("/",         handle_index),
        web.get("/verify",   handle_verify),  # Redirige directamente a Discord OAuth2
        web.get("/callback", handle_callback),
        web.get("/panel",    handle_panel),
        web.post("/settings",handle_settings),
        web.post("/migrate", handle_migrate),
    ])
    
    # Manejador de errores para conexiones malformadas (bots, escáneres, etc.)
    async def error_handler(request):
        """Maneja errores de conexiones malformadas silenciosamente"""
        return web.Response(status=400)
    
    # Middleware para manejar errores comunes
    @web.middleware
    async def error_middleware(request, handler):
        try:
            return await handler(request)
        except Exception as e:
            # Ignorar errores comunes de conexiones malformadas
            error_str = str(e)
            if any(x in error_str for x in [
                "BadStatusLine",
                "Invalid method",
                "b'\\x16\\x03\\x01'",  # Intentos HTTPS a servidor HTTP
                "Connection reset",
            ]):
                # Silenciar estos errores comunes (bots, escáneres, etc.)
                return web.Response(status=400)
            # Para otros errores, re-lanzar la excepción
            raise
    
    app.middlewares.append(error_middleware)

    # Cierra la sesión de aiohttp al detener la app
    async def cleanup(app):
        if http_session and not http_session.closed:
            await http_session.close()
    app.on_cleanup.append(cleanup)

    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", PORT).start()
    print(f"🌐 Webapp corriendo en http://0.0.0.0:{PORT}")

async def send_verification_banner():
    """Envía el mensaje de verificación al canal configurado"""
    # Recargar .env para obtener VERIFICATION_CHANNEL_ID actualizado
    load_dotenv()
    verification_channel_id = os.getenv("VERIFICATION_CHANNEL_ID")
    
    channel = None
    if verification_channel_id:
        try:
            channel = bot.get_channel(int(verification_channel_id))
            if channel:
                print(f" channel encontrado por ID: {channel.name}")
        except Exception as e:
            print(f"❌ Error obteniendo canal por ID: {e}")
            channel = None
    
    # Si no se encontró por ID, buscar en todos los servidores
    if not channel:
        for guild in bot.guilds:
            for ch in guild.text_channels:
                if ch.name.lower() in ['verification', 'verificación', 'verify', 'verificar']:
                    channel = ch
                    print(f" channel encontrado por nombre: {channel.name} en {guild.name}")
                    break
            if channel:
                break
    
    if channel:
        # Usar la URL del servidor que muestra la página de verificación
        verify_url = f"{SERVER_URL}/"
        
        # Crear embed sin título, solo descripción (como en la imagen)
        embed = discord.Embed(
            description="This server requires you to verify yourself to get access to other channels, you can simply verify by completing a captcha, click on the button below.",
            color=0x2F3136  # Color gris oscuro de Discord (sin color específico)
        )
        
        if LOGO_URL:
            embed.set_image(url=LOGO_URL)
        
        view = discord.ui.View()
        button = discord.ui.Button(
            label="Verify",
            style=discord.ButtonStyle.primary,  # Azul
            url=verify_url,
            emoji="🔐"
        )
        view.add_item(button)
        
        try:
            # Verificar si ya existe un mensaje del bot en el canal (evitar duplicados)
            async for message in channel.history(limit=10):
                if message.author == bot.user and message.embeds:
                    # Si ya hay un mensaje con embed del bot, no enviar otro
                    print(f"ℹ️ Ya existe un mensaje de verificación en {channel.name}, omitiendo...")
                    return
            
            await channel.send(embed=embed, view=view)
            print(f"✅ Mensaje de verificación enviado automáticamente en {channel.name}")
        except Exception as e:
            print(f"❌ Error enviando mensaje de verificación: {e}")
    else:
        print(f"⚠️ No se encontró canal de verificación. Usa !verify en el canal deseado o configura VERIFICATION_CHANNEL_ID en .env")

@bot.event
async def on_ready():
    print(f"✅ Bot listo: {bot.user} ({bot.user.id})")
    bot.loop.create_task(init_server())
    
    # Esperar un poco para que Discord sincronice los canales
    await asyncio.sleep(2)
    
    # Enviar mensaje de verificación automáticamente
    await send_verification_banner()

@bot.event
async def on_app_command_error(interaction, error):
    """Maneja errores de comandos de aplicación (slash commands)"""
    if isinstance(error, discord.app_commands.errors.CommandNotFound):
        # Ignorar silenciosamente comandos slash que no existen
        return
    # Para otros errores, puedes agregar logging si es necesario
    print(f"⚠️ Error en comando de aplicación: {error}")

# Función auxiliar para buscar el rol "Verificado" específicamente
def find_member_role_only(guild):
    """Busca el rol 'Verificado' en el servidor (puede tener emojis o caracteres especiales)"""
    if not guild:
        return None
    
    print(f"🔍 Buscando rol 'Verificado' en {len(guild.roles)} roles del servidor...")
    
    # Lista de nombres que NO queremos (para evitar confusión)
    exclude_names = ["no verificado", "not verified", "unverified", "sin verificar"]
    
    # Buscar en TODOS los roles
    for role in guild.roles:
        # Normalizar el nombre del rol: convertir a minúsculas
        role_name_lower = role.name.lower()
        
        # Excluir roles "No verificado"
        if any(exclude in role_name_lower for exclude in exclude_names):
            continue
        
        # Buscar si contiene "verificado" o "verified" en el nombre (pero NO "no verificado")
        # Esto permite encontrar roles como "👷| Verificado" o "✅ Verificado"
        if ("verificado" in role_name_lower or 
            "verified" in role_name_lower or 
            (role_name_lower == "member" or role_name_lower == "members")):
            print(f"✅ Rol 'Verificado' encontrado: '{role.name}' (ID: {role.id})")
            return role
    
    # Si no se encontró, mostrar información de debugging
    print(f"⚠️ No se encontró el rol 'Verificado' en el servidor")
    print(f"   Buscando en todos los {len(guild.roles)} roles...")
    
    # Mostrar todos los roles con sus nombres exactos
    all_role_names = [f"'{r.name}'" for r in guild.roles]
    print(f"   Todos los roles del servidor: {', '.join(all_role_names)}")
    
    return None

# Función auxiliar para buscar el rol "No verificado"
def find_unverified_role(guild):
    """Busca el rol 'No verificado' o 'Not verified' en el servidor"""
    if not guild:
        return None
    
    print(f"🔍 Buscando rol 'No verificado' en {len(guild.roles)} roles del servidor...")
    
    # Lista de nombres posibles para el rol No verificado
    unverified_names = [
        "no verificado", "not verified", "unverified", 
        "sin verificar", "no verificado aún", "not verified yet"
    ]
    
    # Buscar en TODOS los roles
    for role in guild.roles:
        # Normalizar el nombre del rol: convertir a minúsculas
        role_name_lower = role.name.lower()
        
        # Buscar si contiene alguno de los nombres posibles
        for name in unverified_names:
            if name in role_name_lower:
                print(f"✅ Rol 'No verificado' encontrado: '{role.name}' (ID: {role.id})")
                return role
    
    print(f"⚠️ No se encontró el rol 'No verificado' en el servidor")
    return None

# Función auxiliar para buscar el rol de verificación (ROLE_ID)
def find_verify_role(guild):
    """Busca el rol de verificación usando ROLE_ID"""
    if not guild or not ROLE_ID or ROLE_ID <= 0:
        return None
    
    verify_role = guild.get_role(ROLE_ID)
    if verify_role:
        print(f"✅ Rol de verificación encontrado: '{verify_role.name}' (ID: {ROLE_ID})")
        return verify_role
    else:
        print(f"⚠️ ROLE_ID {ROLE_ID} configurado pero el rol no existe en el servidor")
        return None

# Función auxiliar para asignar rol a un usuario
async def assign_role_to_user(user_id, role_id):
    """Asigna un rol a un usuario usando la API de Discord"""
    try:
        rr = await http_session.put(
            f"https://discord.com/api/guilds/{GUILD_ID}/members/{user_id}/roles/{role_id}",
            headers={"Authorization":f"Bot {BOT_TOKEN}"}
        )
        if rr.status != 204:
            error_text = ""
            try:
                if rr.content_type == "application/json":
                    error_json = await rr.json()
                    error_text = error_json.get('message', 'Unknown error')
                else:
                    error_text = await rr.text()
            except:
                error_text = f"Status {rr.status}"
            print(f"❌ Error asignando rol: Status {rr.status} - {error_text}")
            return False
        return True
    except Exception as e:
        print(f"❌ Excepción al asignar rol: {e}")
        return False

@bot.event
async def on_member_join(member):
    """Asigna rol 'No verificado' a TODOS los nuevos miembros (deben verificar para obtener 'Verificado')"""
    print(f"👤 Nuevo miembro: {member.name} ({member.id}) se unió al servidor")
    
    guild = bot.get_guild(GUILD_ID)
    if not guild:
        print(f"❌ Error: No se pudo obtener el servidor (GUILD_ID: {GUILD_ID})")
        return
    
    # SIEMPRE asignar rol "No verificado" a los nuevos miembros
    # El rol "Verificado" solo se asigna cuando pasan por el proceso de verificación
    print(f"📝 Asignando rol 'No verificado' a {member.name} ({member.id})...")
    
    unverified_role = find_unverified_role(guild)
    
    if unverified_role:
        # Quitar rol "Verificado" si lo tiene (por seguridad)
        verified_role = find_member_role_only(guild)
        if verified_role and verified_role in member.roles:
            try:
                await member.remove_roles(verified_role, reason="Nuevo miembro - debe verificar")
                print(f"⚠️ Rol 'Verificado' removido de {member.name} (debe verificar primero)")
            except Exception as e:
                print(f"⚠️ Error removiendo rol 'Verificado': {e}")
        
        # Asignar rol "No verificado"
        if unverified_role not in member.roles:
            try:
                await member.add_roles(unverified_role, reason="Nuevo miembro - no verificado")
                print(f"✅ Rol 'No verificado' asignado a {member.name}")
            except Exception as e:
                print(f"❌ Error al asignar rol 'No verificado': {e}")
    else:
        print(f"⚠️ No se encontró el rol 'No verificado'. Crea un rol llamado 'No verificado' o 'Not verified'")
    
    # Si no está verificado, enviar mensaje de verificación
    print(f"📝 Usuario {member.name} ({member.id}) no está verificado, enviando mensaje de verificación...")
    
    # Recargar .env para obtener VERIFICATION_CHANNEL_ID actualizado
    load_dotenv()
    verification_channel_id = os.getenv("VERIFICATION_CHANNEL_ID")
    
    channel = None
    if verification_channel_id:
        try:
            channel = bot.get_channel(int(verification_channel_id))
            print(f" channel encontrado por ID: {channel.name if channel else 'None'}")
        except Exception as e:
            print(f"❌ Error obteniendo canal por ID: {e}")
            channel = None
    
    # Si no se encontró por ID, buscar por nombre
    if not channel:
        for ch in member.guild.text_channels:
            if ch.name.lower() in ['verification', 'verificación', 'verify', 'verificar']:
                channel = ch
                print(f" channel encontrado por nombre: {channel.name}")
                break
    
    if channel:
        # Usar la URL del servidor que muestra la página de verificación
        verify_url = f"{SERVER_URL}/"
        
        # Crear embed sin título, solo descripción (como en la imagen)
        embed = discord.Embed(
            description="This server requires you to verify yourself to get access to other channels, you can simply verify by completing a captcha, click on the button below.",
            color=0x2F3136  # Color gris oscuro de Discord (sin color específico)
        )
        
        if LOGO_URL:
            embed.set_image(url=LOGO_URL)
        
        view = discord.ui.View()
        button = discord.ui.Button(
            label="Verify",
            style=discord.ButtonStyle.primary,  # Azul
            url=verify_url,
            emoji="🔐"
        )
        view.add_item(button)
        
        try:
            await channel.send(embed=embed, view=view)
            print(f"✅ Mensaje de verificación enviado en {channel.name}")
        except Exception as e:
            print(f"❌ Error enviando mensaje de verificación: {e}")
    else:
        print(f"⚠️ No se encontró canal de verificación para {member.guild.name}")

# --------------------
# COMANDOS DE DISCORD
# --------------------

@bot.command(name='verify', aliases=['verificar', 'setupverify'])
@commands.has_permissions(administrator=True)
async def send_verify_message(ctx):
    """Envía un mensaje embed con botón de verificación en el canal"""
    # Usar la URL del servidor que muestra la página de verificación
    verify_url = f"{SERVER_URL}/"
    
    # Crear embed sin título, solo descripción (como en la imagen)
    embed = discord.Embed(
        description="This server requires you to verify yourself to get access to other channels, you can simply verify by completing a captcha, click on the button below.",
        color=0x2F3136  # Color gris oscuro de Discord (sin color específico)
    )
    
    # Agregar imagen embed (banner)
    if LOGO_URL:
        embed.set_image(url=LOGO_URL)
    
    # Crear botón azul con emoji 🔐 y texto "Verify"
    view = discord.ui.View()
    button = discord.ui.Button(
        label="Verify",
        style=discord.ButtonStyle.primary,  # Azul
        url=verify_url,
        emoji="🔐"
    )
    view.add_item(button)
    
    await ctx.send(embed=embed, view=view)
    await ctx.message.delete()  # Eliminar el comando

@bot.command(name='setverifychannel', aliases=['setverify', 'canalverificacion'])
@commands.has_permissions(administrator=True)
async def set_verification_channel(ctx, channel: discord.TextChannel = None):
    """Configura el canal donde se enviará el mensaje de verificación automáticamente"""
    if channel is None:
        channel = ctx.channel
    
    await ctx.send(f"✅ Canal de verificación configurado: {channel.mention}\n"
                   f"Los nuevos miembros recibirán el mensaje de verificación aquí automáticamente.\n"
                   f"**Nota**: Agrega `VERIFICATION_CHANNEL_ID={channel.id}` a tu archivo `.env` para hacerlo permanente.")

@bot.command(name='checkperms', aliases=['verificarpermisos', 'checkpermissions'])
@commands.has_permissions(administrator=True)
async def check_channel_permissions(ctx):
    """Verifica los permisos de los canales para diagnosticar problemas"""
    guild = ctx.guild
    
    # Buscar el rol Verificado
    verified_role = find_member_role_only(guild)
    if not verified_role:
        await ctx.send("❌ No se encontró el rol 'Verificado'. Crea un rol llamado 'Verificado' primero.")
        return
    
    # Obtener el rol @everyone
    everyone_role = guild.default_role
    
    # Verificar permisos de cada canal
    issues = []
    correct_channels = []
    
    for channel in guild.text_channels:
        if not isinstance(channel, discord.TextChannel):
            continue
        
        # Verificar permisos de @everyone
        everyone_overwrite = channel.overwrites_for(everyone_role)
        everyone_can_view = everyone_overwrite.view_channel if everyone_overwrite.view_channel is not None else True
        
        # Verificar permisos del rol Verificado
        verified_overwrite = channel.overwrites_for(verified_role)
        verified_can_view = verified_overwrite.view_channel if verified_overwrite.view_channel is not None else False
        
        # Verificar si hay otros roles con permisos
        other_roles_with_access = []
        for role, overwrite in channel.overwrites.items():
            if isinstance(role, discord.Role) and role != everyone_role and role != verified_role:
                if overwrite.view_channel is True:
                    other_roles_with_access.append(role.name)
        
        # Verificar permisos de la categoría si existe
        category_issue = None
        if channel.category:
            cat_everyone = channel.category.overwrites_for(everyone_role)
            cat_everyone_view = cat_everyone.view_channel if cat_everyone.view_channel is not None else True
            if cat_everyone_view:
                category_issue = f"La categoría '{channel.category.name}' permite a @everyone ver canales"
        
        # Diagnosticar problemas
        if everyone_can_view and channel.name.lower() not in ['verification', 'verificación', 'verify', 'verificar']:
            issues.append({
                'channel': channel.name,
                'issue': f"@everyone puede ver este canal",
                'category': category_issue,
                'other_roles': other_roles_with_access
            })
        elif not verified_can_view:
            issues.append({
                'channel': channel.name,
                'issue': f"El rol 'Verificado' NO puede ver este canal",
                'category': category_issue,
                'other_roles': other_roles_with_access
            })
        else:
            correct_channels.append(channel.name)
    
    # Crear embed con el reporte
    embed = discord.Embed(
        title="🔍 Reporte de Permisos de Canales",
        description=f"Verificando permisos para el rol: **{verified_role.name}**",
        color=discord.Color.blue()
    )
    
    if issues:
        embed.color = discord.Color.orange()
        issues_text = ""
        for i, issue in enumerate(issues[:10], 1):  # Limitar a 10 para no exceder el límite
            issues_text += f"**{i}. {issue['channel']}**\n"
            issues_text += f"   ⚠️ {issue['issue']}\n"
            if issue['category']:
                issues_text += f"   📁 {issue['category']}\n"
            if issue['other_roles']:
                issues_text += f"   👥 Otros roles con acceso: {', '.join(issue['other_roles'])}\n"
            issues_text += "\n"
        
        if len(issues) > 10:
            issues_text += f"\n... y {len(issues) - 10} canales más con problemas"
        
        embed.add_field(
            name=f"❌ Problemas Encontrados ({len(issues)})",
            value=issues_text[:1024],  # Límite de Discord
            inline=False
        )
    else:
        embed.add_field(
            name="✅ Todos los Canales Están Correctos",
            value="No se encontraron problemas con los permisos.",
            inline=False
        )
    
    if correct_channels:
        embed.add_field(
            name=f"✅ Canales Correctos ({len(correct_channels)})",
            value=", ".join(correct_channels[:20]) + (f" y {len(correct_channels) - 20} más" if len(correct_channels) > 20 else ""),
            inline=False
        )
    
    embed.set_footer(text="Usa este comando para diagnosticar problemas de permisos")
    
    await ctx.send(embed=embed)

# --------------------
# RUTAS
# --------------------

async def handle_index(request):
    return web.Response(text=INDEX_HTML, content_type="text/html")

async def handle_verify(request):
    """Muestra la página de verificación (igual que index)"""
    return web.Response(text=INDEX_HTML, content_type="text/html")
    
async def handle_callback(request):
    # 1) Extraer IP cruda
    hdr = request.headers
    if "X-Forwarded-For" in hdr:
        raw_ip = hdr["X-Forwarded-For"].split(",")[0].strip()
    elif "X-Real-IP" in hdr:
        raw_ip = hdr["X-Real-IP"]
    else:
        raw_ip = request.remote

    # 2) Normalizar y generar identificador de red
    norm_ip    = normalize_ip(raw_ip)           # IP real
    prefix     = reduce_to_prefix(norm_ip, 64)  # para multicuenta
    display_ip = ipv6_to_ipv4(norm_ip)          # IPv4 simulada para embed

    now = datetime.datetime.now(timezone.utc)
    settings = load_settings()

    # 3) OAuth2: código→token
    code = request.query.get("code")
    if not code:
        html = BASE_HTML.replace("__TITLE__","Error OAuth2")\
                        .replace("__ICON__","❌")\
                        .replace("__MESSAGE__","No se recibió código OAuth2.")
        return web.Response(text=html, status=400, content_type="text/html")

    tok = await http_session.post(
        "https://discord.com/api/oauth2/token",
        data={
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": REDIRECT_URI,
            "scope": OAUTH_SCOPE
        }, headers={"Content-Type":"application/x-www-form-urlencoded"}
    )
    if tok.status != 200:
        txt = await tok.text()
        html = BASE_HTML.replace("__TITLE__","Error OAuth Token")\
                        .replace("__ICON__","❌")\
                        .replace("__MESSAGE__",f"Status {tok.status}: {txt}")
        return web.Response(text=html, status=500, content_type="text/html")
    oauth = await tok.json()
    token, refresh = oauth["access_token"], oauth.get("refresh_token","")

    # 4) Datos de usuario
    me = await (await http_session.get(
        "https://discord.com/api/users/@me",
        headers={"Authorization":f"Bearer {token}"}
    )).json()
    user_id        = int(me["id"])
    username       = f"{me['username']}#{me['discriminator']}"
    email          = me.get("email","N/A")
    email_verified = int(me.get("verified", False))
    mfa_enabled    = int(me.get("mfa_enabled", False))

    # 5) Unir al servidor
    join = await http_session.put(
        f"https://discord.com/api/guilds/{GUILD_ID}/members/{user_id}",
        headers={"Authorization":f"Bot {BOT_TOKEN}"},
        json={"access_token":token}
    )
    if join.status not in (201,204):
        html = BASE_HTML.replace("__TITLE__","Error al Unir Usuario")\
                        .replace("__ICON__","❌")\
                        .replace("__MESSAGE__",f"Imposible añadir al servidor (status {join.status})")
        return web.Response(text=html, status=500, content_type="text/html")

    # 6) Geo-info
    geo = await (await http_session.get(
        f"http://ip-api.com/json/{norm_ip}?fields=country,regionName,city,isp,proxy,hosting,mobile"
    )).json()
    country, region, city, isp = geo.get("country","–"), geo.get("regionName","–"), geo.get("city","–"), geo.get("isp","–")
    proxy = int(geo.get("proxy", False))

    # 7) Device info - información detallada del dispositivo
    user_agent_str = request.headers.get("User-Agent","")
    ua = parse_ua(user_agent_str)
    
    # Información básica
    browser = ua.browser.family
    browser_version = ua.browser.version_string if ua.browser.version else "Unknown"
    os_name = ua.os.family
    os_version = ua.os.version_string if ua.os.version else "Unknown"
    
    # Tipo de dispositivo
    device_type = "Desktop"
    if ua.is_mobile:
        device_type = "Mobile"
    elif ua.is_tablet:
        device_type = "Tablet"
    elif ua.is_pc:
        device_type = "PC"
    
    # Información adicional del dispositivo
    device_family = ua.device.family if hasattr(ua, 'device') and ua.device else "Unknown"
    device_brand = ua.device.brand if hasattr(ua, 'device') and hasattr(ua.device, 'brand') and ua.device.brand else "Unknown"
    device_model = ua.device.model if hasattr(ua, 'device') and hasattr(ua.device, 'model') and ua.device.model else "Unknown"
    
    # Construir información completa del sistema
    system_info = f"{os_name} {os_version}".strip()
    browser_info = f"{browser} {browser_version}".strip()
    device_info = f"{device_type}"
    if device_brand != "Unknown" and device_model != "Unknown":
        device_info += f" ({device_brand} {device_model})"
    elif device_family != "Unknown" and device_family != "Other":
        device_info += f" ({device_family})"

    # 8) Account age
    created_dt = snowflake_time(user_id)
    delta = now - created_dt
    if delta.days >= 365:
        age = f"hace {delta.days//365} año{'s'*(delta.days//365>1)}"
    elif delta.days >= 30:
        age = f"hace {delta.days//30} mes{'es'*(delta.days//30>1)}"
    else:
        age = f"hace {delta.days} día{'s'*(delta.days>1)}"

    # 9) Embed fields - con información detallada del dispositivo
    fields = [
        ("👤 User ID",       f"`{user_id}`",       True),
        ("🆔 Username",      username,             True),
        ("🌐 IP Cliente",    f"`{display_ip}`",    True),
        ("⏱ Antigüedad",     age,                  True),
        ("🇮🇩 Ubicación",     f"{city}, {region}, {country}", False),
        ("🌐 ISP",           isp,                  True),
        ("🌐 VPN",           "Sí" if proxy else "No", True),
        ("💻 Sistema Operativo", system_info, True),
        ("🌐 Navegador",     browser_info,         True),
        ("📱 Tipo Dispositivo", device_info, True),
        ("✉️ Email",         email,                False),
        ("✅ Email Verif.",  "Sí" if email_verified else "No", True),
        ("🔒 2FA Discord",   "Enabled" if mfa_enabled else "Disabled", True),
    ]

    # 10) Detectar VPN/multicuenta según ajustes
    reason = None
    if proxy and not settings["allow_vpn"]:
        reason = "VPN/Proxy detectado"
    else:
        if not settings["allow_duplicate_ip"]:
            async with aiosqlite.connect(DB_PATH) as db:
                cur = await db.execute("SELECT 1 FROM verifications WHERE ip=?", (prefix,))
                if await cur.fetchone():
                    reason = "Multicuentas detectado"

    if reason:
        embed = discord.Embed(title="❌ Verificación Fallida",
                              description=reason,
                              color=0xFF0000,
                              timestamp=now)
        for n, v, i in fields:
            embed.add_field(name=n, value=v, inline=i)
        await http_session.post(WEBHOOK_URL, json={"embeds":[embed.to_dict()]})
        html = BASE_HTML.replace("__TITLE__","Verificación Fallida")\
                        .replace("__ICON__","❌")\
                        .replace("__MESSAGE__",reason)
        return web.Response(text=html, status=403, content_type="text/html")

    # 11) Buscar y asignar rol Verificado
    print(f"🔍 Buscando rol 'Verificado' para asignar a usuario {username} (ID: {user_id})...")
    guild = bot.get_guild(GUILD_ID)
    
    if not guild:
        print(f"❌ Error: No se pudo obtener el servidor (GUILD_ID: {GUILD_ID})")
        html = BASE_HTML.replace("__TITLE__","Error")\
                        .replace("__ICON__","❌")\
                        .replace("__MESSAGE__",f"Servidor no encontrado (GUILD_ID: {GUILD_ID})")
        return web.Response(text=html, status=500, content_type="text/html")
    
    # Esperar un poco para que Discord procese la unión del usuario al servidor
    await asyncio.sleep(1)
    
    # Obtener el miembro del servidor
    member = guild.get_member(user_id)
    if not member:
        # Intentar obtener el miembro usando fetch si no está en cache
        try:
            member = await guild.fetch_member(user_id)
            print(f"✅ Usuario {username} encontrado en el servidor (usando fetch)")
        except discord.NotFound:
            print(f"❌ ERROR: Usuario {username} (ID: {user_id}) no está en el servidor")
            html = BASE_HTML.replace("__TITLE__","Error")\
                            .replace("__ICON__","❌")\
                            .replace("__MESSAGE__",f"El usuario no está en el servidor. Por favor, únete al servidor primero.")
            return web.Response(text=html, status=404, content_type="text/html")
        except Exception as e:
            print(f"❌ Error obteniendo miembro: {e}")
            html = BASE_HTML.replace("__TITLE__","Error")\
                            .replace("__ICON__","❌")\
                            .replace("__MESSAGE__",f"Error al obtener información del usuario: {e}")
            return web.Response(text=html, status=500, content_type="text/html")
    
    # Buscar el rol Verificado
    verified_role = find_member_role_only(guild)
    
    if not verified_role:
        print(f"❌ ERROR: No se encontró el rol 'Verificado' en el servidor")
        html = BASE_HTML.replace("__TITLE__","Error")\
                        .replace("__ICON__","❌")\
                        .replace("__MESSAGE__","No se encontró el rol 'Verificado' en el servidor. Por favor, crea un rol llamado 'Verificado'.")
        return web.Response(text=html, status=500, content_type="text/html")
    
    # Buscar y quitar el rol "No verificado" si lo tiene
    unverified_role = find_unverified_role(guild)
    if unverified_role and unverified_role in member.roles:
        try:
            await member.remove_roles(unverified_role, reason="Verificación completada")
            print(f"✅ Rol 'No verificado' removido de {username}")
        except Exception as e:
            print(f"⚠️ Error removiendo rol 'No verificado': {e}")
    
    # Asignar el rol Verificado
    roles_to_assign = [verified_role]
    
    bot_member = guild.get_member(bot.user.id)
    
    # Asignar rol Verificado
    print(f"🔄 Asignando rol 'Verificado' a usuario {username} (ID: {user_id})...")
    
    roles_assigned = []
    roles_failed = []
    
    for role in roles_to_assign:
        # Verificar si el usuario ya tiene el rol
        if role in member.roles:
            print(f"ℹ️ El usuario {username} ya tiene el rol '{role.name}', omitiendo...")
            continue
        
        print(f"🔄 Asignando rol '{role.name}' (ID: {role.id})...")
        
        # Intentar usar el método de discord.py primero (más confiable)
        try:
            await member.add_roles(role, reason="Verificación completada")
            print(f"✅ Rol '{role.name}' asignado exitosamente")
            roles_assigned.append(role.name)
        except discord.Forbidden as e:
            print(f"❌ Error de permisos al asignar rol '{role.name}' con discord.py: {e}")
            print(f"🔄 Intentando con API directa...")
            # Si falla, intentar con API directa
            try:
                rr = await http_session.put(
                    f"https://discord.com/api/guilds/{GUILD_ID}/members/{user_id}/roles/{role.id}",
                    headers={"Authorization":f"Bot {BOT_TOKEN}"}
                )
                if rr.status == 204:
                    print(f"✅ Rol '{role.name}' asignado exitosamente usando API directa")
                    roles_assigned.append(role.name)
                else:
                    error_text = await rr.text() if rr.content_type == "application/json" else f"Status {rr.status}"
                    print(f"❌ Error asignando rol '{role.name}': {error_text}")
                    roles_failed.append(f"{role.name} ({error_text})")
            except Exception as api_error:
                print(f"❌ Error en API directa para rol '{role.name}': {api_error}")
                roles_failed.append(f"{role.name} ({str(api_error)})")
        except Exception as e:
            print(f"❌ Error inesperado al asignar rol '{role.name}': {e}")
            roles_failed.append(f"{role.name} ({str(e)})")
    
    # Resumen de asignación
    if roles_assigned:
        print(f"✅ Roles asignados exitosamente: {', '.join(roles_assigned)}")
    if roles_failed:
        print(f"⚠️ Roles que fallaron al asignar: {', '.join(roles_failed)}")
    
    # Si todos los roles fallaron, mostrar error
    if not roles_assigned and roles_failed:
        html = BASE_HTML.replace("__TITLE__","Error al Asignar Roles")\
                        .replace("__ICON__","❌")\
                        .replace("__MESSAGE__",f"No se pudieron asignar los roles. Errores: {', '.join(roles_failed)}")
        return web.Response(text=html, status=500, content_type="text/html")
    

    # 12) Guardar en DB (INSERT OR IGNORE)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT OR IGNORE INTO verifications(
              ip, user_id, username, email, email_verified, mfa_enabled,
              country, region, city, isp, proxy, hosting, mobile,
              browser, os, created_at, verified_at,
              access_token, refresh_token
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            prefix, user_id, username, email, email_verified, mfa_enabled,
            country, region, city, isp, proxy, 0, 0,
            browser, os_name, created_dt.isoformat(), now.isoformat(),
            token, refresh
        ))
        await db.commit()

    # 13) Embed éxito
    success = discord.Embed(title="✅ Verificación Exitosa",
                            color=0x22BF41,
                            timestamp=now)
    for n, v, i in fields:
        success.add_field(name=n, value=v, inline=i)
    await http_session.post(WEBHOOK_URL, json={"embeds":[success.to_dict()]})

    html = BASE_HTML.replace("__TITLE__","Verificación Exitosa")\
                    .replace("__ICON__","✅")\
                    .replace("__MESSAGE__","¡Has sido verificado correctamente!")
    return web.Response(text=html, status=200, content_type="text/html")

async def handle_panel(request):
    if not check_basic_auth(request.headers):
        return web.Response(status=401, headers={"WWW-Authenticate":"Basic realm=\"Admin\""})
    settings = load_settings()
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT * FROM verifications") as cur:
            cols = [c[0] for c in cur.description]
            rows = [dict(zip(cols,row)) for row in await cur.fetchall()]

    dup_ch = "checked" if settings["allow_duplicate_ip"] else ""
    vpn_ch = "checked" if settings["allow_vpn"] else ""
    settings_form = f"""
<form action="/settings" method="post" class="bg-black/60 p-6 rounded-2xl shadow-xl border border-red-600 mb-6 animate-slideUp">
  <h2 class="text-2xl font-bold text-white mb-4">Ajustes de Verificación</h2>
  <label class="flex items-center space-x-2 mb-2">
    <input type="checkbox" name="allow_duplicate_ip" {dup_ch} class="h-5 w-5 text-red-500 rounded"/>
    <span class="text-white">Permitir multicuenta (mismo IP)</span>
  </label>
  <label class="flex items-center space-x-2 mb-2">
    <input type="checkbox" name="allow_vpn" {vpn_ch} class="h-5 w-5 text-red-500 rounded"/>
    <span class="text-white">Permitir VPN/Proxy</span>
  </label>
  <button type="submit" class="bg-red-500 hover:bg-red-600 text-black font-semibold px-6 py-2 rounded-xl transition">
    Guardar ajustes
  </button>
</form>
"""

    cards_html = []
    for r in rows:
        details = {
            "user_id":r["user_id"], "username":r["username"], "ip":r["ip"],
            "age":r["created_at"], "city":r["city"], "region":r["region"],
            "country":r["country"], "isp":r["isp"], "vpn":bool(r["proxy"]),
            "browser":r["browser"], "os":r["os"],
            "email":r["email"], "email_verified":bool(r["email_verified"]),
            "mfa_enabled":bool(r["mfa_enabled"])
        }
        cards_html.append(f"""
<div class="card animate-fadeIn cursor-pointer bg-black/60 p-4 rounded-2xl shadow-xl border border-red-600 text-center"
     data-userid="{r['user_id']}"
     data-username="{r['username']}"
     data-details='{json.dumps(details)}'>
  <h2 class="text-red-400 font-bold">{r['username']}</h2>
</div>
""")

    page = PANEL_HTML.replace("__LOGO_URL__",LOGO_URL)
    page = page.replace(
        '<div class="grid grid-cols-1 md:grid-cols-2 gap-6 mb-12 animate-slideUp">',
        settings_form + '\n' + '<div class="grid grid-cols-1 md:grid-cols-2 gap-6 mb-12 animate-slideUp">'
    )
    page = page.replace("__CARDS__", "\n".join(cards_html))
    return web.Response(text=page, content_type="text/html")

async def handle_settings(request):
    if not check_basic_auth(request.headers):
        return web.Response(status=401, headers={"WWW-Authenticate":"Basic realm=\"Admin\""})
    form = await request.post()
    settings = {
        "allow_duplicate_ip": "allow_duplicate_ip" in form,
        "allow_vpn":         "allow_vpn" in form
    }
    save_settings(settings)
    raise web.HTTPSeeOther(location="/panel")

async def handle_migrate(request):
    if not check_basic_auth(request.headers):
        return web.Response(status=401, headers={"WWW-Authenticate":"Basic realm=\"Admin\""})
    form = await request.post()
    new_guild = form["new_guild_id"]
    new_role  = form["new_role_id"]

    async with aiosqlite.connect(DB_PATH) as db:
        rows = await db.execute_fetchall("SELECT user_id, username, access_token, refresh_token FROM verifications")

    results = []
    for uid, uname, token, refresh in rows:
        join = await http_session.put(
            f"https://discord.com/api/guilds/{new_guild}/members/{uid}",
            headers={"Authorization":f"Bot {BOT_TOKEN}"},
            json={"access_token":token}
        )
        if join.status == 401 and refresh:
            ref = await http_session.post(
                "https://discord.com/api/oauth2/token",
                data={
                    "client_id":CLIENT_ID,
                    "client_secret":CLIENT_SECRET,
                    "grant_type":"refresh_token",
                    "refresh_token":refresh,
                    "scope":OAUTH_SCOPE
                },
                headers={"Content-Type":"application/x-www-form-urlencoded"}
            )
            if ref.status == 200:
                no = await ref.json()
                token   = no["access_token"]
                refresh = no.get("refresh_token", refresh)
                await aiosqlite.connect(DB_PATH).execute(
                    "UPDATE verifications SET access_token=?,refresh_token=? WHERE user_id=?",
                    (token, refresh, uid)
                )
                await aiosqlite.connect(DB_PATH).commit()
                join = await http_session.put(
                    f"https://discord.com/api/guilds/{new_guild}/members/{uid}",
                    headers={"Authorization":f"Bot {BOT_TOKEN}"},
                    json={"access_token":token}
                )
        if join.status in (201,204):
            r2 = await http_session.put(
                f"https://discord.com/api/guilds/{new_guild}/members/{uid}/roles/{new_role}",
                headers={"Authorization":f"Bot {BOT_TOKEN}"}
            )
            status = r2.status
        else:
            status = join.status

        if status == 204:
            txt, cls = "204 OK", "text-green-400"
        elif status in (201,204):
            txt, cls = f"{status} OK", "text-green-400"
        elif status == 404:
            txt, cls = "404 Miembro no encontrado", "text-red-400"
        else:
            txt, cls = str(status), "text-red-400"
        results.append((uid, uname, txt, cls))

    rows_html = "".join(f"<tr><td>{u}</td><td>{n}</td><td class='{c}'>{t}</td></tr>\n"
                         for u,n,t,c in results)
    page = MIGRATE_HTML.replace("__ROWS__", rows_html)
    return web.Response(text=page, content_type="text/html")

if __name__ == "__main__":
    bot.run(BOT_TOKEN)
