import os
import asyncio
import tempfile
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes
from groq import Groq
import httpx

# --- CONFIGURAÇÃO ---
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
NOTION_TOKEN = os.getenv("NOTION_TOKEN")
NOTION_PAGE_ID = os.getenv("NOTION_PAGE_ID")

groq_client = Groq(api_key=GROQ_API_KEY)

NOTION_HEADERS = {
    "Authorization": f"Bearer {NOTION_TOKEN}",
    "Content-Type": "application/json",
    "Notion-Version": "2022-06-28"
}

# --- ESTADO DA SESSÃO ---
sessao_ativa = {}

# --- FUNÇÕES NOTION ---
async def criar_pagina_notion(titulo: str, conteudo: str, tipo: str = "reuniao"):
    emoji = "📋" if tipo == "reuniao" else "✅" if tipo == "tarefa" else "📝"
    data_hoje = datetime.now().strftime("%d/%m/%Y %H:%M")
    
    payload = {
        "parent": {"page_id": NOTION_PAGE_ID},
        "icon": {"emoji": emoji},
        "properties": {
            "title": {
                "title": [{"text": {"content": f"{titulo} — {data_hoje}"}}]
            }
        },
        "children": [
            {
                "object": "block",
                "type": "paragraph",
                "paragraph": {
                    "rich_text": [{"type": "text", "text": {"content": conteudo}}]
                }
            }
        ]
    }
    
    async with httpx.AsyncClient() as client:
        r = await client.post(
            "https://api.notion.com/v1/pages",
            headers=NOTION_HEADERS,
            json=payload,
            timeout=30
        )
        return r.status_code == 200, r.json()

async def adicionar_tarefa_notion(tarefa: str):
    data_hoje = datetime.now().strftime("%d/%m/%Y")
    conteudo = f"☐ {tarefa}\nAdicionada em: {data_hoje}"
    return await criar_pagina_notion(f"Tarefa: {tarefa[:40]}", conteudo, "tarefa")

# --- TRANSCRIÇÃO ÁUDIO ---
async def transcrever_audio(caminho_ficheiro: str) -> str:
    with open(caminho_ficheiro, "rb") as f:
        transcricao = groq_client.audio.transcriptions.create(
            file=(os.path.basename(caminho_ficheiro), f.read()),
            model="whisper-large-v3",
            language="pt",
            response_format="text"
        )
    return transcricao

# --- RESUMO COM GROQ ---
async def resumir_texto(texto: str, contexto: str = "reuniao") -> str:
    if contexto == "reuniao":
        system = """És um assistente de negócios do Tiago Silva, que tem uma agência digital em Portugal.
        Resume reuniões de forma estruturada em português europeu.
        Formato do resumo:
        📋 RESUMO DA REUNIÃO
        
        👥 Participantes mencionados:
        [lista]
        
        🎯 Principais pontos discutidos:
        [lista numerada]
        
        ✅ Decisões tomadas:
        [lista]
        
        📌 Próximas ações:
        [lista com responsável e prazo se mencionado]
        
        💶 Valores/propostas mencionados:
        [se houver]"""
    else:
        system = "Resume o seguinte texto de forma clara e concisa em português europeu."
    
    resposta = groq_client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": f"Texto a resumir:\n\n{texto}"}
        ],
        max_tokens=1000
    )
    return resposta.choices[0].message.content

# --- COMANDOS ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    texto = """👋 Olá Tiago! Sou o teu assistente HQ.

🎙️ *Manda áudio* → transcrevo e resumo
✍️ *Escreve texto* → resumo e guardo no Notion
📋 */reuniao [cliente]* → início de sessão de reunião
✅ */tarefa [descrição]* → adiciono tarefa no Notion
💾 */guardar* → guarda o resumo da sessão no Notion
❓ */ajuda* → ver todos os comandos"""
    await update.message.reply_text(texto, parse_mode="Markdown")

async def cmd_reuniao(update: Update, context: ContextTypes.DEFAULT_TYPE):
    cliente = " ".join(context.args) if context.args else "Sem cliente definido"
    chat_id = update.effective_chat.id
    sessao_ativa[chat_id] = {
        "cliente": cliente,
        "inicio": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "notas": [],
        "tipo": "reuniao"
    }
    await update.message.reply_text(
        f"📋 Sessão iniciada: *{cliente}*\n\nManda áudios ou texto durante a reunião. No final usa /guardar.",
        parse_mode="Markdown"
    )

async def cmd_tarefa(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("❌ Usa: /tarefa descrição da tarefa")
        return
    
    tarefa = " ".join(context.args)
    await update.message.reply_text("⏳ A adicionar tarefa no Notion...")
    
    sucesso, _ = await adicionar_tarefa_notion(tarefa)
    if sucesso:
        await update.message.reply_text(f"✅ Tarefa adicionada no Notion:\n_{tarefa}_", parse_mode="Markdown")
    else:
        await update.message.reply_text("❌ Erro ao adicionar no Notion. Tenta novamente.")

async def cmd_guardar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    
    if chat_id not in sessao_ativa or not sessao_ativa[chat_id]["notas"]:
        await update.message.reply_text("❌ Não há sessão ativa ou notas para guardar. Usa /reuniao primeiro.")
        return
    
    sessao = sessao_ativa[chat_id]
    await update.message.reply_text("⏳ A resumir e guardar no Notion...")
    
    texto_completo = "\n\n".join(sessao["notas"])
    resumo = await resumir_texto(texto_completo, "reuniao")
    
    titulo = f"Reunião — {sessao['cliente']}"
    sucesso, resposta = await criar_pagina_notion(titulo, resumo, "reuniao")
    
    if sucesso:
        url = resposta.get("url", "")
        await update.message.reply_text(
            f"✅ Guardado no Notion!\n\n{resumo[:500]}...\n\n🔗 {url}",
            parse_mode="Markdown"
        )
        del sessao_ativa[chat_id]
    else:
        await update.message.reply_text("❌ Erro ao guardar no Notion.")

async def cmd_ajuda(update: Update, context: ContextTypes.DEFAULT_TYPE):
    texto = """📚 *Comandos disponíveis:*

