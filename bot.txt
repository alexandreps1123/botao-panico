"""
Bot de pânico para Telegram.

- /start            -> mostra o teclado com os botões
- Botão PÂNICO      -> envia alerta + localização ao vivo ao grupo
- Localização ao vivo compartilhada no chat com o bot -> repassada ao grupo
- Botão PARAR       -> encerra o compartilhamento e avisa o grupo
"""

import logging
import os

from telegram import KeyboardButton, ReplyKeyboardMarkup, Update
from telegram.ext import (
    ApplicationBuilder, CommandHandler, ContextTypes, MessageHandler, filters,
)

logging.basicConfig(level=logging.INFO)

# ---------------------- CONFIGURAÇÃO (vem do .env) ----------------------
TOKEN = os.environ["BOT_TOKEN"]
CONTATOS = [int(x) for x in os.environ["CONTATOS"].split(",") if x.strip()]
NOME = os.environ.get("NOME", "Alguém")
AUTORIZADOS = [int(x) for x in os.environ.get("AUTORIZADOS", "").split(",") if x.strip()]

DURACAO = 86400  # tempo máximo da localização ao vivo no grupo (segundos)

BTN_PANICO = "🚨 PÂNICO"
BTN_PARAR = "🛑 PARAR"

TECLADO = ReplyKeyboardMarkup(
    [
        [KeyboardButton(BTN_PANICO, request_location=True)],  # pede a posição
        [KeyboardButton(BTN_PARAR)],
    ],
    resize_keyboard=True,
    is_persistent=True,
)

# Alertas ativos em memória: {id_do_usuario: {id_do_chat_destino: id_da_mensagem}}
# (se o bot reiniciar, essa lista se perde)
sessoes = {}


def autorizado(update: Update) -> bool:
    """Se AUTORIZADOS estiver vazio, libera todos; senão, só quem está na lista."""
    return not AUTORIZADOS or update.effective_user.id in AUTORIZADOS


# ---------------------------- COMANDOS BÁSICOS ----------------------------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Em caso de emergência, toque em 🚨 PÂNICO.",
        reply_markup=TECLADO,
    )


async def meu_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Mostra o ID do chat (use no grupo para descobrir o ID do grupo)."""
    await update.message.reply_text(f"Chat ID: {update.effective_chat.id}")


# ------------------------------- ALERTA ---------------------------------
async def receber_localizacao(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Chamada quando o usuário toca em PÂNICO (envia uma posição)."""
    if not autorizado(update):
        return
    user = update.effective_user
    loc = update.message.location
    mapa = f"https://www.google.com/maps?q={loc.latitude},{loc.longitude}"

    # Alerta já ativo: o toque só atualiza a posição
    if user.id in sessoes:
        await atualizar_destinos(context, user.id, loc.latitude, loc.longitude)
        return

    destinos = {}

    for chat in CONTATOS:
        try:
            # 1) Texto de alerta (é ele que notifica o grupo)
            await context.bot.send_message(
                chat,
                f"🚨 ALERTA DE PÂNICO 🚨\n{NOME} precisa de ajuda!\n📍 {mapa}",
            )
            # 2) Pin de localização ao vivo (será atualizado depois)
            msg = await context.bot.send_location(
                chat, loc.latitude, loc.longitude, live_period=DURACAO
            )
            destinos[chat] = msg.message_id
        except Exception as e:
            logging.error("Falha ao avisar %s: %s", chat, e)

    sessoes[user.id] = destinos

    await update.message.reply_text(
        "✅ Alerta enviado.\n\n"
        "Para o grupo acompanhar você em movimento, compartilhe agora:\n"
        "📎 → Localização → Compartilhar localização em tempo real "
        "(escolha 8 horas).\n\n"
        "Ligue também para 190 (polícia) ou 192 (SAMU), se necessário.",
        reply_markup=TECLADO,
    )


async def atualizar_destinos(context, user_id, lat, lon):
    """Move o pin ao vivo em todos os destinos do alerta ativo."""
    for chat, msg_id in sessoes.get(user_id, {}).items():
        try:
            await context.bot.edit_message_live_location(
                latitude=lat, longitude=lon, chat_id=chat, message_id=msg_id
            )
        except Exception as e:
            # "message is not modified" aparece se a posição não mudou: normal
            logging.warning("Atualização em %s: %s", chat, e)


async def localizacao_atualizada(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Chamada a cada movimento da localização ao vivo compartilhada com o bot."""
    msg = update.edited_message
    if not msg or not msg.location:
        return
    user_id = msg.from_user.id
    if user_id in sessoes:
        await atualizar_destinos(context, user_id, msg.location.latitude, msg.location.longitude)


# ------------------------------- ENCERRAR --------------------------------
async def parar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not autorizado(update):
        return
    user_id = update.effective_user.id
    destinos = sessoes.pop(user_id, None)

    if not destinos:
        await update.message.reply_text("Nenhum alerta ativo.", reply_markup=TECLADO)
        return

    for chat, msg_id in destinos.items():
        try:
            await context.bot.stop_message_live_location(chat_id=chat, message_id=msg_id)
            await context.bot.send_message(
                chat, f"⏹️ {NOME} encerrou o compartilhamento de localização."
            )
        except Exception as e:
            logging.error("Falha ao encerrar em %s: %s", chat, e)

    await update.message.reply_text(
        "Alerta encerrado.\nSe ainda estiver compartilhando localização ao vivo "
        "no chat do bot, pare também por lá.",
        reply_markup=TECLADO,
    )


# ------------------------------ INICIALIZAÇÃO ------------------------------
def main():
    app = ApplicationBuilder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("meuid", meu_id))
    # Primeira posição (botão PÂNICO)
    app.add_handler(MessageHandler(
        filters.LOCATION & ~filters.UpdateType.EDITED_MESSAGE, receber_localizacao))
    # Atualizações da localização ao vivo
    app.add_handler(MessageHandler(
        filters.LOCATION & filters.UpdateType.EDITED_MESSAGE, localizacao_atualizada))
    # Botão PARAR
    app.add_handler(MessageHandler(filters.Regex(f"^{BTN_PARAR}$"), parar))

    app.run_polling()


if __name__ == "__main__":
    main()
