# 🔐 Guía de Configuración del Bot de Verificación Discord

## 📋 Requisitos Previos

1. Acceso a tu servidor de Discord (con permisos de administrador)
2. Acceso a Discord Developer Portal
3. Un dominio o IP pública donde esté alojado el bot (para el REDIRECT_URI)

---

## 🚀 Paso 1: Crear la Aplicación en Discord

1. Ve a [Discord Developer Portal](https://discord.com/developers/applications)
2. Haz clic en **"New Application"**
3. Dale un nombre a tu aplicación (ej: "Bot de Verificación")
4. Acepta los términos y crea la aplicación

---

## 🤖 Paso 2: Configurar el Bot

1. En el menú lateral, ve a **"Bot"**
2. Haz clic en **"Add Bot"** y confirma
3. En la sección **"Token"**, haz clic en **"Reset Token"** y copia el token (este es tu `DISCORD_BOT_TOKEN`)
4. Activa las siguientes opciones:
   - ✅ **PRESENCE INTENT**
   - ✅ **SERVER MEMBERS INTENT** (MUY IMPORTANTE)
   - ✅ **MESSAGE CONTENT INTENT** (opcional, para comandos)

---

## 🔑 Paso 3: Obtener Credenciales OAuth2

1. En el menú lateral, ve a **"OAuth2"** → **"General"**
2. Copia el **"Client ID"** (este es tu `DISCORD_CLIENT_ID`)
3. Haz clic en **"Reset Secret"** y copia el **"Client Secret"** (este es tu `DISCORD_CLIENT_SECRET`)

---

## 🔗 Paso 4: Configurar Redirect URI

1. En **"OAuth2"** → **"General"**, desplázate hasta **"Redirects"**
2. Haz clic en **"Add Redirect"**
3. Agrega tu URL de callback. Ejemplos:
   - Si tienes dominio: `https://tudominio.com/callback`
   - Si usas IP pública: `http://TU_IP_PUBLICA:700/callback`
   - **IMPORTANTE**: Debe coincidir exactamente con el `REDIRECT_URI` en tu `.env`

---

## 👥 Paso 5: Invitar el Bot a tu Servidor

1. En **"OAuth2"** → **"URL Generator"**
2. Selecciona los siguientes scopes:
   - ✅ `bot`
   - ✅ `identify`
   - ✅ `email`
   - ✅ `guilds.join`
3. En **"Bot Permissions"**, selecciona:
   - ✅ `Manage Roles`
   - ✅ `Create Instant Invite`
4. Copia la URL generada y ábrela en tu navegador
5. Selecciona tu servidor y autoriza el bot

---

## 🆔 Paso 6: Obtener IDs del Servidor y Rol

### Obtener GUILD_ID (ID del Servidor):

1. En Discord, activa el **Modo Desarrollador**:
   - Ve a **Configuración de Usuario** → **Avanzado** → Activa **"Modo Desarrollador"**
2. Haz clic derecho en tu servidor → **"Copiar ID"** (este es tu `GUILD_ID`)

### Obtener ROLE_ID (ID del Rol):

1. Ve a **Configuración del Servidor** → **Roles**
2. Crea un nuevo rol o selecciona uno existente para los usuarios verificados
3. Asegúrate de que el bot tenga permisos para asignar este rol (el rol del bot debe estar **ARRIBA** del rol a asignar)
4. Haz clic derecho en el rol → **"Copiar ID"** (este es tu `ROLE_ID`)

---

## 📢 Paso 7: Crear Webhook (Opcional pero Recomendado)

1. En tu servidor, ve a **Configuración del Canal** → **Integraciones** → **Webhooks**
2. Haz clic en **"Nuevo Webhook"**
3. Dale un nombre (ej: "Verificaciones")
4. Selecciona el canal donde quieres recibir notificaciones
5. Copia la **"URL del Webhook"** (este es tu `WEBHOOK_URL`)

---

## ⚙️ Paso 8: Configurar el archivo .env

Edita el archivo `.env` en `/root/cyroz/` con los siguientes valores:

```env
DISCORD_BOT_TOKEN=tu_token_del_bot_aqui
DISCORD_CLIENT_ID=tu_client_id_aqui
DISCORD_CLIENT_SECRET=tu_client_secret_aqui
GUILD_ID=id_de_tu_servidor
ROLE_ID=id_del_rol_verificado
REDIRECT_URI=http://TU_IP_O_DOMINIO:700/callback
WEBHOOK_URL=https://discord.com/api/webhooks/TU_WEBHOOK_URL
ADMIN_USER=tu_usuario_admin
ADMIN_PASS=tu_contraseña_admin
LOGO_URL=https://i.imgur.com/lsXLlLL.png
```

**Ejemplo:**
```env
DISCORD_BOT_TOKEN=MTIzNDU2Nzg5MDEyMzQ1Njc4OTA.Xxxxxx.xxxxxxxxxxxxxxxxxxxxxxxxxxxxx
DISCORD_CLIENT_ID=123456789012345678
DISCORD_CLIENT_SECRET=abcdefghijklmnopqrstuvwxyz123456
GUILD_ID=987654321098765432
ROLE_ID=111222333444555666
REDIRECT_URI=http://192.168.1.100:700/callback
WEBHOOK_URL=https://discord.com/api/webhooks/123456789/abcdefghijklmnop
ADMIN_USER=admin
ADMIN_PASS=mi_contraseña_segura
LOGO_URL=https://i.imgur.com/lsXLlLL.png
```

---

## 🌐 Paso 9: Configurar Firewall (Si es necesario)

Si tu servidor tiene firewall, asegúrate de abrir el puerto 700:

```bash
# Para UFW (Ubuntu)
sudo ufw allow 700/tcp

# Para firewalld (CentOS/RHEL)
sudo firewall-cmd --add-port=700/tcp --permanent
sudo firewall-cmd --reload
```

---

## ✅ Paso 10: Probar el Bot

1. Reinicia el bot si está corriendo:
   ```bash
   screen -r discord_bot
   # Presiona Ctrl+C para detener
   # Luego ejecuta: python3 bot.py
   ```

2. Accede a la página de verificación:
   - `http://TU_IP_O_DOMINIO:700/`
   - O si tienes dominio: `https://tudominio.com/`

3. Haz clic en "Verificar" y deberías ser redirigido a Discord OAuth2

4. Autoriza la aplicación y serás redirigido de vuelta

5. Si todo está bien, recibirás el rol automáticamente

---

## 🔧 Panel de Administración

Accede al panel de administración en:
- `http://TU_IP_O_DOMINIO:700/panel`

Usa las credenciales configuradas en `ADMIN_USER` y `ADMIN_PASS`.

Desde aquí puedes:
- Ver todas las verificaciones
- Cambiar configuraciones (permitir VPN, multicuentas, etc.)
- Migrar usuarios a otro servidor

---

## 🐛 Solución de Problemas

### El bot no asigna roles:
- Verifica que el rol del bot esté **ARRIBA** del rol a asignar en la jerarquía
- Verifica que el bot tenga el permiso "Manage Roles"

### Error en OAuth2:
- Verifica que el `REDIRECT_URI` en `.env` coincida **exactamente** con el configurado en Discord Developer Portal
- Verifica que el `CLIENT_ID` y `CLIENT_SECRET` sean correctos

### El bot no se conecta:
- Verifica que el `DISCORD_BOT_TOKEN` sea correcto
- Verifica que el bot esté invitado al servidor
- Revisa los logs: `tail -f /tmp/bot.log`

---

## 📝 Notas Importantes

- El bot debe tener el rol **ARRIBA** del rol que va a asignar
- El `REDIRECT_URI` debe coincidir exactamente (incluyendo http/https, puerto, etc.)
- Si cambias el `REDIRECT_URI`, actualízalo también en Discord Developer Portal
- El puerto 700 debe estar accesible desde internet si quieres que usuarios externos se verifiquen