/reuniao [cliente] — inicia sessão de reunião
/tarefa [descrição] — adiciona tarefa no Notion
/guardar — resume e guarda sessão no Notion
/ajuda — este menu

*Durante uma sessão:*
🎙️ Manda áudios → transcrevo automaticamente
✍️ Manda texto → adiciono às notas
*/guardar* → resume tudo e guarda no Notion

*Exemplos:*
`/reuniao Lápides D'Saudade`
`/tarefa Criar Meta Business Manager para Sandra`"""
    await update.message.reply_text(texto, parse_mode="Markdown")

# --- HANDLERS DE MENSAGENS ---
async def handle_audio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    await update.message.reply_text("🎙️ A transcrever áudio...")
    
    audio = update.message.voice or update.message.audio
    ficheiro = await context.bot.get_file(audio.file_id)
    
    with tempfile.NamedTemporaryFile(suffix=".ogg", delete=False) as tmp:
        await ficheiro.download_to_drive(tmp.name)
        caminho = tmp.name
    
    try:
        transcricao = await transcrever_audio(caminho)
        os.unlink(caminho)
        
        if chat_id in sessao_ativa:
            sessao_ativa[chat_id]["notas"].append(f"[Áudio transcrito]: {transcricao}")
            await update.message.reply_text(
                f"✅ Transcrito e adicionado à sessão *{sessao_ativa[chat_id]['cliente']}*:\n\n_{transcricao}_",
                parse_mode="Markdown"
            )
        else:
            resumo = await resumir_texto(transcricao)
            keyboard = [[
                InlineKeyboardButton("💾 Guardar no Notion", callback_data=f"guardar|{resumo[:200]}"),
            ]]
            await update.message.reply_text(
                f"📝 Transcrição:\n_{transcricao}_\n\n📋 Resumo:\n{resumo}",
                parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
    except Exception as e:
        await update.message.reply_text(f"❌ Erro na transcrição: {str(e)}")

async def handle_texto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    texto = update.message.text
    
    if texto.startswith("/"):
        return
    
    if chat_id in sessao_ativa:
        sessao_ativa[chat_id]["notas"].append(texto)
        cliente = sessao_ativa[chat_id]["cliente"]
        total = len(sessao_ativa[chat_id]["notas"])
        await update.message.reply_text(
            f"✅ Nota #{total} adicionada à sessão *{cliente}*\nUsa /guardar quando terminares.",
            parse_mode="Markdown"
        )
    else:
        keyboard = [[
            InlineKeyboardButton("📋 Resumir", callback_data="resumir"),
            InlineKeyboardButton("✅ Guardar como tarefa", callback_data="tarefa"),
        ]]
        await update.message.reply_text(
            "O que queres fazer com este texto?",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        context.user_data["ultimo_texto"] = texto

async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    if query.data == "resumir":
        texto = context.user_data.get("ultimo_texto", "")
        if texto:
            resumo = await resumir_texto(texto)
            await query.edit_message_text(f"📋 Resumo:\n\n{resumo}")
    
    elif query.data == "tarefa":
        texto = context.user_data.get("ultimo_texto", "")
        if texto:
            sucesso, _ = await adicionar_tarefa_notion(texto[:100])
            if sucesso:
                await query.edit_message_text(f"✅ Adicionado como tarefa no Notion!")
            else:
                await query.edit_message_text("❌ Erro ao adicionar no Notion.")

# --- MAIN ---
def main():
    app = Application.builder().token(TELEGRAM_TOKEN).build()
    
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("reuniao", cmd_reuniao))
    app.add_handler(CommandHandler("tarefa", cmd_tarefa))
    app.add_handler(CommandHandler("guardar", cmd_guardar))
    app.add_handler(CommandHandler("ajuda", cmd_ajuda))
    app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, handle_audio))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_texto))
    app.add_handler(CallbackQueryHandler(handle_callback))
    
    print("Bot Tiago HQ a correr...")
    app.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()
