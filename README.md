# Tiago HQ Bot

Bot Telegram para gestão de reuniões e tarefas com integração Notion.

## Funcionalidades
- 🎙️ Transcrição de áudio (Groq Whisper)
- 📋 Resumo de reuniões com IA
- ✅ Adicionar tarefas no Notion
- 💾 Guardar notas de reunião no Notion

## Variáveis de ambiente (Railway)
```
TELEGRAM_TOKEN=
GROQ_API_KEY=
NOTION_TOKEN=
NOTION_PAGE_ID=379bfb50b08a80dc8e0ddbb6b37b97bc
```

## Comandos
- /reuniao [cliente] — inicia sessão
- /tarefa [descrição] — adiciona tarefa
- /guardar — guarda resumo no Notion
- /ajuda — menu de ajuda
